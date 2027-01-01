"""Tự chấm hình trước khi báo xong (ADR-0069): khung trống, đứng hình, cảnh hỏng.

`qc.check` lo độ dài, cỡ hình, tiếng. Ở đây xem chính hình ảnh, vì các video cũ từng "đạt" mọi phép
đo kỹ thuật mà vẫn có đoạn chỉ là một mảng màu."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import numpy as np

_W, _H, _RATE = 180, 320, 10
# Đo 2026-12-30. Chi tiết thấp nhất: kiểu này 7,0; hai video mẹo cũ bị chê 0,02. Độ động thấp nhất
# trong 0,6 giây: 1,4 so với 0,18.
BLANK, STILL = 3.0, 0.3


def frames(ffmpeg: str, video: Path) -> Any:
    cmd = [ffmpeg, "-v", "error", "-i", str(video), "-vf", f"fps={_RATE},scale={_W}:{_H}"]
    cmd += ["-f", "rawvideo", "-pix_fmt", "gray", "-"]
    raw = subprocess.run(  # noqa: S603
        cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=300, check=True
    ).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, _H, _W).astype(np.float32)


def _runs(bad: Any, least: int) -> list[float]:
    """Giây bắt đầu của những đoạn hỏng dài từ `least` khung trở lên."""
    out, count = [], 0
    for i, wrong in enumerate([*bad, False]):
        if wrong:
            count += 1
            continue
        if count >= least:
            out.append((i - count) / _RATE)
        count = 0
    return out


def judge(ffmpeg: str, video: Path) -> dict[str, Any]:
    seen = frames(ffmpeg, video)
    detail = np.abs(np.diff(seen, axis=2)).mean((1, 2)) + np.abs(np.diff(seen, axis=1)).mean((1, 2))
    motion = np.abs(np.diff(seen, axis=0)).mean((1, 2))
    blank, still = _runs(detail < BLANK, 2), _runs(motion < STILL, 6)
    errors = [f"hình gần như trống tại giây {s:.1f}" for s in blank]
    errors += [f"hình đứng im tại giây {s:.1f}" for s in still]
    return {
        "errors": errors,
        "moments": [*blank, *still],
        "detail": round(float(detail.min()), 2),
        "motion": round(float(motion.mean()), 2),
        "stillest": round(float(np.convolve(motion, np.ones(6) / 6, "valid").min()), 2),
    }
