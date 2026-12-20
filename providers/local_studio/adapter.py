"""LocalStudioAdapter — dựng video/ảnh 100% trên máy: `video.compose@1`, lookbook, tách nền."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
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


_ROOT = Path(__file__).resolve().parents[2]


def _in_subprocess(kind: str, job: dict[str, Any], out: Path, work: Path) -> dict[str, Any]:
    spec = work / f"{kind}.json"
    spec.write_text(json.dumps({"kind": kind, "job": job, "out": str(out)}), encoding="utf-8")
    code, err = mc.run(
        [sys.executable, "-m", "providers.local_studio.render_cli", str(spec)],
        cwd=_ROOT,
        timeout=900,
    )
    result = spec.with_suffix(".result.json")
    if code != 0 or not result.is_file():
        raise RuntimeError(f"mã {code}: {err}")
    return dict(json.loads(result.read_text(encoding="utf-8")))


def _run(capability: str, payload: dict[str, Any]) -> dict[str, Any]:
    # import trễ: máy thiếu thư viện vẫn nạp được provider, chỉ báo không khỏe
    name = capability.partition("@")[0]
    if name == "video.compose":
        from providers.local_studio.compose import compose  # noqa: PLC0415

        return {"video": compose(payload)}
    if name == "video.promo":
        from providers.local_studio.promo import compose_promo  # noqa: PLC0415

        made = compose_promo(payload)
        return {
            "videos": made["videos"],
            "meta": {"color": made["color"], "seconds": made["seconds"]},
        }
    if name == "video.film":
        from providers.local_studio.film import compose_film  # noqa: PLC0415

        made = compose_film(payload)
        return {
            "video": made["video"],
            "shorts": made["shorts"],
            "meta": {"warnings": made["warnings"]},
        }
    work = mc.new_work_dir()
    if name == "image.cutout":
        from PIL import Image  # noqa: PLC0415

        from providers.local_studio import lookbook  # noqa: PLC0415

        source = Path(str(payload["image"]))
        rgba, ok = lookbook.cutout_rgba(lookbook.load_rgba(source))
        if not ok:
            raise RuntimeError(f"không tách được nền của {source.name}")
        out = work / "tach-nen.png"
        Image.fromarray(rgba).save(out)
        return {"image": {"path": str(out)}}
    if name == "image.lookboard":
        made = _in_subprocess("boards", payload, work, work)
        return {"images": made["images"], "meta": {"warnings": made["warnings"]}}
    out = work / "lookbook.mp4"
    made = _in_subprocess("lookbook", payload, out, work)
    return {
        "video": {"path": str(out), "duration_sec": made["duration_sec"]},
        "meta": {"warnings": made["warnings"]},
    }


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
        try:
            result = await asyncio.to_thread(_run, capability, payload)
        except Exception as exc:
            raise ProviderError(
                ErrorCode.INTERNAL,
                f"Dựng lỗi: {exc}",
                hint="Xem lại ảnh/clip đầu vào; chạy lại chỉ dựng những phần còn thiếu",
            ) from exc
        return {**result, "meta": {**result.get("meta", {}), "engine": "local.studio"}}

    async def cancel(self, call_id: str) -> None:
        pass
