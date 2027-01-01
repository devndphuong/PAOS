"""StubComposeAdapter — mô tả video sẽ dựng, không tạo file (dùng khi thiếu thư viện/khi test)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sdk.provider import CallContext, Estimate, Health, load_provider_manifest

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"


class StubComposeAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=10, confidence=1.0)

    async def invoke(  # noqa: PLR0911
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        name = capability.partition("@")[0]
        if name == "image.cutout":
            return {"image": {"placeholder_text": "[stub:image.cutout]"}}
        if name == "image.lookboard":
            return {"images": [{"name": "stub.txt", "placeholder_text": "[stub:lookboard]"}]}
        if name == "image.tryon":
            return {
                "image": {"placeholder_text": "[stub:tryon]"},
                "person": {"placeholder_text": "[stub:person]"},
            }
        if name == "document.read":
            return {"text": "[stub:document]"}
        if name == "image.illustrate":
            return {
                "images": [
                    {"id": s["id"], "placeholder_text": "[stub:illustrate]"}
                    for s in payload["shots"]
                ]
            }
        if name == "audio.narrate":
            return {
                "scenes": [
                    {"id": s["id"], "duration_sec": 1.0, "placeholder_text": "[stub:narrate]"}
                    for s in payload["scenes"]
                ]
            }
        if name == "video.promo":
            return {
                "videos": [
                    {
                        "template": i["template"],
                        "placeholder_text": "[stub:promo]",
                        "duration_sec": 9,
                    }
                    for i in payload["items"]
                ]
            }
        if name == "video.film":
            seconds = 6.0 * len(payload["segments"])
            return {
                "video": {"placeholder_text": "[stub:film]", "duration_sec": seconds},
                "shorts": [],
            }
        if name == "video.present":
            return {"video": {"placeholder_text": "[stub:present]", "duration_sec": 30.0}}
        if name == "video.lesson":
            return {"video": {"placeholder_text": "[stub:lesson]", "duration_sec": 30.0}}
        if name == "video.toon":
            seconds = float(payload["seconds"])
            return {"video": {"placeholder_text": "[stub:toon]", "duration_sec": seconds}}
        if name == "video.lookbook":
            seconds = float(payload.get("seconds") or 9)
            return {"video": {"placeholder_text": "[stub:lookbook]", "duration_sec": seconds}}
        scenes = payload["storyboard"]["scenes"]
        total = sum(
            max(float(v.get("duration_sec") or 0), 2.5)
            for v in [payload.get("voices", {}).get(s["id"], {}) for s in scenes]
        )
        text = f"[stub:video.compose] {len(scenes)} cảnh, khoảng {total:.1f}s"
        return {
            "video": {"placeholder_text": text, "duration_sec": round(total, 2)},
            "meta": {"deterministic": True},
        }

    async def cancel(self, call_id: str) -> None:
        pass
