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
        chosen = library.choose(ask.count, channel, ask.formats, used)
        if not chosen:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                "Kênh này chưa bật định dạng nào mà tôi tự dựng được",
                hint="Vào màn Kênh của tôi, chọn thêm định dạng được dùng",
            )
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
            "items": items,
        }
        question = f"Duyệt kế hoạch {len(items)} video: {made_plan['name']}?"
        return ExecResult(
            data={"plan": made_plan, "question": question, "summary": summary(made_plan)}
        )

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
            notes.append("Ý do AI viết, có thể sai kiến thức: bạn kiểm từng câu trước khi duyệt")
            if len(made) < len(written):
                notes.append(f"Chỉ viết được {len(made)}/{len(written)} ý đạt yêu cầu")
            found |= made
        for n, item in found.items():
            key = chosen[n]
            item |= {
                "format": key,
                **library.production(library.formats()[key], channel),
                "steps": bool(library.formats()[key].get("write", {}).get("steps")),
                "checks": library.checks(key, channel),
            }
        return [found[n] for n in sorted(found)]

    def _lessons(self, count: int, ask: Ask, notes: list[str]) -> list[dict[str, Any]]:
        """Bài lấy từ bộ soạn sẵn: mô hình trên máy viết tiếng Nhật chưa đủ tin để đem dạy."""
        left = bank.unused([str(t) for t in self._inputs.get("used_titles") or []])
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
        if ask.platforms == ["youtube"]:
            notes.append("Bài học là video dọc, hợp YouTube Shorts")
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
        known = " ".join([request, *(str(v) for v in channel.values())])
        good: dict[int, dict[str, Any]] = {}
        for _ in range(_TRIES):
            left = [n for n in jobs if n not in good]
            if not left:
                break
            taken = [*used, *(g["title"] for g in good.values())]
            answers = await self._write(request, channel, [jobs[n] for n in left], taken)
            for n, raw in zip(left, answers, strict=False):
                rule = jobs[n].format["write"]
                item = ideas.tidy(
                    raw,
                    known,
                    str(channel.get("avoid") or ""),
                    [*used, *(g["title"] for g in good.values())],
                    len(rule["points"]) if rule["strict"] else 2,
                )
                if item is not None:
                    good[n] = {**item, "category": jobs[n].pillar}
        return dict(sorted(good.items()))

    async def _write(
        self, request: str, brand: dict[str, Any], jobs: list[ideas.Job], used: list[str]
    ) -> list[Any]:
        outside = self._inputs.get("engine") == "chatgpt"
        out = await self._ctx.call(
            "text.assist@1" if outside else "text.generate@1",
            {
                "prompt": ideas.prompt(request, brand, jobs, used),
                "json_schema": ideas.schema(len(jobs)),
                "max_tokens": 400 * len(jobs),
                "temperature": 0.7,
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
    }
    return {k: " ".join(str(v).split()) for k, v in found.items() if v}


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
            f"   {item['hook']}",
            *(f"   • {p}" for p in [*item["points"], *item.get("also", [])]),
            f"   {item['cta']}",
        ]
    return "\n".join(lines)
