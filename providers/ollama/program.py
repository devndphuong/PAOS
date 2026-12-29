"""Tìm chương trình Ollama đã cài.

ADR-0058: PAOS không tự bật Ollama hay llama-server trên card bằng Vulkan nữa. Cách đó làm Windows
sập màn hình xanh (0x10E, bộ quản lý bộ nhớ card) trên GTX 1050 khi mô hình không vừa card."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def binary() -> str | None:
    found = shutil.which("ollama")
    if found:
        return found
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(local) if local.is_file() else None
