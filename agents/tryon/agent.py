"""TryOn Agent — người mẫu AI (hoặc ảnh người bạn đưa) mặc thử món đồ."""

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
_PHOTOS = {".png", ".jpg", ".jpeg", ".webp"}


class TryOnAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        ask = inputs.get("tryon")
        if not isinstance(ask, dict) or not ask.get("garment"):
            return ValidationResult(ok=False, reason="Cần ảnh sản phẩm")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._ask: dict[str, Any] = inputs["tryon"]
        self._files: dict[str, str] = inputs.get("files") or {}
        return Plan(prompt="tryon")

    def _path(self, name: Any) -> str:
        path = self._files.get(str(name), "")
        if Path(path).suffix.lower() not in _PHOTOS:
            raise AgentError(
                ErrorCode.INVALID_INPUT, f"'{name}' không phải ảnh", hint="Chọn ảnh jpg/png/webp"
            )
        return path

    async def execute(self, plan: Plan) -> ExecResult:
        ask = self._ask
        payload: dict[str, Any] = {
            "garment": self._path(ask["garment"]),
            "category": str(ask.get("category") or "ao"),
            "seed": int(ask.get("seed") or 1),
        }
        if ask.get("person"):
            payload["person"] = self._path(ask["person"])
        else:
            payload["model"] = "male" if ask.get("model") == "male" else "female"
        await self._ctx.progress(
            10.0, "Đang vẽ người mẫu và mặc thử (máy yếu có thể mất nhiều phút)"
        )
        result = await self._ctx.call("image.tryon@1", payload)
        return ExecResult(data={"image": result["image"]})

    async def review(self, result: ExecResult) -> ReviewResult:
        return ReviewResult(passed=True)

    async def publish(self, result: ExecResult) -> list[Artifact]:
        image = result.data["image"]
        if image.get("path"):
            return [
                await self._ctx.write_artifact_file(
                    "tryon", "nguoi-mau.png", Path(image["path"]), mime="image/png"
                )
            ]
        return [
            await self._ctx.write_artifact(
                "tryon", "nguoi-mau.txt", image.get("placeholder_text", "")
            )
        ]

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL, "TryOnAgent không hỗ trợ resume()", hint="Bấm mặc thử lại"
        )
