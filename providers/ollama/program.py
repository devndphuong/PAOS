"""Tìm chương trình Ollama đã cài.

ADR-0058: PAOS không tự bật Ollama hay llama-server trên card bằng Vulkan nữa. Cách đó làm Windows
sập màn hình xanh (0x10E, bộ quản lý bộ nhớ card) trên GTX 1050 khi mô hình không vừa card."""

from __future__ import annotations

import functools
import os
import shutil
import subprocess
import sys
from pathlib import Path

_ENOUGH_MB = 6_000


def binary() -> str | None:
    found = shutil.which("ollama")
    if found:
        return found
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(local) if local.is_file() else None


@functools.cache
def small_card() -> bool:
    """Card NVIDIA dưới 6 GB: mô hình ngôn ngữ không vừa, thử là sập tiến trình hoặc sập cả máy."""
    exe = shutil.which("nvidia-smi")
    if exe is None:
        return False
    try:
        done = subprocess.run(  # noqa: S603 — công cụ đi kèm driver
            [exe, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=False,
            creationflags=0x08000000 if sys.platform == "win32" else 0,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return False
    sizes = [int(x) for x in done.stdout.split() if x.isdigit()]
    return bool(sizes) and max(sizes) < _ENOUGH_MB
