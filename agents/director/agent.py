"""Director Agent — chủ đề + tên ảnh/clip -> storyboard.json (ADR-0042, không dùng LLM)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agents.director.rules import build_storyboard, normalize_storyboard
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


class DirectorAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        if not str(inputs.get("text") or "").strip() and not inputs.get("storyboard"):
            return ValidationResult(ok=False, reason="MISSING_TEXT")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._inputs = inputs
        return Plan(prompt=str(inputs.get("text") or ""))

    async def execute(self, plan: Plan) -> ExecResult:
        given = self._inputs.get("storyboard")
        if given:
            board = normalize_storyboard(given)
        else:
            names = [Path(str(m)).name for m in self._inputs.get("media") or []]
            board = build_storyboard(
                plan.prompt,
                names,
                template=self._inputs.get("template"),
                aspect=self._inputs.get("aspect"),
                seed=int(self._inputs.get("seed") or 1),
            )
        return ExecResult(data={"storyboard": board})

    async def review(self, result: ExecResult) -> ReviewResult:
        if not result.data["storyboard"]["scenes"]:
            return ReviewResult(passed=False, reason="EMPTY_STORYBOARD")
        return ReviewResult(passed=True)

    async def publish(self, result: ExecResult) -> list[Artifact]:
        board = result.data["storyboard"]
        script = "\n".join(s["voice"] for s in board["scenes"] if s.get("voice"))
        return [
            await self._ctx.write_artifact(
                "storyboard",
                "storyboard.json",
                json.dumps(board, ensure_ascii=False, indent=2),
                mime="application/json",
            ),
            await self._ctx.write_artifact("script", "loi-thoai.txt", script),
        ]

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL,
            "DirectorAgent không hỗ trợ resume()",
            hint="Chạy lại từ đầu: phân cảnh sinh bằng luật, rất nhanh",
        )
