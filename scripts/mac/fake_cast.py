"""Gói tranh giả để thử bộ cài: tranh thật là của người dùng, không có trong kho công khai."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Any

import skia

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from providers.local_lesson import cast  # noqa: E402
from providers.local_toon import artpack  # noqa: E402

_SKIN, _HAIR, _WHITE = 0xFFF6D0B0, 0xFF4A2E25, 0xFFFFFFFF


def _fill(color: int) -> Any:
    return skia.Paint(Color=color, AntiAlias=True)


def _person(c: Any, x: dict[str, Any], shirt: int) -> None:
    """Một người đơn giản nhưng đúng số đo: đầu, mắt, mày, miệng nằm đúng chỗ bộ dựng sẽ tìm."""
    ink = skia.Paint(Color=0xFF2B2325, AntiAlias=True, StrokeWidth=9)
    ink.setStyle(skia.Paint.kStroke_Style)
    (hx, hy, rx, ry), (nx, ny) = x["head"], x["neck"]

    def oval(left: float, top: float, right: float, bottom: float, color: int) -> None:
        box = skia.Rect.MakeLTRB(left, top, right, bottom)
        c.drawOval(box, _fill(color))
        c.drawOval(box, ink)

    body = skia.Rect.MakeLTRB(hx - rx * 0.95, ny - 20, hx + rx * 0.95, 1700)
    c.drawRoundRect(body, 90, 90, _fill(shirt))
    c.drawRoundRect(body, 90, 90, ink)
    c.drawRect(skia.Rect.MakeLTRB(nx - 60, hy, nx + 60, ny + 20), _fill(_SKIN))
    oval(hx - rx, hy - ry + 30, hx + rx, hy + ry * 0.6, _HAIR)
    oval(hx - rx * 0.75, hy - ry * 0.45, hx + rx * 0.75, hy + ry * 0.85, _SKIN)
    for (ex, ey), (a, b), _lid in x["eyes"]:
        oval(ex - a * 0.6, ey - b * 0.8, ex + a * 0.6, ey + b * 0.8, _WHITE)
        c.drawCircle(ex, ey, b * 0.45, _fill(0xFF2B2325))
    for bx, by in x["brow"]:
        c.drawLine(bx - 45, by, bx + 45, by, ink)
    left, middle, right = x["line"]
    c.drawLine(*left, *middle, ink)
    c.drawLine(*middle, *right, ink)


def main(out: Path) -> None:
    surface = skia.Surface(*cast.SHEET_SIZE)
    c = surface.getCanvas()
    c.clear(_WHITE)
    for n, x in enumerate(cast.SPEC.values()):
        c.save()
        c.clipRect(skia.Rect.MakeLTRB(*x["crop"]))
        c.translate(*x["crop"][:2])
        c.scale(1 / cast.ZOOM, 1 / cast.ZOOM)
        _person(c, x, 0xFF3568B0 + n * 0x1500)
        c.restore()
    with tempfile.TemporaryDirectory() as folder:
        os.environ["PAOS_AI_DIR"] = folder
        sheet = cast.sheet()
        sheet.parent.mkdir(parents=True)
        surface.makeImageSnapshot().save(str(sheet))
        artpack.pack(out)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
