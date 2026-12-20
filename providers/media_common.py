"""Tiện ích dùng chung cho provider dựng video THẬT chạy trên máy (ffmpeg, Piper, SAPI).

Không import kernel/apps. Mọi thứ tìm công cụ theo thứ tự: biến môi trường > PATH > nơi winget cài.
`PAOS_STUB_ONLY=1` tắt provider thật (test/CI dùng để luôn dùng bản stub tất định)."""

from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import wave
from pathlib import Path

_WORK_ROOT = Path(tempfile.gettempdir()) / "paos-media"
_KEEP_SECONDS = 24 * 3600
_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)


def stub_only() -> bool:
    return os.environ.get("PAOS_STUB_ONLY", "") not in ("", "0")


def find_tool(name: str) -> str | None:
    """Tìm `ffmpeg`/`ffprobe`: PAOS_<NAME> > PATH > thư mục gói winget (chưa kịp vào PATH)."""
    override = os.environ.get(f"PAOS_{name.upper()}")
    if override and Path(override).is_file():
        return override
    found = shutil.which(name)
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA")
    if local:
        pattern = rf"{local}\Microsoft\WinGet\Packages\Gyan.FFmpeg*\**\bin\{name}.exe"
        hits = sorted(glob.glob(pattern, recursive=True))
        if hits:
            return hits[-1]
    return None


def ai_dir() -> Path:
    """Nơi để mô hình nặng: `PAOS_AI_DIR` > cạnh thư mục dữ liệu > `~/.paos/ai`."""
    if os.environ.get("PAOS_AI_DIR"):
        return Path(os.environ["PAOS_AI_DIR"])
    if os.environ.get("PAOS_DATA_DIR"):
        beside = Path(os.environ["PAOS_DATA_DIR"]).parent / "ai"
        if beside.is_dir():
            return beside
    return Path.home() / ".paos" / "ai"


def find_font() -> str | None:
    override = os.environ.get("PAOS_FONT")
    if override and Path(override).is_file():
        return override
    return next((f for f in _FONT_CANDIDATES if Path(f).is_file()), None)


def new_work_dir() -> Path:
    """Thư mục tạm riêng cho 1 lần gọi; dọn các thư mục cũ hơn 24h mỗi lần tạo mới."""
    _WORK_ROOT.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - _KEEP_SECONDS
    for old in _WORK_ROOT.iterdir():
        if old.is_dir() and old.stat().st_mtime < cutoff:
            shutil.rmtree(old, ignore_errors=True)
    path = _WORK_ROOT / uuid.uuid4().hex[:12]
    path.mkdir()
    return path


def run(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    timeout: float = 600,
    env: dict[str, str] | None = None,
) -> tuple[int, str]:
    """Chạy lệnh đồng bộ (gọi qua asyncio.to_thread). Trả (mã thoát, đuôi stderr)."""
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    try:
        proc = subprocess.run(  # noqa: S603 — lệnh do provider tự dựng, không lấy chuỗi từ ngoài
            cmd,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=flags,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, f"quá {timeout:.0f}s"
    return proc.returncode, (proc.stderr or "")[-1500:]


def wav_duration(path: Path) -> float:
    with wave.open(str(path)) as w:
        return round(w.getnframes() / float(w.getframerate()), 2)


def split_scenes(text: str, count: int) -> list[str]:
    """Chia văn bản thành `count` đoạn theo câu, cân bằng số từ (mỗi đoạn là 1 cảnh)."""
    import re  # noqa: PLC0415

    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", text) if s.strip()]
    if not sentences:
        return [text.strip() or "PAOS"]
    count = max(1, min(count, len(sentences)))
    per = len(sentences) / count
    return [" ".join(sentences[round(i * per) : round((i + 1) * per)]) for i in range(count)]
