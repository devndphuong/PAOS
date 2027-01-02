# ruff: noqa: PLR2004, E501, PLR0917 — bảng hình và số đo
"""Hình các vật được nhắc tới trong lời thoại (ADR-0059).

Phần lớn lấy từ bộ hình màu có sẵn trong Windows (Segoe UI Emoji: viền đậm, màu phẳng, cùng kiểu với
nhân vật vẽ). Món nào bộ đó thiếu hoặc cần chữ trên bìa thì vẽ ở đây. Mọi món nằm trong ô vuông cạnh 1,
gốc ở giữa đáy."""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

import skia

from providers.fonts import family as family_of

_INK = 0xFF221B1B
_GLYPH = {
    "book": "📕", "bag": "👜", "backpack": "🎒", "pen": "🖊", "pencil": "✏", "ruler": "📏", "scissors": "✂",
    "phone": "📱", "laptop": "💻", "computer": "🖥", "watch": "⌚", "clock": "⏰", "umbrella": "☂", "key": "🔑",
    "wallet": "👛", "glasses": "👓", "hat": "👒", "shirt": "👕", "shoes": "👟", "gloves": "🧤", "scarf": "🧣",
    "camera": "📷", "newspaper": "📰", "letter": "✉", "map": "🗺", "picture": "🖼", "money": "💵", "yen": "💴", "ticket": "🎫",
    "gift": "🎁", "flower": "💐", "cake": "🎂", "bread": "🍞", "apple": "🍎", "banana": "🍌", "orange": "🍊",
    "egg": "🥚", "fish": "🐟", "chicken": "🍗", "rice": "🍚", "noodles": "🍜", "coffee": "☕", "tea": "🍵",
    "milk": "🥛", "chopsticks": "🥢", "ball": "⚽", "guitar": "🎸", "medicine": "💊", "dog": "🐕", "cat": "🐈",
    "bird": "🐦", "tree": "🌳", "tv": "📺", "bed": "🛏", "door": "🚪", "lamp": "💡", "car": "🚗", "bicycle": "🚲",
    "motorbike": "🛵", "bus": "🚌", "train": "🚆", "plane": "✈", "house": "🏠", "school": "🏫", "hospital": "🏥",
    "chair": "🪑",
}  # fmt: skip
# bề cao thật trong cảnh, theo đơn vị nhân vật (người lớn cao khoảng 1000)
_TALL = {
    "teacher_desk": 330, "desk": 330, "chair": 380, "blackboard": 520, "computer": 300, "dog": 300, "cat": 230,
    "tree": 820, "tv": 330, "bed": 330, "door": 900, "car": 430, "bicycle": 430, "motorbike": 430, "bus": 640,
    "train": 640, "plane": 560, "house": 760, "school": 760, "hospital": 760,
}  # fmt: skip
_COVER = {  # (chữ lớn, chữ nhỏ, màu bìa)
    "dictionary": ("辞書", "ABC", 0xFF3E6FB0), "dictionary_ja": ("日本語", "辞典", 0xFFC63B3B),
    "dictionary_en": ("English", "ABC", 0xFF2F5FA8), "dictionary_vi": ("Tiếng Việt", "ABC", 0xFFB8892B),
    "dictionary_ko": ("한국어", "사전", 0xFF2F8F83), "dictionary_zh": ("中文", "词典", 0xFFB23A5A),
}  # fmt: skip


def tall(key: str) -> float:
    return float(_TALL.get(key, 150))


def _pen(width: float) -> Any:
    return skia.Paint(
        Color=_INK, AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=width,
        StrokeJoin=skia.Paint.kRound_Join, StrokeCap=skia.Paint.kRound_Cap,
    )  # fmt: skip


def _slab(c: Any, box: tuple[float, float, float, float], color: int, r: float = 0.02,
          line: float = 0.034) -> None:  # fmt: skip
    rect = skia.Rect.MakeLTRB(*box)
    c.drawRoundRect(rect, r, r, skia.Paint(Color=color, AntiAlias=True))
    if line:
        c.drawRoundRect(rect, r, r, _pen(line))


