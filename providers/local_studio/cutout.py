"""Tách chủ thể khỏi nền bằng GrabCut — thuật toán đồ thị cổ điển của OpenCV, KHÔNG dùng model AI.

Kết quả dùng để tạo chiều sâu (parallax) và đặt chữ SAU người. Viền không hoàn hảo; khi tỷ lệ
vùng tách bất thường thì trả None để cảnh dùng ảnh nguyên."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

_WORK_SIDE = 640
_DEFAULT_BOX = (0.16, 0.2, 0.68, 0.79)  # x, y, rộng, cao (tỷ lệ) — người đứng giữa khung
_MIN_AREA, _MAX_AREA = 0.04, 0.6


def cut_out(rgb: Any, box: list[float] | None = None) -> tuple[Any, Any] | None:
    """(chủ thể RGBA, nền đã lấp chỗ trống) cùng cỡ ảnh vào; None nếu tách không tin được."""
    h, w = rgb.shape[:2]
    scale = min(1.0, _WORK_SIDE / max(h, w))
    small = cv2.resize(rgb, (max(2, int(w * scale)), max(2, int(h * scale))))
    sh, sw = small.shape[:2]
    bx, by, bw, bh = box or _DEFAULT_BOX
    rect = (
        int(bx * sw),
        int(by * sh),
        max(2, min(int(bw * sw), sw - int(bx * sw) - 1)),
        max(2, min(int(bh * sh), sh - int(by * sh) - 1)),
    )
    mask = np.zeros((sh, sw), np.uint8)
    bgd, fgd = np.zeros((1, 65)), np.zeros((1, 65))
    try:
        cv2.grabCut(small, mask, rect, bgd, fgd, 5, cv2.GC_INIT_WITH_RECT)
    except cv2.error:
        return None
    fg = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(fg)
    if count <= 1:
        return None
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    fg = np.where(labels == largest, 255, 0).astype(np.uint8)
    area = float(fg.mean()) / 255
    if not _MIN_AREA <= area <= _MAX_AREA:
        return None
    hole = cv2.dilate(fg, np.ones((15, 15), np.uint8))
    background = cv2.GaussianBlur(cv2.inpaint(small, hole, 9, cv2.INPAINT_TELEA), (0, 0), 2.5)
    alpha = cv2.GaussianBlur(cv2.resize(fg, (w, h)), (0, 0), max(1.0, 1.2 / scale))
    person = np.dstack([rgb, alpha])
    return person, cv2.resize(background, (w, h))
