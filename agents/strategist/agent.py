"""Strategist Agent — yêu cầu bằng lời -> kế hoạch chiến dịch để người duyệt (ADR-0068)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from agents.lesson import bank, phrases, reader, talk, troupe
from agents.strategist import ideas, library
from agents.strategist.brief import Brief
from agents.strategist.understand import MAKE, Ask, as_dict, how_many, slots, understand
from sdk.agent import (
    AgentContext,
    AgentError,
    AgentManifest,
    Artifact,
    ExecResult,
    Plan,
    ReviewResult,
    ValidationResult,
    load_agent_manifest,
)
from sdk.provider import ErrorCode

_MANIFEST_PATH = Path(__file__).parent / "manifest.yaml"
_NAMES = {"tiktok": "TikTok", "facebook": "Facebook", "youtube": "YouTube"}
_POSTING = {
    "ask": "bạn bấm đăng từng bài",
    "approved": "bạn duyệt video xong là tự lên lịch",
    "plan": "DUYỆT KẾ HOẠCH NÀY LÀ DỰNG VÀ ĐĂNG CÔNG KHAI LUÔN, không hỏi lại",
}
# Đề bài có sẵn câu Nhật: làm đúng dạng của đề, không xét danh sách định dạng của kênh.
_BY_BRIEF = (library.PHRASES, library.TALK)
_GUESSED = re.compile(r"^(?:anh|chị|cô|ông|em|cậu)(?= (?:là|có|đã|đang|muốn|thích|ở|đi)\b)", re.I)
_TRIES = 3  # số lượt viết lại tối đa cho mỗi nhóm ý


_MORE = "Tích “Viết ý bằng ChatGPT” rồi giao lại, hoặc dán sẵn câu Nhật kèm nghĩa."


class StrategistAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        if not str(inputs.get("request") or "").strip():
            return ValidationResult(ok=False, reason="MISSING_REQUEST")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._inputs = inputs
        now = datetime.fromisoformat(str(inputs["now"]))
        ask = understand(str(inputs["request"]), now, inputs.get("brand") or {})
        return Plan(prompt=str(inputs["request"]), context={"ask": ask})

    async def execute(self, plan: Plan) -> ExecResult:
        ask: Ask = plan.context["ask"]
        if ask.action != "campaign":
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                "Chưa rõ bạn muốn làm nội dung gì",
                hint="Ví dụ: Làm 5 video TikTok về cà phê phin, từ ngày mai lúc 9 giờ",
            )
        notes = list(ask.notes)
        channel: dict[str, Any] = self._inputs.get("brand") or {}
        used = [str(x) for x in self._inputs.get("used_formats") or []]
        self._sources = self._gather(channel, ask)
        weights = {str(k): float(v) for k, v in (self._inputs.get("format_weights") or {}).items()}
        chosen = library.choose(ask.count, channel, ask.formats, used, bool(self._sources), weights)
        if not chosen:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                "Kênh này chưa bật định dạng nào mà tôi tự dựng được",
                hint="Vào màn Kênh của tôi, chọn thêm định dạng được dùng",
            )
        if library.lacks_sources(chosen) and not ideas.facts(self._sources):
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                "Tư liệu quá ít để viết: cần ít nhất ba dữ kiện riêng biệt",
                hint="Thêm vài dòng: thông số, điểm được, điểm chưa được",
            )
        for key in dict.fromkeys(chosen):
            roles = library.formats()[key].get("write", {}).get("roles") or []
            missing = ideas.lacking_roles(ideas.facts(self._sources), roles)
            if missing:
                raise AgentError(
                    ErrorCode.INVALID_INPUT,
                    f"Tư liệu chưa nói: {', '.join(missing)}. Tôi không tự bịa phần này",
                    hint="Thêm dòng có nhãn, ví dụ: “Chưa được: dây điện ngắn”",
                )
        if not ask.formats:
            notes += [
                f"Làm nhiều “{library.formats()[k]['name']}” hơn vì được xem gấp {weights[k]:g} "
                "lần mức thường"
                for k in dict.fromkeys(chosen)
                if weights.get(k, 1.0) > 1.2  # noqa: PLR2004 — chênh ít thì không đáng nói
            ]
        approved = channel.get("formats") or []
        outside = [
            k for k in dict.fromkeys(chosen)
            if approved and k not in approved and k not in _BY_BRIEF  # do chính đề bài quyết
        ]  # fmt: skip
        notes += [
            f"“{library.formats()[k]['name']}” nằm ngoài danh sách định dạng của kênh, tôi làm "
            "theo lời bạn"
            for k in outside
        ]
        items = await self._fill(plan.prompt, ask, chosen, channel, notes)
        for item, when in zip(items, slots(ask), strict=False):
            item["planned_at"] = when.isoformat()
        made_plan = {
            **as_dict(ask),
            "brief": brief(channel, ask, items),
            "request": plan.prompt,
            "name": self._name(plan.prompt),
            "count": len(items),
            "notes": notes,
            "photos": self._inputs.get("photos") or [],
            "autopost": channel.get("autopost") or "ask",
            "youtube": _shape(channel, ask),
            "items": items,
        }
        question = f"Duyệt kế hoạch {len(items)} video: {made_plan['name']}?"
        return ExecResult(
            data={"plan": made_plan, "question": question, "summary": summary(made_plan)}
        )

    def _gather(self, channel: dict[str, Any], ask: Ask) -> str:
        """Tư liệu của lần giao này trước (kể cả mục NỘI DUNG của đề bài), rồi tới nền của kênh."""
        written = [b.get("content") for b in ask.briefs]
        parts = [self._inputs.get("sources"), *written, channel.get("facts")]
        return "\n\n".join(str(p).strip() for p in parts if str(p or "").strip())

    async def _fill(
        self, request: str, ask: Ask, chosen: list[str], channel: dict[str, Any], notes: list[str]
    ) -> list[dict[str, Any]]:
        """Nội dung cho từng chỗ, đúng thứ tự định dạng đã chọn."""
        prepared = [n for n, k in enumerate(chosen) if k == library.LESSON]
        sayings = [n for n, k in enumerate(chosen) if k in _BY_BRIEF]
        written = [n for n in range(len(chosen)) if n not in {*prepared, *sayings}]
        found: dict[int, dict[str, Any]] = {}
        if prepared:
            found |= zip(prepared, self._lessons(len(prepared), ask, notes), strict=False)
        if sayings:
            found |= zip(
                sayings, await self._sayings(len(sayings), ask, channel, notes), strict=False
            )
        if written:
            themes = library.pillars(channel)
            jobs = {}
            for n in written:
                item = library.formats()[chosen[n]]
                angles = item["write"]["angles"]
                turn = sum(k == chosen[n] for k in chosen[:n])
                jobs[n] = ideas.Job(
                    item, angles[turn % len(angles)], themes[n % len(themes)] if themes else ""
                )
            made = await self._write_ideas(request, channel, jobs)
            notes.append(
                "Mỗi câu đã được đối chiếu với một dòng tư liệu, ghi ngay bên dưới câu đó"
                if self._sources
                else "Ý do AI viết không có tư liệu, có thể sai kiến thức: bạn kiểm từng câu, hoặc "
                "đưa tư liệu rồi giao lại"
            )
            if len(made) < len(written):
                notes.append(f"Chỉ viết được {len(made)}/{len(written)} ý đạt yêu cầu")
            found |= made
        for n, item in found.items():
            key = chosen[n]
            kind = (item.get("lesson") or {}).get("kind")
            if key in _BY_BRIEF:
                key = library.TALK if kind == talk.KIND else library.PHRASES
            item |= {
                "format": key,
                **library.production(library.formats()[key]),
                "checks": library.checks(key, channel),
            }
        return [found[n] for n in sorted(found)]

    def _lessons(self, count: int, ask: Ask, notes: list[str]) -> list[dict[str, Any]]:
        """Bài lấy từ bộ soạn sẵn: mô hình trên máy viết tiếng Nhật chưa đủ tin để đem dạy."""
        left = bank.unused(
            [str(t) for t in self._inputs.get("used_titles") or []], self._inputs.get("own_lessons")
        )
        if not left:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                "Đã dùng hết bộ bài tiếng Nhật soạn sẵn cho kênh này",
                hint="Cần soạn thêm bài, hoặc bỏ bài cũ trong chiến dịch để làm lại",
            )
        chosen = left[:count]
        notes.append("Câu tiếng Nhật do AI soạn: bạn đọc kỹ từng câu trước khi duyệt")
        if len(chosen) < count:
            notes.append(f"Chỉ còn {len(chosen)} bài soạn sẵn chưa dùng, bạn cần {count}")
        return [bank.outline(x) for x in chosen]

    async def _sayings(
        self, count: int, ask: Ask, channel: dict[str, Any], notes: list[str]
    ) -> list[dict[str, Any]]:
        """Câu người dùng dán sẵn thì giữ nguyên từng chữ; chỉ có chủ đề thì lấy trong kho."""
        request = str(self._inputs["request"])
        jobs = list(ask.briefs) or [Brief("", {"topic": "", "content": request})] * count
        made: list[dict[str, Any]] = []
        said: list[str] = []
        taken: set[str] = set()
        sources = str(self._inputs.get("sources") or "")
        for job in jobs[:count]:
            about = job.topic or (request if not ask.briefs else job.orders)
            paper = reader.read(job.whole if ask.briefs else request, sources)
            if paper.talk:
                made.append(talk.outline(await self._talk(paper, job.topic, made, said)))
                continue
            own = phrases.complete(paper.phrases)
            if own:
                group = await self._meanings(own[: phrases.MOST], said)
                title = job.topic or paper.title or _title(own, about)
                if len(own) > phrases.MOST:
                    said.append(f"Mỗi video tối đa {phrases.MOST} câu, tôi lấy các câu đầu")
                said.append("Câu tiếng Nhật và nghĩa lấy nguyên từ đề bài, không thêm câu nào")
            else:
                group, title = await self._pick(about, how_many(about), taken, said), job.topic
            taken |= {p["ja"] for p in group}
            topic = phrases.topic_of(about)
            name = title or _named(request, count) or f"{len(group)} câu {_kind(topic)}tiếng Nhật"
            again = sum(i["title"].startswith(name[:1].upper() + name[1:]) for i in made)
            name += f", phần {again + 1}" if again else ""
            question = paper.ask or _question(job) or _asked(topic, group)
            lesson = phrases.build(
                name, group, troupe.wanted(request), question, self._recent(made), self._seed()
            )
            if self._inputs.get("english"):
                lesson = {**lesson, "english": True}
            wrong = phrases.problems(lesson)
            if wrong:
                raise AgentError(
                    ErrorCode.INVALID_INPUT, f"“{name}”: {'; '.join(wrong)}",
                    hint="Thêm dòng nghĩa tiếng Việt ngay dưới câu đó rồi giao lại",
                )  # fmt: skip
            explained = await self._explain(group, paper, said) if paper.explain else {}
            lesson = phrases.teach(lesson, paper, explained)
            said += [f"Chưa làm được lời dặn này: “{x}”" for x in paper.unclear]
            made.append(phrases.outline(lesson))
            said.append(_course(lesson))
        notes += dict.fromkeys(said)
        return made

    async def _meanings(self, group: list[dict[str, Any]], said: list[str]) -> list[dict[str, Any]]:
        """Câu nào đề bài không ghi nghĩa thì máy dịch, và nói rõ câu đó do máy dịch."""
        out = []
        for phrase in group:
            if phrase.get("vi"):
                out.append(phrase)
                continue
            text = await self._translated(phrase["ja"], "vi")
            if text:
                said.append(f"Nghĩa của “{phrase['ja']}” do máy dịch: {text}. Bạn kiểm lại")
            out.append({**phrase, "vi": text})
        if self._inputs.get("english"):
            out = [{**p, "en": p.get("en") or await self._translated(p["ja"], "en")} for p in out]
            said.append("Nghĩa tiếng Anh do máy dịch, bạn kiểm lại")
        return out

    async def _translated(
        self, text: str, target: str, names: dict[str, str] | None = None, source: str = "ja"
    ) -> str:
        """Dịch trên máy. Máy chưa cài bộ dịch thì rỗng, để bước kiểm bài nói đúng câu nào thiếu."""
        ask: dict[str, Any] = {"text": text, "source": source, "target": target}
        if names:
            ask["terms"] = [{"from": k, "to": v} for k, v in names.items()]
        try:
            text = str((await self._ctx.call("text.translate@1", ask))["text"]).strip(" .\n")
        except Exception:
            return ""
        if target == "vi":  # tiếng Nhật bỏ chủ ngữ: máy đoán bừa "Anh", "Cô", có khi trái giới
            text = _GUESSED.sub("Bạn", text)
        return text[:1].upper() + text[1:]

    def _recent(self, made: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Ai đã đóng những video gần đây, mới nhất trước, kể cả các video cùng kế hoạch này."""
        fresh = [lineup(i["lesson"]) for i in reversed(made) if i.get("lesson")]
        return [*fresh, *(self._inputs.get("used_casts") or [])]

    def _seed(self) -> int:
        return len(self._inputs.get("used_titles") or [])

    async def _set_scene(self, lesson: dict[str, Any], scene: str) -> None:
        """Nơi kho chưa có lời tả thì dịch đúng lời người dùng, không lấy đại một nơi khác."""
        if scene and not phrases.place_named(scene):
            told = await self._translated(scene, "en", source="vi")
            lesson["places"] = talk.views(scene, told)

    async def _talk(
        self, paper: reader.Paper, topic: str, made: list[dict[str, Any]], said: list[str]
    ) -> dict[str, Any]:
        """Hội thoại: giữ đủ mọi lượt lời theo thứ tự, mỗi người nói đúng lời của mình."""
        english = bool(self._inputs.get("english"))
        rows = [p for p in paper.phrases if p.get("speaker")]
        if len(rows) > talk.MOST:
            said.append(f"Mỗi video tối đa {talk.MOST} lượt lời, tôi lấy các lượt đầu")
        speakers = list(dict.fromkeys(p["speaker"] for p in rows))
        names = talk.katakana_names([p["ja"] for p in rows], speakers)
        known: dict[str, tuple[str, str]] = {}
        machine: list[str] = []
        english_by_machine: list[str] = []

        async def meant(row: dict[str, Any]) -> dict[str, Any]:
            ja = row["ja"]
            if ja not in known:
                vi, en = talk.meaning(ja, speakers, paper.vocab)
                vi = str(row.get("vi") or vi)
                if not vi:
                    vi = await self._translated(ja, "vi", names)
                    machine.append(ja)
                if english and not en:
                    en = await self._translated(ja, "en", names)
                    english_by_machine.append(ja)
                known[ja] = (vi, en if english else "")
            vi, en = known[ja]
            return {"text": ja, "kana": reader.kana(row), "read": row.get("read") or "",
                    "vi": vi, "en": en, "note": row.get("note") or "",
                    "speaker": row.get("speaker") or ""}  # fmt: skip

        turns = [await meant(p) for p in rows[: talk.MOST]]
        recap = [await meant(p) for p in paper.recap[:4]]
        hints = {p["speaker"]: troupe.gender_of(p["speaker"], p.get("note") or "") for p in rows}
        asked = troupe.wanted(f"{self._inputs['request']}\n{self._inputs.get('sources') or ''}")
        for name, person in zip(speakers, asked, strict=False):
            hints[name] = person
        lesson = talk.build(
            topic or talk.title_of(paper, speakers), turns, scene=paper.scene, ask=paper.ask,
            recap=recap, recap_title=paper.recap_title, people=hints, recent=self._recent(made),
            seed=self._seed(), english=english,
        )  # fmt: skip
        await self._set_scene(lesson, paper.scene)
        wrong = talk.problems(lesson)
        if wrong:
            raise AgentError(
                ErrorCode.INVALID_INPUT, f"“{lesson['title']}”: {'; '.join(wrong)}",
                hint="Thêm nghĩa tiếng Việt ngay dưới lời đó rồi giao lại",
            )  # fmt: skip
        if machine:
            said.append(f"Nghĩa của {len(machine)} lời do máy dịch, bạn kiểm: {' '.join(machine)}")
        if english_by_machine:
            said.append("Nghĩa tiếng Anh một phần do máy dịch, bạn kiểm lại")
        said += [f"Chưa làm được lời dặn này: “{x}”" for x in paper.unclear]
        said.append(
            "Mạch video: từng người nói đúng lời của mình, mỗi lời một lần, máy quay đổi theo "
            "người nói" + ("; cuối video nhắc lại các câu bạn dặn" if recap else "")
        )
        return lesson

    async def _explain(
        self, group: list[dict[str, Any]], paper: reader.Paper, said: list[str]
    ) -> dict[int, dict[str, str]]:
        """Lời giải thích từng câu: của người dùng, của kho N5, rồi mới tới AI viết."""
        found = {n: phrases.explained(p, paper.patterns) for n, p in enumerate(group)}
        outside = self._inputs.get("engine") == "chatgpt"
        for n in [n for n, x in found.items() if not x]:
            order = phrases.explain_order(group[n])
            try:
                out = await self._ctx.call("text.assist@1" if outside else "text.generate@1", order)
                found[n] = phrases.accept_note(str(out.get("text") or ""))
            except Exception:  # không có lời giải thích thì vẫn dạy câu đó, và nói rõ
                found[n] = {}
            said.append(
                f"Lời giải thích câu {n + 1} do AI viết, bạn kiểm kỹ"
                if found[n]
                else f"Câu {n + 1} chưa có lời giải thích: kho chưa có mẫu này. Bạn thêm dòng "
                "“Giải thích: …” dưới câu đó nếu cần"
            )
        return found

    async def _pick(
        self, about: str, many: int, taken: set[str], notes: list[str]
    ) -> list[dict[str, Any]]:
        """Câu theo chủ đề: kho soạn sẵn trước, kho không có thì ChatGPT nếu người dùng đã chọn."""
        topic = phrases.topic_of(about)
        left = [p for p in topic["phrases"] if p["ja"] not in taken] if topic else []
        if topic and left:
            if len(left) < many:
                notes.append(f"Kho chỉ còn {len(left)} câu {topic['name']}, bạn cần {many}")
            notes.append("Câu tiếng Nhật do AI soạn sẵn: bạn đọc kỹ từng câu trước khi duyệt")
            return left[:many]
        if self._inputs.get("engine") == "chatgpt":
            notes.append("Câu tiếng Nhật do ChatGPT viết: bạn kiểm kỹ từng câu trước khi duyệt")
            return await self._outside(about, many, taken)
        known = ", ".join(t["name"] for t in phrases.topics())
        raise AgentError(
            ErrorCode.INVALID_INPUT,
            ("Kho câu soạn sẵn chưa có chủ đề này" if not topic
             else f"Đã lấy hết câu {topic['name']} trong kho") + f". {_MORE} Kho đang có: {known}",
            hint=_MORE,
        )  # fmt: skip

    async def _outside(self, about: str, many: int, taken: set[str]) -> list[dict[str, Any]]:
        out = await self._ctx.call("text.assist@1", phrases.order(about, many, sorted(taken)))
        found = phrases.accept(out.get("text") or "", many)
        if len(found) < many:
            raise AgentError(
                ErrorCode.QUALITY_BELOW_THRESHOLD, "ChatGPT chưa viết đủ câu đúng khuôn",
                hint="Giao lại, hoặc dán sẵn câu Nhật kèm nghĩa",
            )  # fmt: skip
        return found

    async def _write_ideas(
        self, request: str, channel: dict[str, Any], jobs: dict[int, ideas.Job]
    ) -> dict[int, dict[str, Any]]:
        used = [str(t) for t in self._inputs.get("used_titles") or []]
        found: dict[int, dict[str, Any]] = {}
        places = list(jobs)
        for start in range(0, len(places), ideas.BATCH):
            group = {n: jobs[n] for n in places[start : start + ideas.BATCH]}
            made = await self._batch(request, channel, group, used)
            if not made:
                break
            found |= made
            used += [i["title"] for i in made.values()]
            await self._ctx.progress(
                90.0 * len(found) / len(jobs), f"Đã viết {len(found)}/{len(jobs)} ý tưởng"
            )
        if not found:
            raise AgentError(
                ErrorCode.QUALITY_BELOW_THRESHOLD,
                "AI chưa viết được ý tưởng nào đạt yêu cầu",
                hint="Nói rõ chủ đề hơn, hoặc điền hồ sơ kênh rồi thử lại",
            )
        return found

    async def _batch(
        self, request: str, channel: dict[str, Any], jobs: dict[int, ideas.Job], used: list[str]
    ) -> dict[int, dict[str, Any]]:
        """Một nhóm ý; ý nào không đạt thì viết lại riêng ý đó, vẫn đúng định dạng đã giao."""
        known = " ".join([request, self._sources, *(str(v) for v in channel.values())])
        good: dict[int, dict[str, Any]] = {}
        for _ in range(_TRIES):
            left = [n for n in jobs if n not in good]
            if not left:
                break
            taken = [*used, *(g["title"] for g in good.values())]
            answers = await self._write(request, channel, [jobs[n] for n in left], taken)
            lines = ideas.facts(self._sources)
            for n, raw in zip(left, answers, strict=False):
                rule = jobs[n].format["write"]
                if lines and isinstance(raw, dict):
                    raw = ideas.ground(raw, lines, rule.get("roles"))  # noqa: PLW2901
                item = ideas.tidy(
                    raw,
                    known,
                    str(channel.get("avoid") or ""),
                    [*used, *(g["title"] for g in good.values())],
                    len(rule["points"]) if rule["strict"] else 2,
                    rule.get("punch") or "",
                )
                if item is not None:
                    good[n] = {**item, "category": jobs[n].pillar}
        for item in good.values():
            item["pictures"] = await self._pictures(item)
        return dict(sorted(good.items()))

    async def _pictures(self, item: dict[str, Any]) -> list[str]:
        count = len(item["points"]) + 1
        for _ in range(2):
            out = await self._ctx.call(
                "text.generate@1",
                {
                    "prompt": ideas.picture_prompt(item),
                    "json_schema": ideas.picture_schema(count),
                    "max_tokens": 220,
                    "temperature": 0.3,
                    "task_class": "campaign_ideas",
                },
            )
            try:
                found = ideas.pictures(json.loads(out["text"])["pictures"])
            except (ValueError, KeyError, TypeError):
                continue
            if sum(bool(x) for x in found) >= count - 1:
                # cảnh thiếu tranh mượn cảnh trước nó, không rơi về một tranh không liên quan
                return [x or next(y for y in [*found[n::-1], *found] if y)
                        for n, x in enumerate(found)]  # fmt: skip
        return []

    async def _write(
        self, request: str, brand: dict[str, Any], jobs: list[ideas.Job], used: list[str]
    ) -> list[Any]:
        outside = self._inputs.get("engine") == "chatgpt"
        out = await self._ctx.call(
            "text.assist@1" if outside else "text.generate@1",
            {
                "prompt": ideas.prompt(request, brand, jobs, used, self._sources),
                "json_schema": ideas.schema(len(jobs), len(ideas.facts(self._sources))),
                "max_tokens": 650 * len(jobs),
                "temperature": 0.4 if self._sources else 0.7,
                "task_class": "campaign_ideas",
            },
        )
        try:
            found = json.loads(out["text"])["items"]
        except (ValueError, KeyError, TypeError):
            return []  # trả lời sai khuôn: coi như chưa viết được, lượt sau viết lại
        return found if isinstance(found, list) else []

    @staticmethod
    def _name(request: str) -> str:
        name = " ".join(request.split())
        return name if len(name) <= 80 else name[:80].rsplit(" ", 1)[0] + "…"  # noqa: PLR2004

    async def review(self, result: ExecResult) -> ReviewResult:
        return ReviewResult(passed=bool(result.data["plan"]["items"]))

    async def publish(self, result: ExecResult) -> list[Artifact]:
        text = json.dumps(result.data["plan"], ensure_ascii=False, indent=2)
        return [
            await self._ctx.write_artifact("plan", "ke-hoach.json", text, mime="application/json")
        ]

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL,
            "StrategistAgent không hỗ trợ resume()",
            hint="Chạy lại từ đầu; các đoạn đã viết lấy lại từ cache",
        )


