"""LocalStudioAdapter — `video.compose@1`: storyboard + giọng đọc -> .mp4 (100% trên máy)."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from typing import Any

from providers import media_common as mc
from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_NEEDS = ("skia", "moderngl", "PIL", "cv2", "numpy")


class LocalStudioAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        missing = [m for m in _NEEDS if importlib.util.find_spec(m) is None]
        if mc.stub_only() or missing or mc.find_tool("ffmpeg") is None:
            return Health(
                healthy=False,
                detail=f"Thiếu {', '.join(missing) or 'ffmpeg'} (paosctl media setup)",
            )
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        scenes = len(payload.get("storyboard", {}).get("scenes", []))
        return Estimate(cost=0.0, latency_ms=8000 * max(1, scenes), confidence=0.6)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        # import trễ: máy thiếu thư viện vẫn nạp được provider, chỉ báo không khỏe
        from providers.local_studio.compose import compose  # noqa: PLC0415

        try:
            result = await asyncio.to_thread(compose, payload)
        except Exception as exc:
            raise ProviderError(
                ErrorCode.INTERNAL,
                f"Dựng video lỗi: {exc}",
                hint="Xem lại ảnh/clip và phân cảnh; chạy lại chỉ dựng những cảnh còn thiếu",
            ) from exc
        return {"video": result, "meta": {"engine": "local.studio"}}

    async def cancel(self, call_id: str) -> None:
        pass
