# ruff: noqa: PLR2004, PLR0917
"""Vẽ từng khung hình của một bài học. `Film` là khung dọc; khung ngang ở `wide.py` (ADR-0069)."""

from __future__ import annotations

import math
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import skia

from providers.local_lesson import cast, timeline
from providers.local_lesson.acting import RATE, perform
from providers.local_lesson.props import (
    CORAL,
    CREAM,
    GREEN,
    INK,
    TEAL,
    YELLOW,
    fill,
    path,
    stroke,
    thing,
)
from providers.local_lesson.puppet import Puppet
from providers.local_studio.gfx import (
    clamp,
    ease_back,
    ease_in_out,
    ease_out,
    load_rgb,
    to_skia,
)
from providers.local_toon.captions import Type

RED, GREY = 0xFFFF4A3D, 0xFF7A6E80
_COLD = (0.42, 0.45, 0.13, 0, -0.05, 0.30, 0.56, 0.14, 0, -0.03, 0.30, 0.45, 0.33, 0, 0.05, 0, 0, 0,
         1, 0)  # fmt: skip
_HOT_RAYS = (0xFFFFD447, 0xFFFFF7EA, 0xFFFFB02E, 0xFFFF6B57)
_DARK_RAYS = (0xFF2B2140, 0xFF5A3FA0, 0xFF3C2C6B, 0xFF8E6BFF)
_TEAL_RAYS = (0xFF1FA6A2, 0xFF2BB9B4, 0xFF178D89)
_GOLD_RAYS = (0xFFFFD447, 0xFFFFE07A, 0xFFFFC23A)
_CORAL_RAYS = (0xFFFF6B57, 0xFFFF8A73, 0xFFF2503F)


def differing(sentence: str, model: str) -> str:
    """Phần đầu câu khác với câu mẫu: chính là từ người xem phải tự nói."""
    same = 0
    while same < min(len(sentence), len(model)) and sentence[-1 - same] == model[-1 - same]:
        same += 1
    return sentence[: len(sentence) - same]