def _title(own: list[dict[str, Any]], about: str) -> str:
    topic = phrases.topic_of(about)
    return f"{len(own)} câu {_kind(topic)}tiếng Nhật"


def _kind(topic: dict[str, Any] | None) -> str:
    return f"{topic['name']} " if topic else ""


def _named(request: str, count: int) -> str:
    """Người dùng chỉ gõ chủ đề thì chủ đề đó là tên video."""
    line = " ".join(request.split()).strip(" .")
    plain = count == 1 and len(line) <= 70 and not MAKE.search(line.lower())  # noqa: PLR2004
    return line if plain else ""


def lineup(lesson: dict[str, Any]) -> dict[str, Any]:
    """Ai đóng và giọng nào trong một bài, để video sau chọn người khác."""
    return {
        "people": list((lesson.get("cast") or {}).values()),
        "voices": list((lesson.get("voices") or {}).values()),
        "narrator": lesson.get("narrator") or "",
    }


def _course(lesson: dict[str, Any]) -> str:
    """Mạch của đúng video này, để người dùng so với điều mình đã dặn."""
    each = "nghe nhanh, nghĩa, nghe chậm"
    each += ", giải thích cách dùng" if any(p.get("why") for p in lesson["phrases"]) else ""
    last = "bài tập cho người xem" if lesson.get("drill") else "câu hỏi cho người xem"
    practice = "nhân vật nói liền cả đoạn, rồi " if lesson.get("practice") else "rồi "
    return (
        f"Mạch video: hai nhân vật gặp nhau; mỗi câu một bối cảnh ({each}, nhân vật kia nói lại); "
        f"{practice}{last}"
    )


