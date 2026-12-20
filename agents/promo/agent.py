"""Promo Agent — chuẩn bị chữ, giọng (nếu chọn) rồi gọi `video.promo` cho các mẫu được yêu cầu."""

from __future__ import annotations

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
_PHOTOS = {".png", ".jpg", ".jpeg", ".webp"}
_SOUNDS = {".wav", ".mp3", ".m4a", ".ogg", ".weba"}
_INFO = ("name", "price", "brand", "cta", "category")
AI_MODEL_PREFIX = "nguoi-mau-ai-"  # tên ảnh mặc thử trên người mẫu máy vẽ (giao diện đặt)
TEMPLATES = (
    "model",
    "commercial",
    "magic",
    "beatsync",
    "transform",
    "ootd",
    "looks3",
    "showcase",
    "pov",
    "luxury",
    "beforeafter",
    "fan",
)
_NOUNS = {"ao": "chiếc áo", "quan": "chiếc quần", "vay": "chiếc váy", "giay": "đôi giày"}
# chế độ "giọng + nhạc": mỗi mẫu một câu mở; câu chốt dùng chung
_OPENERS = {
    "model": "Mặc {noun} này lên trông thế này.",
    "commercial": "Giới thiệu đến bạn {noun} mới về.",
    "magic": "Đoán xem trong hộp có gì nào?",
    "beatsync": "Xem theo nhịp nhé.",
    "transform": "Tủ đồ hôm qua nhạt quá. Hôm nay thì khác.",
    "ootd": "Đồ mặc hôm nay đây.",
    "looks3": "Một món, ba cách phối.",
    "showcase": "Nhìn gần {noun} này nhé.",
    "pov": "Bạn vừa tìm thấy {noun} này đấy.",
    "luxury": "Tinh tế trong từng chi tiết.",
    "beforeafter": "Thêm một chút màu cho tủ đồ.",
    "fan": "Đổi góc theo từng vòng quạt.",
}


def voice_lines(template: str, info: dict[str, str]) -> list[str]:
    noun = _NOUNS.get(info.get("category", ""), "món đồ")
    price = f" Giá {info['price']}." if info.get("price") else ""
    closing = (
        f"{info.get('name') or noun.capitalize()}.{price} {info.get('cta') or 'Nhắn tin đặt ngay'}."
    )
    return [_OPENERS[template].format(noun=noun), closing]


class PromoAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        promo = inputs.get("promo")
        if not isinstance(promo, dict) or not promo.get("photos"):
            return ValidationResult(ok=False, reason="Cần ít nhất một ảnh sản phẩm")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._ask: dict[str, Any] = inputs["promo"]
        self._files: dict[str, str] = inputs.get("files") or {}
        return Plan(prompt="promo")

    def _path(self, name: Any, allowed: set[str]) -> str:
        path = self._files.get(str(name), "")
        if Path(path).suffix.lower() not in allowed:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"'{name}' không đúng loại file",
                hint="Ảnh: jpg/png/webp. Nhạc: mp3/wav/m4a/ogg",
            )
        return path

    async def execute(self, plan: Plan) -> ExecResult:
        ask = self._ask
        info_raw = ask.get("info") or {}
        info = {k: " ".join(str(info_raw.get(k) or "").split())[:80] for k in _INFO}
        items = [i for i in ask.get("items") or [] if i.get("template") in TEMPLATES]
        if not items:
            # không chọn mẫu: làm mọi mẫu dựng được từ những gì đang có
            items = [{"template": t} for t in TEMPLATES if t != "model" or ask.get("person")]
        mode = ask.get("mode") if ask.get("mode") in ("music", "text", "voice") else "text"
        payload: dict[str, Any] = {
            "items": items[:24],
            "photos": [self._path(n, _PHOTOS) for n in ask["photos"][:8]],
            "info": info,
            "style": str(ask.get("style") or "trending"),
            "mode": mode,
            "music": str(ask.get("music") or "auto"),
            "aspect": str(ask.get("aspect") or "9:16"),
            "preview": bool(ask.get("preview")),
            "seed": int(ask.get("seed") or 1),
        }
        if ask.get("person"):
            payload["person"] = self._path(ask["person"], _PHOTOS)
            # chỉ người mẫu do máy vẽ mới được làm cử động; ảnh người thật giữ nguyên dáng
            payload["animate"] = str(ask["person"]).startswith(AI_MODEL_PREFIX)
        if payload["music"] == "custom" and ask.get("music_file"):
            payload["music_file"] = self._path(ask["music_file"], _SOUNDS)
        if mode == "voice":
            voices: dict[str, list[dict[str, str]]] = {}
            for template in dict.fromkeys(i["template"] for i in payload["items"]):
                await self._ctx.progress(10.0, "Đang tạo giọng đọc")
                spoken = []
                for line in voice_lines(template, info):
                    out = await self._ctx.call("audio.tts@1", {"text": line, "voice": "default"})
                    if out["audio"].get("path"):
                        spoken.append({"path": out["audio"]["path"]})
                voices[template] = spoken
            payload["voices"] = voices
        await self._ctx.progress(30.0, f"Đang dựng {len(payload['items'])} video")
        result = await self._ctx.call("video.promo@1", payload)
        return ExecResult(data={"videos": result["videos"], "meta": result.get("meta", {})})

    async def review(self, result: ExecResult) -> ReviewResult:
        if not result.data["videos"]:
            return ReviewResult(passed=False, reason="EMPTY_RESULT")
        return ReviewResult(passed=True)

    async def publish(self, result: ExecResult) -> list[Artifact]:
        artifacts, listed = [], []
        preview = bool(self._ask.get("preview"))
        for n, video in enumerate(result.data["videos"]):
            template = video["template"]
            name = f"{template}-{video.get('style') or 'mau'}.mp4"
            if name in listed:
                name = f"{template}-{n + 1}.mp4"
            listed.append(name)
            if video.get("path"):
                artifacts.append(
                    await self._ctx.write_artifact_file(
                        "preview" if preview else "video",
                        name,
                        Path(video["path"]),
                        mime="video/mp4",
                    )
                )
            else:
                artifacts.append(
                    await self._ctx.write_artifact(
                        "video", f"{name}.txt", video.get("placeholder_text", "")
                    )
                )
        await self._ctx.write_artifact(
            "report",
            "ket-qua.json",
            json.dumps(
                {
                    "videos": [
                        {"file": f, "template": v["template"], "duration_sec": v["duration_sec"]}
                        for f, v in zip(listed, result.data["videos"], strict=True)
                    ],
                    **result.data["meta"],
                },
                ensure_ascii=False,
                indent=2,
            ),
            mime="application/json",
        )
        return artifacts

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL, "PromoAgent không hỗ trợ resume()", hint="Tạo lại video"
        )
