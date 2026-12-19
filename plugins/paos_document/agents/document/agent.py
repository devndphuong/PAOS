"""DocumentAgent — đọc tài liệu rồi tóm tắt. Chỉ import `sdk.*` (doc 12 §5)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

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


class DocumentAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        if not str(inputs.get("file_path", "")).strip():
            return ValidationResult(ok=False, reason="MISSING_FILE_PATH")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        return Plan(prompt=inputs["file_path"], task_class="summarize_vi")

    async def execute(self, plan: Plan) -> ExecResult:
        file_path = plan.prompt
        parsed = await self._ctx.call("doc.parse@1", {"file_path": file_path})
        text, used_ocr = parsed["text"], False
        if not parsed["has_text_layer"]:
            text = (await self._ctx.call("doc.ocr@1", {"file_path": file_path}))["text"]
            used_ocr = True
        prompt = self._ctx.prompt("v1").replace("{{text}}", text)
        out = await self._ctx.call(
            "text.generate@1", {"prompt": prompt, "task_class": plan.task_class}
        )
        return ExecResult(data={"summary": out["text"], "used_ocr": used_ocr})

    async def review(self, result: ExecResult) -> ReviewResult:
        if not result.data.get("summary"):
            return ReviewResult(passed=False, reason="EMPTY_SUMMARY")
        return ReviewResult(passed=True)

    async def publish(self, result: ExecResult) -> list[Artifact]:
        artifact = await self._ctx.write_artifact("summary", "summary.txt", result.data["summary"])
        await self._ctx.emit("document.summarized", {"artifact_id": artifact.artifact_id})
        return [artifact]

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL,
            "DocumentAgent không hỗ trợ resume() — manifest.checkpointable=False",
            hint="Chạy lại từ đầu",
        )
