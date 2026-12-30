"""Món đồ trong bài học. Ba món hay dùng vẽ cùng nét mực với nhân vật, còn lại lấy ở `things2d`."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import skia

from providers.local_toon import things2d
from providers.local_toon.captions import Type

INK, CREAM, CORAL = 0xFF2A2233, 0xFFFFF7EA, 0xFFFF6B57
YELLOW, GREEN, TEAL = 0xFFFFD447, 0xFF2FB873, 0xFF1FA6A2
_MOVES = {"M": "moveTo", "L": "lineTo", "Q": "quadTo", "C": "cubicTo"}


def fill(color: int, alpha: float | None = None) -> Any:
    paint = skia.Paint(Color=color, AntiAlias=True)
    if alpha is not None:
        paint.setAlphaf(max(0.0, min(1.0, alpha)))
    return paint


def stroke(width: float, color: int = INK, alpha: float = 1.0) -> Any:
    return skia.Paint(
        Color=color, AntiAlias=True, Alphaf=max(0.0, min(1.0, alpha)), StrokeWidth=width,
        Style=skia.Paint.kStroke_Style, StrokeJoin=skia.Paint.kRound_Join,
        StrokeCap=skia.Paint.kRound_Cap,
    )  # fmt: skip


def path(*steps: tuple[Any, ...]) -> Any:
    out = skia.Path()
    for move, *numbers in steps:
        getattr(out, _MOVES[move])(*numbers)
    out.close()
    return out


def _solid(c: Any, shape: Any, color: int, width: float = 0.028) -> None:
    c.drawPath(shape, fill(color))
    c.drawPath(shape, stroke(width))


def _oval(c: Any, box: tuple[float, float, float, float], color: int, width: float = 0.028) -> None:
    x, y, a, b = box
    rect = skia.Rect.MakeLTRB(x - a, y - b, x + a, y + b)
    c.drawOval(rect, fill(color))
    if width:
        c.drawOval(rect, stroke(width))


def _bands(c: Any, shape: Any, bands: list[tuple[tuple[float, float, float, float], int]]) -> None:
    c.save()
    c.clipPath(shape, True)
    for box, color in bands:
        c.drawRect(skia.Rect.MakeLTRB(*box), fill(color))
    c.restore()
    c.drawPath(shape, stroke(0.028))


def _coffee(c: Any) -> None:
    _oval(c, (0, 0.40, 0.62, 0.13), 0xFFE9E2F2)
    _oval(c, (0, 0.375, 0.36, 0.06), 0xFFCFC5DC, 0)
    handle = skia.Path()
    handle.addOval(skia.Rect.MakeLTRB(0.30, -0.12, 0.62, 0.22))
    c.drawPath(handle, stroke(0.13))
    c.drawPath(handle, stroke(0.075, 0xFFFFFFFF))
    cup = path(("M", -0.44, -0.22), ("C", -0.44, 0.18, -0.26, 0.38, 0, 0.38),
               ("C", 0.26, 0.38, 0.44, 0.18, 0.44, -0.22))  # fmt: skip
    _solid(c, cup, 0xFFFFFFFF)
    _bands(c, cup, [((0.16, -0.3, 0.5, 0.5), 0xFFDCD3E6), ((-0.5, 0.02, 0.5, 0.1), CORAL)])
    _oval(c, (0, -0.22, 0.44, 0.13), 0xFFFFFFFF)
    _oval(c, (0, -0.205, 0.36, 0.09), 0xFF5A3220, 0.016)
    shine = skia.Rect.MakeLTRB(-0.27, -0.26, 0.1, -0.15)
    c.drawArc(shine, 190, 110, False, stroke(0.025, 0xFF9A6240))


def _tea(c: Any) -> None:
    _oval(c, (0, 0.44, 0.46, 0.09), 0xFF8A5535)
    cup = path(("M", -0.34, -0.32), ("C", -0.37, 0.1, -0.32, 0.42, -0.2, 0.44), ("L", 0.2, 0.44),
               ("C", 0.32, 0.42, 0.37, 0.1, 0.34, -0.32))  # fmt: skip
    _solid(c, cup, TEAL)
    _bands(c, cup, [((0.13, -0.4, 0.5, 0.5), 0xFF17837F), ((-0.5, 0.28, 0.5, 0.5), 0xFFE8D9BE)])
    _oval(c, (0, -0.32, 0.34, 0.1), 0xFFE8D9BE)
    _oval(c, (0, -0.305, 0.275, 0.068), 0xFF8FBF4F, 0.016)
    c.drawString("茶", -0.13, 0.12, Type().get(0.27, "ja"), fill(CREAM))


def _cake(c: Any) -> None:
    _oval(c, (0, 0.40, 0.66, 0.13), 0xFFE9E2F2)
    body = path(("M", -0.5, -0.1), ("L", 0.46, -0.1), ("L", 0.46, 0.32), ("Q", 0, 0.42, -0.5, 0.32))
    _solid(c, body, 0xFFFFE3A6)
    _bands(c, body, [((-0.6, 0.06, 0.6, 0.17), 0xFFFFFFFF), ((0.3, -0.2, 0.6, 0.5), 0x1A2A2233)])
    for x in (-0.36, -0.12, 0.12, 0.34):
        c.drawCircle(x, 0.115, 0.05, fill(CORAL))
    cream = path(
        ("M", -0.52, -0.12), ("Q", -0.3, -0.34, 0.1, -0.34), ("Q", 0.42, -0.33, 0.5, -0.12),
        ("Q", 0.44, 0.02, 0.36, -0.07), ("Q", 0.26, 0.04, 0.16, -0.06),
        ("Q", 0.04, 0.05, -0.08, -0.06),
        ("Q", -0.2, 0.05, -0.3, -0.06), ("Q", -0.44, 0.04, -0.52, -0.12),
    )  # fmt: skip
    _solid(c, cream, 0xFFFFFFFF)
    berry = path(("M", -0.13, -0.36), ("C", -0.17, -0.5, 0.17, -0.5, 0.13, -0.36),
                 ("C", 0.1, -0.22, 0.03, -0.16, 0, -0.15),
                 ("C", -0.03, -0.16, -0.1, -0.22, -0.13, -0.36))  # fmt: skip
    _solid(c, berry, 0xFFF0413F)
    for x, y in ((-0.05, -0.36), (0.05, -0.36), (0, -0.28)):
        c.drawCircle(x, y, 0.011, fill(YELLOW))
    leaf = path(("M", 0, -0.45), ("L", -0.12, -0.49), ("L", -0.05, -0.43), ("L", 0, -0.39),
                ("L", 0.05, -0.43), ("L", 0.12, -0.49))  # fmt: skip
    _solid(c, leaf, GREEN, 0.02)


_DRAWN: dict[str, Callable[[Any], None]] = {"coffee": _coffee, "tea": _tea, "cake": _cake}
HOT = frozenset(("coffee", "tea", "noodles", "rice"))


def names() -> set[str]:
    return set(_DRAWN) | set(things2d._GLYPH) | {"water", "notebook"}


def steam(c: Any, x: float, y: float, t: float, high: float) -> None:
    for i in range(3):
        line, phase = skia.Path(), t * 2.1 + i * 2
        for j in range(16):
            u = j / 15
            px, py = x + (i - 1) * 34 + math.sin(phase + u * 5) * 26 * u, y - u * high
            (line.lineTo if j else line.moveTo)(px, py)
        paint = stroke(13, 0xFFFFFFFF, 0.55 * (0.6 + 0.4 * math.sin(phase)))
        paint.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 7))
        c.drawPath(line, paint)


def thing(c: Any, name: str, at: tuple[float, float], size: float, t: float = 0.0) -> None:
    """Vẽ một món cỡ `size` với tâm ở `at`, lắc nhẹ theo thời gian."""
    c.save()
    c.translate(at[0], at[1] + math.sin(t * 2.4) * 6)
    c.rotate(2.2 * math.sin(t * 1.7))
    if name in HOT:
        steam(c, 0, -size * 0.34, t, size * 0.5)
    if name in _DRAWN:
        c.scale(size * 0.8, size * 0.8)
        _DRAWN[name](c)
    else:
        things2d.draw(c, {"key": name}, 0, size * 0.42, size * 0.84)
    c.restore()
