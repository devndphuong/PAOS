"""Làm cử động ảnh người mẫu AI đứng yên: lắc hông, nghiêng đầu, thở, nhún theo nhịp.

Đây là BÓP MÉO MỀM một ảnh tĩnh (warp 2D), không phải AI sinh video: không bước đi, không xoay lưng,
tay không vung. Bù lại chạy tức thì trên CPU và món đồ giữ nguyên như ảnh mặc thử.
Chỉ dùng cho người mẫu do máy vẽ, không dùng cho ảnh người thật.
"""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np

_PAD = 0.07  # chừa mép để phần lắc không bị cắt
_NECK = 0.17  # vị trí cổ tính từ đỉnh đầu, theo tỉ lệ chiều cao người
# (vị trí theo chiều cao, hệ số lệch ngang): hông đẩy một bên, vai và đầu bù nhẹ về bên kia
_SWAY = ((0.0, -0.55), (0.15, -0.5), (0.3, -0.25), (0.55, 1.0), (0.76, 0.62), (1.0, 0.0))


class Puppet:
    def __init__(self, rgba: Any, height: int = 1400) -> None:
        k = min(1.0, height / rgba.shape[0])
        if k < 1.0:
            rgba = cv2.resize(rgba, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        h, w = rgba.shape[:2]
        side, top = int(w * _PAD), int(h * _PAD)
        self.image = cv2.copyMakeBorder(
            rgba, top, 0, side, side, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0)
        )
        self.h, self.w = self.image.shape[:2]
        self.body = float(h)
        self.grid_x, self.grid_y = np.meshgrid(
            np.arange(self.w, dtype=np.float32), np.arange(self.h, dtype=np.float32)
        )
        u = np.clip((np.arange(self.h) - top) / h, 0.0, 1.0)
        self.u = u.astype(np.float32)[:, None]
        points, values = zip(*_SWAY, strict=True)
        profile = np.interp(u, points, values).astype(np.float32)
        self.sway = cv2.GaussianBlur(profile[:, None], (1, 0), sigmaX=1, sigmaY=h * 0.04)
        # trục giữa thân theo từng hàng (để thở và nghiêng đầu quanh đúng chỗ)
        alpha = self.image[..., 3].astype(np.float32)
        weight = alpha.sum(axis=1)
        mid = np.where(weight > 0, (alpha * self.grid_x).sum(axis=1) / (weight + 1e-6), self.w / 2)
        self.axis = cv2.GaussianBlur(
            mid.astype(np.float32)[:, None], (1, 0), sigmaX=1, sigmaY=h * 0.05
        )
        neck = min(self.h - 1, top + int(h * _NECK))
        self.neck_x, self.neck_y = float(self.axis[neck, 0]), float(neck)
        self.head = np.clip((_NECK + 0.04 - self.u) / 0.08, 0.0, 1.0)  # 1 ở đầu, 0 từ vai xuống
        self.chest = np.exp(-(((self.u - 0.3) / 0.1) ** 2))

    def frame(self, t: float, since_beat: float = 9.0, period: float = 2.0) -> Any:
        """Ảnh RGBA lúc t. `since_beat`: giây từ phách gần nhất, `period`: một vòng lắc."""
        phase = math.tau * t / period
        sway = math.sin(phase) * self.body * 0.022
        bounce = math.exp(-max(0.0, since_beat) * 9.0) * self.body * 0.008
        breath = 0.014 * math.sin(math.tau * t / 3.1)
        tilt = 0.06 * math.sin(phase * 0.5 + 1.1)
        dx = self.sway * sway + (self.grid_x - self.axis) * (self.chest * breath)
        dx -= self.head * tilt * (self.grid_y - self.neck_y)
        dy = (1.0 - self.u) * (bounce + abs(math.cos(phase)) * self.body * 0.004)
        dy = dy + self.head * tilt * (self.grid_x - self.neck_x)
        return cv2.remap(
            self.image,
            self.grid_x - dx.astype(np.float32),
            self.grid_y - dy.astype(np.float32),
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(0, 0, 0, 0),
        )
