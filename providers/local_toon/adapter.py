"""LocalToonAdapter — `video.toon@1`: diễn hoạt hình 2D hoàn toàn trên máy (ADR-0051)."""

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


def _run(payload: dict[str, Any], process: str) -> dict[str, Any]:
    # import trễ: máy thiếu thư viện vẫn nạp được provider, chỉ báo không khỏe
    from providers.local_toon.produce import produce  # noqa: PLC0415

    return produce(payload, process)


class LocalToonAdapter:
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
        return Estimate(
            cost=0.0, latency_ms=int(3000 * float(payload.get("seconds") or 30)), confidence=0.5
        )

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        try:
            video = await asyncio.to_thread(_run, payload, ctx.process_id if ctx else "")
        except Exception as exc:
            raise ProviderError(
                ErrorCode.INTERNAL,
                f"Dựng hoạt hình lỗi: {exc}",
                hint="Chạy lại: những cảnh quay đã xong được giữ, chỉ dựng phần thiếu",
            ) from exc
        return {"video": video, "meta": {"engine": "local.toon"}}

    async def cancel(self, call_id: str) -> None:
        return None
