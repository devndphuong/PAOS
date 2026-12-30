"""Strategist Agent — yêu cầu bằng lời -> kế hoạch chiến dịch để người duyệt (ADR-0068)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from agents.lesson import bank
from agents.strategist import ideas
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
_KINDS = {
    "tips": "mẹo bằng chữ lớn và lời đọc tiếng Việt, không có nhân vật",
    "lesson": "bài học tiếng Nhật có nhân vật cử động, chữ Nhật, cách đọc và nghĩa",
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
        ask = understand(str(inputs["request"]), datetime.fromisoformat(str(inputs["now"])))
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
        if ask.kind == "lesson":
            items = self._lessons(ask, notes)
        else:
            items = await self._write_ideas(plan.prompt, ask)
            if len(items) < ask.count:
                notes.append(f"Chỉ viết được {len(items)}/{ask.count} ý đạt yêu cầu")
        for item, when in zip(items, slots(ask), strict=False):
            item["planned_at"] = when.isoformat()
        made_plan = {
            **as_dict(ask),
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

    def _lessons(self, ask: Ask, notes: list[str]) -> list[dict[str, Any]]:
        """Bài lấy từ bộ soạn sẵn: mô hình trên máy viết tiếng Nhật chưa đủ tin để đem dạy."""
        left = bank.unused([str(t) for t in self._inputs.get("used_titles") or []])
        if not left:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                "Đã dùng hết bộ bài tiếng Nhật soạn sẵn cho thương hiệu này",
                hint="Cần soạn thêm bài, hoặc bỏ bài cũ trong chiến dịch để làm lại",
            )
        chosen = left[: ask.count]
        notes.append("Câu tiếng Nhật do AI soạn: bạn đọc kỹ từng câu trước khi duyệt")
        if len(chosen) < ask.count:
            notes.append(f"Chỉ còn {len(chosen)} bài soạn sẵn chưa dùng, bạn cần {ask.count}")
        if ask.platforms == ["youtube"]:
            notes.append("Bài học là video dọc, hợp YouTube Shorts")
        return [bank.outline(x) for x in chosen]

    async def _write_ideas(self, request: str, ask: Ask) -> list[dict[str, Any]]:
        brand = self._inputs.get("brand") or {}
        used = [str(t) for t in self._inputs.get("used_titles") or []]
        items: list[dict[str, Any]] = []
        while len(items) < ask.count:
            made = await self._batch(request, brand, len(items), ask.count, used)
            if not made:
                break
            items += made
            used += [i["title"] for i in made]
            await self._ctx.progress(
                90.0 * len(items) / ask.count, f"Đã viết {len(items)}/{ask.count} ý tưởng"
            )
        if not items:
            raise AgentError(
                ErrorCode.QUALITY_BELOW_THRESHOLD,
                "AI chưa viết được ý tưởng nào đạt yêu cầu",
                hint="Nói rõ chủ đề hơn, hoặc điền hồ sơ thương hiệu rồi thử lại",
            )
        return items

    async def _batch(
        self, request: str, brand: dict[str, Any], done: int, total: int, used: list[str]
    ) -> list[dict[str, Any]]:
        """Một nhóm ý; ý nào không đạt thì viết lại riêng ý đó."""
        known = " ".join([request, *(str(v) for v in brand.values())])
        wanted = min(ideas.BATCH, total - done)
        good: list[dict[str, Any]] = []
        for _ in range(_TRIES):
            missing = wanted - len(good)
            if missing == 0:
                break
            start = done + len(good)
            angles = [ideas.ANGLES[(start + n) % len(ideas.ANGLES)] for n in range(missing)]
            taken = [*used, *(g["title"] for g in good)]
            for raw in await self._write(request, brand, angles, taken):
                titles = [*used, *(g["title"] for g in good)]
                item = ideas.tidy(raw, known, str(brand.get("avoid") or ""), titles)
                if item is not None and len(good) < wanted:
                    good.append(item)
        return good

    async def _write(
        self, request: str, brand: dict[str, Any], angles: list[str], used: list[str]
    ) -> list[Any]:
        outside = self._inputs.get("engine") == "chatgpt"
        out = await self._ctx.call(
            "text.assist@1" if outside else "text.generate@1",
            {
                "prompt": ideas.prompt(request, brand, angles, used),
                "json_schema": ideas.schema(len(angles)),
                "max_tokens": 400 * len(angles),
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


def summary(plan: dict[str, Any]) -> str:
    """Thứ người duyệt đọc: đủ để quyết định mà không cần mở tệp nào."""
    where = ", ".join(_NAMES[p] for p in plan["platforms"])
    lines = [f"{len(plan['items'])} video cho {where}"]
    lines.append(f"Kiểu video: {_KINDS[plan['kind']]}")
    lines += [f"Lưu ý: {n}" for n in plan["notes"]]
    for i, item in enumerate(plan["items"], 1):
        when = datetime.fromisoformat(item["planned_at"])
        lines += [
            "",
            f"{i}. {item['title']} ({when:%H:%M %d/%m})",
            f"   {item['hook']}",
            *(f"   • {p}" for p in [*item["points"], *item.get("also", [])]),
            f"   {item['cta']}",
        ]
    return "\n".join(lines)
