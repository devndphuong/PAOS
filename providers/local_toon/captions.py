# ruff: noqa: PLR0917, RUF001 — hàm vẽ nhận vị trí, cỡ, màu; dấu câu CJK
"""Phụ đề: đúng từng chữ của tiếng nói, nhiều kiểu, song ngữ, đủ font năm thứ tiếng (ADR-0053)."""

from __future__ import annotations

from typing import Any

import skia

from providers.fonts import family as family_of
from providers.local_studio.gfx import Fonts, ease_back

_FAMILY = {"BeVietnamPro": "", "Rounded": "Bahnschrift", "Serif": "Cambria"}
_SCRIPT = {"ja": "Yu Gothic UI", "ko": "Malgun Gothic", "zh": "Microsoft YaHei"}
_SIZE = {"small": 0.8, "medium": 1.0, "large": 1.25}
_PLACE = {"bottom": (0.9, 0.8), "lower": (0.76, 0.68), "top": (0.12, 0.13)}  # (ngang, dọc)


_WEIGHT = {"Regular": 400, "Medium": 500, "SemiBold": 600, "Bold": 700}
_RUBY, _LOW = 0.44, 0.45  # cỡ furigana và romaji so với chữ chính


def _wide(word: dict[str, Any], font: Any) -> float:
    return float(word.get("wide") or font.measureText(word["w"]))


class Type:
    """Chọn chữ theo ngôn ngữ: chữ Nhật, Hàn, Trung cần font riêng, không thì ra ô vuông."""

    def __init__(self) -> None:
        self._own = Fonts()
        self._faces: dict[str, Any] = {}

    def latin(self, size: float, language: str, weight: str) -> Any:
        """Chữ cho dòng cách đọc. Pinyin có dấu ǎ ǐ ǒ ǔ ǚ mà Be Vietnam Pro không có."""
        if language != "zh":
            return self._own.get(size, weight)
        key = f"latin-{weight}"
        if key not in self._faces:
            bold = skia.FontStyle.Bold() if weight == "Bold" else skia.FontStyle.Normal()
            self._faces[key] = skia.Typeface(family_of("Segoe UI"), bold)
        return skia.Font(self._faces[key], size)

    def get(self, size: float, language: str = "vi", font: str = "", weight: str = "Bold") -> Any:
        family = _SCRIPT.get(language) or _FAMILY.get(font, "")
        if (
            not family and weight == "SemiBold"
        ):  # bộ chữ kèm theo không có cỡ này: nét thường dày lên
            thick = self._own.get(size, "Regular")
            thick.setEmbolden(True)
            return thick
        if not family:
            return self._own.get(size, weight)
        key = f"{family}-{weight}"
        if key not in self._faces:
            style = skia.FontStyle(
                _WEIGHT.get(weight, 700), skia.FontStyle.kNormal_Width,
                skia.FontStyle.kUpright_Slant,
            )  # fmt: skip
            self._faces[key] = skia.Typeface(family_of(family), style)
        return skia.Font(self._faces[key], size)


