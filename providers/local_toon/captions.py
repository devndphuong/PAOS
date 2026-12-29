# ruff: noqa: PLR0917 — hàm vẽ nhận vị trí, cỡ, màu
"""Phụ đề: đúng từng chữ của tiếng nói, nhiều kiểu, song ngữ, đủ font năm thứ tiếng (ADR-0053)."""

from __future__ import annotations

from typing import Any

import skia

from providers.local_studio.gfx import Fonts, ease_back

_FAMILY = {"BeVietnamPro": "", "Rounded": "Bahnschrift", "Serif": "Cambria"}
_SCRIPT = {"ja": "Yu Gothic UI", "ko": "Malgun Gothic", "zh": "Microsoft YaHei"}
_SIZE = {"small": 0.8, "medium": 1.0, "large": 1.25}
_PLACE = {"bottom": (0.9, 0.8), "lower": (0.76, 0.68), "top": (0.12, 0.13)}  # (ngang, dọc)


class Type:
    """Chọn chữ theo ngôn ngữ: chữ Nhật, Hàn, Trung cần font riêng, không thì ra ô vuông."""

    def __init__(self) -> None:
        self._own = Fonts()
        self._faces: dict[str, Any] = {}

    def get(self, size: float, language: str = "vi", font: str = "", weight: str = "Bold") -> Any:
        family = _SCRIPT.get(language) or _FAMILY.get(font, "")
        if not family:
            return self._own.get(size, weight)
        if family not in self._faces:
            self._faces[family] = skia.Typeface(family, skia.FontStyle.Bold())
        return skia.Font(self._faces[family], size)


