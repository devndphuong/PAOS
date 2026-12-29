"""Từ chữ người dùng nhập tới kịch bản chờ duyệt: hiểu, viết theo hình thức, dịch, soát (ADR-0053).

Không vẽ, không đọc, không dựng gì ở đây. Kết quả luôn dừng lại chờ người dùng xác nhận."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from agents.dialogue import (
    actions,
    bilingual,
    casting,
    director,
    interpreter,
    native,
    parse,
    quick,
    scriptwriter,
    terms,
    things,
    writer,
)
from agents.dialogue.forms import DEFAULT_FORM, FORMS, form_of
from agents.dialogue.language import LANGUAGES, detect, fits
from agents.dialogue.themes import DEFAULT_STYLE, theme_of
from sdk.agent import AgentError
from sdk.provider import ErrorCode

_LONGEST_NAME = 12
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
        self.names: dict[str, str] = {}  # tên nhân vật viết bằng chữ của ngôn ngữ video
        self._written = "vi"
        self._people: dict[str, Any] = {}  # nhân vật đã chốt ở lượt viết đầu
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
        if self._settings.get("given") and self.language != "vi":
            return self._from_given(text)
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
        if written == "vi":
            things.fill(script["lines"])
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

    def _from_given(self, text: str) -> dict[str, Any]:
        """Người dùng đã có bản dịch: ghép lời, chọn vai, giọng. Không gọi AI, không sửa chữ."""
        found = bilingual.pair(text, self.language, str(self._settings.get("translation") or ""))
        if not found["done"]:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                found["reason"],
                hint="Dán bản dịch vào ô ở bước 3, hoặc chọn để máy dịch",
            )
        lines = [
            {"n": i, "speaker": x["speaker"], "original": x["original"] or x["spoken"], "note": ""}
            for i, x in enumerate(found["lines"], 1)
        ]
        self._check_size(lines)
        both = len(found["bare"]) < len(lines)
        speakers = list(dict.fromkeys(x["speaker"] for x in lines if x["speaker"]))
        people = [{"name": n, "gender": g} for n, g in native.genders(speakers).items()]
        said = " ".join(x["original"] for x in lines)
        data = {"characters": people, "places": bilingual.place_of(said), "title": ""}
        script = {**writer.build_cast(lines, data, self.theme), "lines": lines, "cards": []}
        writer.apply_lines(lines, {}, "", [])
        writer.second_guess(lines)
        for line, given in zip(lines, found["lines"], strict=True):
            line |= {"spoken": given["spoken"], "translated": given["spoken"], "back": "",
                     "subtitle": given["spoken"], "check": [], "act": None}  # fmt: skip
            if not given["spoken"]:
                line["stale"] = True  # bấm "Dịch lại" thì máy chỉ dịch đúng những lời này
        script["title"] = " ".join(lines[0]["original"].split())[:60]
        if both:
            things.fill(lines)
        casting.cast_voices(script["characters"], self.language, self.form)
        if not found["ready"]:
            self.notes.append(found["reason"])
        return script | {
            "source": text,
            "source_language": "vi" if both else self.language,
            "script_language": "vi" if both else self.language,
            "language": self.language,
            "form": self.form_key,
            "translated": both,
            "given": True,
        }

    @staticmethod
    def _check_size(lines: list[dict[str, Any]]) -> None:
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
        if written == "vi":
            things.fill(script["lines"])
        script["names"] = {**(script.get("names") or {}), **self.names}
        return script

    # --- hội thoại có sẵn -------------------------------------------------------------------
    async def _from_dialogue(self, text: str, language: str) -> dict[str, Any]:
        lines = parse.dialogue(text)
        if not lines:
            raise AgentError(
                ErrorCode.INVALID_INPUT, "Chưa có hội thoại", hint="Nhập ít nhất một câu thoại"
            )
        self._check_size(lines)
        await self._progress(2.0, "Đang hiểu hội thoại và lập hồ sơ nhân vật")
        if self._outside():
            data = await self._ask(
                writer.cast_prompt(lines, self.theme), writer.CAST_SCHEMA, 1800, writer.SYSTEM
            )
        if not self._outside():  # kể cả khi dịch vụ ngoài vừa hỏng giữa chừng
            known = {x["speaker"] for x in lines if x["speaker"]}
            shape = quick.cast_schema(len(known), any(not x["speaker"] for x in lines))
            ask = quick.cast_prompt(lines, self.theme)
            data = quick.cast_data(await self._ask(ask, shape, 700, writer.SYSTEM))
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
        for attempt in range(3 if self._outside() else 2):
            await self._progress(
                3.0 + 2 * attempt,
                "Đang viết kịch bản"
                if not attempt
                else f"Đang viết lại: {'; '.join(faults)}"[:120],
            )
            again = f"\n\nBẢN TRƯỚC CÓ LỖI, viết lại cả kịch bản và sửa: {'; '.join(faults)}."
            if self._outside():
                data = await self._ask(
                    ask + (again if faults else ""), shape, 6000, scriptwriter.SYSTEM
                )
            if not self._outside():
                data = await self._quick_story(text, seconds, again if faults else "")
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

    async def _quick_story(self, text: str, seconds: float, again: str) -> dict[str, Any]:
        """Viết bằng mô hình trên máy: chốt nhân vật trước, rồi mới viết lời."""
        if quick.told(self.form) and not self._people:
            ask, shape = quick.plan(self.form, text, self.theme)
            self._people = await self._ask(ask, shape, 500, scriptwriter.SYSTEM)
            await self._progress(5.0, "Đang viết lời thoại")
        who = quick.names(self.form, self._people)
        people = writer._rows(self._people, "characters")
        ask = quick.story_prompt(self.form, text, seconds, self.theme, people) + again
        shape = quick.story_schema(self.form, seconds, who)
        lines = await self._ask(ask, shape, 2200, scriptwriter.SYSTEM)
        return quick.story_data(self.form, {**self._people, **lines})

    # --- dịch và cảm xúc --------------------------------------------------------------------
    async def _fill(self, script: dict[str, Any], target: str, acting: bool) -> None:
        lines = script["lines"]
        if not target and not acting:
            writer.apply_lines(lines, {}, "", [])
            return
        names = [c["name"] for c in script["characters"]]
        # máy dịch tự chia đoạn; chia nhỏ ở đây chỉ làm phải đổi qua đổi lại hai mô hình
        size = writer.LINES_PER_CALL if self._outside() else 16
        for start in range(0, len(lines), size):
            batch = lines[start : start + size]
            await self._progress(
                10.0 + 80.0 * start / len(lines),
                f"Đang {'dịch' if target else 'biên tập'} lời {start + 1}/{len(lines)}",
            )
            # dịch vụ ngoài làm một lượt; mô hình trên máy xét cảm xúc và dịch thành hai việc riêng
            goal = target if self._outside() else ""
            missing: list[dict[str, Any]] = []
            if acting and not goal:
                await self._act(batch, names)
            if goal:
                missing = await self._ask_lines(batch, script, goal, acting)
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
            await self._settle_words(script, lines, target)
        if acting and not self._outside():
            writer.second_guess(lines)

    async def _settle_words(
        self, script: dict[str, Any], lines: list[dict[str, Any]], target: str
    ) -> None:
        """Những chữ có đúng một cách viết: tên riêng, đây đó kia. Rồi soát từng lời."""
        source = str(script.get("script_language") or self._written)
        names = [c["name"] for c in script["characters"]]
        await self._own_names(script, lines)
        wrong = 0
        for line in lines:
            if source == "vi":
                line["spoken"] = things.point_right(line["original"], line["spoken"], target)
            line["check"] = interpreter.inspect(line, source, target, names)
            wrong += bool(line["check"])
        if wrong and len(lines) == len(script["lines"]):
            self.notes.append(f"{wrong} lời máy không chắc đã dịch đúng, cần bạn xem lại")

    async def _own_names(self, script: dict[str, Any], lines: list[dict[str, Any]]) -> None:
        """Tên nhân vật viết bằng chữ của ngôn ngữ video, cùng một cách ở mọi lời."""
        if self.language not in native.NEEDS:
            return
        cast = [c["name"] for c in script["characters"]]
        forms, unknown = native.table(cast, self.language)
        for word in unknown if self._translate else []:
            ask = {"text": word, "source": "vi", "target": self.language, "quick": True}
            try:
                said = " ".join((await self._translate(ask)).split()).strip("。.!？? ")  # type: ignore[misc]  # noqa: RUF001
            except Exception:
                break
            if fits(said, self.language, []) and len(said) <= _LONGEST_NAME:
                forms[word] = said
        forms |= {k: v for k, v in (script.get("names") or {}).items() if v}  # người dùng đã sửa
        script["names"] = self.names = forms
        for line in lines:
            for key in ("spoken", "translated"):
                line[key] = native.apply(str(line.get(key) or line["spoken"]), forms)

    async def _ask_lines(
        self, batch: list[dict[str, Any]], script: dict[str, Any], goal: str, acting: bool
    ) -> list[dict[str, Any]]:
        """Dịch vụ ngoài dịch và diễn cả đoạn trong một lượt; trả những lời còn thiếu."""
        names = [c["name"] for c in script["characters"]]
        schema = writer.lines_schema(True, acting)
        missing = batch
        for _attempt in range(3):
            ask = writer.lines_prompt(missing, script, goal, self.theme)
            data = await self._ask(ask, schema, 130 * len(missing) + 200, writer.SYSTEM)
            missing = writer.apply_lines(missing, data, goal, names)
            if not missing or not self._outside():
                break
        return missing

    async def _act(self, batch: list[dict[str, Any]], names: list[str]) -> None:
        """Mô hình trên máy chỉ nói cảm xúc và việc làm của từng lời, mã lo phần còn lại."""
        ask, shape = quick.acting_prompt(batch), quick.acting_schema(len(batch))
        data = await self._ask(ask, shape, 45 * len(batch) + 80, writer.SYSTEM)
        writer.apply_lines(batch, quick.acting_data(data, batch), "", names)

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
        every = script.get("all_lines") or script["lines"]
        left: list[dict[str, Any]] = []
        careful = self._settings.get("care") == "careful"
        worker = interpreter.Interpreter(translate, source, target, names, careful)
        waiting = batch
        if not careful and not any(x.get("retry") for x in batch):
            await self._progress(12.0, f"Đang dịch {len(batch)} lời")
            waiting = []
            for start in range(0, len(batch), interpreter.BLOCK):
                part = batch[start : start + interpreter.BLOCK]
                before = [x for x in every if x["n"] < part[0]["n"]]
                try:
                    waiting += await worker.block(part, script, before)
                except Exception:
                    waiting += part
        for i, line in enumerate(waiting):
            await self._progress(
                40.0 + 50.0 * i / len(waiting),
                f"Đang {'dịch và kiểm' if careful else 'dịch lại'} lời {line['n']}/{len(every)}",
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
                return left + [x for x in waiting[i:] if not x.get("spoken")]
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
        table = {k: native.apply(v, script.get("names") or {}) for k, v in table.items()}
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
                "quick": self._settings.get("care") != "careful",
            }
            rows.append({"i": i, "text": await translate(ask) if text.strip() else ""})
        return {"items": rows}

    def energy(self) -> float:
        return theme_of(self.theme).energy * self.form.energy
