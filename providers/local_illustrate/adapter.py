"""`image.illustrate@1` — tranh minh họa nguyên bản vẽ trên máy, có cache theo (lời tả, seed, cỡ).

Dùng lại Stable Diffusion và venv mà bộ mặc thử đã cài (`paosctl ai setup`)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from providers import keepwarm
from providers import media_common as mc
from providers.local_illustrate.install import FAST, weights
from providers.local_tryon import install
from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_WORKER = Path(__file__).parent / "worker.py"


def cache_dir() -> Path:
    base = os.environ.get("PAOS_DATA_DIR")
    root = Path(base) if base else Path(tempfile.gettempdir())
    path = root / "cache" / "illustrate"
    path.mkdir(parents=True, exist_ok=True)
    return path


def plan(
    shots: list[dict[str, Any]], checkpoint: str = "", fast: bool = False
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """(những tranh còn phải vẽ, danh sách kết quả theo đúng thứ tự được hỏi)."""
    missing, results = [], []
    for shot in shots:
        keyed = [
            shot["prompt"],
            shot.get("seed", 1),
            shot.get("width", 512),
            shot.get("height", 896),
        ]
        stamp = [*keyed, checkpoint] if checkpoint else keyed
        if fast:
            stamp = [*stamp, "hyper8"]
        key = hashlib.sha256(json.dumps(stamp).encode("utf-8")).hexdigest()[:24]
        out = cache_dir() / f"{key}.png"
        results.append({"id": str(shot["id"]), "path": str(out)})
        if not out.is_file():
            missing.append(
                {
                    "prompt": keyed[0],
                    "seed": keyed[1],
                    "width": keyed[2],
                    "height": keyed[3],
                    "out": str(out),
                }
            )
    return missing, results


def _run(root: Path, shots: list[dict[str, Any]], checkpoint: str, fast: str = "") -> None:
    work = mc.new_work_dir()
    spec = work / "illustrate.json"
    job = {
        "root": str(root),
        "checkpoint": str(weights(root, checkpoint)),
        "fast": fast,
        "shots": shots,
    }
    spec.write_text(json.dumps(job), encoding="utf-8")
    code, err = keepwarm.ARTIST.run(
        [str(install.venv_python(root)), str(_WORKER), "--serve"], spec, timeout=3600
    )
    if code != 0 or not all(Path(s["out"]).is_file() for s in shots):
        raise RuntimeError(f"Vẽ tranh lỗi (mã {code}): {err}")


class LocalIllustrateAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        if mc.stub_only():
            return Health(healthy=False, detail="PAOS_STUB_ONLY")
        if not install.installed(mc.ai_dir()):
            return Health(healthy=False, detail="Chưa cài: chạy `paosctl ai setup`")
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(
            cost=0.0, latency_ms=90_000 * len(payload.get("shots") or []), confidence=0.5
        )

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        checkpoint = str(payload.get("checkpoint") or "")
        # chưa tải mô hình được yêu cầu thì vẽ bằng mô hình có sẵn, và cache riêng cho nó
        if (
            checkpoint == "dreamshaper"
            and "dreamshaper" not in weights(mc.ai_dir(), checkpoint).name
        ):
            checkpoint = ""
        # người dùng cũ chưa tải bộ vẽ nhanh thì vẫn vẽ cách cũ
        booster = mc.ai_dir() / "weights" / FAST.target
        fast = str(booster) if payload.get("fast") and booster.is_file() else ""
        missing, results = plan(list(payload["shots"]), checkpoint, bool(fast))
        if missing:
            try:
                await asyncio.to_thread(_run, mc.ai_dir(), missing, checkpoint, fast)
            except RuntimeError as exc:
                raise ProviderError(
                    ErrorCode.PROVIDER_DOWN,
                    str(exc),
                    retryable=True,
                    hint="Tranh đã vẽ xong vẫn được giữ; bấm chạy lại để vẽ tiếp phần thiếu",
                ) from exc
        return {"images": results}

    async def cancel(self, call_id: str) -> None:
        return None
