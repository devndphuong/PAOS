"""Image Agent — 1 trong 3 nhánh song song của Video plugin phần 2 (doc 01
§3 UC1, doc 19 P-M3-4). KHÔNG gọi text.generate — đi thẳng image.generate@1
với mô tả rút từ script, không cần LLM lập kế hoạch ảnh ở lát này (đơn giản
hoá có chủ đích, chưa có bằng chứng cần bước lập kế hoạch riêng — P4)."""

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

_MAX_SCENES = 6
_WORDS_PER_SCENE = 18  # ~7s lời đọc mỗi cảnh
_MANIFEST_PATH = Path(__file__).parent / "manifest.yaml"


_CLIP_SUFFIXES = {".mp4", ".mov", ".webm", ".m4v"}
_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}


def _user_scene(path: str) -> dict[str, str]:
    kind = "clip" if Path(path).suffix.lower() in _CLIP_SUFFIXES else "photo"
    return {"path": path, "kind": kind}


class ImageAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        if not inputs.get("script", "").strip():
            return ValidationResult(ok=False, reason="MISSING_SCRIPT")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        # Ảnh/clip người dùng đưa vào (paosd đã đổi tên file -> đường dẫn trong kho media).
        self._media = [str(m) for m in inputs.get("media") or []]
        return Plan(prompt=f"Minh hoạ cho đoạn kịch bản: {inputs['script']}")

    async def execute(self, plan: Plan) -> ExecResult:
        if self._media:  # ADR-0040: dùng chính tư liệu của người dùng, không sinh thẻ chữ
            return ExecResult(data={"images": [_user_scene(p) for p in self._media]})
        words = len(plan.prompt.split())
        scenes = min(_MAX_SCENES, max(1, round(words / _WORDS_PER_SCENE)))
        out = await self._ctx.call("image.generate@1", {"prompt": plan.prompt, "count": scenes})
        return ExecResult(data={"images": out["images"]})

    async def review(self, result: ExecResult) -> ReviewResult:
        images = result.data.get("images", [])
        if len(images) == 0:
            return ReviewResult(passed=False, reason="EMPTY_IMAGES")
        return ReviewResult(passed=True)

    async def publish(self, result: ExecResult) -> list[Artifact]:
        artifacts = []
        for i, image in enumerate(result.data["images"]):
            if image.get("path"):  # file thật trên máy, mỗi file là một cảnh
                source = Path(image["path"])
                suffix = source.suffix.lower() or ".png"
                artifact = await self._ctx.write_artifact_file(
                    "image",
                    f"scene_{i}{suffix}",
                    source,
                    mime=_MIME.get(suffix, "image/png"),
                )
            else:
                content = image.get("placeholder_text", "")
                artifact = await self._ctx.write_artifact("image", f"image_{i}.txt", content)
            artifacts.append(artifact)
        await self._ctx.emit(
            "image.batch.created", {"artifact_ids": [a.artifact_id for a in artifacts]}
        )
        return artifacts

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL,
            "ImageAgent không hỗ trợ resume() — manifest.checkpointable=False",
            hint="Đừng gọi resume() cho agent không checkpointable; Runner nên chạy lại từ đầu",
        )
