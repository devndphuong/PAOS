"""Studio Agent — giọng đọc từng cảnh (Capability audio.tts) rồi dựng video (video.compose).

Giọng người dùng tự thu (`voice_file`) được ưu tiên hơn giọng máy."""

from __future__ import annotations

import asyncio
import json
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


class StudioAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        if not (inputs.get("storyboard") or {}).get("scenes"):
            return ValidationResult(ok=False, reason="MISSING_STORYBOARD")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._board: dict[str, Any] = inputs["storyboard"]
        self._files: dict[str, str] = inputs.get("files") or {}
        self._plan_only = bool(inputs.get("plan_only"))
        self._preview = bool(inputs.get("preview"))
        return Plan(prompt="compose")

    async def _voice(self, scene: dict[str, Any]) -> dict[str, Any] | None:
        recorded = self._files.get(str(scene.get("voice_file") or ""))
        if recorded:  # độ dài do provider đo từ file
            return {"path": recorded, "duration_sec": 0}
        text = str(scene.get("voice") or "").strip()
        if not text:
            return None
        out = await self._ctx.call("audio.tts@1", {"text": text, "voice": "default"})
        return dict(out["audio"])

    async def execute(self, plan: Plan) -> ExecResult:
        if self._plan_only:
            return ExecResult(data={"video": {}, "plan_only": True})
        scenes = self._board["scenes"]
        await self._ctx.progress(10.0, "Đang tạo giọng đọc từng cảnh")
        spoken = await asyncio.gather(*(self._voice(s) for s in scenes))
        voices = {
            s["id"]: {k: v[k] for k in ("path", "duration_sec") if k in v}
            for s, v in zip(scenes, spoken, strict=True)
            if v
        }
        await self._ctx.progress(30.0, f"Đang dựng {len(scenes)} cảnh")
        out = await self._ctx.call(
            "video.compose@1",
            {
                "storyboard": self._board,
                "files": self._files,
                "voices": voices,
                "preview": self._preview,
            },
        )
        await self._ctx.progress(95.0, "Đã dựng và kiểm xong")
        return ExecResult(data={"video": out["video"]})

    async def review(self, result: ExecResult) -> ReviewResult:
        if result.data.get("plan_only") or result.data["video"].get("duration_sec"):
            return ReviewResult(passed=True)
        return ReviewResult(passed=False, reason="EMPTY_VIDEO")

    async def publish(self, result: ExecResult) -> list[Artifact]:
        if result.data.get("plan_only"):
            return []
        video = result.data["video"]
        artifacts: list[Artifact] = []
        if video.get("path"):
            kind, name = ("preview", "xem-truoc.mp4") if self._preview else ("video", "video.mp4")
            for scene_media in dict.fromkeys(s.get("media") for s in self._board["scenes"]):
                source = Path(self._files.get(str(scene_media or ""), ""))
                if source.suffix.lower() in _MIME and not self._preview:
                    await self._ctx.write_artifact_file(
                        "image", source.name, source, mime=_MIME[source.suffix.lower()]
                    )
            if video.get("srt_path"):
                await self._ctx.write_artifact_file(
                    "subtitle", "phu-de.srt", Path(video["srt_path"]), mime="application/x-subrip"
                )
            if video.get("voice_path"):
                await self._ctx.write_artifact_file(
                    "voice", "voiceover.wav", Path(video["voice_path"]), mime="audio/wav"
                )
            await self._ctx.write_artifact(
                "report",
                "kiem-tra.json",
                json.dumps(video.get("qc", {}), ensure_ascii=False, indent=2),
                mime="application/json",
            )
            artifacts.append(
                await self._ctx.write_artifact_file(
                    kind, name, Path(video["path"]), mime="video/mp4"
                )
            )
        else:
            artifacts.append(
                await self._ctx.write_artifact(
                    "video", "video.txt", video.get("placeholder_text", "")
                )
            )
        await self._ctx.emit(
            "video.rendered",
            {
                "artifact_id": artifacts[-1].artifact_id,
                "duration_sec": video["duration_sec"],
                "degraded": not video.get("path"),
            },
        )
        return artifacts

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL,
            "StudioAgent không hỗ trợ resume()",
            hint="Chạy lại: các cảnh đã dựng được lấy từ cache",
        )