def _write(c: Any, text: str, x: float, y: float, size: float, room: float, color: int) -> None:
    """Chữ in trên bìa, canh giữa, tự thu nhỏ cho vừa. Skia vẽ chữ cỡ nhỏ hơn 1 bị vỡ nên phóng lên."""
    family = "Microsoft YaHei" if any(ch in "词典中" for ch in text) else "Yu Gothic UI"
    if any("가" <= ch <= "힣" for ch in text):
        family = "Malgun Gothic"
    elif text.isascii() or any("À" <= ch <= "ỹ" for ch in text):
        family = "Segoe UI"
    font = skia.Font(skia.Typeface(family_of(family), skia.FontStyle.Bold()), 100)
    scale = min(size, room / max(1.0, font.measureText(text)) * 100) / 100
    c.save()
    c.translate(x - font.measureText(text) * scale / 2, y)
    c.scale(scale, scale)
    c.drawString(text, 0, 0, font, skia.Paint(Color=color, AntiAlias=True))
    c.restore()


def _dictionary(key: str) -> Callable[[Any], None]:
    def draw(c: Any) -> None:
        big, small, color = _COVER[key]
        _slab(c, (-0.32, -0.93, 0.4, -0.05), 0xFFF7F1E3)  # ruột giấy dày
        for i in range(4):
            y = -0.115 - 0.022 * i
            c.drawLine(
                -0.3, y, 0.385, y, skia.Paint(Color=0xFFB9AE98, StrokeWidth=0.008, AntiAlias=True)
            )
        _slab(c, (-0.38, -0.97, 0.34, -0.17), color)
        _slab(c, (-0.38, -0.97, -0.25, -0.17), 0xFF000000 | ((color & 0xFEFEFE) >> 1), 0.02, 0.018)
        _slab(c, (-0.19, -0.84, 0.29, -0.36), 0xFFFDF6E4, 0.02, 0.014)
        _write(c, big, 0.05, -0.56, 0.2, 0.42, _INK)
        _write(c, small, 0.05, -0.41, 0.1, 0.4, 0xFF6B5D4A)

    return draw


def _notebook(c: Any) -> None:
    _slab(c, (-0.36, -0.95, 0.36, -0.04), 0xFFF7F3EA)
    _slab(c, (-0.36, -0.97, 0.33, -0.08), 0xFF57A6D9)
    _slab(c, (-0.13, -0.8, 0.26, -0.5), 0xFFFFFFFF, 0.02, 0.014)
    for y in (-0.7, -0.6):
        c.drawLine(-0.08, y, 0.2, y, _pen(0.012))
    for i in range(7):  # gáy lò xo
        y = -0.9 + i * 0.125
        c.drawOval(skia.Rect.MakeXYWH(-0.44, y - 0.022, 0.15, 0.044), _pen(0.022))


def _desk(teacher: bool) -> Callable[[Any], None]:
    def draw(c: Any) -> None:
        wood, dark = 0xFFC58A4F, 0xFF9A6536
        if teacher:
            _slab(c, (-0.72, -0.6, 0.72, -0.02), 0xFFB57A42)
            _slab(c, (0.28, -0.54, 0.66, -0.3), dark, 0.02, 0.018)
            _slab(c, (0.28, -0.26, 0.66, -0.06), dark, 0.02, 0.018)
            for y in (-0.42, -0.16):
                _slab(c, (0.42, y - 0.018, 0.52, y + 0.018), 0xFFE9C36A, 0.01, 0.01)
        else:
            for x in (-0.6, 0.52):
                _slab(c, (x, -0.6, x + 0.08, 0.0), dark, 0.01, 0.02)
        _slab(c, (-0.8, -0.72, 0.8, -0.58), wood)
        if teacher:  # sách và lọ bút cho ra bàn giáo viên
            _slab(c, (-0.62, -0.79, -0.22, -0.72), 0xFFC63B3B, 0.01, 0.016)
            _slab(c, (-0.58, -0.86, -0.25, -0.79), 0xFF3E6FB0, 0.01, 0.016)
            _slab(c, (0.4, -0.88, 0.54, -0.72), 0xFF5FA777, 0.02, 0.016)
            for x, top in ((0.43, -1.0), (0.48, -0.97), (0.51, -1.01)):
                c.drawLine(x, -0.88, x, top, _pen(0.02))

    return draw


def _blackboard(c: Any) -> None:
    _slab(c, (-0.8, -0.98, 0.8, -0.12), 0xFFB57A42)
    _slab(c, (-0.73, -0.91, 0.73, -0.19), 0xFF2F6B57, 0.01, 0.016)
    _write(c, "あ A 1", 0.0, -0.46, 0.26, 1.1, 0xFFF4F6F0)
    _slab(c, (-0.3, -0.12, 0.3, -0.07), 0xFF9A6536, 0.01, 0.016)