def _question(job: Brief) -> str:
    """Câu hỏi cuối bài ghi ở mục KẾT THÚC, bỏ lời dặn "Đặt câu hỏi:" đứng trước."""
    text = " ".join(job.get("ending").split())
    found = re.search(r"([^:.!]*\?)", text)
    return found[1].strip(' "“”') if found else ""


def _asked(topic: dict[str, Any] | None, group: list[dict[str, Any]]) -> str:
    """Câu hỏi sẵn của chủ đề, chỉ dùng khi câu trả lời có trong video."""
    return str(topic["ask"]) if topic and topic.get("answer") in [p["ja"] for p in group] else ""


def _shape(channel: dict[str, Any], ask: Ask) -> str:
    """Câu giao việc thắng hồ sơ kênh; không ai nói gì thì làm cả hai để lúc đăng còn chọn."""
    return ask.youtube or str(channel.get("youtube") or "both")


def brief(channel: dict[str, Any], ask: Ask, items: list[dict[str, Any]]) -> dict[str, str]:
    """Kênh nào, cho ai, nhằm gì, bằng định dạng và bộ dựng nào. Trả lời xong mới được làm."""
    names = [library.formats()[i["format"]]["name"] for i in items]
    made = [library.engines()[i["engine"]]["name"] for i in items]
    found = {
        "Kênh": channel.get("name"),
        "Khán giả": channel.get("audience"),
        "Vấn đề của họ": channel.get("problems"),
        "Mục tiêu": library.OBJECTIVES.get(str(channel.get("objective") or "")),
        "Định dạng": ", ".join(dict.fromkeys(names)),
        "Cách dựng": ", ".join(dict.fromkeys(made)),
        "Nền tảng": ", ".join(_NAMES[p] for p in ask.platforms),
        "YouTube": library.YOUTUBE[_shape(channel, ask)] if "youtube" in ask.platforms else "",
        "Đăng bài": _POSTING[str(channel.get("autopost") or "ask")],
    }
    return {k: " ".join(str(v).split()) for k, v in found.items() if v}


