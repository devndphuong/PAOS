"""Strategist Agent — yêu cầu bằng lời -> kế hoạch chiến dịch để người duyệt (ADR-0068)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from agents.lesson import bank
from agents.strategist import ideas, library
from agents.strategist.understand import Ask, as_dict, slots, understand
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
_TRIES = 3  # số lượt viết lại tối đa cho mỗi nhóm ý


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
        self._sources = self._gather(channel)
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
        outside = [k for k in dict.fromkeys(chosen) if approved and k not in approved]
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

    def _gather(self, channel: dict[str, Any]) -> str:
        """Tư liệu của lần giao này trước, rồi tới tư liệu nền của kênh."""
        parts = [self._inputs.get("sources"), channel.get("facts")]
        return "\n\n".join(str(p).strip() for p in parts if str(p or "").strip())

    async def _fill(
        self, request: str, ask: Ask, chosen: list[str], channel: dict[str, Any], notes: list[str]
    ) -> list[dict[str, Any]]:
        """Nội dung cho từng chỗ, đúng thứ tự định dạng đã chọn."""
        prepared = [n for n, k in enumerate(chosen) if k == library.LESSON]
        written = [n for n, k in enumerate(chosen) if k != library.LESSON]
        found: dict[int, dict[str, Any]] = {}
        if prepared:
            found |= zip(prepared, self._lessons(len(prepared), ask, notes), strict=False)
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