def _eraser(c: Any) -> None:
    c.save()
    c.rotate(-14)
    _slab(c, (-0.42, -0.42, 0.42, -0.06), 0xFFFDFBF6, 0.06)
    _slab(c, (-0.1, -0.44, 0.42, -0.04), 0xFF4E8FD0, 0.03)
    c.restore()


def _water(c: Any) -> None:
    glass = skia.Path()
    glass.addPoly(
        [skia.Point(*p) for p in ((-0.27, -0.92), (0.27, -0.92), (0.2, -0.05), (-0.2, -0.05))], True
    )
    level = skia.Path()
    level.addPoly(
        [skia.Point(*p) for p in ((-0.25, -0.7), (0.25, -0.7), (0.2, -0.05), (-0.2, -0.05))], True
    )
    c.drawPath(glass, skia.Paint(Color=0xFFE9F5FB, AntiAlias=True))
    c.drawPath(level, skia.Paint(Color=0xFF7CC4EC, AntiAlias=True))
    c.drawPath(glass, _pen(0.028))
    c.drawLine(
        -0.15, -0.6, -0.12, -0.2, skia.Paint(Color=0xB0FFFFFF, StrokeWidth=0.035, AntiAlias=True)
    )


_OWN: dict[str, Callable[[Any], None]] = {
    **{k: _dictionary(k) for k in _COVER}, "notebook": _notebook, "teacher_desk": _desk(True),
    "desk": _desk(False), "blackboard": _blackboard, "eraser": _eraser, "water": _water,
}  # fmt: skip
KEYS = frozenset({*_GLYPH, *_OWN})


@functools.lru_cache(maxsize=4)
def _font(size: int) -> Any:
    return skia.Font(skia.Typeface(family_of("Segoe UI Emoji")), size)


@functools.lru_cache(maxsize=96)
def _bounds(glyph: str) -> tuple[float, float, float, float]:
    """Khung thật của một hình màu ở cỡ 200, đo bằng điểm ảnh vì chỉ số của font tính cả khoảng trống."""
    surface = skia.Surface(320, 320)
    c = surface.getCanvas()
    c.clear(0)
    c.drawString(glyph, 40, 230, _font(200), skia.Paint(AntiAlias=True))
    seen = surface.toarray()[..., 3] > 20
    rows, columns = seen.any(1).nonzero()[0], seen.any(0).nonzero()[0]
    if not len(rows):
        return 0.0, 0.0, 200.0, 200.0
    return columns[0] - 40.0, rows[0] - 230.0, columns[-1] - 40.0, rows[-1] - 230.0


@functools.lru_cache(maxsize=16)
def _photo(path: str) -> Any:
    return skia.Image.open(path)


def draw(c: Any, thing: dict[str, Any], x: float, y: float, size: float) -> None:
    """Vẽ vật cao `size`, đứng ở (x, y)."""
    key, photo = str(thing.get("key") or ""), str(thing.get("image") or "")
    c.save()
    c.translate(x, y)
    if photo:  # ảnh của người dùng, đóng khung như tấm ảnh in
        image = _photo(photo)
        wide = min(1.6, image.width() / image.height())
        box = skia.Rect.MakeLTRB(-size * wide / 2, -size, size * wide / 2, 0)
        c.drawRoundRect(box.makeOutset(size * 0.04, size * 0.04), size * 0.03, size * 0.03,
                        skia.Paint(Color=0xFFFFFFFF, AntiAlias=True))  # fmt: skip
        c.drawImageRect(image, box, skia.SamplingOptions(skia.CubicResampler.Mitchell()))
        c.drawRect(box, _pen(size * 0.018))
    elif key in _OWN:
        c.scale(size, size)
        _OWN[key](c)
    elif key in _GLYPH:
        glyph = _GLYPH[key]
        left, top, right, bottom = _bounds(glyph)
        scale = size / max(1.0, bottom - top, (right - left) * 0.86)
        c.scale(scale, scale)
        c.translate(-(left + right) / 2, -bottom)
        c.drawString(glyph, 0, 0, _font(200), skia.Paint(AntiAlias=True))
    c.restore()


def picture(key: str, size: int = 160) -> bytes:
    """Ảnh PNG một món cho màn hình chọn."""
    surface = skia.Surface(size, size)
    c = surface.getCanvas()
    c.clear(0xFFEAF1F6)
    wide = 0.58 if key in ("teacher_desk", "desk", "blackboard") else 0.8
    draw(c, {"key": key}, size / 2, size * (0.5 + wide / 2), size * wide)
    return bytes(surface.makeImageSnapshot().encodeToData())
