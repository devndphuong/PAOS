# ruff: noqa: PLR2004, PLR0917
"""Vẽ một cảnh của định dạng chung, khung dọc hoặc ngang (ADR-0071).

Mỗi cảnh tự đủ dữ liệu nên dựng lại được riêng. `kind` là cách bày cảnh, định dạng chọn cách nào cho
từng cảnh; kênh quyết định màu, người dẫn và tranh."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, ClassVar

import skia

from providers.local_lesson.acting import perform
from providers.local_lesson.film import GREY, RED, Film
from providers.local_lesson.props import CREAM, GREEN, INK, fill, stroke
from providers.local_lesson.puppet import Puppet
from providers.local_present.palettes import PALETTES
from providers.local_studio.gfx import clamp, ease_back, ease_out, load_rgb, to_skia
from providers.local_toon.captions import Type

_LINEAR = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
ANSWER_SECONDS = 3.0
_CALM = {"lid": "", "mouth": "", "eye": 1, "blush": 0, "gx": 0, "gy": 0, "shrug": 0, "pitch": 0,
         "smile": 1}  # fmt: skip
_MOODS: dict[str, list[tuple[float, dict[str, Any]]]] = {
    "hook": [(0, {**_CALM, "eye": 1.2, "brow": 1.3, "tilt": -8}), (0.9, {"eye": 1, "tilt": 5})],
    "step": [(0, {**_CALM, "brow": 0.8, "tilt": -5, "yaw": 0.5}), (1.6, {"tilt": 5, "yaw": -0.3})],
    "versus": [(0, {**_CALM, "brow": 0.6, "gy": -1, "tilt": 6}), (1.5, {"gy": 0, "tilt": -5})],
    "false": [(0, {**_CALM, "mouth": "o", "eye": 1.25, "brow": 1.3, "shrug": 1, "tilt": 6}),
              (0.7, {"mouth": "", "eye": 1, "shrug": 0, "brow": -0.3, "tilt": -6})],
    "true": [(0, {**_CALM, "lid": "happy", "blush": 0.7, "tilt": 7}), (0.9, {**_CALM, "tilt": -4})],
    "count": [(0, {**_CALM, "brow": 1, "tilt": -7, "gx": -0.8}), (2.2, {"tilt": 7, "gx": 0.6})],
    "reveal": [(0, {**_CALM, "lid": "happy", "blush": 0.9, "tilt": 7}), (1.3, {**_CALM})],
    "story": [(0, {**_CALM, "tilt": 4, "brow": 0.4}), (1.8, {"tilt": -5, "brow": 0.9})],
    "cta": [(0, {**_CALM, "lid": "happy", "blush": 0.7, "tilt": 6}), (1.1, {**_CALM, "tilt": -5})],
}  # fmt: skip


class Stage(Film):
    """Dùng lại nét vẽ của bài học; chỗ đứng tính theo khung dọc hoặc ngang."""

    def __init__(self, job: dict[str, Any], surface: Any) -> None:
        # KHÔNG gọi Film.__init__: cảnh ở đây độc lập, không có dòng thời gian của cả bài.
        self.scene, self.look = job["scene"], job["look"]
        self.seconds = float(self.scene["seconds"])
        self.w, self.h = surface.out.shape[1], surface.out.shape[0]
        self.tall = self.h > self.w
        self.colors = PALETTES[self.look["palette"]]
        self.type, self.c, self.quiet = Type(), None, False
        self.key: dict[str, str] = {}
        self._cache: dict[tuple[str, str], Any] = {}
        host = self.look.get("host") or ""
        if host:
            context = surface._gr if surface.gpu else None
            self.key = {"host": host}
            self.puppets = {"host": Puppet(host, context)}
            kind = self.scene["kind"]
            self.acts = {
                "host": perform(
                    _MOODS[kind], [self.scene["line"]], self.seconds, seed=3 + self.scene["n"],
                    waving=[(0, 1.4)] if kind in ("cta", "hook") else [], frozen=[],
                )
            }  # fmt: skip

    # --- chỗ đứng ---------------------------------------------------------------------------
    def _zone(self) -> dict[str, tuple[float, ...]]:
        """title (x, y dòng đầu, rộng) · card (x, y, w, h) · host (x, y mặt, cỡ) · talk (x, y)."""
        lone = not self.key
        if self.tall:
            left = self.scene["n"] % 2 == 0
            return {
                "title": (540, 215, 980),
                "card": (70, 480, 940, 1000) if lone else (70, 470, 940, 640),
                "host": (300 if left else 790, 1275, 0.92),
                "talk": (540, 1640),
            }
        return {
            "title": (620 if self.key else 960, 205, 1060 if self.key else 1700),
            "card": (110, 390, 1030, 470) if self.key else (260, 390, 1400, 470),
            "host": (1510, 560, 1.12),
            "talk": (960, 985),
        }

    def _picture(self, name: str, soft: bool = False) -> Any:
        """Tranh của cảnh, hoặc bản nhòe phủ kín khung. Không có tranh thì None."""
        mark = (name, "soft" if soft else "sharp")
        if mark not in self._cache:
            source = str((self.scene.get("pictures") or {}).get(name) or "")
            image = to_skia(load_rgb(Path(source), 1600)) if Path(source).is_file() else None
            if image is not None and soft:
                made = skia.Surface(self.w // 2, self.h // 2)
                paint = skia.Paint(ImageFilter=skia.ImageFilters.Blur(16, 16, skia.TileMode.kClamp))
                self._cover(made.getCanvas(), image, (0, 0, self.w / 2, self.h / 2), 1.05, paint)
                image = made.makeImageSnapshot()
            self._cache[mark] = image
        return self._cache[mark]

    @staticmethod
    def _cover(c: Any, image: Any, box: tuple[float, ...], zoom: float, paint: Any = None,
               drift: tuple[float, float] = (0, 0)) -> None:  # fmt: skip
        """Phủ kín khung mà không méo. `drift` trong -1..1: lia máy trong phần tranh dư ra."""
        x, y, w, h = box
        s = max(w / image.width(), h / image.height()) * zoom
        iw, ih = image.width() * s, image.height() * s
        left = x + (w - iw) / 2 + drift[0] * (iw - w) / 2
        top = y + (h - ih) / 2 + drift[1] * (ih - h) / 2
        c.save()
        c.clipRect(skia.Rect.MakeXYWH(x, y, w, h), True)
        c.drawImageRect(image, skia.Rect.MakeXYWH(left, top, iw, ih), _LINEAR, paint)
        c.restore()

    def _back(self, t: float, name: str, rays: bool, dark: float = 0.28) -> None:
        """Nền luôn có chi tiết và luôn động, nên không bao giờ có khung trống."""
        image = self._picture(name, soft=True)
        if rays or image is None:
            self.rays(t * 0.6, self.colors["rays"], (self.w / 2, self.h * 0.55), 380, 60)
            return
        full = (0.0, 0.0, float(self.w), float(self.h))
        self._cover(self.c, image, full, 1.12 + 0.02 * math.sin(t), None, (math.sin(t * 0.5), 0))
        self.c.drawPaint(fill(0xFF1A1424, dark))
        for i in range(16):
            x = ((i * 0.618 + t * 0.02) % 1) * self.w
            y = ((i * 0.377 - t * 0.035) % 1) * self.h
            self.c.drawCircle(x, y, 5 + i % 5, fill(0xFFFFF3D6, 0.16 + 0.1 * math.sin(t * 2 + i)))

    def _frame(self, name: str, box: tuple[float, ...], t: float, turn: float = 0) -> None:
        """Tranh trong khung nét mực, máy quay lia chậm. Không có tranh thì vẽ tia sáng."""
        x, y, w, h = box
        self.c.save()
        self.c.translate(x + w / 2, y + h / 2)
        self.c.rotate(turn + 0.5 * math.sin(t * 1.3))
        self.c.translate(-x - w / 2, -y - h / 2)
        self.card(x, y, w, h, CREAM, 40)
        inner = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x + 14, y + 14, w - 28, h - 28), 30, 30)
        self.c.save()
        self.c.clipRRect(inner, True)
        image = self._picture(name)
        if image is None:
            self.rays(t, self.colors["rays"], (x + w / 2, y + h / 2), 120, 40)
        else:
            way = 1 if self.scene["n"] % 2 else -1
            push = clamp(t / max(1.0, self.seconds))
            drift = (way * (0.8 - 1.6 * push), 0.35 * math.sin(t * 0.7))
            self._cover(self.c, image, (x, y, w, h), 1.12 + 0.16 * push, None, drift)
        self.c.restore()
        self.c.drawRRect(inner, stroke(4))
        self.c.restore()

    def _host(self, t: float, x: float, y: float, size: float, **extra: Any) -> None:
        if self.key:
            rise = (1 - ease_back(clamp((t + 0.12) / 0.34))) * 420 if self.scene["n"] else 0
            side = "left" if x < self.w / 2 else "right"
            self.person("host", t, x, y + rise, size, side, **extra)

    def _lines(self, words: str, size: float, room: float) -> list[str]:
        """Một dòng nếu vừa, không thì hai dòng cân nhau."""
        font, parts = self.font(size), words.split()
        if font.measureText(words) <= room or len(parts) < 2:
            return [words]
        cuts = [(" ".join(parts[:i]), " ".join(parts[i:])) for i in range(1, len(parts))]
        best = min(cuts, key=lambda p: max(font.measureText(p[0]), font.measureText(p[1])))
        return list(best)

    def _title(self, words: str, u: float, y: float, size: float = 132, tag: str = "") -> None:
        x, _, room = self._zone()["title"]
        size = size if self.tall else size * 0.84
        rows = self._lines(words.upper(), size, room * (1 if self.tall else 1.25))
        widest = max(self.font(size).measureText(r) for r in rows)
        size = min(size, size * room / widest)
        if tag:
            wide = self.font(56).measureText(tag) + 80
            with self.pop(x, y - size * 0.95, u + 0.12, -8):
                self.card(x - wide / 2, y - size - 62, wide, 90, self.colors["tag"], 45)
                self.text(tag, x, y - size + 4, self.font(56), CREAM)
        for i, row in enumerate(rows):
            color = self.colors["pop"] if i == len(rows) - 1 else CREAM
            self.slam(row, x, y + size * (0.28 + 1.06 * i), size, u - 0.1 * i, color, -2, 30)

    def slam(self, words: str, x: float, y: float, size: float, u: float, color: int = CREAM,
             turn: float = 0, edge: float = 30) -> None:  # fmt: skip
        """Như bài học, nhưng không thu chữ theo bề rộng khung dọc."""
        if u < 0:
            return
        k = 1 + 0.22 * (1 - ease_out(clamp(u / 0.13)))
        rattle = (1 - clamp((u - 0.1) / 0.25)) * 8 if u > 0.1 else 0
        font = self.font(size)
        self.c.save()
        self.c.translate(x + rattle * math.sin(u * 90), y + rattle * math.cos(u * 77))
        self.c.rotate(turn)
        self.c.scale(k, k)
        self.text(words, 7, 11, font, INK, edge)
        self.text(words, 0, 0, font, color, edge)
        self.c.restore()

    def _captions(self, t: float) -> None:
        """Lời đọc từng cụm, từ đang nói có nền sáng."""
        line = self.scene["line"]
        inner = t - line["start"]
        chunks = [c for c in line["chunks"] if c]
        if self.quiet or not chunks or inner < chunks[0][0]["start"] - 0.1:
            return
        chunk = [c for c in chunks if c[0]["start"] - 0.06 <= inner] or chunks[:1]
        words, (x, y) = chunk[-1], self._zone()["talk"]
        size, room = (62, 960) if self.tall else (56, 1700)
        gap = size * 0.3
        rows: list[list[dict[str, Any]]] = [[]]
        for word in words:
            wide = sum(self.font(size).measureText(w["w"]) + gap for w in [*rows[-1], word])
            if wide > room and rows[-1]:
                rows.append([])
            rows[-1].append(word)
        font = self.font(size)
        for i, row in enumerate(rows):
            total = sum(font.measureText(w["w"]) + gap for w in row) - gap
            left, base = x - total / 2, y + (i - (len(rows) - 1) / 2) * size * 1.32
            for word in row:
                wide = font.measureText(word["w"])
                on = word["start"] <= inner < word["end"]
                if on:
                    box = skia.Rect.MakeXYWH(left - 12, base - size * 0.92, wide + 24, size * 1.24)
                    self.c.drawRoundRect(box, 16, 16, fill(self.colors["pop"]))
                self.text(word["w"], left + wide / 2, base, font, INK if on else CREAM,
                          0 if on else 20)  # fmt: skip
                left += wide + gap

    def _dots(self, u: float) -> None:
        """Đang ở ý thứ mấy: người xem biết còn bao nhiêu nữa."""
        n, total = self.scene["n"], self.scene["total"]
        x = self._zone()["talk"][0]
        for i in range(1, total + 1):
            on = i <= n
            r = 13 + (7 * ease_back(clamp(u / 0.3)) if i == n else 0)
            at = (x + (i - (total + 1) / 2) * 62, 1795 if self.tall else 1046)
            self.c.drawCircle(*at, r + 5, fill(INK))
            self.c.drawCircle(*at, r, fill(self.colors["pop"] if on else 0xFF9A90A8))

    def _mark(self, x: float, y: float, r: float, good: bool, u: float) -> None:
        with self.pop(x, y, u, -40):
            self.c.drawCircle(x, y, r + 10, fill(INK))
            self.c.drawCircle(x, y, r, fill(GREEN if good else RED))
            sign = skia.Path()
            if good:
                sign.moveTo(x - r * 0.45, y + r * 0.02)
                sign.lineTo(x - r * 0.1, y + r * 0.38)
                sign.lineTo(x + r * 0.5, y - r * 0.35)
            else:
                for a, b in ((-1, 1), (1, -1)):
                    sign.moveTo(x + a * r * 0.4, y - r * 0.4)
                    sign.lineTo(x + b * r * 0.4, y + r * 0.4)
            self.c.drawPath(sign, stroke(r * 0.26, CREAM))

    # --- các cách bày cảnh ------------------------------------------------------------------
    def _hook(self, t: float) -> None:
        """Khung đầu tiên đã đủ người, tranh, chữ; giữa chừng đổi cỡ máy để giữ mắt người xem."""
        z, cut = self._zone(), self.scene["cut"]
        near = t >= cut
        self._back(t, "hook", rays=not near, dark=0.2)
        x, y, w, h = z["card"]
        u = t + 1 if not near else t - cut
        grow = 1 + 0.05 * (1 - ease_out(clamp((t if not near else u) / 0.3)))
        self.c.save()
        self.c.translate(self.w / 2, self.h / 2)
        self.c.scale(grow, grow)
        self.c.translate(-self.w / 2, -self.h / 2)
        if near and self.key:
            hx = 540 if self.tall else 1380
            self._host(t, hx, 1060 if self.tall else 600, 1.42 if self.tall else 1.35)
        elif near and self._picture("hook") is not None:
            full = (0.0, 0.0, float(self.w), float(self.h))
            drift = (math.sin(u * 0.8), 0.0)
            self._cover(self.c, self._picture("hook"), full, 1.15 + 0.03 * u, None, drift)
            self.c.drawPaint(fill(0xFF1A1424, 0.18))
        else:
            self._frame("hook", (x, y, w, h), t, -3)
            loud = {"open": 0.8} if t < 0.14 else {}
            self._host(t, *z["host"], **loud)
        self.c.restore()
        self._title(self.scene["key"], t + 1 if not near else u, z["title"][1], 150)
        self._captions(t)

    def _step(self, t: float) -> None:
        z, name = self._zone(), self.scene["id"]
        self._back(t, name, rays=self.scene["n"] % 2 == 0)
        x, y, w, h = z["card"]
        slide = (1 - ease_back(clamp((t + 0.1) / 0.36))) * 900 * (1 if self.scene["n"] % 2 else -1)
        self._frame(name, (x + slide, y, w, h), t, 1.6 if self.scene["n"] % 2 else -1.6)
        self._host(t, *z["host"])
        self._title(self.scene["key"], t, z["title"][1] + 30, 124, self.scene["tag"])
        self._dots(t)
        self._captions(t)

    def _versus(self, t: float) -> None:
        """Hai lựa chọn cùng trên hình; bên đang nói sáng và lớn hơn. Cảnh cuối sáng cả hai."""
        z, turn = self._zone(), self.scene["n"]
        self._back(t, "p1", rays=True)
        x, y, w, h = z["card"]
        h = h if self.key or not self.tall else h * 0.8
        names = self.scene["keys"][:2]
        for i in (0, 1):
            on = turn in (i + 1, 3)
            half = (w - 30) / 2
            lift = 14 * ease_out(clamp(t / 0.3)) if turn == i + 1 else 0
            box = (x + i * (half + 30) - lift, y - lift, half + 2 * lift, h + 2 * lift)
            self._frame(f"p{i + 1}", box, t + i, (-1.5, 1.5)[i])
            if not on:
                shade = skia.Rect.MakeXYWH(*box)
                self.c.drawRoundRect(shade, 40, 40, fill(0xFF1A1424, 0.55))
            self.card(box[0] + 16, box[1] + 16, box[2] - 32, 84, CREAM, 30)
            label = names[i].upper()
            self.text(label, box[0] + box[2] / 2, box[1] + 76,
                      self.fitted(label, 50, box[2] - 70), INK if on else GREY)  # fmt: skip
        with self.pop(x + w / 2, y + h * 0.42, t + (0.1 if turn > 1 else -0.15), 30):
            self.c.drawCircle(x + w / 2, y + h * 0.42, 66, fill(INK))
            self.c.drawCircle(x + w / 2, y + h * 0.42, 56, fill(self.colors["pop"]))
            self.text("VS", x + w / 2, y + h * 0.42 + 19, self.font(54))
        self._host(t, *z["host"])
        self._title(self.scene["key"], t, z["title"][1] + 30, 118, self.scene["tag"])
        self._dots(t)
        self._captions(t)

    def _verdict(self, t: float, good: bool) -> None:
        z, name = self._zone(), self.scene["id"]
        self._back(t, name, rays=not good)
        x, y, w, h = z["card"]
        self._frame(name, (x, y, w, h), t, 0)
        if not good:
            self.c.drawRoundRect(skia.Rect.MakeXYWH(x, y, w, h), 40, 40, fill(0xFF2A2233, 0.35))
        self._host(t, *z["host"])
        self._mark(x + w - 130, y + 130, 104, good, t - 0.3)
        self._title(self.scene["key"], t, z["title"][1] + 30, 124, self.scene["tag"])
        self._dots(t)
        self._captions(t)

    def _false(self, t: float) -> None:
        self._verdict(t, good=False)

    def _true(self, t: float) -> None:
        self._verdict(t, good=True)

    def _count(self, t: float) -> None:
        """Gợi ý, rồi để người xem tự trả lời trong ba giây."""
        self._step(t)
        left = self.seconds - t
        if left <= ANSWER_SECONDS:
            x, y, w, h = self._zone()["card"]
            with self.pop(x + w / 2, y + h / 2, ANSWER_SECONDS - left):
                self._ring(x + w / 2, y + h / 2, min(w, h) * 0.34, left)

    def _reveal(self, t: float) -> None:
        z, name = self._zone(), self.scene["id"]
        self._back(t, name, rays=True)
        x, y, w, h = z["card"]
        grow = ease_back(clamp((t + 0.08) / 0.3))
        self._frame(name, (x + w / 2 * (1 - grow), y + h / 2 * (1 - grow), w * grow, h * grow), t)
        self._host(t, *z["host"])
        self._title(self.scene["key"], t, z["title"][1] + 30, 138, self.scene["tag"])
        self._confetti(x + w / 2, y + h * 0.4, t)
        self._dots(t)
        self._captions(t)

    def _story(self, t: float) -> None:
        """Tranh phủ kín như phim; người kể đứng trong cảnh."""
        name, image = self.scene["id"], self._picture(self.scene["id"])
        if image is None:
            self._back(t, name, rays=True)
        else:
            push = clamp(t / max(1.0, self.seconds))
            way = 1 if self.scene["n"] % 2 else -1
            full = (0.0, 0.0, float(self.w), float(self.h))
            self._cover(self.c, image, full, 1.1 + 0.14 * push, None, (way * (1 - 2 * push), 0))
        shade = skia.GradientShader.MakeLinear(
            [skia.Point(0, 0), skia.Point(0, self.h)],
            [0xCC1A1424, 0x001A1424, 0x001A1424, 0xDD1A1424],
            [0.0, 0.34, 0.62, 1.0],
        )
        if image is not None:  # chỉ tranh mới cần tối hai đầu cho chữ dễ đọc
            self.c.drawPaint(skia.Paint(Shader=shade))
        z = self._zone()
        x, y, size = z["host"]
        self._host(t, x, y + (90 if self.tall else 60), size * 0.86)
        self._title(self.scene["key"], t, z["title"][1], 116)
        self._captions(t)

    def _cta(self, t: float) -> None:
        """Điều cần nhớ nếu có, không thì tranh mở màn; nút theo dõi luôn hiện từ khung đầu."""
        z, keys = self._zone(), self.scene["keys"]
        self._back(t, "hook", rays=True)
        x, y, w, h = z["card"]
        if keys:
            top, step = (400, 158) if self.tall else (y - 30, 158)
            for i, key in enumerate(keys):
                row = top + i * step
                with self.pop(x + w / 2, row + 62, t + 0.3 - 0.16 * i, -6):
                    self.card(x + 20, row, w - 40, 124, CREAM, 40)
                    self._mark(x + 100, row + 62, 36, True, t + 0.1 - 0.16 * i)
                    self.text(key, x + w / 2 + 50, row + 82, self.fitted(key, 58, w - 260))
        else:
            self._frame("hook", (x, y - (40 if self.tall else 0), w, h), t, -2)
        hx, hy, size = z["host"]
        self._host(t, hx, hy + (50 if self.tall else 0), size)
        self._title(self.scene["key"], t + 1, z["title"][1], 112)
        self._captions(t)

    _KINDS: ClassVar = {
        "hook": _hook, "step": _step, "versus": _versus, "false": _false, "true": _true,
        "count": _count, "reveal": _reveal, "story": _story, "cta": _cta,
    }  # fmt: skip

    def draw(self, canvas: Any, t: float) -> None:
        self.c = canvas
        kick = 1 + 0.05 * (1 - ease_out(clamp(t / 0.22))) if self.scene["n"] else 1.0
        hard = self.scene["kind"] in ("hook", "false", "reveal")
        quake = 24 * max(0.0, 1 - t / 0.35) ** 2 if hard else 0.0
        canvas.save()
        shake = (quake * math.sin(t * 95), quake * math.cos(t * 83))
        canvas.translate(self.w / 2 + shake[0], self.h / 2 + shake[1])
        canvas.scale(kick * 1.03, kick * 1.03)
        canvas.translate(-self.w / 2, -self.h / 2)
        self._KINDS[self.scene["kind"]](self, t)
        canvas.restore()
