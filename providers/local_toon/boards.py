# ruff: noqa: PLR2004, PLR0917 — hàm vẽ nhận vị trí, cỡ, màu
"""Bảng minh họa cạnh người nói: ý chính, các bước, biểu đồ, con số, so sánh, ảnh (ADR-0053).

Mỗi mục hiện đúng lúc lời nói tới nó. Mọi con số là số trong kịch bản, không tự tính thêm."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import skia

from providers.local_studio.gfx import clamp, ease_out, load_rgb, to_skia
from providers.local_toon.captions import Type, lay_out

_ROW = 122  # bề cao một mục
_GLASS, _INK, _DIM = 0xE8121829, 0xFFFFFFFF, 0xFFB9C3DA
_LEFT, _RIGHT = 0xFFFFB454, 0xFF6EC1FF
_THOUSANDS = re.compile(r"\d{1,3}(?:[.,]\d{3})+")
_SMOOTH = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)


def value_of(text: str) -> float:
    """ "1.200" là một nghìn hai, "3,5" là ba rưỡi."""
    found = re.search(r"\d+(?:[.,]\d+)*", text)
    if not found:
        return 0.0
    raw = found.group(0)
    if _THOUSANDS.fullmatch(raw):
        return float(re.sub(r"[.,]", "", raw))
    return float(raw.replace(",", ".")) if raw.count(".") + raw.count(",") < 2 else 0.0


class Boards:
    def __init__(self, job: dict[str, Any]) -> None:
        self.job = job
        self.w, self.h = int(job["width"]), int(job["height"])
        self.unit = min(self.w, self.h) / 1080
        self.language = str(job.get("language") or "vi")
        self.type = Type()
        self.pictures: dict[str, Any] = {}

    # --- khung ------------------------------------------------------------------------------
    def area(self, side: float, alone: bool) -> Any:
        """Chỗ đặt bảng: bên phía nhân vật đang quay mặt; khung dọc thì nửa trên."""
        w, h = self.w, self.h
        if h > w:
            return skia.Rect.MakeLTRB(w * 0.07, h * 0.07, w * 0.93, h * 0.42)
        if alone:
            return skia.Rect.MakeLTRB(w * 0.2, h * 0.1, w * 0.8, h * 0.72)
        left = w * 0.46 if side > 0 else w * 0.05
        return skia.Rect.MakeXYWH(left, h * 0.1, w * 0.49, h * 0.64)

    def _fitted(self, card: dict[str, Any], box: Any) -> Any:
        """Khung ôm vừa nội dung, không để trống nửa bảng."""
        if card["kind"] == "image":
            return box
        rows = 2.6 if card["kind"] == "number" else len(card["items"])
        tall = (150 + rows * _ROW + (70 if card["kind"] == "versus" else 0)) * self.unit
        tall = min(box.height(), tall)
        return skia.Rect.MakeXYWH(box.left(), box.centerY() - tall / 2, box.width(), tall)

    def draw(self, c: Any, card: dict[str, Any], t: float, side: float, alone: bool) -> None:
        box = self._fitted(card, self.area(side, alone))
        k = ease_out((t - card["start"] + 0.05) / 0.35)
        c.save()
        c.translate((1 - k) * 60 * self.unit * (side or 1), 0)
        layer = skia.Paint(Alphaf=clamp(k))
        c.saveLayer(None, layer)
        pad, radius = 44 * self.unit, 30 * self.unit
        shadow = skia.ImageFilters.DropShadow(0, 10, 18, 18, 0x66000000)
        c.drawRoundRect(
            box, radius, radius, skia.Paint(Color=_GLASS, AntiAlias=True, ImageFilter=shadow)
        )
        inner = box.makeInset(pad, pad * 0.85)
        if card["title"]:
            top = self._text(c, card["title"], inner.left(), inner.top(), inner.width(), 44, _INK)
            rule = skia.Rect.MakeXYWH(inner.left(), top + 8 * self.unit, 90 * self.unit, 5)
            c.drawRect(rule, skia.Paint(Color=_LEFT, AntiAlias=True))
            inner = skia.Rect.MakeLTRB(
                inner.left(), top + 34 * self.unit, inner.right(), inner.bottom()
            )
        painter = {
            "points": self._points, "steps": self._steps, "bars": self._bars,
            "number": self._number, "versus": self._versus, "image": self._image,
        }[card["kind"]]  # fmt: skip
        painter(c, card, inner, t)
        c.restore()
        c.restore()

    def _text(
        self, c: Any, text: str, x: float, y: float, width: float, size: float, color: int,
        middle: bool = False, lines: int = 2,
    ) -> float:  # fmt: skip
        """Viết chữ vừa bề ngang, tự nhỏ lại nếu quá số dòng; trả đáy của khối chữ."""
        size *= self.unit
        while True:
            font = self.type.get(size, self.language)
            rows = lay_out(self._pieces(text), font, width)
            widest = max(r[-1][1] + font.measureText(r[-1][0]["w"]) for r in rows)
            if (len(rows) <= lines and widest <= width) or size < 16 * self.unit:
                break
            size *= 0.92
        ink = skia.Paint(Color=color, AntiAlias=True)
        for r, row in enumerate(rows):
            total = row[-1][1] + font.measureText(row[-1][0]["w"])
            left = x + (width - total) / 2 if middle else x
            for word, dx in row:
                c.drawString(word["w"], left + dx, y + size * (0.95 + 1.22 * r), font, ink)
        return float(y + size * (1.2 + 1.22 * (len(rows) - 1)))

    def _pieces(self, text: str) -> list[dict[str, Any]]:
        from providers.local_toon.lipsync import tokens  # noqa: PLC0415

        return tokens(text, self.language) or [{"w": " "}]

    def _shown(self, card: dict[str, Any], i: int, t: float) -> float:
        return clamp(ease_out((t - card["marks"][i]) / 0.4))

    def _rows(self, card: dict[str, Any], box: Any, t: float) -> list[tuple[Any, Any, float]]:
        """(mục, ô, độ hiện) chia đều bề cao."""
        count = max(1, len(card["items"]))
        tall = min(box.height() / count, 1.2 * _ROW * self.unit)
        gap = max(0.0, (box.height() - tall * count) / 2)
        out = []
        for i, item in enumerate(card["items"]):
            row = skia.Rect.MakeXYWH(box.left(), box.top() + gap + tall * i, box.width(), tall)
            out.append((item, row, self._shown(card, i, t)))
        return out

    # --- từng loại --------------------------------------------------------------------------
    def _points(self, c: Any, card: dict[str, Any], box: Any, t: float) -> None:
        for item, row, k in self._rows(card, box, t):
            if k <= 0:
                continue
            c.saveLayerAlpha(None, int(255 * k))
            dot = 11 * self.unit
            y = row.top() + 27 * self.unit
            c.drawCircle(row.left() + dot, y, dot, skia.Paint(Color=_LEFT, AntiAlias=True))
            x = row.left() + 44 * self.unit + (1 - k) * 24 * self.unit
            self._entry(c, item, x, row, row.width() - 50 * self.unit)
            c.restore()

    def _entry(self, c: Any, item: dict[str, Any], x: float, row: Any, width: float) -> None:
        """Ý chính, và dòng phụ nhỏ hơn ở dưới nếu có."""
        more = " ".join(v for v in (item["value"], item["text"]) if v)
        y = self._text(c, item["label"], x, row.top(), width, 43, _INK, lines=1 if more else 2)
        if more:
            self._text(c, more, x, y, width, 34, _DIM, lines=1)

    def _steps(self, c: Any, card: dict[str, Any], box: Any, t: float) -> None:
        r = 30 * self.unit
        rows = self._rows(card, box, t)
        for i, (item, row, k) in enumerate(rows):
            if k <= 0:
                continue
            c.saveLayerAlpha(None, int(255 * k))
            x, y = row.left() + r, row.top() + r
            if i + 1 < len(rows):
                line = skia.Paint(Color=0x66FFB454, StrokeWidth=5 * self.unit)
                reach = self._shown(card, i + 1, t)
                c.drawLine(x, y + r, x, y + r + (row.height() - 2 * r) * reach, line)
            c.drawCircle(x, y, r, skia.Paint(Color=_LEFT, AntiAlias=True))
            font = self.type.get(34 * self.unit)
            mark = str(i + 1)
            c.drawString(
                mark, x - font.measureText(mark) / 2, y + 12 * self.unit, font,
                skia.Paint(Color=0xFF121829, AntiAlias=True),
            )  # fmt: skip
            wide = row.width() - 2 * r - 24 * self.unit
            self._entry(c, item, x + r + 22 * self.unit, row, wide)
            c.restore()

    def _bars(self, c: Any, card: dict[str, Any], box: Any, t: float) -> None:
        top = max((value_of(x["value"]) for x in card["items"]), default=1.0) or 1.0
        for i, (item, row, k) in enumerate(self._rows(card, box, t)):
            if k <= 0:
                continue
            said = f"{item['value']} {item['text']}".strip()
            font = self.type.get(38 * self.unit, self.language)
            room = row.width() - font.measureText(said) - 20 * self.unit
            y = self._text(c, item["label"], row.left(), row.top(), row.width(), 36, _DIM, lines=1)
            bar = skia.Rect.MakeXYWH(
                row.left(), y + 8 * self.unit, max(6.0, room * value_of(item["value"]) / top * k),
                min(38 * self.unit, row.bottom() - y - 14 * self.unit),
            )  # fmt: skip
            color = _LEFT if i % 2 == 0 else _RIGHT
            c.drawRoundRect(bar, 10, 10, skia.Paint(Color=color, AntiAlias=True))
            ink = skia.Paint(Color=_INK, AntiAlias=True, Alphaf=k)
            c.drawString(
                said, bar.right() + 14 * self.unit, bar.centerY() + 12 * self.unit, font, ink
            )

    def _number(self, c: Any, card: dict[str, Any], box: Any, t: float) -> None:
        item, k = card["items"][0], self._shown(card, 0, t)
        if k <= 0:
            return
        c.save()
        grow = 0.86 + 0.14 * k
        c.translate(box.centerX(), box.centerY())
        c.scale(grow, grow)
        c.translate(-box.centerX(), -box.centerY())
        said = f"{item['value']} {item['text']}".strip()
        y = box.top() + box.height() * 0.16
        y = self._text(c, said, box.left(), y, box.width(), 128, _LEFT, middle=True, lines=1)
        self._text(
            c, item["label"], box.left(), y + 24 * self.unit, box.width(), 40, _INK, middle=True
        )
        c.restore()

    def _versus(self, c: Any, card: dict[str, Any], box: Any, t: float) -> None:
        half = box.width() / 2 - 14 * self.unit
        right = box.centerX() + 14 * self.unit
        a = self._text(c, card["left"], box.left(), box.top(), half, 40, _LEFT, True, 1)
        b = self._text(c, card["right"], right, box.top(), half, 40, _RIGHT, True, 1)
        box = skia.Rect.MakeLTRB(box.left(), max(a, b) + 6 * self.unit, box.right(), box.bottom())
        for item, row, k in self._rows(card, box, t):
            if k <= 0:
                continue
            c.saveLayerAlpha(None, int(255 * k))
            line = skia.Paint(Color=0x33FFFFFF, StrokeWidth=2 * self.unit)
            c.drawLine(row.left(), row.top(), row.right(), row.top(), line)
            y = self._text(
                c, item["label"], row.left(), row.top() + 6 * self.unit, row.width(), 25, _DIM,
                True, 1,
            )  # fmt: skip
            self._text(c, item["text"], row.left(), y, half, 38, _INK, True)
            self._text(c, item["value"], right, y, half, 38, _INK, True)
            c.restore()

    def _image(self, c: Any, card: dict[str, Any], box: Any, t: float) -> None:
        path = str(card.get("image") or "")
        if path not in self.pictures:
            self.pictures[path] = (
                to_skia(load_rgb(Path(path), 1400)) if Path(path).is_file() else None
            )
        picture = self.pictures[path]
        if picture is None:
            return
        slow = 1 + 0.04 * clamp((t - card["start"]) / max(0.1, card["end"] - card["start"]))
        scale = min(box.width() / picture.width(), box.height() / picture.height())
        w, h = picture.width() * scale, picture.height() * scale
        frame = skia.Rect.MakeXYWH(box.centerX() - w / 2, box.centerY() - h / 2, w, h)
        c.save()
        c.clipRRect(skia.RRect.MakeRectXY(frame, 18 * self.unit, 18 * self.unit), True)
        grown = skia.Rect.MakeXYWH(
            box.centerX() - w * slow / 2, box.centerY() - h * slow / 2, w * slow, h * slow
        )
        c.drawImageRect(picture, grown, _SMOOTH)
        c.restore()
