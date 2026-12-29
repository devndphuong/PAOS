"""Từ chữ người dùng nhập tới kịch bản chờ duyệt: hiểu, viết theo hình thức, dịch, soát (ADR-0053).

Không vẽ, không đọc, không dựng gì ở đây. Kết quả luôn dừng lại chờ người dùng xác nhận."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from agents.dialogue import (
    actions,
    casting,
    director,
    interpreter,
    parse,
    scriptwriter,
    terms,
    writer,
)
from agents.dialogue.forms import DEFAULT_FORM, FORMS, form_of
from agents.dialogue.language import LANGUAGES, detect, fits
from agents.dialogue.themes import DEFAULT_STYLE, theme_of
from sdk.agent import AgentError
from sdk.provider import ErrorCode

_KEEP = 5  # số bản dịch cũ giữ cho mỗi lời
Progress = Callable[[float, str], Awaitable[None]]


def settle_acts(script: dict[str, Any], style: str) -> list[str]:
    """Mọi hành động thành hành động dựng được; trả lời báo cho những chỗ phải thay hay bỏ."""
    notes = []
    starts = sorted(p["from_line"] for p in script["places"]) or [1]
    for line in script["lines"]:
        first = max((s for s in starts if s <= line["n"]), default=1)
        until = min((s for s in starts if s > line["n"]), default=len(script["lines"]) + 1)
        here = [x for x in script["lines"] if first <= x["n"] < until]
        people = director.visible(here)
        act, note = actions.resolve(line.get("act"), line["speaker"], people, style != "anime3d")
        line["act"] = act
        if note:
            notes.append(f"Lời {line['n']}: {note}")
    return notes


class Scribe:
    """Người viết. `ask(prompt, schema, tokens, system)` hỏi máy viết; `outside()` cho biết còn dùng
    được dịch vụ ngoài không."""

    def __init__(
        self,
        ask: Callable[..., Awaitable[dict[str, Any]]],
        progress: Progress,
        outside: Callable[[], bool],
        settings: dict[str, Any],
        translate: interpreter.Translate | None = None,
    ) -> None:
        self._ask, self._progress, self._outside = ask, progress, outside
        self._settings = settings
        self._translate = translate
        self.notes: list[str] = []
        self._written = "vi"
        key = str(settings.get("form") or DEFAULT_FORM)
        self.form_key = key if key in FORMS else DEFAULT_FORM
        self.form = form_of(key)
        self.theme = str(settings.get("theme") or self.form.theme)
        self.language = str(settings.get("language") or "vi")
        if self.language not in LANGUAGES:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                "Chưa có giọng cho ngôn ngữ này",
                hint=f"Chọn một trong: {', '.join(x.native for x in LANGUAGES.values())}",
            )

    async def write(self, text: str) -> dict[str, Any]:
        text = text.strip()
        if not any(c.isalnum() for c in text):
            raise AgentError(
                ErrorCode.INVALID_INPUT, "Chưa có nội dung", hint="Nhập nội dung trước đã"
            )
        found = detect(text)
        if self.form_key == DEFAULT_FORM:
            script, written = await self._from_dialogue(text, found), found
        else:
            # kịch bản luôn viết bằng tiếng Việt trước để người dùng đọc và soát được
            script, written = await self._from_content(text), "vi"
        target = "" if written == self.language else self.language
        self._written = written
        await self._fill(script, target, acting=self.form_key == DEFAULT_FORM)
        if target:
            await self._translate_cards(script)
        self.notes += settle_acts(script, str(self._settings.get("style") or DEFAULT_STYLE))
        casting.cast_voices(script["characters"], self.language, self.form)
        for line in script["lines"]:
            line["subtitle"] = line["spoken"]
        return script | {
            "source": text,
            "source_language": found,
            "script_language": written,
            "language": self.language,
            "form": self.form_key,
            "translated": bool(target),
        }

    async def retranslate(self, script: dict[str, Any]) -> dict[str, Any]:
        """Dịch lại đúng những lời người dùng vừa sửa bản gốc, không đụng lời khác."""
        written = str(script.get("script_language") or "vi")
        stale = [x for x in script["lines"] if x.pop("stale", False)]
        target = "" if written == self.language else self.language
        for line in stale:  # giữ lại các bản dịch trước để người dùng quay lại được
            if line.get("spoken"):
                line["history"] = [*(line.get("history") or []), line["spoken"]][-_KEEP:]
            line["spoken"] = line["back"] = ""
            line["seen"] = False
        if stale:
            await self._fill(
                {**script, "lines": stale, "all_lines": script["lines"]}, target, acting=False
            )
        for line in stale:
            line["subtitle"] = line["spoken"]
        return script

    # --- hội thoại có sẵn -------------------------------------------------------------------
    async def _from_dialogue(self, text: str, language: str) -> dict[str, Any]:
        lines = parse.dialogue(text)
        if not lines:
            raise AgentError(
                ErrorCode.INVALID_INPUT, "Chưa có hội thoại", hint="Nhập ít nhất một câu thoại"
            )
        if len(lines) > parse.MAX_LINES:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"Hội thoại có {len(lines)} lời, tối đa {parse.MAX_LINES}",
                hint="Chia thành nhiều video",
            )
        if len({x["speaker"] for x in lines if x["speaker"]}) > writer.MAX_CAST:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"Tối đa {writer.MAX_CAST} nhân vật trong một video",
                hint="Bớt nhân vật hoặc chia thành nhiều video",
            )
        await self._progress(2.0, "Đang hiểu hội thoại và lập hồ sơ nhân vật")
        data = await self._ask(
            writer.cast_prompt(lines, self.theme), writer.CAST_SCHEMA, 1800, writer.SYSTEM
        )
        return {**writer.build_cast(lines, data, self.theme), "lines": lines, "cards": []}

    # --- viết từ nội dung -------------------------------------------------------------------
    async def _from_content(self, text: str) -> dict[str, Any]:
        if len(text) > scriptwriter.MAX_SOURCE:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"Nội dung dài {len(text)} ký tự, tối đa {scriptwriter.MAX_SOURCE}",
                hint="Chia nội dung thành nhiều video",
            )
        seconds = float(self._settings.get("length") or 60)
        ask = scriptwriter.prompt(self.form, text, seconds, self.theme)
        shape = scriptwriter.schema(self.form)
        best: dict[str, Any] = {}
        faults: list[str] = []
        for attempt in range(3):
            await self._progress(
                3.0 + 2 * attempt,
                "Đang viết kịch bản"
                if not attempt
                else f"Đang viết lại: {'; '.join(faults)}"[:120],
            )
            again = f"\n\nBẢN TRƯỚC CÓ LỖI, viết lại cả kịch bản và sửa: {'; '.join(faults)}."
            data = await self._ask(
                ask + (again if faults else ""), shape, 6000, scriptwriter.SYSTEM
            )
            script = scriptwriter.build(self.form, data, text, self.theme)
            if not script["lines"]:
                faults = faults or ["không có lời nào đúng khuôn"]
                continue
            left = scriptwriter.problems(self.form, script, text)
            if not best or len(left) <= len(faults):
                best, faults = script, left
            if not left:
                break
        if not best:
            raise AgentError(
                ErrorCode.QUALITY_BELOW_THRESHOLD,
                "Máy chưa viết được kịch bản dùng được",
                hint="Dùng ChatGPT, hoặc viết nội dung rõ hơn rồi chạy lại",
            )
        self.notes += [f"Cần bạn soát: {x}" for x in faults]
        if not self.form.facts_only and len(text.split()) < 40:  # noqa: PLR2004
            self.notes.append(
                "Nội dung bạn nhập ngắn nên máy viết thêm từ kiến thức chung: hãy kiểm lại dữ kiện"
            )
        return best

    # --- dịch và cảm xúc --------------------------------------------------------------------
    async def _fill(self, script: dict[str, Any], target: str, acting: bool) -> None:
        lines = script["lines"]
        if not target and not acting:
            writer.apply_lines(lines, {}, "", [])
            return
        names = [c["name"] for c in script["characters"]]
        size = writer.LINES_PER_CALL if self._outside() else 8
        for start in range(0, len(lines), size):
            batch = lines[start : start + size]
            await self._progress(
                10.0 + 80.0 * start / len(lines),
                f"Đang {'dịch' if target else 'biên tập'} lời {start + 1}/{len(lines)}",
            )
            # dịch vụ ngoài làm một lượt; mô hình trên máy xét cảm xúc và dịch thành hai việc riêng
            goal = target if self._outside() else ""
            schema = writer.lines_schema(bool(goal), acting)
            missing = batch
            for _attempt in range(3 if acting or goal else 0):
                ask = writer.lines_prompt(missing, script, goal, self.theme)
                data = await self._ask(ask, schema, 130 * len(missing) + 200, writer.SYSTEM)
                missing = writer.apply_lines(missing, data, goal, names)
                if not missing or (goal and not self._outside()):
                    break
            if target and not self._outside():
                waiting = missing if goal else batch
                if self._translate:  # máy dịch chuyên dụng; không có thì nhờ mô hình viết dịch tạm
                    waiting = await self._interpret(self._translate, waiting, script, target, names)
                missing = await self._one_by_one(waiting, script, target, names)
            if missing:
                raise AgentError(
                    ErrorCode.QUALITY_BELOW_THRESHOLD,
                    f"Chưa dịch được {len(missing)} câu, vd: {missing[0]['original'][:60]}",
                    hint="Dùng ChatGPT để dịch, hoặc chạy lại",
                )
            if target and self._outside():
                fixes = await self._ask(
                    writer.check_prompt(batch, target),
                    writer.CHECK_SCHEMA,
                    120 * len(batch) + 200,
                    writer.SYSTEM,
                )
                writer.apply_fixes(batch, fixes, target, names)
        if target:
            source = str(script.get("script_language") or self._written)
            wrong = 0
            for line in lines:
                line["check"] = interpreter.inspect(line, source, target, names)
                wrong += bool(line["check"])
            if wrong and len(lines) == len(script["lines"]):
                self.notes.append(f"{wrong} lời máy không chắc đã dịch đúng, cần bạn xem lại")
        if acting and not self._outside():
            writer.second_guess(lines)

    async def _interpret(
        self,
        translate: interpreter.Translate,
        batch: list[dict[str, Any]],
        script: dict[str, Any],
        target: str,
        names: list[str],
    ) -> list[dict[str, Any]]:
        """Máy dịch trên máy, từng lời một; trả những lời nó không dịch được."""
        source = str(script.get("script_language") or self._written)
        worker = interpreter.Interpreter(translate, source, target, names)
        every = script.get("all_lines") or script["lines"]
        left = []
        for i, line in enumerate(batch):
            await self._progress(
                10.0 + 80.0 * line["n"] / max(len(every), line["n"]),
                f"Đang dịch và kiểm lời {line['n']}/{len(every)}",
            )
            before = [x for x in every if x["n"] < line["n"]]
            try:
                if not await worker.line(line, script, before):
                    left.append(line)
            except Exception as exc:  # chưa cài hoặc hỏng: phần còn lại dịch bằng mô hình viết
                self._translate = None
                reason = getattr(exc, "message", "") or str(exc)
                self.notes.append(
                    f"{reason}. Bản dịch này do mô hình viết làm nên có thể sai nhiều, hãy đọc kỹ"
                )
                return left + batch[i:]
        return left

    async def _one_by_one(
        self, batch: list[dict[str, Any]], script: dict[str, Any], target: str, names: list[str]
    ) -> list[dict[str, Any]]:
        """Mô hình trên máy dịch từng câu rồi tự dịch ngược; trả những câu chưa dịch được."""
        source = str(script.get("script_language") or self._written)
        missing = []
        for line in batch:
            who = "" if line.get("offscreen") else line["speaker"]
            for _attempt in range(2):
                ask = writer.one_prompt(line["original"], source, target, who)
                got = await self._ask(ask, writer.ONE_SCHEMA, 260, writer.ONE_SYSTEM)
                text = " ".join(str(got.get("translation") or "").split())
                if fits(text, target, names):
                    line["spoken"] = line["translated"] = text
                    break
            else:
                missing.append(line)
                continue
            back = writer.one_prompt(line["spoken"], target, "vi")
            got = await self._ask(back, writer.ONE_SCHEMA, 260, writer.ONE_SYSTEM)
            line["back"] = " ".join(str(got.get("translation") or "").split())
        return missing

    async def _translate_cards(self, script: dict[str, Any]) -> None:
        found = [script["title"], *scriptwriter.card_strings(script)]
        if self._translate and not self._outside():
            data = await self._interpret_cards(self._translate, found)
        else:
            data = await self._ask_cards(found)
        table = {}
        for row in writer._rows(data, "items"):
            i, text = row.get("i"), " ".join(str(row.get("text") or "").split())
            if isinstance(i, int) and 0 <= i < len(found) and fits(text, self.language, []):
                table[found[i]] = text
        script["title_translated"] = table.get(script["title"], script["title"])
        missing = [x for x in found[1:] if x not in table]
        if missing:  # bảng còn chữ chưa dịch thì bỏ bảng đó, không chiếu lẫn hai thứ tiếng
            lost = set(missing)
            before = len(script["cards"])
            script["cards"] = [
                c
                for c in script["cards"]
                if not lost & set(scriptwriter.card_strings({"cards": [c]}))
            ]
            self.notes.append(f"Bỏ {before - len(script['cards'])} bảng minh họa chưa dịch được")
        scriptwriter.put_strings(script, table)

    async def _ask_cards(self, found: list[str]) -> dict[str, Any]:
        rows = "\n".join(f"{i}. {x}" for i, x in enumerate(found))
        name = LANGUAGES[self.language].name
        return await self._ask(
            f"Dịch từng mục ngắn sang {name}, thật gọn để in lên hình, đúng số i. Tiền 'đồng' viết "
            f"là VND, không giữ chữ tiếng Việt có dấu:\n{rows}",
            scriptwriter.CARD_SCHEMA,
            40 * len(found) + 100,
            writer.SYSTEM,
        )

    async def _interpret_cards(
        self, translate: interpreter.Translate, found: list[str]
    ) -> dict[str, Any]:
        rows = []
        for i, text in enumerate(found):
            fixed = terms.fixed(text, self.language) if self._written == "vi" else []
            ask = {
                "text": terms.plain(text),
                "source": self._written,
                "target": self.language,
                "terms": [{"from": a, "to": b} for a, b in fixed],
            }
            rows.append({"i": i, "text": await translate(ask) if text.strip() else ""})
        return {"items": rows}

    def energy(self) -> float:
        return theme_of(self.theme).energy * self.form.energy
