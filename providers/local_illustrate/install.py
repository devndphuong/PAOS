"""Tải mô hình vẽ DreamShaper 8 (OpenRAIL-M) cho tranh truyện huyền huyễn (ADR-0050)."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path

from providers.local_tryon import install as base

DREAMSHAPER = base.ModelFile(
    "Lykon/DreamShaper", "DreamShaper_8_pruned.safetensors", "sd/dreamshaper-8.safetensors"
)


def weights(root: Path, name: str) -> Path:
    """File mô hình vẽ: `dreamshaper` nếu đã tải, không thì Realistic Vision có sẵn."""
    wanted = root / "weights" / DREAMSHAPER.target
    if name == "dreamshaper" and wanted.is_file():
        return wanted
    return root / "weights" / "sd" / "realistic-vision.safetensors"


if __name__ == "__main__":  # python -m providers.local_illustrate.install
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    where = os.environ.get("PAOS_AI_DIR")
    log: Callable[[str], None] = lambda m: print(m, flush=True)  # noqa: T201, E731
    base.download(Path(where) if where else Path.home() / ".paos" / "ai", DREAMSHAPER, log)
