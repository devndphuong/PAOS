"""Film Agent — kịch bản theo mẫu (hoặc bản người dùng đã sửa) -> giọng từng câu -> `video.film`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agents.film.scripts import SHOTS, TEMPLATES, build, fit_to_footage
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
_CLIPS = {".mp4", ".mov", ".webm", ".m4v"}
_INFO = ("name", "brand", "price", "sale", "sizes", "material", "cta", "shipping")
_MAX_SEGMENTS = 80


def parse_comments(text: str) -> list[tuple[str, str]]:
    """Mỗi dòng `câu hỏi | câu trả lời` do người bán dán vào."""
    pairs = []
    for line in str(text or "").splitlines():
        question, sep, answer = line.partition("|")
        if sep and question.strip() and answer.strip():
            pairs.append((question.strip()[:200], answer.strip()[:300]))
    return pairs


def _clean_segments(segments: Any) -> list[dict[str, Any]]:
    out = []
    for raw in list(segments)[:_MAX_SEGMENTS]:
        line = " ".join(str(raw.get("line") or "").split())[:400]
        out.append({**raw, "line": line, "head": str(raw.get("head") or "")[:60]})
    return out


class FilmAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        film = inputs.get("film")
        if not isinstance(film, dict):
            return ValidationResult(ok=False, reason="Thiếu thông tin phim")
        if not film.get("plan_only") and not film.get("photos"):
            return ValidationResult(ok=False, reason="Chọn ít nhất một ảnh sản phẩm")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._film: dict[str, Any] = inputs["film"]
        self._files: dict[str, str] = inputs.get("files") or {}
        info = self._film.get("info") or {}
        self._info = {k: " ".join(str(info.get(k) or "").split())[:120] for k in _INFO}
        self._info["name"] = self._info["name"] or "món đồ mới"
        self._info["cta"] = self._info["cta"] or "Nhắn tin để đặt"
        return Plan(prompt=str(self._film.get("template") or "alive"))

    def _path(self, name: Any, allowed: set[str]) -> str:
        path = self._files.get(str(name), "")
        if Path(path).suffix.lower() not in allowed:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"'{name}' không đúng loại file",
                hint="Ảnh: jpg/png/webp. Đoạn quay: mp4/mov/webm",
            )
        return path

    async def execute(self, plan: Plan) -> ExecResult:
        template = plan.prompt if plan.prompt in TEMPLATES else "alive"
        edited = self._film.get("segments")
        segments = (
            _clean_segments(edited)
            if edited
            else build(
                template,
                self._info,
                parse_comments(self._film.get("comments", "")),
                int(self._film.get("seed") or 1),
            )
        )
        self._template = template
        if self._film.get("plan_only"):
            return ExecResult(data={"segments": segments, "video": {}})

        photos = [self._path(n, _PHOTOS) for n in self._film.get("photos") or []]
        known = {shot for shot, _ in SHOTS}
        clips = {
            shot: self._path(name, _CLIPS)
            for shot, name in (self._film.get("clips") or {}).items()
            if shot in known and name
        }
        if not edited:  # ô quay trống: đổi lời để không nói sai về hình đang chiếu
            segments = fit_to_footage(segments, set(clips), bool(self._film.get("model_photo")))
        voices: dict[str, Any] = {}
        for i, segment in enumerate(segments):  # lần lượt: một giọng đọc dùng chung
            if i % 5 == 0:
                await self._ctx.progress(5.0 + 30.0 * i / len(segments), "Đang tạo giọng đọc")
            if not segment["line"]:
                continue
            out = await self._ctx.call("audio.tts@1", {"text": segment["line"], "voice": "default"})
            audio = out["audio"]
            voices[str(i)] = {k: audio[k] for k in ("path", "duration_sec") if k in audio}
        await self._ctx.progress(40.0, f"Đang dựng {len(segments)} đoạn phim")
        payload: dict[str, Any] = {
            "segments": segments,
            "voices": voices,
            "photos": photos,
            "clips": clips,
            "info": self._info,
            "aspect": str(self._film.get("aspect") or "9:16"),
            "preview": bool(self._film.get("preview")),
            "seed": int(self._film.get("seed") or 1),
        }
        if self._film.get("model_photo"):
            payload["model_photo"] = self._path(self._film["model_photo"], _PHOTOS)
        result = await self._ctx.call("video.film@1", payload)
        empty = [label for shot, label in SHOTS if shot not in clips]
        return ExecResult(
            data={
                "segments": segments,
                "video": result["video"],
                "shorts": result["shorts"],
                "warnings": result.get("meta", {}).get("warnings", []),
                "missing_shots": empty,
            }
        )

    async def review(self, result: ExecResult) -> ReviewResult:
        if not result.data["segments"]:
            return ReviewResult(passed=False, reason="EMPTY_SCRIPT")
        return ReviewResult(passed=True)

    async def publish(self, result: ExecResult) -> list[Artifact]:
        data = result.data
        script = "\n".join(s["line"] for s in data["segments"] if s["line"])
        artifacts = [
            await self._ctx.write_artifact(
                "storyboard",
                "kich-ban.json",
                json.dumps(data["segments"], ensure_ascii=False, indent=2),
                mime="application/json",
            ),
            await self._ctx.write_artifact("script", "loi-thoai.txt", script),
        ]
        video = data["video"]
        if not video:
            return artifacts
        if video.get("path"):
            artifacts.append(
                await self._ctx.write_artifact_file(
                    "video", f"phim-{self._template}.mp4", Path(video["path"]), mime="video/mp4"
                )
            )
        else:
            artifacts.append(
                await self._ctx.write_artifact(
                    "video", "phim.txt", video.get("placeholder_text", "")
                )
            )
        for short in data.get("shorts", []):
            if short.get("path"):
                artifacts.append(
                    await self._ctx.write_artifact_file(
                        "short", short["name"], Path(short["path"]), mime="video/mp4"
                    )
                )
        artifacts.append(
            await self._ctx.write_artifact(
                "report",
                "kiem-tra.json",
                json.dumps(
                    {
                        "duration_sec": video.get("duration_sec"),
                        "warnings": data.get("warnings", []),
                        "missing_shots": data.get("missing_shots", []),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                mime="application/json",
            )
        )
        return artifacts

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL,
            "FilmAgent không hỗ trợ resume()",
            hint="Chạy lại: đoạn đã dựng lấy từ cache",
        )