def lay_out(
    words: list[dict[str, Any]], font: Any, limit: float, loose: float = 1.0
) -> list[list[tuple[Any, float]]]:
    """Xếp chữ thành ít dòng nhất, các dòng dài gần bằng nhau: [[(từ, x)]]."""
    space = font.measureText(" ") * loose
    wide = [w.get("wide") or font.measureText(w["w"]) for w in words]
    whole = sum(wide) + space * sum(not w.get("glue") or "wide" in w for w in words[1:])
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
        lead = 0.0 if not rows[-1] or (word.get("glue") and not word.get("wide")) else space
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
            "second": False, "reading": True, **(job.get("captions") or {}),
        }  # fmt: skip
        self.language = str(job.get("language") or "vi")
        self.type = Type()
        self.edge = 1.0  # viền quanh cách đọc; trên nền đen trơn thì không cần
        self.light = "Bold"
        self.hush: tuple[int, int] | None = None  # màu riêng cho (furigana, romaji)
        # điện thoại xem gần nên chữ nhỏ và mảnh hơn vẫn rõ, đỡ che hình
        phone = self.w < self.h
        self.weight = "SemiBold" if phone else "Bold"
        self.rim = 0.15 if phone else 0.2  # bề dày viền chữ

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
        size = (52 if wide else 55) * self.unit * _SIZE.get(self.how["size"], 1.0)
        font = self.type.get(size, self.language, self.how["font"], self.weight)
        loose = 1.7 if self.how["look"] == "pop" else 1.0  # chừa chỗ cho từ đang phóng to
        chunk, above, under = self._readings(chunk, font)
        rows = lay_out(chunk, font, self.w * (0.8 if wide else 0.86), loose)
        below = self._second(line, t, size * 0.62) if self.how["second"] else []
        if self.how.get("english") and line.get("english"):
            below += self._second(line, t, size * 0.62, "english")
        step, small = size * 1.3 + above + under, size * 0.62 * 1.35
        base = self.h * _PLACE[self.how["place"]][0 if wide else 1]
        if low and not wide:  # bảng minh họa ở trên, mặt người ở giữa: chữ xuống thấp hơn
            base = max(base, self.h * 0.88)
        if self.how["place"] != "top":
            base -= (len(rows) - 1) * step + len(below) * small + under
        else:
            base += above
        if self.how["look"] == "box":
            self._box(c, rows, font, (base, step, above, under), below, small)
        for r, row in enumerate(rows):
            total = row[-1][1] + _wide(row[-1][0], font)
            left = (self.w - total) / 2
            for word, x in row:
                on = t >= line["start"] + word["start"] - 0.02
                since = t - line["start"] - word["start"]
                here = on and since < word["end"] - word["start"] + 0.04
                spare = (_wide(word, font) - font.measureText(word["w"])) / 2
                spot = left + x + spare
                self._word(c, word["w"], spot, base + r * step, font, line, on, here, since)
                if "wide" in word:
                    self._sounds(c, word, spot, base + r * step, font, on)
        native = str(self.job.get("second_language") or "vi")
        soft = self.type.get(size * 0.62, native, weight=self.weight)
        for i, text in enumerate(below):
            x = (self.w - soft.measureText(text)) / 2
            y = base + (len(rows) - 1) * step + under + (i + 1) * small + size * 0.12
            self._ink(c, text, x, y, soft, 0xFFE9EEF7, size * self.rim * 0.65)

    def _readings(
        self, chunk: list[dict[str, Any]], font: Any
    ) -> tuple[list[dict[str, Any]], float, float]:
        """(từ kèm bề ngang thật, chỗ chừa ở trên, chỗ chừa ở dưới). Cách đọc dài hơn chữ thì ô của
        từ đó rộng ra, để các từ không đè lên nhau."""
        if not self.how["reading"] or not any(w.get("low") for w in chunk):
            return chunk, 0.0, 0.0
        size = font.getSize()
        low = self.type.latin(size * _LOW, self.language, self.light)
        ruby = self.type.get(size * _RUBY, self.language, weight=self.weight)
        out = []
        for word in chunk:
            tops = sum(
                max(font.measureText(b), ruby.measureText(f)) if f else font.measureText(b)
                for b, f in word["parts"]
            )
            wide = max(font.measureText(word["w"]), low.measureText(word["low"]), tops)
            out.append({**word, "wide": wide})
        tall = size * 0.52 if any(f for w in chunk for _b, f in w["parts"]) else 0.0
        return out, tall, size * 0.5

    def _sounds(
        self, c: Any, word: dict[str, Any], x: float, y: float, font: Any, on: bool
    ) -> None:
        """Furigana ngay trên phần chữ Hán, romaji hay pinyin ở dưới, canh giữa từng từ."""
        size = font.getSize()
        ruby = self.type.get(size * _RUBY, self.language, weight=self.weight)
        at = x
        for base, above in word["parts"]:
            wide = font.measureText(base)
            if above:
                left = at + (wide - ruby.measureText(above)) / 2
                self._ink(
                    c,
                    above,
                    left,
                    y - size * 0.98,
                    ruby,
                    self.hush[0] if self.hush else 0xFFFFFFFF,
                    size * 0.1 * self.edge,
                )
            at += wide
        low = self.type.latin(size * _LOW, self.language, self.light)
        core = font.measureText(word["w"].strip("、。，．！？；：「」『』（）“”,.!?;:…"))
        lead = font.measureText(word["w"][: len(word["w"]) - len(word["w"].lstrip("「『（“"))])
        left = x + lead + (core - low.measureText(word["low"])) / 2
        shade = self.hush[1] if self.hush else 0xFFFFFFFF if on else 0xFFC9D2E3
        self._ink(c, word["low"], left, y + size * 0.52, low, shade, size * 0.1 * self.edge)

    def _second(
        self, line: dict[str, Any], t: float, size: float, key: str = "original"
    ) -> list[str]:
        """Dòng tiếng gốc: cả câu nếu vừa hai dòng, dài hơn thì chia đều theo thời gian nói."""
        font = self.type.get(size, "vi", weight=self.weight)
        words = [{"w": w} for w in str(line[key]).split()]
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
        edge = 0.0 if look == "box" else size * self.rim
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
        self, c: Any, rows: list[Any], font: Any, at: tuple[float, ...], below: list[str],
        small: float,
    ) -> None:  # fmt: skip
        base, step, above, under = at
        size = font.getSize()
        widths = [row[-1][1] + _wide(row[-1][0], font) for row in rows]
        soft = self.type.get(size * 0.62, "vi", weight=self.weight)
        half = max([*widths, *(soft.measureText(x) for x in below)]) / 2 + size * 0.5
        bottom = base + (len(rows) - 1) * step + under + len(below) * small + size * 0.42
        box = skia.Rect.MakeLTRB(
            self.w / 2 - half, base - above - size * 1.12, self.w / 2 + half, bottom
        )
        paint = skia.Paint(Color=0xC80F1220, AntiAlias=True)
        c.drawRoundRect(box, size * 0.32, size * 0.32, paint)
