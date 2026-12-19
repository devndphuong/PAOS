# ruff: noqa: PLR2004
"""Kiểm file đầu ra trước khi coi là xong (docs/22 §7): luồng hình/tiếng, cỡ, độ dài, khung đen,
im lặng dài, vỡ tiếng."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from providers import media_common as mc


def _stderr(cmd: list[str]) -> str:
    return subprocess.run(  # noqa: S603
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    ).stderr


def check(ffmpeg: str, video: Path, *, width: int, height: int, duration: float) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    ffprobe = mc.find_tool("ffprobe") or ffmpeg.replace("ffmpeg.exe", "ffprobe.exe")
    cmd = [ffprobe, "-v", "error", "-of", "json", "-show_format", "-show_streams", str(video)]
    raw = subprocess.run(  # noqa: S603
        cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=120, check=False
    ).stdout
    info = json.loads(raw or b"{}")
    streams = {s.get("codec_type"): s for s in info.get("streams", [])}
    if "video" not in streams:
        errors.append("thiếu luồng hình")
    elif (streams["video"].get("width"), streams["video"].get("height")) != (width, height):
        errors.append("sai độ phân giải")
    if "audio" not in streams:
        errors.append("thiếu luồng tiếng")
    actual = float(info.get("format", {}).get("duration") or 0)
    if abs(actual - duration) > 0.8:
        errors.append(f"sai độ dài: {actual:.1f}s thay vì {duration:.1f}s")
    filters = ["-vf", "blackdetect=d=0.8:pix_th=0.03"]
    filters += ["-af", "silencedetect=n=-50dB:d=2.5,volumedetect"]
    head = [ffmpeg, "-hide_banner", "-nostats", "-i", str(video)]
    log = _stderr([*head, *filters, "-f", "null", "-"])
    for start in re.findall(r"black_start:([\d.]+)", log):
        warnings.append(f"khung đen kéo dài tại giây {float(start):.1f}")
    for start in re.findall(r"silence_start: ([\d.]+)", log):
        warnings.append(f"im lặng dài tại giây {float(start):.1f}")
    peak = re.search(r"max_volume: (-?[\d.]+) dB", log)
    if peak and float(peak.group(1)) > 0:
        warnings.append("âm thanh bị vỡ (vượt 0 dB)")
    return {"errors": errors, "warnings": warnings, "duration_sec": round(actual, 2)}
