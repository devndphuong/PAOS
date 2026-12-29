# ruff: noqa: PLR2004
"""Đặt vật được nhắc tới vào cảnh, và cảnh cận món đồ kèm tên gọi (ADR-0059).

Trong tay người nói thì cầm lên; ở chỗ người nghe thì người nghe cầm; ở xa thì đứng riêng một góc và
người nói chỉ tay về phía đó. Hàm thuần theo thời gian như mọi phần khác của sân khấu."""

from __future__ import annotations

from itertools import pairwise
from typing import Any

import skia

from providers.local_studio.gfx import ease_back
from providers.local_toon import things2d
from providers.local_toon.captions import Type
from providers.local_toon.looks import darker, lighter

_LEAD = 0.25  # vật hiện sớm hơn lời nói một chút
BIG = 200.0  # cao hơn mức này thì đứng trên sàn, không cầm


class Showing:
    def __init__(self, lines: list[dict[str, Any]]) -> None:
        self.spans: list[tuple[float, float, dict[str, Any], str]] = []
        for i, line in enumerate(lines):
            thing = line.get("thing")
            if thing:
                until = lines[i + 1]["start"] - _LEAD if i + 1 < len(lines) else line["end"] + 9
                self.spans.append((line["start"] - _LEAD, until, thing, str(line["speaker"])))
        self.type = Type()

    def at(self, t: float) -> tuple[dict[str, Any], str, float] | None:
        """(vật, người đang nói, đã hiện được bao lâu) lúc t."""
        for start, until, thing, speaker in self.spans:
            if start <= t < until:
                return thing, speaker, t - start
        return None

    @staticmethod
    def on_floor(thing: dict[str, Any]) -> bool:
        if thing["place"] == "said":
            return False
        return thing["place"] == "far" or things2d.tall(thing["key"]) > BIG or not thing["holder"]

    def floor(self, spots: dict[str, float], start: float, end: float) -> tuple[Any, float] | None:
        """(vật đứng trên sàn trong khoảng này, chỗ đứng), để máy quay chừa chỗ."""
        for a, b, thing, speaker in self.spans:
            if a < end and b > start and self.on_floor(thing):
                return thing, self.spot(thing, speaker, spots)
        return None

    @staticmethod
    def spot(thing: dict[str, Any], speaker: str, spots: dict[str, float]) -> float:
        """Ở xa: ngoài cùng bên phải. Ở gần: ngay cạnh người giữ, phía ngoài."""
        xs = list(spots.values()) or [0.0]
        room = max(150.0, things2d.tall(thing["key"]) * 0.55)
        if thing["place"] == "far":
            return max(xs) + 215.0 + room
        me = spots.get(thing["holder"] or speaker, 0.0)
        return me + (1 if me >= sum(xs) / len(xs) else -1) * (150.0 + room)

    def stand(self, c: Any, thing: dict[str, Any], x: float, age: float) -> None:
        """Vật đứng trên sàn; món nhỏ thì có bàn đỡ cho vừa tầm mắt."""
        grow = ease_back(min(1.0, age / 0.28)) if age < 0.28 else 1.0
        size = things2d.tall(thing["key"])
        far = thing["place"] == "far"
        c.save()
        c.translate(x, -40.0 if far else 0.0)
        c.scale(0.92 if far else 1.0, 0.92 if far else 1.0)
        shade = skia.Paint(Color=0xFF1A1420, AntiAlias=True, Alphaf=0.22)
        c.drawOval(skia.Rect.MakeXYWH(-size * 0.62 - 40, -14, size * 1.24 + 80, 34), shade)
        base = 0.0
        if size <= BIG:
            things2d.draw(c, {"key": "desk"}, 0, 0, 300)
            base, size = -216.0, 190.0
        things2d.draw(c, thing, 0, base, size * grow)
        c.restore()

    # --- cảnh cận ---------------------------------------------------------------------------
    def close_up(
        self, c: Any, shot: dict[str, Any], t: float, size: tuple[int, int], who: tuple[int, int]
    ) -> None:
        """Một món đồ giữa khung, tay chỉ vào, tên gọi bên dưới. `who`: màu da, màu áo người nói."""
        w, h = size
        thing, unit = shot["thing"], min(w, h) / 1080
        age = t - shot["start"]
        grow = ease_back(min(1.0, age / 0.3)) if age < 0.3 else 1.0
        slow = 1 + 0.04 * min(1.0, age / 3)
        portrait = w < h * 1.3  # dọc và vuông: tên nằm dưới; ngang: tên nằm bên trái
        cx, foot = w / 2, h * (0.52 if portrait else 0.62)
        tall = min(h * 0.44, w * 0.5) * slow
        glow = skia.GradientShader.MakeRadial(
            skia.Point(cx, foot - tall / 2), tall * 1.25, [0xE6FFFFFF, 0x00FFFFFF], [0.35, 1.0]
        )
        c.drawPaint(skia.Paint(Shader=glow))
        shade = skia.Paint(Color=0xFF1A1420, AntiAlias=True, Alphaf=0.25)
        shade.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 10 * unit))
        c.drawOval(skia.Rect.MakeXYWH(cx - tall * 0.5, foot - 12 * unit, tall, 34 * unit), shade)
        flat = thing["key"] in ("teacher_desk", "desk", "blackboard")
        things2d.draw(c, thing, cx, foot, tall * grow * (0.72 if flat else 1.0))
        self._hand(c, cx + tall * 0.5, foot - tall * 0.2, tall, who)
        if portrait:
            self._name(c, thing, cx, foot + 40 * unit, unit)
        else:  # khung ngang: tên ở bên trái để không đè phụ đề
            self._name(c, thing, cx - tall * 1.02, foot - tall * 0.62, unit * 1.15)

    @staticmethod
    def _hand(c: Any, x: float, y: float, tall: float, who: tuple[int, int]) -> None:
        """Bàn tay chỉ vào vật từ góc phải dưới."""
        from providers.local_toon.drawn_body import hand_shape  # noqa: PLC0415 — tránh vòng nạp

        skin, cloth = who
        ink = skia.Paint(Color=0xFF221B1B, AntiAlias=True, Style=skia.Paint.kStroke_Style,
                         StrokeWidth=3.2, StrokeJoin=skia.Paint.kRound_Join)  # fmt: skip
        c.save()
        c.translate(x + tall * 0.34, y + tall * 0.2)
        c.rotate(-152)
        c.scale(tall / 230, -tall / 230)
        sleeve = skia.Path()
        sleeve.moveTo(-6, -21)
        sleeve.lineTo(-330, -42)
        sleeve.lineTo(-330, 46)
        sleeve.lineTo(-6, 21)
        sleeve.close()
        shape, lines = hand_shape("point")
        c.drawPath(shape, skia.Paint(Color=skin, AntiAlias=True))
        c.drawPath(shape, ink)
        for a, b, d in lines:
            path = skia.Path()
            path.moveTo(*a)
            path.quadTo(*b, *d)
            thin = skia.Paint(ink)
            thin.setStrokeWidth(2)
            c.drawPath(path, thin)
        shader = skia.GradientShader.MakeLinear(
            [skia.Point(0, -40), skia.Point(0, 44)], [lighter(cloth, 0.08), darker(cloth, 0.14)]
        )
        c.drawPath(sleeve, skia.Paint(Shader=shader, AntiAlias=True))
        c.drawPath(sleeve, ink)
        c.restore()

    def _name(self, c: Any, thing: dict[str, Any], x: float, y: float, unit: float) -> None:
        """Tên gọi: chữ của ngôn ngữ video, dưới là tiếng Việt. Đang hỏi thì chỉ có dấu hỏi."""
        word = "?" if thing.get("ask") else str(thing.get("word") or "")
        meaning = "" if thing.get("ask") else str(thing.get("meaning") or "")
        if not word:
            return
        font = self.type.get(74 * unit, str(thing.get("language") or "vi"), weight="Bold")
        small = self.type.get(38 * unit, "vi", weight="Regular")
        wide = max(font.measureText(word), small.measureText(meaning)) + 76 * unit
        tall = (150 if meaning else 112) * unit
        box = skia.Rect.MakeXYWH(x - wide / 2, y, wide, tall)
        c.drawRoundRect(box, 26 * unit, 26 * unit, skia.Paint(Color=0xF2FFFFFF, AntiAlias=True))
        edge = skia.Paint(Color=0xFF221B1B, AntiAlias=True, Style=skia.Paint.kStroke_Style,
                          StrokeWidth=4 * unit)  # fmt: skip
        c.drawRoundRect(box, 26 * unit, 26 * unit, edge)
        ink = skia.Paint(Color=0xFF221B1B, AntiAlias=True)
        c.drawString(word, x - font.measureText(word) / 2, y + 82 * unit, font, ink)
        soft = skia.Paint(Color=0xFF6B5D4A, AntiAlias=True)
        c.drawString(meaning, x - small.measureText(meaning) / 2, y + 130 * unit, small, soft)

    @staticmethod
    def clear_spot(heads: list[float], w: float, r: float) -> float:
        """Chỗ trống đủ rộng giữa các gương mặt, gần giữa khung nhất; chật thì chỗ rộng nhất."""
        edges = [-r, *sorted(x for x in heads if 0 < x < w), w + r]
        gaps = [(b - a, (a + b) / 2) for a, b in pairwise(edges)]
        wide = [g for g in gaps if g[0] >= r * 3.4] or [max(gaps)]
        x = min(wide, key=lambda g: abs(g[1] - w / 2))[1]
        return min(max(x, r * 1.2), w - r * 1.2)

    def bubble(
        self,
        c: Any,
        thing: dict[str, Any],
        age: float,
        size: tuple[int, int],
        heads: list[float],
    ) -> None:
        """Phong cách 3D: vật hiện trong khung tròn phía trên vì hình phẳng không đứng cạnh được."""
        w, h = size
        full = min(w, h) * 0.13
        r = full * (ease_back(min(1.0, age / 0.28)) if age < 0.28 else 1.0)
        x, y = self.clear_spot(heads, w, full), full * 1.25
        c.drawCircle(x, y, r, skia.Paint(Color=0xF2FFFFFF, AntiAlias=True))
        edge = skia.Paint(Color=0xFF221B1B, AntiAlias=True, Style=skia.Paint.kStroke_Style,
                          StrokeWidth=r * 0.035)  # fmt: skip
        c.drawCircle(x, y, r, edge)
        things2d.draw(c, thing, x, y + r * 0.6, r * 1.2)