def _claims(item: dict[str, Any]) -> list[str]:
    """Từng ý, kèm dòng tư liệu nó dựa vào để người duyệt so ngay tại chỗ."""
    out = []
    proof = item.get("proof") or []
    for n, point in enumerate(item["points"]):
        out.append(f"   • {point}")
        if n < len(proof) and proof[n].strip(" .") != point.strip(" ."):
            lead = "" if proof[n] == ideas.UNPROVEN else "tư liệu: "
            out.append(f"     ↳ {lead}{proof[n]}")
    return [*out, *(f"   • {p}" for p in item.get("also", []))]


def summary(plan: dict[str, Any]) -> str:
    """Thứ người duyệt đọc: đủ để quyết định mà không cần mở tệp nào."""
    lines = [f"{len(plan['items'])} video", *(f"{k}: {v}" for k, v in plan["brief"].items())]
    lines += [f"Lưu ý: {n}" for n in plan["notes"]]
    for i, item in enumerate(plan["items"], 1):
        when = datetime.fromisoformat(item["planned_at"])
        about = [library.formats()[item["format"]]["name"], item.get("category")]
        lines += [
            "",
            f"{i}. {item['title']} ({when:%H:%M %d/%m})",
            f"   Định dạng: {' · '.join(x for x in about if x)}",
            *([f"   Chữ mở màn: {item['punch']}"] if item.get("punch") else []),
            f"   {item['hook']}",
            *_claims(item),
            f"   {item['cta']}",
        ]
    return "\n".join(lines)