class Film:
    W, H = 1080, 1920
    MIDDLE, ROOM = 540, 960  # giữa và bề rộng dành cho câu tiếng Nhật
    REACH = 980  # chữ lớn rộng tối đa
    GLOW = (540.0, 800.0)  # tâm vòng lấp lánh

    def __init__(self, job: dict[str, Any], surface: Any) -> None:
        self.lesson, self.plan = job["lesson"], job["plan"]
        self.at, self.lines = self.plan["at"], self.plan["lines"]
        self.seconds = float(self.plan["seconds"])
        self.order = timeline.segments(self.plan)
        self.type = Type()
        self.c: Any = None
        context = surface._gr if surface.gpu else None
        self.key = self.lesson["cast"]
        self.puppets = {who: Puppet(self.key[who], context) for who in ("you", "other")}
        self._photos: dict[tuple[str, float], Any] = {}
        self._prepare()

    def _prepare(self) -> None:
        """Diễn xuất của từng người, tính sẵn một lần."""
        at, lines = self.at, self.lines
        moods = timeline.beats(self.plan)
        greet = [(at["reply"], at["swap"]), (at["why"], at["fix"]), (at["turn"], at["reveal"])]
        stare = [(at["freeze"], lines["huh"]["start"] - 0.12)]
        self.acts = {
            who: perform(
                moods[who], [x for x in lines.values() if x["who"] == who], self.seconds,
                seed=seed, waving=greet if who == "other" else [],
                frozen=stare if who == "other" else [],
            )
            for who, seed in (("you", 3), ("other", 8))
        }  # fmt: skip
        self.mask = differing(self.lesson["turn"]["ja"], self.lesson["right"]["ja"])

    def _scene(self, name: str) -> Any:
        return self._practice if name in ("swap", "turn") else getattr(self, f"_{name}")

    # --- nét cơ bản -------------------------------------------------------------------------
    def font(self, size: float, language: str = "vi", weight: str = "ExtraBold") -> Any:
        return self.type.get(size, language, weight=weight if language == "vi" else "Bold")

    def text(
        self, words: str, x: float, y: float, font: Any, color: int = INK, edge: float = 0
    ) -> None:
        left = x - font.measureText(words) / 2
        if edge:
            self.c.drawString(words, left, y, font, stroke(edge))
        self.c.drawString(words, left, y, font, fill(color))

    def fitted(self, words: str, size: float, room: float, language: str = "vi") -> Any:
        font = self.font(size, language)
        wide = font.measureText(words)
        return font if wide <= room else self.font(size * room / wide, language)

    def card(
        self, x: float, y: float, w: float, h: float, color: int = CREAM, r: float = 44
    ) -> None:
        box = skia.Rect.MakeXYWH(x, y, w, h)
        self.c.drawRoundRect(box.makeOffset(10, 14), r, r, fill(INK))
        self.c.drawRoundRect(box, r, r, fill(color))
        self.c.drawRoundRect(box, r, r, stroke(6))

    @contextmanager
    def pop(self, x: float, y: float, t: float, turn: float = 0) -> Iterator[None]:
        k = ease_back(clamp(t / 0.38))
        self.c.save()
        self.c.translate(x, y)
        self.c.rotate(turn * (1 - k))
        self.c.scale(max(0.001, k), max(0.001, k))
        self.c.translate(-x, -y)
        try:
            yield
        finally:
            self.c.restore()

    def slam(
        self, words: str, x: float, y: float, size: float, u: float, color: int = CREAM,
        turn: float = 0, edge: float = 30,
    ) -> None:  # fmt: skip
        """Chữ đập vào màn hình rồi rung nhẹ."""
        if u < 0:
            return
        k = 1 + 1.6 * (1 - ease_out(clamp(u / 0.13)))
        rattle = (1 - clamp((u - 0.1) / 0.25)) * 9 if u > 0.1 else 0
        font = self.fitted(words, size, self.REACH)
        self.c.save()
        self.c.translate(x + rattle * math.sin(u * 90), y + rattle * math.cos(u * 77))
        self.c.rotate(turn)
        self.c.scale(k, k)
        self.text(words, 8, 12, font, INK, edge)
        self.text(words, 0, 0, font, color, edge)
        self.c.restore()

    def rays(
        self, t: float, colors: tuple[int, ...], at: tuple[float, float], hole: float, n: int = 70
    ) -> None:
        self.c.drawPaint(fill(colors[0]))
        rng = np.random.default_rng(int(t * 12))
        for i in range(n):
            a = 2 * math.pi * (i + rng.random() * 0.8) / n
            w, r = rng.uniform(0.008, 0.035), hole * rng.uniform(0.85, 1.25)
            ray = path(
                ("M", at[0] + math.cos(a) * r, at[1] + math.sin(a) * r * 1.25),
                ("L", at[0] + math.cos(a - w) * 2400, at[1] + math.sin(a - w) * 2400),
                ("L", at[0] + math.cos(a + w) * 2400, at[1] + math.sin(a + w) * 2400),
            )
            self.c.drawPath(ray, fill(colors[1 + i % (len(colors) - 1)]))

    def _photo(self, who: str, blur: float) -> Any:
        """Tranh nền đã làm nhòe sẵn một lần, không nhòe lại ở mỗi khung."""
        if (who, blur) not in self._photos:
            source = (self.lesson.get("places") or {}).get(who) or ""
            made = skia.Surface(self.W, self.H)
            c = made.getCanvas()
            if source and Path(source).is_file():
                image = to_skia(load_rgb(Path(source), 1700))
                s = max(self.W / image.width(), self.H / image.height())
                w, h = image.width() * s, image.height() * s
                paint = skia.Paint()
                paint.setImageFilter(skia.ImageFilters.Blur(blur, blur, skia.TileMode.kClamp))
                box = skia.Rect.MakeXYWH((self.W - w) / 2, (self.H - h) / 2, w, h)
                c.drawImageRect(image, box, skia.SamplingOptions(skia.FilterMode.kLinear), paint)
            else:  # chưa có tranh: nền màu dịu, video vẫn ra
                top, low = (0xFF8FD3C8, 0xFF3F8F88) if who == "other" else (0xFFFFD9A8, 0xFFC98A5A)
                shade = skia.GradientShader.MakeLinear(
                    [skia.Point(0, 0), skia.Point(0, self.H)], [top, low]
                )
                c.drawPaint(skia.Paint(Shader=shade))
            self._photos[(who, blur)] = made.makeImageSnapshot()
        return self._photos[(who, blur)]

    def place(self, who: str, zoom: float, blur: float, dark: float, t: float) -> None:
        w, h = self.W * zoom, self.H * zoom
        box = skia.Rect.MakeXYWH((self.W - w) / 2, (self.H - h) / 2, w, h)
        self.c.drawImageRect(
            self._photo(who, blur), box, skia.SamplingOptions(skia.FilterMode.kLinear)
        )
        if dark:
            self.c.drawPaint(fill(0xFF1A1424, dark))
        for i in range(18):  # bụi nắng
            d = 0.4 + 0.6 * ((i * 37) % 23) / 23
            x, y = (
                ((i * 0.618 + t * 0.014 * d) % 1) * self.W,
                ((i * 0.377 - t * 0.022 * d) % 1) * self.H,
            )
            glow = fill(0xFFFFF3D6, (0.12 + 0.12 * math.sin(t * 1.3 + i) ** 2) * d)
            glow.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 4))
            self.c.drawCircle(x, y, 4 + 7 * d, glow)

    def person(
        self, who: str, t: float, x: float, y: float, size: float, side: str = "",
        **extra: Any,
    ) -> None:  # fmt: skip
        """Đặt giữa khuôn mặt ở (x, y). Đứng lệch bên nào thì mép tranh bị cắt cụt quay ra ngoài."""
        act = self.acts[who]
        pose = {**act[min(len(act) - 1, round(t * RATE))], **extra}
        spec = cast.SPEC[self.key[who]]
        flip = bool(side) and spec["cut"] not in ("", side)
        self.c.save()
        self.c.translate(x, y)
        self.c.scale(-size if flip else size, size)
        self.c.translate(-spec["head"][0], -spec["face_y"])
        self.puppets[who].draw(self.c, pose)
        self.c.restore()

    def sentence(
        self, line: dict[str, Any], t: float, y: float, size: float, mask: str = "",
        shown: bool = False,
    ) -> None:  # fmt: skip
        """Câu Nhật: furigana trên, romaji dưới, từ đang nói sáng. `mask`: phần đầu câu bị che."""
        words = []
        for word in (w for chunk in line["chunks"] for w in chunk):
            parts = [(b.strip("。、"), over) for b, over in word["parts"] if b.strip("。、")]
            if parts:
                words.append({**word, "parts": parts, "text": "".join(b for b, _ in parts)})
        covered, blank = 0, 0
        while blank < len(words) and covered < len(mask):
            covered += len(words[blank]["text"])
            blank += 1
        gap = 0.2

        def widths(at: float) -> list[float]:
            big, low = self.font(at, "ja"), self.font(at * 0.34, "vi", "Bold")
            return [
                max(big.measureText(w["text"]), low.measureText(w.get("low") or "")) + at * gap
                for w in words
            ]

        room = widths(size)
        if sum(room) > self.ROOM:
            size *= self.ROOM / sum(room)
            room = widths(size)
        big, small = self.font(size, "ja"), self.font(size * 0.36, "ja")
        low = self.font(size * 0.34, "vi", "Bold")
        x, inner = self.MIDDLE - sum(room) / 2, t - line["start"]
        for i, (word, wide) in enumerate(zip(words, room, strict=True)):
            on = word["start"] <= inner < word["end"]
            middle = x + wide / 2
            box = skia.Rect.MakeXYWH(x + 3, y - size * 0.86, wide - 6, size * 1.12)
            x += wide
            if i < blank and not shown:
                self.c.drawRoundRect(box, 16, 16, fill(YELLOW))
                self.text("?", middle, y - size * 0.02, self.font(size * 0.95))
                continue
            if on or i < blank:
                self.c.drawRoundRect(box, 16, 16, fill(YELLOW))
            lift = 8 * math.sin(math.pi * clamp((inner - word["start"]) / 0.25)) if on else 0
            left = middle - big.measureText(word["text"]) / 2
            for base, over in word["parts"]:
                part = big.measureText(base)
                self.c.drawString(base, left, y - lift, big, fill(INK))
                if over:
                    self.text(over, left + part / 2, y - size * 0.98, small, CORAL)
                left += part
            self.text(word.get("low") or "", middle, y + size * 0.62, low, GREY)

    def bubble(
        self, box: tuple[float, float, float, float], ja: str, vi: str, tail: float,
        color: int, size: float = 62,
    ) -> None:  # fmt: skip
        x, y, w, h = box
        self.card(x, y, w, h)
        points = [(tail - 32, y + h - 4), (tail + 8, y + h + 56), (tail + 40, y + h - 4)]
        self.c.drawPath(path(("M", *points[0]), ("L", *points[1]), ("L", *points[2])), fill(CREAM))
        edge = skia.Path()
        edge.moveTo(points[0][0], y + h)
        edge.lineTo(*points[1])
        edge.lineTo(points[2][0], y + h)
        self.c.drawPath(edge, stroke(6))
        self.text(ja, x + w / 2, y + h * 0.47, self.fitted(ja, size, w - 60, "ja"))
        self.text(vi, x + w / 2, y + h * 0.82, self.fitted(vi, 46, w - 50), color)

    def _drop(self, x: float, y: float, size: float, t: float) -> None:
        v = t % 1.1 / 1.1
        shape = path(("M", 0, -1), ("C", 0.15, -0.4, 0.6, 0, 0.6, 0.45),
                     ("C", 0.6, 1.15, -0.6, 1.15, -0.6, 0.45),
                     ("C", -0.6, 0, -0.15, -0.4, 0, -1))  # fmt: skip
        self.c.save()
        self.c.translate(x, y + v * 70)
        self.c.scale(size, size)
        self.c.drawPath(shape, fill(0xFF8FD6FF, 1 - v * v))
        self.c.drawPath(shape, stroke(0.14, INK, 1 - v * v))
        self.c.restore()

    def _ring(self, x: float, y: float, r: float, left: float) -> None:
        self.c.drawCircle(x, y, r, fill(INK))
        box = skia.Rect.MakeLTRB(x - r + 16, y - r + 16, x + r - 16, y + r - 16)
        share = clamp(left / timeline.ANSWER_SECONDS)
        self.c.drawArc(box, -90, 360 * share, False, stroke(18, YELLOW))
        n = max(1, math.ceil(left))
        k = 1 + 0.25 * (1 - clamp((n - left) / 0.25))
        self.c.save()
        self.c.translate(x, y)
        self.c.scale(k, k)
        self.text(str(n), 0, 42, self.font(120), CREAM)
        self.c.restore()

    def _confetti(self, x: float, y: float, t: float) -> None:
        if not 0 <= t <= 1.3:
            return
        rng = np.random.default_rng(5)
        for i in range(46):
            a, v = rng.uniform(0, 6.28), rng.uniform(300, 1100)
            self.c.save()
            self.c.translate(
                x + math.cos(a) * v * t, y + math.sin(a) * v * t - 260 * t + 900 * t * t
            )
            self.c.rotate(t * rng.uniform(-500, 500))
            color = (CORAL, YELLOW, GREEN, TEAL, CREAM)[i % 5]
            self.c.drawRect(skia.Rect.MakeWH(20, 12), fill(color, 1 - t / 1.3))
            self.c.restore()

    def _sparkles(self, t: float) -> None:
        for i in range(7):
            v, a = (t * 0.7 + i * 0.143) % 1, i * 2.4
            s = 22 * (1 - v) + 6
            star = path(("M", 0, -2 * s), ("Q", s * 0.3, -s * 0.3, 2 * s, 0),
                        ("Q", s * 0.3, s * 0.3, 0, 2 * s), ("Q", -s * 0.3, s * 0.3, -2 * s, 0),
                        ("Q", -s * 0.3, -s * 0.3, 0, -2 * s))  # fmt: skip
            self.c.save()
            self.c.translate(
                self.GLOW[0] + math.cos(a) * (455 + 90 * v),
                self.GLOW[1] + math.sin(a) * (500 + 130 * v),
            )
            self.c.rotate(t * 90 + i * 40)
            self.c.drawPath(star, fill(YELLOW, (1 - v) * 0.95))
            self.c.restore()

    # --- các cảnh ---------------------------------------------------------------------------
    def _hook(self, t: float, u: float) -> None:
        self.rays(t, _HOT_RAYS, (540, 980), 430)
        zoom = 1.62 + 0.3 * (1 - ease_out(clamp(u / 0.35))) + 0.05 * u
        loud = {"open": 0.85} if t < 0.16 else {}  # khung đầu tiên đã phải là người đang hét
        self.person("you", t, 545, 1000, zoom, **loud)
        first, second = self.lesson["hook"]
        self.slam(first, 540, 215, 134, u + 1, CREAM, -3)
        self.slam(second, 540, 408, 150, u + 1, RED, -3, 32)
        self.card(40, 1385, 1000, 320)
        self.sentence(self.lines["wrong"], t, 1545, 96)
        mean = f"“{self.lesson['wrong']['vi']}”"
        self.text(mean, 540, 1672, self.fitted(mean, 52, 920))

    def _freeze(self, t: float, u: float) -> None:
        cold = skia.Paint(ColorFilter=skia.ColorFilters.Matrix(list(_COLD)))
        self.c.saveLayer(None, cold)
        self.place("other", 1.25 + 0.04 * u, 9, 0.18, t)
        self.person("other", t, 540, 980, 1.42 + 0.12 * u)
        self.c.restore()
        for i in range(26):
            x, h = 40 + i * 40, 330 + 170 * ((i * 37) % 11) / 11
            shade = skia.GradientShader.MakeLinear(
                [skia.Point(x, 0), skia.Point(x, h)], [0xDD1D2340, 0x001D2340]
            )
            paint = skia.Paint(AntiAlias=True, StrokeWidth=5, Shader=shade)
            self.c.drawLine(x, 0, x, h * clamp(u / 0.25), paint)
        for i in range(3):
            with self.pop(430 + i * 110, 300, u - 0.08 - 0.13 * i):
                self.c.drawCircle(430 + i * 110, 300, 25, fill(INK))
                self.c.drawCircle(430 + i * 110, 300, 17, fill(CREAM))
        huh = self.lesson["huh"]
        with self.pop(540, 1540, t - self.lines["huh"]["start"] + 0.06):
            self.card(200, 1400, 680, 270)
            self.text(huh["ja"], 540, 1530, self.fitted(huh["ja"], 120, 620, "ja"))
            self.text(huh["vi"], 540, 1630, self.fitted(huh["vi"], 50, 620), GREY)

    def _shock(self, t: float, u: float) -> None:
        self.rays(t, _DARK_RAYS, (540, 1050), 470)
        self.person("you", t, 540, 1090, 1.45 - 0.06 * ease_out(clamp(u / 0.3)))
        self._drop(900, 820, 46, t)
        self._drop(190, 900, 38, t + 0.5)
        self.slam("SAI Ở ĐÂU?", 540, 390, 190, u - 0.02, YELLOW, -5, 36)

    def _why(self, t: float, u: float) -> None:
        blame, half = t >= self.at["blame"], self.H / 2
        for i, who in enumerate(("other", "you")):
            active = blame == (i == 1)
            top = i * half
            self.c.save()
            window = skia.Rect.MakeLTRB(-60, top - 60 * (1 - i), self.W + 60, top + half + 60 * i)
            self.c.clipRect(window)
            self.c.translate((1 - ease_out(clamp(u / 0.3))) * (700 if i else -700), 0)
            self.c.save()
            self.c.translate(0, top - half / 2)
            self.place(who, 1.2, 8, 0.05, t)
            self.c.restore()
            brag = i == 1 and active and t < self.at["blame"] + 1.45
            show = (
                {"open": 0.55 + 0.4 * abs(math.sin(t * 11)), "lid": "happy", "mouth": ""}
                if brag
                else {}
            )
            side = "right" if i else "left"
            size = 1.0 + 0.05 * active
            self.person(who, t, 790 if i else 300, top + 560, size, side, **show)
            if not active:
                shade = skia.Rect.MakeLTRB(-900, top - 60, self.W + 900, top + half + 60)
                self.c.drawRect(shade, fill(0xFF1A1424, 0.38))
            self.c.restore()
        for grow, color in ((15, INK), (9, CREAM)):
            self.c.drawRect(
                skia.Rect.MakeLTRB(-60, half - grow, self.W + 60, half + grow), fill(color)
            )
        ask, wrong = self.lesson["ask"], self.lesson["wrong"]
        with self.pop(760, 500, u - 0.18):
            self.bubble((500, 250, 550, 230), ask["ja"], ask["vi"], 600, 0xFF1C8A57)
        with self.pop(330, 1230, t - self.at["blame"] - 0.02):
            self.bubble((30, 1210, 600, 230), wrong["ja"], wrong["vi"], 540, 0xFFD9432F)
        with self.pop(330, 1600, t - self.at["blame"] - 1.0, -30):
            self.c.save()
            self.c.translate(290, 1640)
            self.c.rotate(-8)
            self.card(-250, -75, 500, 150, RED)
            verdict = self.lesson["verdict"]
            font = self.fitted(verdict, 92, 450)
            self.text(verdict, 0, font.getSize() * 0.36, font, CREAM)
            self.c.restore()

    def _fix(self, t: float, u: float) -> None:
        self.rays(t * 0.35, _TEAL_RAYS, (540, 960), 300, 46)
        first, second = self.lesson["fix"]["title"]
        self.slam(first, 540, 560, 124, u + 0.05, CREAM)
        self.slam(second, 540, 700, 124, u - 0.3, YELLOW)
        parts = self.lesson["fix"]["parts"]
        big, small = self.font(74, "ja"), self.font(38)
        sizes = [max(big.measureText(p["ja"]) + 60, small.measureText(p["vi"]) + 40) for p in parts]
        shrink = min(1.0, (980 - 24 * (len(parts) - 1)) / sum(sizes))
        x = (self.W - sum(sizes) * shrink - 24 * (len(parts) - 1)) / 2
        for i, (part, size) in enumerate(zip(parts, sizes, strict=True)):
            w = size * shrink
            with self.pop(x + w / 2, 1000, u - 0.3 - 0.2 * i, -12):
                self.card(x, 880, w, 210, YELLOW if part.get("slot") else CREAM)
                word = self.fitted(part["ja"], 74, w - 40, "ja")
                self.text(part["ja"], x + w / 2, 1000, word)
                self.text(part["vi"], x + w / 2, 1062, self.fitted(part["vi"], 38, w - 24), GREY)
            x += w + 24
        for i, name in enumerate(self.lesson["things"]):
            with self.pop(220 + i * 320, 1380, u - 0.85 - 0.12 * i, 20):
                thing(self.c, name, (220 + i * 320, 1380 + 18 * math.sin(t * 6 + i)), 270, t + i)

    def _answer(self, t: float, u: float) -> None:
        self.place("you", 1.2 + 0.012 * u, 9, 0.08, t)
        fast = self.lines["right"]["start"] - 0.1
        slow = t < fast
        grow = 0 if slow else 0.12 * ease_back(clamp((t - fast) / 0.3))
        self.person("you", t, 540, 720, 1.2 + grow)
        with self.pop(540, 1450, u + 0.1):
            self.card(40, 1290, 1000, 400)
            self.sentence(self.lines["slow" if slow else "right"], t, 1480, 100)
            mean = self.lesson["right"]["vi"]
            self.text(mean, 540, 1635, self.fitted(mean, 56, 920))
        with self.pop(870, 1130, u - 0.25, 30):
            thing(self.c, self.lesson["things"][0], (870, 1130), 270, t)
        tag, wide = ("nghe chậm", 290) if slow else ("tốc độ thật", 310)
        with self.pop(200, 1275, t - (self.at["answer"] + 0.1 if slow else fast)):
            self.card(75, 1232, wide, 80, TEAL, 40)
            self.text(tag, 75 + wide / 2, 1286, self.font(40, "vi", "Bold"), CREAM)

    def _reply(self, t: float, u: float) -> None:
        self.place("other", 1.16 + 0.03 * u, 6, 0, t)
        self.person("other", t, 540, 900, 1.42)
        slide = 1300 - 520 * ease_out(clamp((u - 0.15) / 0.55))
        if self.lesson.get("counter"):
            for box, color in (
                ((-60, 1690, self.W + 60, self.H + 60), 0xFF8A5535),
                ((-60, 1644, self.W + 60, 1690), 0xFFC9895A),
                ((-60, 1644, self.W + 60, 1650), INK),
                ((-60, 1690, self.W + 60, 1697), INK),
            ):
                self.c.drawRect(skia.Rect.MakeLTRB(*box), fill(color))
        if self.lesson.get("handed", True):
            thing(self.c, self.lesson["things"][0], (slide, 1500), 400, 0)
        self._sparkles(t)
        reply = self.lesson["reply"]
        with self.pop(540, 300, t - self.lines["reply"]["start"] + 0.1):
            self.bubble((140, 130, 800, 240), reply["ja"], reply["vi"], 560, 0xFF1C8A57, 76)

    def _practice(self, t: float, u: float) -> None:
        turn = t >= self.at["turn"]
        shown = t >= self.at["reveal"]
        asking = turn and not shown
        self.place("other" if asking else "you", 1.25, 13, 0.22, t)
        if shown:
            self.rays(t * 0.5, _GOLD_RAYS, (540, 1200), 420, 50)
        who, side = ("other" if asking else "you"), ("right" if turn else "left")
        self.person(who, t, 740 if turn else 330, 1290, 1.0, side)
        change, lesson = self.at["change"], self.lesson
        if turn:
            since = t - self.at["reveal"] if shown else u
            self.slam("CHUẨN RỒI!" if shown else "ĐẾN LƯỢT BẠN!", 540, 270, 128, since, YELLOW)
            note = lesson["turn"]["done" if shown else "task"]
            self.text(note, 540, 385, self.fitted(note, 68, 980), CREAM, 20)
        else:
            self.slam(lesson["swap"]["title"], 540, 330, 128, u - 0.05, YELLOW)
        swapped = turn or t >= change
        line = self.lines["turn" if turn else "swap" if swapped else "slow"]
        if not swapped:
            line = {**line, "start": 1e6}  # câu cũ nằm yên, không sáng chữ nào
        self.card(40, 460, 1000, 360)
        self.sentence(line, t, 635, 96, self.mask if turn else "", shown)
        mean = lesson["turn" if turn else "swap" if swapped else "right"]["vi"]
        if asking:
            mean = lesson["turn"]["blank"]
        self.text(mean, 540, 780, self.fitted(mean, 50, 920))
        if turn:
            self._your_turn(t, u, shown)
            return
        away = (t - change) / 0.4
        if away < 1:
            x = 830 + 900 * ease_in_out(clamp(away))
            thing(self.c, lesson["things"][0], (x, 1160), 360, t)
        if away > 0:
            with self.pop(830, 1160, t - change - 0.12, 40):
                thing(self.c, lesson["things"][1], (830, 1160), 390, t)

    def _your_turn(self, t: float, u: float, shown: bool) -> None:
        count = self.at["count"]
        with self.pop(265, 1130, u - 0.2, -20):
            thing(self.c, self.lesson["things"][2], (265, 1110), 350, t)
        if count <= t < self.at["reveal"]:
            with self.pop(265, 1480, t - count):
                self._ring(265, 1480, 130, self.at["reveal"] - t)
            self.slam("Nói to lên!", 285, 1690, 66, t - count - 0.1, CREAM, 0, 18)
        if shown:
            self._confetti(540, 650, t - self.at["reveal"])

    def _next(self, t: float, u: float) -> None:
        self.rays(t * 0.6, _CORAL_RAYS, (540, 1150), 480, 56)
        self.person("you", t, 540, 1130, 1.35)
        self._drop(900, 880, 40, t)
        first, second = self.lesson["next"]["title"]
        self.slam(first, 540, 270, 130, u - 0.02, CREAM)
        self.slam(second, 540, 420, 130, u - 0.75, YELLOW)
        with self.pop(540, 1640, u - 1.5):
            self.card(130, 1560, 820, 150, CREAM, 75)
            self.text(
                "Theo dõi, tập sau trả lời",
                540,
                1658,
                self.fitted("Theo dõi, tập sau trả lời", 60, 740),
            )

    def draw(self, canvas: Any, t: float) -> None:
        self.c = canvas
        name, start = [(k, a) for k, a in self.order if a <= t][-1]
        u = t - start
        kick = 1 + 0.06 * (1 - ease_out(clamp(u / 0.25))) if t > 0.1 else 1.0
        quake = 26 * max(0.0, 1 - u / 0.35) ** 2 if name in ("hook", "shock") else 0.0
        canvas.save()
        canvas.translate(
            self.W / 2 + quake * math.sin(u * 95), self.H / 2 + quake * math.cos(u * 83)
        )
        canvas.scale(kick, kick)
        canvas.translate(-self.W / 2, -self.H / 2)
        self._scene(name)(t, u)
        canvas.restore()
        bar = skia.Rect.MakeXYWH(0, self.H - 14, self.W * t / self.seconds, 14)
        canvas.drawRect(bar, fill(CORAL))
