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

FAST = base.ModelFile(  # vẽ 8 bước thay 26 (ADR-0052)
    "ByteDance/Hyper-SD",
    "Hyper-SD15-8steps-lora.safetensors",
    "sd/fast/hyper-sd15-8steps.safetensors",
)


_REAL = "realistic-vision.safetensors"


def weights(root: Path, name: str) -> Path:
    """File mô hình vẽ: `dreamshaper` nếu đã tải, không thì Realistic Vision có sẵn."""
    wanted = root / "weights" / DREAMSHAPER.target
    if name == "dreamshaper" and wanted.is_file():
        return wanted
    return root / "weights" / "sd" / _REAL


_TORCH = ("torch==2.8.0", "torchvision==0.23.0")  # cùng bản với máy Windows


def ready(root: Path) -> bool:
    """Đủ để vẽ: thư viện, cấu hình, và một trong hai mô hình."""
    sd = root / "weights" / "sd"
    return (
        base.venv_python(root).is_file()
        and (sd / "config" / "model_index.json").is_file()
        and any((sd / f).is_file() for f in ("dreamshaper-8.safetensors", _REAL))
    )


def setup(root: Path, log: Callable[[str], None]) -> None:
    """Cài riêng phần vẽ tranh (ADR-0081). Bộ mặc thử cần card NVIDIA nên máy Mac không cài nó."""
    root.mkdir(parents=True, exist_ok=True)
    for item in (*(f for f in base.FILES if f.target.startswith(("sd/", "clip/"))),
                 DREAMSHAPER, FAST):  # fmt: skip
        base.download(root, item, log)
    env, py = base.environment(root), base.venv_python(root)
    if not py.is_file():
        base._sh([sys.executable, "-m", "venv", str(root / "tryon-venv")], log)
    pip = [str(py), "-m", "pip", "install", "--disable-pip-version-check", "--timeout", "120"]
    packages = ("safetensors", "pillow", "numpy", "diffusers==0.35.*", "transformers==4.57.*")
    base._sh([*pip, "--retries", "10", *_TORCH, *packages, "accelerate"], log, env)
    log("✓ Bộ vẽ tranh sẵn sàng")


if __name__ == "__main__":  # python -m providers.local_illustrate.install
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    where = os.environ.get("PAOS_AI_DIR")
    log: Callable[[str], None] = lambda m: print(m, flush=True)  # noqa: T201, E731
    for item in (DREAMSHAPER, FAST):
        base.download(Path(where) if where else Path.home() / ".paos" / "ai", item, log)
