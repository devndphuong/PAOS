# ruff: noqa: PLR2004
"""Bài học khung ngang 1920x1080 cho video thường của YouTube (ADR-0074).

Bố cục riêng, không phải khung dọc đệm hai bên: người nói đứng bên trái, chữ và thẻ câu bên phải.
Thời gian, diễn xuất, màu và cách vẽ từng món dùng chung với khung dọc."""

from __future__ import annotations

import math

import skia

from providers.local_lesson import film
from providers.local_lesson.film import GREY, RED, Film
from providers.local_lesson.props import CREAM, INK, TEAL, YELLOW, fill, thing
from providers.local_studio.gfx import clamp, ease_back, ease_in_out, ease_out

_X = 430  # người đứng: mép tranh bị cắt cụt nằm ngoài khung
_C = 1330  # giữa cột chữ
_LEFT, _WIDE = 800, 1060  # thẻ câu


class Wide(Film):
    W, H = 1920, 1080
    MIDDLE, ROOM = _C, 1010
    REACH = 1030
    GLOW = (_X, 520.0)

    def _hook(self, t: float, u: float) -> None:
        self.rays(t, film._HOT_RAYS, (_X + 40, 560), 400)
        zoom = 1.05 + 0.2 * (1 - ease_out(clamp(u / 0.35))) + 0.035 * u
        loud = {"open": 0.85} if t < 0.16 else {}
        self.person("you", t, _X, 600, zoom, "left", **loud)
        first, second = self.lesson["hook"]
        self.slam(first, _C, 215, 138, u + 1, CREAM, -3)
        self.slam(second, _C, 410, 156, u + 1, RED, -3, 32)
        self.card(_LEFT, 580, _WIDE, 330)
        self.sentence(self.lines["wrong"], t, 748, 104)
        mean = f"“{self.lesson['wrong']['vi']}”"
        self.text(mean, _C, 872, self.fitted(mean, 54, 980))

    def _freeze(self, t: float, u: float) -> None:
        self.c.saveLayer(None, skia.Paint(ColorFilter=skia.ColorFilters.Matrix(list(film._COLD))))
        self.place("other", 1.1 + 0.03 * u, 9, 0.18, t)
        self.person("other", t, _X, 560, 1.08 + 0.08 * u, "left")
        self.c.restore()
        for i in range(47):
            x, h = 40 + i * 40, 170 + 110 * ((i * 37) % 11) / 11
            shade = skia.GradientShader.MakeLinear(
                [skia.Point(x, 0), skia.Point(x, h)], [0xDD1D2340, 0x001D2340]
            )
            paint = skia.Paint(AntiAlias=True, StrokeWidth=5, Shader=shade)
            self.c.drawLine(x, 0, x, h * clamp(u / 0.25), paint)
        for i in range(3):
            with self.pop(_C - 110 + i * 110, 340, u - 0.08 - 0.13 * i):
                self.c.drawCircle(_C - 110 + i * 110, 340, 27, fill(INK))
                self.c.drawCircle(_C - 110 + i * 110, 340, 19, fill(CREAM))
        huh = self.lesson["huh"]
        with self.pop(_C, 590, t - self.lines["huh"]["start"] + 0.06):
            self.card(_C - 380, 440, 760, 300)
            self.text(huh["ja"], _C, 590, self.fitted(huh["ja"], 134, 690, "ja"))
            self.text(huh["vi"], _C, 695, self.fitted(huh["vi"], 54, 690), GREY)

    def _shock(self, t: float, u: float) -> None:
        self.rays(t, film._DARK_RAYS, (_X + 40, 560), 410)
        self.person("you", t, _X, 590, 1.12 - 0.05 * ease_out(clamp(u / 0.3)), "left")
        self._drop(850, 330, 44, t)
        self._drop(95, 420, 36, t + 0.5)
        self.slam("SAI Ở ĐÂU?", _C + 20, 590, 196, u - 0.02, YELLOW, -5, 36)

    def _why(self, t: float, u: float) -> None:
        """Chia đôi trái phải: người hỏi và người đáp nhìn vào giữa."""
        blame, half = t >= self.at["blame"], self.W / 2
        for i, who in enumerate(("other", "you")):
            active = blame == (i == 1)
            left = i * half
            self.c.save()
            self.c.clipRect(
                skia.Rect.MakeLTRB(left - 60 * (1 - i), -60, left + half + 60 * i, self.H + 60)
            )
            self.c.translate(0, (1 - ease_out(clamp(u / 0.3))) * (600 if i else -600))
            self.c.save()
            self.c.translate(left - half / 2, 0)
            self.place(who, 1.06, 8, 0.05, t)
            self.c.restore()
            brag = i == 1 and active and t < self.at["blame"] + 1.45
            show = (
                {"open": 0.55 + 0.4 * abs(math.sin(t * 11)), "lid": "happy", "mouth": ""}
                if brag
                else {}
            )
            size = 0.9 + 0.04 * active
            self.person(who, t, 1560 if i else 340, 640, size, "right" if i else "left", **show)
            if not active:
                shade = skia.Rect.MakeLTRB(left - 60, -900, left + half + 60, self.H + 900)
                self.c.drawRect(shade, fill(0xFF1A1424, 0.38))
            self.c.restore()
        for grow, color in ((15, INK), (9, CREAM)):
            self.c.drawRect(
                skia.Rect.MakeLTRB(half - grow, -60, half + grow, self.H + 60), fill(color)
            )
        ask, wrong = self.lesson["ask"], self.lesson["wrong"]
        with self.pop(690, 200, u - 0.18):
            self.bubble((470, 60, 460, 220), ask["ja"], ask["vi"], 640, 0xFF1C8A57)
        with self.pop(1200, 200, t - self.at["blame"] - 0.02):
            self.bubble((990, 60, 480, 220), wrong["ja"], wrong["vi"], 1270, 0xFFD9432F)
        with self.pop(1210, 930, t - self.at["blame"] - 1.0, -30):
            self.c.save()
            self.c.translate(1230, 940)
            self.c.rotate(-7)
            self.card(-240, -75, 480, 150, RED)
            verdict = self.lesson["verdict"]
            font = self.fitted(verdict, 92, 430)
            self.text(verdict, 0, font.getSize() * 0.36, font, CREAM)
            self.c.restore()

    def _fix(self, t: float, u: float) -> None:
        self.rays(t * 0.35, film._TEAL_RAYS, (960, 540), 300, 46)
        first, second = self.lesson["fix"]["title"]
        self.slam(first, 960, 190, 128, u + 0.05, CREAM)
        self.slam(second, 960, 335, 128, u - 0.3, YELLOW)
        parts, gap = self.lesson["fix"]["parts"], 30
        big, small = self.font(96, "ja"), self.font(46)
        sizes = [max(big.measureText(p["ja"]) + 80, small.measureText(p["vi"]) + 56) for p in parts]
        shrink = min(1.0, (1640 - gap * (len(parts) - 1)) / sum(sizes))
        x = (self.W - sum(sizes) * shrink - gap * (len(parts) - 1)) / 2
        for i, (part, size) in enumerate(zip(parts, sizes, strict=True)):
            w = size * shrink
            with self.pop(x + w / 2, 560, u - 0.3 - 0.2 * i, -12):
                self.card(x, 430, w, 250, YELLOW if part.get("slot") else CREAM)
                word = self.fitted(part["ja"], 96, w - 50, "ja")
                self.text(part["ja"], x + w / 2, 575, word)
                self.text(part["vi"], x + w / 2, 648, self.fitted(part["vi"], 46, w - 30), GREY)
            x += w + gap
        for i, name in enumerate(self.lesson["things"]):
            at = 560 + i * 400
            with self.pop(at, 880, u - 0.85 - 0.12 * i, 20):
                thing(self.c, name, (at, 880 + 14 * math.sin(t * 6 + i)), 270, t + i)

    def _answer(self, t: float, u: float) -> None:
        self.place("you", 1.08 + 0.01 * u, 9, 0.08, t)
        fast = self.lines["right"]["start"] - 0.1
        slow = t < fast
        grow = 0 if slow else 0.09 * ease_back(clamp((t - fast) / 0.3))
        self.person("you", t, _X, 585, 1.04 + grow, "left")
        with self.pop(_C, 620, u + 0.1):
            self.card(_LEFT, 430, _WIDE, 420)
            self.sentence(self.lines["slow" if slow else "right"], t, 635, 110)
            mean = self.lesson["right"]["vi"]
            self.text(mean, _C, 800, self.fitted(mean, 60, 980))
        with self.pop(1650, 240, u - 0.25, 30):
            thing(self.c, self.lesson["things"][0], (1650, 240), 280, t)
        tag, wide = ("nghe chậm", 290) if slow else ("tốc độ thật", 310)
        with self.pop(980, 400, t - (self.at["answer"] + 0.1 if slow else fast)):
            self.card(840, 362, wide, 80, TEAL, 40)
            self.text(tag, 840 + wide / 2, 416, self.font(40, "vi", "Bold"), CREAM)

    def _reply(self, t: float, u: float) -> None:
        self.place("other", 1.05 + 0.02 * u, 6, 0, t)
        self.person("other", t, _X + 20, 560, 1.08, "left")
        slide = 2100 - 760 * ease_out(clamp((u - 0.15) / 0.55))
        if self.lesson.get("counter"):
            for box, color in (
                ((-60, 950, self.W + 60, self.H + 60), 0xFF8A5535),
                ((-60, 904, self.W + 60, 950), 0xFFC9895A),
                ((-60, 904, self.W + 60, 910), INK),
                ((-60, 950, self.W + 60, 957), INK),
            ):
                self.c.drawRect(skia.Rect.MakeLTRB(*box), fill(color))
        if self.lesson.get("handed", True):
            thing(self.c, self.lesson["things"][0], (slide, 760), 400, 0)
        self._sparkles(t)
        reply = self.lesson["reply"]
        with self.pop(1290, 280, t - self.lines["reply"]["start"] + 0.1):
            self.bubble((880, 130, 880, 270), reply["ja"], reply["vi"], 990, 0xFF1C8A57, 84)

    def _practice(self, t: float, u: float) -> None:
        turn, shown = t >= self.at["turn"], t >= self.at["reveal"]
        asking = turn and not shown
        who = "other" if asking else "you"
        self.place(who, 1.08, 13, 0.22, t)
        if shown:
            self.rays(t * 0.5, film._GOLD_RAYS, (_X + 40, 560), 400, 50)
        self.person(who, t, _X - 30, 600, 1.02, "left")
        change, lesson = self.at["change"], self.lesson
        if turn:
            since = t - self.at["reveal"] if shown else u
            self.slam("CHUẨN RỒI!" if shown else "ĐẾN LƯỢT BẠN!", _C, 165, 128, since, YELLOW)
            note = lesson["turn"]["done" if shown else "task"]
            self.text(note, _C, 275, self.fitted(note, 66, 1040), CREAM, 20)
        else:
            self.slam(lesson["swap"]["title"], _C, 220, 132, u - 0.05, YELLOW)
        swapped = turn or t >= change
        line = self.lines["turn" if turn else "swap" if swapped else "slow"]
        if not swapped:
            line = {**line, "start": 1e6}  # câu cũ nằm yên, không sáng chữ nào
        self.card(_LEFT, 325, _WIDE, 370)
        self.sentence(line, t, 505, 104, self.mask if turn else "", shown)
        mean = lesson["turn" if turn else "swap" if swapped else "right"]["vi"]
        if asking:
            mean = lesson["turn"]["blank"]
        self.text(mean, _C, 655, self.fitted(mean, 54, 980))
        if turn:
            self._your_turn(t, u, shown)
            return
        away = (t - change) / 0.4
        if away < 1:
            x = _C + 900 * ease_in_out(clamp(away))
            thing(self.c, lesson["things"][0], (x, 910), 280, t)
        if away > 0:
            with self.pop(_C, 910, t - change - 0.12, 40):
                thing(self.c, lesson["things"][1], (_C, 910), 300, t)

    def _your_turn(self, t: float, u: float, shown: bool) -> None:
        count = self.at["count"]
        at = _C if shown else _C - 250
        with self.pop(at, 910, u - 0.2, -20):
            thing(self.c, self.lesson["things"][2], (at, 910), 280, t)
        if count <= t < self.at["reveal"]:
            with self.pop(_C + 60, 880, t - count):
                self._ring(_C + 60, 880, 118, self.at["reveal"] - t)
            self.slam("Nói to lên!", _C + 350, 902, 64, t - count - 0.1, CREAM, 0, 18)
        if shown:
            self._confetti(_C, 520, t - self.at["reveal"])

    def _next(self, t: float, u: float) -> None:
        self.rays(t * 0.6, film._CORAL_RAYS, (_X + 40, 560), 410, 56)
        self.person("you", t, _X, 600, 1.06, "left")
        self._drop(850, 340, 40, t)
        first, second = self.lesson["next"]["title"]
        self.slam(first, _C, 350, 138, u - 0.02, CREAM)
        self.slam(second, _C, 530, 138, u - 0.75, YELLOW)
        follow = "Theo dõi, tập sau trả lời"
        with self.pop(_C, 760, u - 1.5):
            self.card(_C - 430, 680, 860, 160, CREAM, 80)
            self.text(follow, _C, 783, self.fitted(follow, 64, 780))
