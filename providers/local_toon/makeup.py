"""Hóa trang lên da mặt mẫu 3D: nếp nhăn tuổi già, râu, ria (ADR-0054).

Mọi mẫu VRoid dùng chung một sơ đồ da mặt, nên các nét vẽ theo tọa độ tỉ lệ 0..1 rơi đúng chỗ ở mọi
mẫu. Nét được làm mềm để trông như bóng da, không như vẽ bút."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

# nửa mặt trái, nửa phải lấy đối xứng: (các điểm, bề dày, độ đậm)
_WRINKLES = (
    (((0.452, 0.668), (0.425, 0.7), (0.398, 0.742), (0.394, 0.79)), 0.0062, 0.85),  # rãnh mũi má
    (((0.29, 0.612), (0.325, 0.637), (0.37, 0.64), (0.41, 0.618)), 0.0046, 0.6),  # bọng mắt
    (((0.262, 0.53), (0.24, 0.516), (0.218, 0.51)), 0.0036, 0.6),  # đuôi mắt
    (((0.258, 0.55), (0.232, 0.551), (0.21, 0.556)), 0.0036, 0.6),
    (((0.264, 0.572), (0.242, 0.585), (0.224, 0.601)), 0.0036, 0.5),
    (((0.433, 0.782), (0.424, 0.81), (0.427, 0.838)), 0.005, 0.6),  # khóe miệng
    (((0.5, 0.372), (0.43, 0.366), (0.36, 0.378)), 0.0042, 0.45),  # trán
    (((0.5, 0.41), (0.425, 0.403), (0.345, 0.416)), 0.0042, 0.45),
    (((0.482, 0.463), (0.486, 0.492)), 0.0036, 0.4),  # giữa hai mày
)


def _curve(points: tuple[tuple[float, float], ...], size: int) -> Any:
    """Đường cong mềm qua các điểm (Catmull-Rom)."""
    p = np.array([points[0], *points, points[-1]], float)
    out = []
    for i in range(1, len(p) - 2):
        for t in np.linspace(0, 1, 14, endpoint=i == len(p) - 3):
            a, b, c, d = p[i - 1], p[i], p[i + 1], p[i + 2]
            out.append(
                0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2
                       + (3 * b - a - 3 * c + d) * t**3)
            )  # fmt: skip
    return np.array(out) * size


def _stroke(mask: Any, line: Any, width: float, power: float) -> None:
    """Nét thuôn hai đầu."""
    count = len(line)
    for i in range(count - 1):
        taper = np.sin(np.pi * (i + 0.7) / (count + 0.4)) ** 0.6
        a, b = (tuple(int(v * 16) for v in line[j]) for j in (i, i + 1))
        thick = max(1, round(width * mask.shape[0] * taper))
        cv2.line(mask, a, b, float(power), thick, cv2.LINE_AA, 4)


def _both(points: tuple[tuple[float, float], ...]) -> list[tuple[tuple[float, float], ...]]:
    return [points, tuple((1 - x, y) for x, y in points)]


def age_skin(skin: Any) -> Any:
    """Da già: nếp nhăn mềm, má hóp nhẹ, da sẫm và xỉn hơn một chút. `skin` là RGBA."""
    size = skin.shape[0]
    mask = np.zeros((size, size), np.float32)
    for points, width, power in _WRINKLES:
        for half in _both(points):
            _stroke(mask, _curve(half, size), width, power)
    mask = cv2.GaussianBlur(mask, (0, 0), size * 0.0016) + 0.5 * cv2.GaussianBlur(
        mask, (0, 0), size * 0.007
    )
    for x in (0.3, 0.7):  # má hóp
        hollow = np.zeros_like(mask)
        centre = (int(x * size), int(0.72 * size))
        cv2.ellipse(hollow, centre, (int(0.05 * size), int(0.075 * size)), 0, 0, 360, 0.2, -1)
        mask += cv2.GaussianBlur(hollow, (0, 0), size * 0.03)
    k = np.clip(mask, 0, 1)[..., None]
    rgb = skin[..., :3].astype(np.float32)
    rgb = rgb * np.array([0.955, 0.94, 0.925])
    rgb = rgb * (1 - k) + rgb * np.array([0.62, 0.5, 0.46]) * k
    return np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), skin[..., 3]])


def beard(skin: Any, kind: str, color: tuple[float, ...]) -> Any:
    """Ria hoặc râu quai nón theo màu tóc, vẽ bằng nhiều sợi ngắn."""
    size = skin.shape[0]
    mask = np.zeros((size, size), np.float32)
    rng = np.random.default_rng(4)
    for _ in range(520):  # ria
        x = float(rng.uniform(-0.082, 0.082))
        y = 0.712 + 0.1 * abs(x) + float(rng.uniform(-0.012, 0.012))
        end = (0.5 + x * 1.16, y + 0.022 + 0.12 * abs(x))
        _stroke(mask, np.array([(0.5 + x, y), end]) * size, 0.0024, 0.9)
    if kind == "beard":
        for _ in range(2600):
            x = float(rng.uniform(-0.25, 0.25))
            low = 0.815 + 0.1 * float(rng.uniform(0, 1))
            y = low - 1.35 * max(0.0, abs(x) - 0.1) * float(rng.uniform(0.6, 1.0))
            end = (0.5 + x * 1.03, y + 0.028)
            _stroke(mask, np.array([(0.5 + x, y), end]) * size, 0.0024, 0.9)
    k = np.clip(cv2.GaussianBlur(mask, (0, 0), size * 0.0012), 0, 1)[..., None]
    ink = np.array(color) * 255
    rgb = skin[..., :3] * (1 - k) + ink * k
    return np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), skin[..., 3]])


def paint(skin: Any, old: bool, hair: str, color: tuple[float, ...]) -> Any:
    out = age_skin(skin) if old else skin
    return beard(out, hair, color) if hair else out
