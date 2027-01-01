"""LocalPresentAdapter — `video.present@1`: mọi định dạng chung, dựng trên máy (ADR-0071)."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from typing import Any

from providers import media_common as mc
from providers.local_lesson import cast
from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_NEEDS = ("skia", "cv2", "numpy")
_SECONDS_TO_RENDER = 150_000


def _run(payload: dict[str, Any], process: str) -> dict[str, Any]:
    # import trễ: máy thiếu thư viện vẫn nạp được provider, chỉ báo không khỏe
    from providers.local_present.produce import produce  # noqa: PLC0415

    return produce(payload, process)


class LocalPresentAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        missing = [m for m in _NEEDS if importlib.util.find_spec(m) is None]
        if mc.stub_only() or missing or mc.find_tool("ffmpeg") is None:
            what = ", ".join(missing) or "ffmpeg"
            return Health(healthy=False, detail=f"Thiếu {what} (paosctl media setup)")
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=_SECONDS_TO_RENDER, confidence=0.6)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        try:
            # người dẫn cần bảng tranh của người dùng; thiếu thì dựng không có người dẫn
            if not cast.ready():
                payload = {**payload, "look": {**payload["look"], "host": ""}}
            video = await asyncio.to_thread(_run, payload, ctx.process_id if ctx else "")
        except ValueError as exc:
            raise ProviderError(
                ErrorCode.INVALID_INPUT,
                f"Nội dung chưa dựng được: {exc}",
                hint="Sửa nội dung, dựng lại",
            ) from exc
        except Exception as exc:
            raise ProviderError(
                ErrorCode.INTERNAL, f"Dựng video lỗi: {exc}", hint="Chạy lại việc này"
            ) from exc
        return {"video": video, "meta": {"engine": "local.present"}}

    async def cancel(self, call_id: str) -> None:
        return None