def lay_out(
    words: list[dict[str, Any]], font: Any, limit: float, loose: float = 1.0
) -> list[list[tuple[Any, float]]]:
    """Xếp chữ thành ít dòng nhất, các dòng dài gần bằng nhau: [[(từ, x)]]."""
    space = font.measureText(" ") * loose
    wide = [font.measureText(w["w"]) for w in words]
    whole = sum(wide) + space * sum(not w.get("glue") for w in words[1:])
    count = max(1, -(-whole // limit))
    fewest = len(_fill(words, wide, space, limit))
    goal = whole / max(count, fewest)
    while goal < limit:
        rows = _fill(words, wide, space, goal)
        if len(rows) <= fewest:
            return rows
        goal *= 1.04
    return _fill(words, wide, space, limit)


def _fill(
    words: list[dict[str, Any]], wide: list[float], space: float, goal: float
) -> list[list[tuple[Any, float]]]:
    rows: list[list[tuple[Any, float]]] = [[]]
    x = 0.0
    for word, width in zip(words, wide, strict=True):
        lead = 0.0 if not rows[-1] or word.get("glue") else space
        if rows[-1] and x + lead + width > goal:
            rows.append([])
            x = lead = 0.0
        rows[-1].append((word, x + lead))
        x += lead + width
    return rows


class Captions:
    def __init__(self, job: dict[str, Any], tints: dict[str, int]) -> None:
        self.job, self.tints = job, tints
        self.w, self.h = int(job["width"]), int(job["height"])
        self.unit = min(self.w, self.h) / 1080
        self.how = {
            "look": "karaoke", "size": "medium", "place": "bottom", "font": "BeVietnamPro",
            "second": False, **(job.get("captions") or {}),
        }  # fmt: skip
        self.language = str(job.get("language") or "vi")
        self.type = Type()

    def draw(self, c: Any, t: float, low: bool = False) -> None:
        line = next(
            (x for x in self.job["lines"] if x["start"] - 0.05 <= t < x["end"] + 0.12), None
        )
        if line is None or not line["chunks"]:
            return
        chunk = next(
            (x for x in line["chunks"] if t < line["start"] + x[-1]["end"] + 0.06),
            line["chunks"][-1],
        )
        wide = self.w >= self.h
        size = (52 if wide else 66) * self.unit * _SIZE.get(self.how["size"], 1.0)
        font = self.type.get(size, self.language, self.how["font"])
        loose = 1.7 if self.how["look"] == "pop" else 1.0  # chừa chỗ cho từ đang phóng to
        rows = lay_out(chunk, font, self.w * (0.8 if wide else 0.86), loose)
        below = self._second(line, t, size * 0.62) if self.how["second"] else []
        step, small = size * 1.3, size * 0.62 * 1.35
        base = self.h * _PLACE[self.how["place"]][0 if wide else 1]
        if low and not wide:  # bảng minh họa ở trên, mặt người ở giữa: chữ xuống thấp hơn
            base = max(base, self.h * 0.88)
        if self.how["place"] != "top":
            base -= (len(rows) - 1) * step + len(below) * small
        if self.how["look"] == "box":
            self._box(c, rows, font, base, step, below, small)
        for r, row in enumerate(rows):
            total = row[-1][1] + font.measureText(row[-1][0]["w"])
            left = (self.w - total) / 2
            for word, x in row:
                on = t >= line["start"] + word["start"] - 0.02
                since = t - line["start"] - word["start"]
                here = on and since < word["end"] - word["start"] + 0.04
                self._word(c, word["w"], left + x, base + r * step, font, line, on, here, since)
        soft = self.type.get(size * 0.62, str(self.job.get("second_language") or "vi"))
        for i, text in enumerate(below):
            x = (self.w - soft.measureText(text)) / 2
            y = base + (len(rows) - 1) * step + (i + 1) * small + size * 0.12
            self._ink(c, text, x, y, soft, 0xFFE9EEF7, size * 0.13)

    def _second(self, line: dict[str, Any], t: float, size: float) -> list[str]:
        """Dòng tiếng gốc: cả câu nếu vừa hai dòng, dài hơn thì chia đều theo thời gian nói."""
        font = self.type.get(size, "vi")
        words = [{"w": w} for w in str(line["original"]).split()]
        if not words:
            return []
        rows = [" ".join(w["w"] for w, _x in row) for row in lay_out(words, font, self.w * 0.8)]
        pages = -(-len(rows) // 2)
        u = (t - line["start"]) / max(0.1, line["end"] - line["start"])
        page = min(pages - 1, max(0, int(u * pages)))
        return rows[page * 2 : page * 2 + 2]

    def _ink(
        self, c: Any, text: str, x: float, y: float, font: Any, color: int, edge: float
    ) -> None:
        if edge:
            stroke = skia.Paint(
                Color=0xF0141019, AntiAlias=True, Style=skia.Paint.kStroke_Style,
                StrokeWidth=edge, StrokeJoin=skia.Paint.kRound_Join,
            )  # fmt: skip
            c.drawString(text, x, y, font, stroke)
        c.drawString(text, x, y, font, skia.Paint(Color=color, AntiAlias=True))

    def _word(
        self, c: Any, text: str, x: float, y: float, font: Any, line: dict[str, Any],
        on: bool, here: bool, since: float,
    ) -> None:  # fmt: skip
        look, size = self.how["look"], font.getSize()
        tint = self.tints[line["speaker"]]
        edge = 0.0 if look == "box" else size * 0.2
        if look == "pop" and here:
            scale = 1 + 0.1 * ease_back(min(1.0, since / 0.14))
            c.save()
            c.translate(x + font.measureText(text) / 2, y - size * 0.3)
            c.scale(scale, scale)
            c.translate(-(x + font.measureText(text) / 2), -(y - size * 0.3))
            self._ink(c, text, x, y, font, tint, edge)
            c.restore()
            return
        lit = on if look in ("karaoke", "box") else False
        self._ink(c, text, x, y, font, tint if lit else 0xFFFFFFFF, edge)

    def _box(
        self, c: Any, rows: list[Any], font: Any, base: float, step: float, below: list[str],
        small: float,
    ) -> None:  # fmt: skip
        size = font.getSize()
        widths = [row[-1][1] + font.measureText(row[-1][0]["w"]) for row in rows]
        soft = self.type.get(size * 0.62, "vi")
        half = max([*widths, *(soft.measureText(x) for x in below)]) / 2 + size * 0.5
        bottom = base + (len(rows) - 1) * step + len(below) * small + size * 0.42
        box = skia.Rect.MakeLTRB(self.w / 2 - half, base - size * 1.12, self.w / 2 + half, bottom)
        paint = skia.Paint(Color=0xC80F1220, AntiAlias=True)
        c.drawRoundRect(box, size * 0.32, size * 0.32, paint)
