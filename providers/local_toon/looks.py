"""Bảng màu và quy chuẩn nét vẽ của từng phong cách (ADR-0051)."""

from __future__ import annotations

from typing import NamedTuple

HAIR = {
    "black": 0xFF2B2A38, "brown": 0xFF5A3A2C, "chestnut": 0xFF8A4B2F, "blonde": 0xFFE8C06A,
    "gray": 0xFF9A9CA6, "white": 0xFFE9E9F0, "red": 0xFFB5402F, "blue": 0xFF3F5E9E,
}  # fmt: skip
CLOTH = {
    "red": 0xFFD9534A, "orange": 0xFFEE8A45, "yellow": 0xFFF1C453, "green": 0xFF5FA777,
    "teal": 0xFF3E9C9C, "blue": 0xFF4B7FC4, "purple": 0xFF8A6BBE, "pink": 0xFFEC8FA8,
    "white": 0xFFF4F2EE, "gray": 0xFF8D93A1, "black": 0xFF3A3B49,
}  # fmt: skip
SKIN = (0xFFFFDDC4, 0xFFF8D0B0, 0xFFFFE3D0, 0xFFF1C3A0, 0xFFFAD6BC)
EYES = (0xFF6B4430, 0xFF3D5A80, 0xFF4F7A54, 0xFF5B4A86, 0xFF7A4A3A)


class Look(NamedTuple):
    line: float = 0.0  # bề dày viền (đơn vị nhân vật)
    ink: int = 0  # màu viền cố định; 0 = viền theo màu mảng
    shade: float = 0.0  # độ đậm mảng tối
    head: float = 1.0  # đầu to bao nhiêu
    body: float = 1.0  # thân cao bao nhiêu
    fps: int = 30  # nhịp vẽ nhân vật
    blur: float = 0.0  # nền mờ kể cả ở toàn cảnh
    marks: bool = True  # ký hiệu truyện tranh (gân giận, tim, giọt mồ hôi)
    old: bool = False  # nét hoạt hình vẽ tay ngày xưa: mắt tròn, mũi tròn, người mập mạp


LOOKS = {
    "vector": Look(shade=0.1),
    "classic": Look(line=5.5, ink=0xFF16141B, head=1.5, body=0.62, fps=12, old=True),
    "anime": Look(line=3.2, shade=0.2),
    "drawn": Look(line=4.2, ink=0xFF221B1B, shade=0.13),
    "chibi": Look(line=4.0, shade=0.14, head=1.62, body=0.56),
    "comic": Look(line=7.0, ink=0xFF17161C, shade=0.24, fps=15),
    "watercolor": Look(line=1.8, shade=0.16, fps=15),
    "anime3d": Look(shade=0.2, marks=False),
    "cinematic": Look(line=2.2, shade=0.26, blur=5.0, marks=False),
}


def darker(color: int, k: float) -> int:
    """Tối đi và ngả lạnh nhẹ, như bóng thật."""
    r, g, b = (color >> 16) & 255, (color >> 8) & 255, color & 255
    r, g, b = int(r * (1 - k)), int(g * (1 - k * 1.05)), int(b * (1 - k * 0.75))
    return 0xFF000000 | (max(0, r) << 16) | (max(0, g) << 8) | max(0, b)


def lighter(color: int, k: float) -> int:
    parts = ((color >> 16) & 255, (color >> 8) & 255, color & 255)
    r, g, b = (int(c + (255 - c) * k) for c in parts)
    return 0xFF000000 | (r << 16) | (g << 8) | b
