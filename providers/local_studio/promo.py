# ruff: noqa: PLR2004, PLR0917 — hằng số bố cục/thời gian đọc dễ hơn khi nằm tại chỗ vẽ
"""Video bán hàng NGẮN từ ảnh sản phẩm (ADR-0046): 11 mẫu x 4 phong cách, cắt đúng nhịp nhạc.

Không AI sinh video: ảnh được tách nền rồi dàn dựng bằng đồ họa, nên sản phẩm giữ đúng như ảnh.
Muốn có người mẫu thì đưa vào ảnh người đang mặc (vd từ `image.tryon`); khi đó MỌI mẫu đều dựng
quanh người mẫu. Người mẫu do máy vẽ được làm cử động (`puppet`), ảnh người thật chỉ lia máy."""

from __future__ import annotations

import json
import math
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import skia

from providers import media_common as mc
from providers.local_studio import audio, cutout, music
from providers.local_studio.gfx import Canvas, Fonts, to_skia, wrap
from providers.local_studio.lookbook import (
    Item,
    Stage,
    cutout_rgba,
    ease,
    load_item,
    load_rgba,
    mix_color,
)
from providers.local_studio.puppet import Puppet

_ROOT = Path(__file__).resolve().parents[2]
_SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
_WORKERS = 3
_SAMPLING = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
_WHITE, _BLACK = 0xFFFFFFFF, 0xFF101014

# mã mẫu -> (số giây, nhạc mặc định)
TEMPLATES: dict[str, tuple[float, str]] = {
    "model": (10, "fashion"),
    "commercial": (10, "luxury"),
    "magic": (10, "cute"),
    "beatsync": (9, "fashion"),
    "transform": (9, "drop"),
    "ootd": (11, "chill"),
    "looks3": (12, "fashion"),
    "showcase": (11, "chill"),
    "pov": (8, "drop"),
    "luxury": (10, "luxury"),
    "beforeafter": (8, "cute"),
    "fan": (10, "fashion"),
}
_NOUNS = {
    "ao": "chiếc áo",
    "quan": "chiếc quần",
    "vay": "chiếc váy",
    "giay": "đôi giày",
    "tui": "chiếc túi",
}
_COLOR_NAMES = (
    (15, "Đỏ"),
    (35, "Cam"),
    (65, "Vàng"),
    (170, "Xanh lá"),
    (255, "Xanh dương"),
    (290, "Tím"),
    (345, "Hồng"),
    (361, "Đỏ"),
)


def paint(color: int, alpha: float = 1.0, **kw: Any) -> Any:
    p = skia.Paint(Color=color, AntiAlias=True, **kw)
    p.setAlphaf(max(0.0, min(1.0, alpha * ((color >> 24) & 255) / 255)))
    return p


def color_name(rgba: Any) -> str:
    """Tên màu chủ đạo của món đồ (màu chiếm diện tích lớn nhất)."""
    pixels = rgba[..., :3][rgba[..., 3] > 200]
    if len(pixels) == 0:
        return "Nhiều màu"
    mid = np.median(pixels, axis=0).astype(np.uint8).reshape(1, 1, 3)
    h, s, v = (int(x) for x in cv2.cvtColor(mid, cv2.COLOR_RGB2HSV)[0, 0])
    if v < 75:
        return "Đen xám" if v > 40 else "Đen"
    if s < 40:
        return "Trắng" if v > 190 else "Xám"
    return next(name for limit, name in _COLOR_NAMES if h * 2 < limit)


def upscaled(rgba: Any, height: int = 1200) -> Any:
    """Phóng ảnh người mẫu cho đỡ mờ khi dựng ở 1080x1920 (Lanczos rồi làm sắc nhẹ)."""
    k = height / rgba.shape[0]
    if k <= 1.0:
        return rgba
    big = cv2.resize(rgba, None, fx=k, fy=k, interpolation=cv2.INTER_LANCZOS4)
    soft = cv2.GaussianBlur(big[..., :3], (0, 0), 1.4)
    big[..., :3] = cv2.addWeighted(big[..., :3], 1.5, soft, -0.5, 0)
    big[..., 3] = cv2.erode(big[..., 3], np.ones((3, 3), np.uint8))  # bỏ viền sáng của phông cũ
    return np.ascontiguousarray(big)


class Assets:
    def __init__(self, job: dict[str, Any]) -> None:
        rng = random.Random(7)  # noqa: S311
        self.items = [load_item(Path(p), rng, []) for p in job["photos"]]
        self.person = load_item(Path(job["person"]), rng, []) if job.get("person") else None
        self.wearing = None  # ảnh người mặc giữ nguyên nền, không tách
        self.studio = 0xFF8A8A8E  # màu nền của ảnh đó
        self.figure = None  # người mẫu đã tách nền (ảnh skia)
        self.puppet = None  # chỉ cho người mẫu máy vẽ
        if job.get("person"):
            raw = load_rgba(Path(job["person"]))
            self.wearing = to_skia(np.ascontiguousarray(raw))
            corner = raw[: max(1, len(raw) // 20), : max(1, raw.shape[1] // 10), :3]
            r, g, b = (int(v) for v in np.median(corner.reshape(-1, 3), axis=0))
            self.studio = skia.ColorSetRGB(r, g, b)
            # thiếu mô hình tách người thì không tách: tách kiểu khác hay mất mặt, mất tay
            if cutout.model_path() is not None:
                rgba, ok = cutout_rgba(raw)
                if ok:
                    rgba = upscaled(rgba)
                    self.figure = to_skia(rgba)
                    self.puppet = Puppet(rgba) if job.get("animate") else None
        image = self.items[0].image
        pixels = image.toarray(colorType=skia.kRGBA_8888_ColorType)
        self.color = color_name(pixels[::4, ::4])


class Promo:
    def __init__(self, job: dict[str, Any], assets: Assets, c: Any, fonts: Fonts) -> None:
        self.job, self.a, self.c, self.fonts = job, assets, c, fonts
        w, h = int(job["width"]), int(job["height"])
        self.scale = min(w, h) / 1080
        self.dw, self.dh = w / self.scale, h / self.scale
        self.dur = float(job["duration"])
        self.template = str(job["template"])
        self.style = str(job.get("style") or "trending")
        self.info: dict[str, str] = job.get("info") or {}
        self.text_on = job.get("mode") != "music"
        self.beats: list[float] = [float(b) for b in job.get("beats") or [0.0, 0.5]]
        self.item = assets.items[0]
        self.stage = Stage(c, self.dw, self.dh, fonts)
        self.noun = _NOUNS.get(str(self.info.get("category")), "món đồ")
        self.rng = random.Random(int(job.get("seed") or 1))  # noqa: S311
        self.accent = self.item.palette[min(1, len(self.item.palette) - 1)] | 0xFF000000
        dark = self.style in ("cinematic",) or self.template in ("luxury", "magic")
        self.ink = _WHITE if dark or self.style == "trending" else _BLACK

    # --- nhịp -------------------------------------------------------------------------------
    def beat_at(self, t: float) -> int:
        return max(0, sum(1 for b in self.beats if b <= t) - 1)

    def pulse(self, t: float, decay: float = 9.0) -> float:
        return math.exp(-(t - self.beats[self.beat_at(t)]) * decay) if t >= self.beats[0] else 0.0

    def drop(self) -> float:
        """Phách gần 42% thời lượng: nơi biến hình."""
        return min(self.beats, key=lambda b: abs(b - self.dur * 0.42))

    # --- nền ---------------------------------------------------------------------------------
    def background(self, t: float, variant: int = 0) -> None:
        base = self.item.palette[variant % len(self.item.palette)] | 0xFF000000
        style = self.style
        if self.template == "luxury":
            self.stage.gradient(0xFF15120E, 0xFF000000)
        elif style == "cinematic" or self.template == "magic":
            self.stage.gradient(mix_color(base, 0xFF0C0C14, 0.68), 0xFF050508)
            self.stage.spotlight(self.dw / 2, self.dh * 0.38, self.dh * 0.48, 0x55FFF0D0)
        elif style == "minimal":
            self.stage.gradient(0xFFFAF8F4, 0xFFECE7DE)
        elif style == "ugc":
            self.stage.gradient(0xFFF3E6D8, 0xFFD9C3AC)
            for i in range(5):
                x = (i * 263 + 90) % int(self.dw)
                self.c.drawCircle(x, self.dh * 0.14 + i * 37, 120, paint(_WHITE, 0.18))
            self.c.drawRect(
                skia.Rect.MakeXYWH(0, self.dh * 0.82, self.dw, self.dh), paint(0xFFB99A7E)
            )
        else:  # trending: khối màu chéo đổi theo nhịp
            vivid = (
                self.item.palette[(variant + self.beat_at(t) // 2) % len(self.item.palette)]
                | 0xFF000000
            )
            self.stage.gradient(mix_color(vivid, _WHITE, 0.08), mix_color(vivid, _BLACK, 0.45))
            path = skia.Path()
            shift = (t * 90) % 300
            path.moveTo(-200 + shift, self.dh)
            path.lineTo(self.dw * 0.55 + shift, 0)
            path.lineTo(self.dw * 0.8 + shift, 0)
            path.lineTo(50 + shift, self.dh)
            path.close()
            self.c.drawPath(path, paint(_WHITE, 0.1))

    def finish(self, t: float) -> None:
        """Hậu kỳ theo phong cách: dải đen điện ảnh, tối góc, chớp theo nhịp."""
        if self.style == "cinematic":
            bar = self.dh * 0.055
            self.c.drawRect(skia.Rect.MakeXYWH(0, 0, self.dw, bar), paint(_BLACK))
            self.c.drawRect(skia.Rect.MakeXYWH(0, self.dh - bar, self.dw, bar), paint(_BLACK))
            vignette = skia.GradientShader.MakeRadial(
                skia.Point(self.dw / 2, self.dh / 2),
                self.dh * 0.68,
                [0x00000000, 0x00000000, 0x99000000],
                [0, 0.6, 1],
            )
            self.c.drawPaint(skia.Paint(Shader=vignette))
        if self.style == "trending" and self.beat_at(t) % 4 == 0:
            self.c.drawPaint(paint(_WHITE, 0.3 * self.pulse(t, 16)))

    # --- thành phần ----------------------------------------------------------------------------
    def fit_width(self, item: Item, width: float, height: float) -> float:
        return min(width, height * item.w / item.h)

    def show(
        self,
        item: Item,
        cx: float,
        cy: float,
        width: float,
        height: float,
        theta: float = 0.0,
        alpha: float = 1.0,
        angle: float = 0.0,
    ) -> None:
        """Đặt món đồ vào ô (cx, cy, width, height) theo tọa độ khung; theta = xoay 3D."""
        if self.style == "ugc":  # tay cầm máy rung nhẹ
            cx += math.sin(self.dur and cx) * 0 + math.sin(self.now * 7.3) * 6
            cy += math.cos(self.now * 5.9) * 8
        wide = self.fit_width(item, width, height)
        self.c.save()
        if angle:
            self.c.translate(cx, cy)
            self.c.rotate(angle)
            self.c.translate(-cx, -cy)
        self.stage.theta = theta
        self.stage.plane(item, cx - self.dw / 2, cy - self.dh / 2, wide, alpha=alpha)
        self.stage.theta = 0.0
        self.c.restore()

    def text(
        self,
        value: str,
        y: float,
        size: float,
        color: int | None = None,
        u: float = 1.0,
        cx: float | None = None,
        width: float | None = None,
        weight: str | None = None,
    ) -> None:
        if not self.text_on or not value or u <= 0:
            return
        color = self.ink if color is None else color
        width = width or self.dw * 0.88
        cx = self.dw / 2 if cx is None else cx
        weight = weight or ("Regular" if self.style == "minimal" else "ExtraBold")
        if self.style == "minimal":
            size *= 0.82
        font = self.fonts.get(size, weight)
        lines = wrap(value, font, width)
        while len(lines) > 3 and size > 26:
            size *= 0.9
            font = self.fonts.get(size, weight)
            lines = wrap(value, font, width)
        rise = (1 - ease(u)) * 50
        for i, line in enumerate(lines):
            x = cx - font.measureText(line) / 2
            base = y + i * size * 1.2 + rise
            if self.style == "ugc":
                box = skia.Rect.MakeXYWH(
                    x - 22, base - size * 0.98, font.measureText(line) + 44, size * 1.3
                )
                self.c.drawRoundRect(box, 18, 18, paint(_WHITE, ease(u)))
                self.c.drawString(line, x, base, font, paint(_BLACK, ease(u)))
                continue
            if color == _WHITE:
                self.c.drawString(line, x + 3, base + 5, font, paint(0x99000000, ease(u)))
            self.c.drawString(line, x, base, font, paint(color, ease(u)))

    def chip(
        self,
        value: str,
        cx: float,
        cy: float,
        size: float = 50,
        u: float = 1.0,
        fill: int | None = None,
    ) -> None:
        if not self.text_on or not value or u <= 0:
            return
        font = self.fonts.get(size)
        wide = font.measureText(value) + size * 1.4
        k = 0.6 + 0.4 * ease(u)
        self.c.save()
        self.c.translate(cx, cy)
        self.c.scale(k, k)
        fill = self.accent if fill is None else fill
        rect = skia.Rect.MakeXYWH(-wide / 2, -size, wide, size * 1.9)
        self.c.drawRoundRect(rect, size, size, paint(fill, ease(u)))
        light = ((fill >> 16 & 255) * 3 + (fill >> 8 & 255) * 6 + (fill & 255)) / 10 > 150
        self.c.drawString(
            value,
            -font.measureText(value) / 2,
            size * 0.33,
            font,
            paint(_BLACK if light else _WHITE, ease(u)),
        )
        self.c.restore()

    def sparkles(
        self, t: float, count: int = 26, color: int = 0xFFFFF2B0, strength: float = 1.0
    ) -> None:
        for i in range(count):
            spin = random.Random(i * 31)  # noqa: S311
            x, y = spin.uniform(0, self.dw), spin.uniform(0, self.dh)
            glow = max(0.0, math.sin(t * spin.uniform(2, 5) + i)) * strength
            r = spin.uniform(8, 24) * glow
            if r > 1:
                self.c.drawPath(_star(x, y - (t * 24) % 90, r), paint(color, glow))

    def confetti(self, t: float, since: float) -> None:
        if since < 0:
            return
        for i in range(90):
            spin = random.Random(i * 17)  # noqa: S311
            angle, speed = spin.uniform(0, math.tau), spin.uniform(260, 900)
            x = self.dw / 2 + math.cos(angle) * speed * since
            y = self.dh * 0.45 + math.sin(angle) * speed * since + 520 * since**2
            if not (0 < x < self.dw and 0 < y < self.dh):
                continue
            color = (
                self.item.palette[i % len(self.item.palette)] | 0xFF000000 if i % 3 else 0xFFFFD60A
            )
            self.c.save()
            self.c.translate(x, y)
            self.c.rotate(t * 400 + i * 40)
            self.c.drawRect(
                skia.Rect.MakeXYWH(-9, -16, 18, 32), paint(color, max(0.0, 1 - since / 2.2))
            )
            self.c.restore()

    # --- người mẫu ------------------------------------------------------------------------------
    @property
    def has_model(self) -> bool:
        return self.a.figure is not None

    def pose(self, t: float) -> Any:
        """Ảnh người mẫu ở thời điểm t (cử động nếu là người mẫu máy vẽ)."""
        if self.a.puppet is None:
            return self.a.figure
        if getattr(self, "_posed_at", None) != t:
            gap = (self.beats[-1] - self.beats[0]) / max(1, len(self.beats) - 1)
            since = t - self.beats[min(self.beat_at(t), len(self.beats) - 1)]
            frame = self.a.puppet.frame(t, since, min(2.6, max(1.4, 4 * gap)))
            self._posed, self._posed_at = to_skia(frame), t
        return self._posed

    def figure(
        self,
        t: float,
        cx: float,
        bottom: float,
        height: float,
        alpha: float = 1.0,
        angle: float = 0.0,
    ) -> None:
        """Người mẫu đứng tại (cx, đáy `bottom`), cao `height`. Ảnh cắt tới gối nên đáy cần che."""
        image = self.pose(t)
        wide = height * image.width() / image.height()
        self.c.save()
        if angle:
            self.c.translate(cx, bottom)
            self.c.rotate(angle)
            self.c.translate(-cx, -bottom)
        shadow = skia.ImageFilters.DropShadow(
            12, 20, 24, 24, skia.ColorSetARGB(int(90 * max(0.0, min(1.0, alpha))), 0, 0, 0)
        )
        rect = skia.Rect.MakeXYWH(cx - wide / 2, bottom - height, wide, height)
        self.c.drawImageRect(image, rect, _SAMPLING, skia.Paint(Alphaf=alpha, ImageFilter=shadow))
        self.c.restore()

    def closeup(self, t: float, focus: float, zoom: float, fx: float = 0.5) -> None:
        """Máy quay nhìn vào điểm (fx, focus) của người mẫu, không bao giờ lộ mép cắt dưới."""
        image = self.pose(t)
        height = self.dh * 0.86 * zoom
        wide = height * image.width() / image.height()
        bottom = max(self.dh + 4, self.dh * 0.5 + (1 - focus) * height)
        self.figure(t, self.dw / 2 + (0.5 - fx) * wide, bottom, height)

    def card(self, x: float, y: float, u: float, size: float = 250) -> None:
        """Thẻ nhỏ "món đang mặc"."""
        if u <= 0:
            return
        x += (1 - ease(u)) * 340
        box = skia.Rect.MakeXYWH(x, y, size, size * 1.15)
        self.c.drawRoundRect(box, 28, 28, paint(_WHITE, 0.95 * ease(u)))
        self.show(self.item, box.centerX(), box.centerY(), size * 0.86, size, alpha=ease(u))

    def end_card(self, t: float, length: float = 2.2) -> bool:
        """Chốt đơn ở cuối: sản phẩm, tên, giá (nếu người bán điền), lời kêu gọi."""
        start = self.dur - length
        if t < start or not self.text_on:
            return False
        u = ease((t - start) / 0.45)
        ground = 0xFF0E0E12 if self.ink == _WHITE else 0xFFF7F4EF
        self.c.drawPaint(paint(ground, u))
        name_y, price_y = self.dh * 0.71, self.dh * 0.79
        if self.has_model:
            floor = self.dh * 0.7
            self.figure(t, self.dw * 0.46, floor, self.dh * 0.64, alpha=u)
            fade = skia.GradientShader.MakeLinear(
                [skia.Point(0, floor - self.dh * 0.12), skia.Point(0, floor)],
                [ground & 0x00FFFFFF, ground],
            )
            top = floor - self.dh * 0.12
            self.c.drawRect(
                skia.Rect.MakeXYWH(0, top, self.dw, self.dh - top),
                skia.Paint(Shader=fade, Alphaf=u),
            )
            self.card(self.dw - 270, self.dh * 0.08, u, 220)
            name_y, price_y = self.dh * 0.74, self.dh * 0.81
        else:
            self.show(self.item, self.dw / 2, self.dh * 0.4, self.dw * 0.72, self.dh * 0.46)
        self.text(self.info.get("name") or "Mới về", name_y, 76, u=u)
        price = self.info.get("price", "")
        if price:
            self.text(price, price_y, 104, self.accent if self.ink == _BLACK else 0xFFFFD60A, u=u)
        pulse = 1 + 0.04 * self.pulse(t)
        self.chip(
            self.info.get("cta") or "Nhắn tin đặt ngay",
            self.dw / 2,
            self.dh * 0.87,
            50 * pulse,
            u=ease((t - start - 0.2) / 0.4),
            fill=0xFFFF3B52,
        )
        return True

    # --- các mẫu -------------------------------------------------------------------------------
    def draw(self, t: float) -> None:
        self.now = t
        getattr(self, f"t_{self.template}")(t)
        self.finish(t)

    def t_model(self, t: float) -> None:
        """Người mẫu mặc món đồ: máy quay đi từ toàn thân vào chi tiết áo rồi lùi ra."""
        if self.a.person is None:  # chưa có ảnh người mặc: trưng bày món đồ, không giả vờ
            self.t_showcase(t)
            return
        photo = self.a.wearing
        span = self.dur - 2.2
        stops = [
            (0.0, 1.0, 0.5),
            (0.3, 1.0, 0.5),
            (0.52, 1.75, 0.36),
            (0.74, 1.45, 0.45),
            (1.0, 1.08, 0.48),
        ]
        u = min(1.0, t / span)
        zoom, focus = stops[-1][1], stops[-1][2]
        for (a, za, fa), (b, zb, fb) in pairwise(stops):
            if u <= b:
                f = ease((u - a) / max(1e-6, b - a))
                zoom, focus = za + (zb - za) * f, fa + (fb - fa) * f
                break
        zoom += 0.012 * self.pulse(t)
        if self.has_model:  # phòng chụp dựng lại từ màu nền ảnh, người mẫu cử động phía trước
            self.stage.gradient(
                mix_color(self.a.studio, _WHITE, 0.18), mix_color(self.a.studio, _BLACK, 0.35)
            )
            self.stage.spotlight(self.dw / 2, self.dh * 0.34, self.dh * 0.5, 0x55FFFFFF)
            self.closeup(t, focus, zoom)
        else:
            k = max(self.dw / photo.width(), self.dh / photo.height()) * zoom
            w, h = photo.width() * k, photo.height() * k
            top = min(0.0, max(self.dh - h, self.dh / 2 - focus * h))
            self.c.drawImageRect(photo, skia.Rect.MakeXYWH((self.dw - w) / 2, top, w, h), _SAMPLING)
        shade = skia.GradientShader.MakeLinear(
            [skia.Point(0, self.dh * 0.66), skia.Point(0, self.dh)], [0x00000000, 0xB0000000]
        )
        self.c.drawRect(
            skia.Rect.MakeXYWH(0, self.dh * 0.66, self.dw, self.dh * 0.34), skia.Paint(Shader=shade)
        )
        inset = ease((t - 1.2) / 0.5) * (1 - ease((t - span + 0.6) / 0.4))
        if inset > 0:  # thẻ "món đang mặc"
            x = self.dw - 300 + (1 - inset) * 340
            self.c.drawRoundRect(
                skia.Rect.MakeXYWH(x, self.dh * 0.64, 260, 300), 28, 28, paint(_WHITE, 0.95)
            )
            self.show(self.item, x + 130, self.dh * 0.64 + 150, 230, 270)
        self.text(
            self.info.get("name") or "Mặc lên là thế này",
            self.dh * 0.87,
            66,
            _WHITE,
            u=(t - 0.5) / 0.5,
            width=self.dw * 0.62,
            cx=self.dw * 0.36,
        )
        if self.info.get("price"):
            self.chip(
                self.info["price"],
                self.dw * 0.3,
                self.dh * 0.93,
                48,
                u=(t - 2.0) / 0.4,
                fill=0xFFFF3B52,
            )
        self.end_card(t)

    def t_commercial(self, t: float) -> None:
        self.background(t)
        self.sparkles(t, 18, strength=0.7)
        dolly = 0.72 + 0.3 * ease(t / (self.dur - 2.2)) + 0.015 * self.pulse(t)
        theta = math.sin(t * 0.7 - 1.2) * 0.3
        if self.has_model:
            self.figure(t, self.dw * 0.47, self.dh + 4, self.dh * 0.8 * min(1.04, dolly))
            self.card(self.dw - 290, self.dh * 0.2, (t - 1.4) / 0.5)
        else:
            self.show(
                self.item,
                self.dw / 2,
                self.dh * 0.5,
                self.dw * 0.86 * dolly,
                self.dh * 0.6 * dolly,
                theta,
            )
        sweep = ((t * 0.55) % 2.2) - 0.6
        if 0 <= sweep <= 1:  # vệt sáng quét ngang
            x = sweep * self.dw
            beam = skia.GradientShader.MakeLinear(
                [skia.Point(x - 180, 0), skia.Point(x + 180, 120)],
                [0x00FFFFFF, 0x55FFFFFF, 0x00FFFFFF],
            )
            self.c.drawPaint(skia.Paint(Shader=beam))
        self.text(self.info.get("name") or "Bộ sưu tập mới", self.dh * 0.13, 82, u=(t - 0.6) / 0.6)
        self.chip(
            f"Tông {self.a.color.lower()}", self.dw / 2, self.dh * 0.88, 44, u=(t - 2.4) / 0.6
        )
        self.end_card(t)

    def reveal(self, t: float, since: float, rise: float, floor: float) -> None:
        """Món đồ bay lên khỏi hộp; có người mẫu thì sau đó người mẫu mặc nó bước ra."""
        wear = ease((since - 1.4) / 0.6) if self.has_model else 0.0
        if wear < 1:
            bob = math.sin(t * 2.4) * 16
            size = 0.3 + 0.7 * rise
            self.show(
                self.item,
                self.dw / 2,
                floor - (floor - self.dh * 0.45) * rise + bob,
                self.dw * 0.7 * size,
                self.dh * 0.48 * size,
                math.sin(t * 1.3) * 0.35,
                alpha=1 - wear,
            )
        if wear > 0:
            bottom = self.dh * (1.45 - 0.45 * wear) + 4
            self.figure(t, self.dw / 2, bottom, self.dh * 0.76, alpha=wear)
            self.c.drawPaint(paint(_WHITE, 0.7 * math.exp(-max(0.0, since - 1.4) * 8)))

    def t_magic(self, t: float) -> None:
        self.background(t)
        opening = self.beats[min(len(self.beats) - 1, 3)]
        lid = ease((t - opening) / 0.45)
        cx, floor = self.dw / 2, self.dh * 0.74
        shake = math.sin(t * 38) * 14 * min(1.0, t / opening) if t < opening else 0.0
        box = paint(0xFFD90429)
        ribbon = paint(0xFFFFD60A)
        rise = ease((t - opening) / 0.9)
        if t >= opening:
            self.stage.spotlight(cx, floor - 120, 900, 0x88FFE9A8)
            for n, part in enumerate(self.item.patches[:10]):
                angle = n * 2.39996
                reach = (360 + (n % 3) * 90) * rise
                x = cx + math.cos(angle + t * 0.5) * reach
                y = self.dh * 0.45 + math.sin(angle + t * 0.5) * reach * 1.25
                k = 170 / max(part.w, part.h) * rise
                self.c.save()
                self.c.translate(x, y)
                self.c.rotate(t * 50 + n * 40)
                self.c.drawImageRect(
                    part.image,
                    skia.Rect.MakeXYWH(-part.w * k / 2, -part.h * k / 2, part.w * k, part.h * k),
                    _SAMPLING,
                )
                self.c.restore()
            self.reveal(t, t - opening, rise, floor)
        self.c.save()
        drop = ease((t - opening - 1.1) / 0.6) if self.has_model else 0.0
        self.c.translate(cx + shake, floor + drop * self.dh * 0.4)
        self.c.drawRoundRect(skia.Rect.MakeXYWH(-260, 0, 520, 300), 24, 24, box)
        self.c.drawRect(skia.Rect.MakeXYWH(-42, 0, 84, 300), ribbon)
        self.c.translate(-260 * lid, -620 * lid)
        self.c.rotate(-36 * lid)
        self.c.drawRoundRect(
            skia.Rect.MakeXYWH(-290, -88, 580, 96), 20, 20, paint(0xFFEF233C, 1 - 0.8 * lid)
        )
        self.c.drawRect(skia.Rect.MakeXYWH(-48, -88, 96, 96), paint(0xFFFFD60A, 1 - 0.8 * lid))
        self.c.restore()
        self.confetti(t, t - opening)
        if t < opening:
            self.text("Đoán xem trong hộp có gì?", self.dh * 0.2, 78, u=t / 0.4)
        else:
            self.text(
                self.info.get("name") or "Hàng mới về!",
                self.dh * 0.13,
                84,
                u=(t - opening - 0.5) / 0.5,
            )
        self.end_card(t)

    def shot(self, index: int, t: float, since: float) -> None:
        """Một "góc máy" khác nhau từ cùng tư liệu, dùng cho cắt cảnh theo nhịp."""
        items = [*self.a.items, *([self.a.person] if self.a.person else [])]
        item = items[index % len(items)]
        look = index % 7
        punch = 1 + 0.14 * math.exp(-since * 7)
        cx, cy = self.dw / 2, self.dh / 2
        self.background(t, index)
        if self.has_model and look != 2:
            self.model_shot(look, t, punch, since)
            return
        if look in (1, 4):  # cận cảnh
            spot = ((0.5, 0.28), (0.3, 0.55), (0.68, 0.7))[(index // 3) % 3]
            k = max(self.dw / item.w, self.dh / item.h) * 1.7 * punch
            x = cx - spot[0] * item.w * k + since * 40
            y = cy - spot[1] * item.h * k
            self.c.drawImageRect(
                item.image, skia.Rect.MakeXYWH(x, y, item.w * k, item.h * k), _SAMPLING
            )
        elif look == 2:  # lặp bốn ô
            for gx in (0, 1):
                for gy in (0, 1):
                    self.show(
                        item,
                        self.dw * (0.27 + 0.46 * gx),
                        self.dh * (0.3 + 0.38 * gy),
                        self.dw * 0.42 * punch,
                        self.dh * 0.34 * punch,
                    )
        elif look == 3:
            self.show(
                item, cx, cy, self.dw * 0.92 * punch, self.dh * 0.68 * punch, angle=-9 + since * 8
            )
        elif look == 5:  # ba bản so le
            for n in (-1, 0, 1):
                self.show(
                    item,
                    cx + n * 340,
                    cy + n * 60,
                    self.dw * 0.42 * punch,
                    self.dh * 0.42,
                    alpha=1.0 if n == 0 else 0.45,
                )
        elif look == 6:
            self.show(
                item, cx, cy, self.dw * 0.8 * punch, self.dh * 0.64 * punch, theta=0.7 - since * 2
            )
        else:
            self.show(item, cx, cy, self.dw * 0.86 * punch, self.dh * 0.64 * punch)

    def model_shot(self, look: int, t: float, punch: float, since: float) -> None:
        """Các góc máy của người mẫu cho cắt cảnh theo nhịp."""
        if look == 0:
            self.figure(t, self.dw / 2, self.dh + 4, self.dh * 0.84 * punch)
        elif look == 1:  # gương mặt và cổ áo
            self.closeup(t, 0.22, 1.55 * punch)
        elif look == 3:  # nghiêng khung
            self.figure(t, self.dw / 2, self.dh + 30, self.dh * 0.86 * punch, angle=-7 + since * 6)
        elif look == 4:  # cận món đồ
            self.closeup(t, 0.36, 1.7 * punch, 0.47)
        elif look == 5:  # ba bản so le
            for n in (-1, 1, 0):
                self.figure(
                    t,
                    self.dw / 2 + n * 330,
                    self.dh + 4,
                    self.dh * (0.8 if n == 0 else 0.64) * punch,
                    alpha=1.0 if n == 0 else 0.5,
                )
        else:  # ngang hông, lia nhẹ
            self.closeup(t, 0.45, 1.4 * punch, 0.5 + since * 0.06)

    def t_beatsync(self, t: float) -> None:
        beat = self.beat_at(t)
        cut = beat // 2 if len(self.beats) > 20 else beat
        since = t - self.beats[min(len(self.beats) - 1, cut * 2 if len(self.beats) > 20 else cut)]
        self.shot(cut, t, max(0.0, since))
        self.c.drawPaint(paint(_WHITE, 0.55 * math.exp(-max(0.0, since) * 18)))
        words = ["MỚI VỀ", self.a.color.upper(), "DỄ PHỐI", "CHẤT RIÊNG", "MẶC LÀ NỔI"]
        self.chip(
            words[(cut // 2) % len(words)],
            self.dw / 2,
            self.dh * 0.86,
            54,
            u=min(1.0, since / 0.15 + 0.3),
        )
        self.end_card(t, 2.0)

    def t_transform(self, t: float) -> None:
        drop = self.drop()
        if t < drop:  # trước: xám, buồn tẻ
            matrix = [
                0.25,
                0.5,
                0.08,
                0,
                0,
                0.25,
                0.5,
                0.08,
                0,
                0,
                0.25,
                0.5,
                0.08,
                0,
                0,
                0,
                0,
                0,
                1,
                0,
            ]
            self.c.saveLayer(None, skia.Paint(ColorFilter=skia.ColorFilters.Matrix(matrix)))
            self.stage.gradient(0xFF77767C, 0xFF3D3C42)
            if self.a.person and not self.has_model:
                self.show(self.a.person, self.dw / 2, self.dh * 0.56, self.dw * 0.9, self.dh * 0.7)
            else:
                # đồ "trơn" hôm qua: bóng xám đúng dáng món đồ, không họa tiết
                flat = skia.Paint(
                    ColorFilter=skia.ColorFilters.Blend(0xFFB4B3BA, skia.BlendMode.kSrcIn),
                    AntiAlias=True,
                )
                wide = self.dw * 0.34
                tall = wide * self.item.h / self.item.w
                for n, (x, y) in enumerate(((0.26, 0.4), (0.74, 0.44), (0.5, 0.66))):
                    sway = math.sin(t * 2 + n) * 8
                    rect = skia.Rect.MakeXYWH(
                        self.dw * x - wide / 2 + sway, self.dh * y - tall / 2, wide, tall
                    )
                    self.c.drawImageRect(self.item.image, rect, _SAMPLING, flat)
            self.c.restore()
            self.text("Tủ đồ hôm qua...", self.dh * 0.14, 76, _WHITE, u=t / 0.4)
            spin = ease((t - drop + 0.3) / 0.3)
            if spin > 0:  # vệt quét che máy ngay trước cú chuyển
                self.c.drawCircle(self.dw / 2, self.dh / 2, self.dh * 0.8 * spin, paint(_BLACK))
            return
        since = t - drop
        self.background(t)
        self.confetti(t, since)
        punch = 1 + 0.35 * math.exp(-since * 6) + 0.02 * self.pulse(t)
        theta = math.sin(since * 2.2) * 0.4 * math.exp(-since * 0.4)
        if self.has_model:
            self.figure(t, self.dw * 0.48, self.dh + 4, self.dh * 0.79 * min(1.12, punch))
            self.card(self.dw - 280, self.dh * 0.2, (since - 0.5) / 0.4)
        else:
            self.show(
                self.item,
                self.dw / 2,
                self.dh * 0.52,
                self.dw * 0.82 * punch,
                self.dh * 0.58 * punch,
                theta,
                angle=(1 - ease(since / 0.4)) * 180,
            )
        self.c.drawPaint(paint(_WHITE, math.exp(-since * 9)))
        self.text("Hôm nay thì khác!", self.dh * 0.13, 84, u=since / 0.3)
        self.chip(
            self.info.get("name") or f"Tông {self.a.color.lower()}",
            self.dw / 2,
            self.dh * 0.87,
            48,
            u=(since - 0.8) / 0.4,
        )
        self.end_card(t)

    def callout(self, value: str, ax: float, ay: float, bx: float, by: float, u: float) -> None:
        if not self.text_on or not value or u <= 0:
            return
        grow = ease(u)
        line = paint(self.ink, grow, Style=skia.Paint.kStroke_Style, StrokeWidth=5)
        self.c.drawCircle(ax, ay, 12 * grow, paint(self.ink, grow))
        self.c.drawLine(ax, ay, ax + (bx - ax) * grow, ay + (by - ay) * grow, line)
        self.chip(value, bx, by, 40, u=(u - 0.5) * 2)

    def t_ootd(self, t: float) -> None:
        self.background(t)
        big = self.fonts.get(300 if self.style != "minimal" else 220)
        ghost = paint(self.ink, 0.14)
        self.c.drawString(
            "OOTD",
            (self.dw - big.measureText("OOTD")) / 2 - math.sin(t * 0.8) * 30,
            self.dh * 0.2,
            big,
            ghost,
        )
        subject = self.a.person or self.item
        walk = ease(t / 1.1)
        step = abs(math.sin(t * 7)) * 26 * (1 - walk)
        cx = self.dw * (-0.35 + 0.85 * walk)
        zoom = 1 + 0.08 * ease((t - 1.5) / 6) + 0.012 * self.pulse(t)
        if self.has_model:
            self.figure(t, cx, self.dh + 30 - step, self.dh * 0.76 * zoom)
        else:
            self.show(
                subject,
                cx,
                self.dh * 0.55 - step,
                self.dw * 0.74 * zoom,
                self.dh * 0.6 * zoom,
                math.sin(t * 0.8) * 0.12,
            )
        if self.a.person:  # có ảnh người mặc: thêm thẻ sản phẩm nhỏ
            u = ease((t - 2.0) / 0.5)
            self.c.drawRoundRect(
                skia.Rect.MakeXYWH(40 - (1 - u) * 400, self.dh * 0.68, 290, 340),
                30,
                30,
                paint(_WHITE, u),
            )
            self.show(self.item, 185 - (1 - u) * 400, self.dh * 0.68 + 170, 250, 300)
        marks = [self.beats[min(len(self.beats) - 1, n)] for n in (3, 5, 7)]
        low = 0.1 if self.has_model else 0.0  # người mẫu: áo nằm thấp hơn ảnh sản phẩm
        for mark, value, ax, ay, bx, by in (
            (marks[0], self.info.get("name") or "Item chính", 0.47, 0.38, 0.24, 0.26),
            (marks[1], f"Màu {self.a.color.lower()}", 0.57, 0.5, 0.79, 0.4),
            (marks[2], self.info.get("price") or "Mới về", 0.5, 0.56, 0.78, 0.74),
        ):
            self.callout(
                value,
                self.dw * ax,
                self.dh * (ay + low),
                self.dw * bx,
                self.dh * (by + low),
                (t - mark) / 0.5,
            )
        self.end_card(t)

    def outfit(self, combo: tuple[int, int], cx: float, top: float, k: float, u: float) -> None:
        """Gợi ý phối: món đồ thật ở trên, quần và giày VẼ theo bảng màu."""
        pants, shoes = combo
        lower = skia.Path()
        lower.moveTo(cx - 150 * k, top)
        lower.lineTo(cx + 150 * k, top)
        lower.lineTo(cx + 178 * k, top + 520 * k)
        lower.lineTo(cx + 46 * k, top + 520 * k)
        lower.lineTo(cx, top + 170 * k)
        lower.lineTo(cx - 46 * k, top + 520 * k)
        lower.lineTo(cx - 178 * k, top + 520 * k)
        lower.close()
        self.c.save()
        self.c.translate(0, (1 - ease(u)) * 500)
        self.c.drawPath(lower, paint(pants))
        self.c.drawRect(
            skia.Rect.MakeXYWH(cx - 150 * k, top, 300 * k, 30 * k),
            paint(mix_color(pants, _BLACK, 0.35)),
        )
        for side in (-1, 1):
            x = cx + side * 112 * k
            self.c.drawRoundRect(
                skia.Rect.MakeXYWH(x - 85 * k, top + 525 * k, 170 * k, 72 * k),
                34 * k,
                34 * k,
                paint(shoes),
            )
            self.c.drawRect(
                skia.Rect.MakeXYWH(x - 85 * k, top + 575 * k, 170 * k, 22 * k),
                paint(_WHITE if shoes != _WHITE else 0xFFB9B9C2),
            )
        self.c.restore()

    def partner(
        self, n: int, combo: tuple[int, int], cx: float, top: float, k: float, u: float
    ) -> bool:
        """Đồ phối của look `n`: ảnh THẬT bạn chọn thêm (ảnh 2, 3, 4) nếu có, không thì hình vẽ."""
        extras = self.a.items[1:]
        if not extras:
            self.outfit(combo, cx, top, k, u)
            return False
        lift = (1 - ease(u)) * 500
        self.show(extras[n % len(extras)], cx, top + 290 * k + lift, 520 * k, 580 * k)
        return True

    def t_looks3(self, t: float) -> None:
        looks = [
            ("Đi làm", (0xFF2F3340, 0xFF7A4A2B), "Quần tối màu + giày da"),
            ("Đi chơi", (0xFF4A6FA5, _WHITE), "Jean xanh + giày trắng"),
            ("Dạo phố", (0xFFC8B89A, 0xFF15151A), "Quần kaki + giày đen"),
        ]
        each = (self.dur - 2.6) / 3
        edges = [min(self.beats, key=lambda b: abs(b - each * n)) for n in range(4)]
        if self.has_model:
            self.model_looks(t, edges, [label for label, _combo, _tip in looks])
            return
        if t >= edges[3]:  # ba phong cách đặt cạnh nhau
            self.background(t)
            for n, (label, combo, _tip) in enumerate(looks):
                u = ease((t - edges[3] - n * 0.18) / 0.4)
                cx = self.dw * (0.18 + 0.32 * n)
                self.partner(n, combo, cx, self.dh * 0.49, 0.52, u)
                self.show(self.item, cx, self.dh * 0.38, self.dw * 0.31, self.dh * 0.24, alpha=u)
                self.chip(label, cx, self.dh * 0.72, 32, u=u)
            self.text("1 món, 3 phong cách", self.dh * 0.15, 80, u=(t - edges[3]) / 0.4)
            self.chip(
                self.info.get("cta") or "Chọn look bạn thích",
                self.dw / 2,
                self.dh * 0.84,
                48,
                u=(t - edges[3] - 0.8) / 0.4,
                fill=0xFFFF3B52,
            )
            return
        n = 0 if t < edges[1] else 1 if t < edges[2] else 2
        label, combo, tip = looks[n]
        since = t - edges[n]
        self.background(t, n)
        real = self.partner(n, combo, self.dw / 2, self.dh * 0.5, 1.0, since / 0.45)
        drop = (1 - ease(since / 0.4)) * -600
        self.show(
            self.item,
            self.dw / 2,
            self.dh * 0.37 + drop,
            self.dw * 0.6,
            self.dh * 0.36,
            math.sin(since * 2) * 0.2,
        )
        self.chip(f"Look {n + 1}: {label}", self.dw / 2, self.dh * 0.11, 58, u=since / 0.25)
        tip = "Phối cùng món này" if real else tip
        self.text(tip, self.dh * 0.9, 42, u=(since - 0.5) / 0.4, weight="Bold")
        self.c.drawPaint(paint(_WHITE, 0.6 * math.exp(-since * 14) if n else 0.0))

    def model_looks(self, t: float, edges: list[float], labels: list[str]) -> None:
        """Người mẫu qua ba dịp mặc; ảnh 2 đến 4 (quần, giày, túi thật) hiện cạnh làm đồ phối."""
        extras = self.a.items[1:]
        if t >= edges[3]:
            self.background(t)
            for n, label in enumerate(labels):
                u = ease((t - edges[3] - n * 0.18) / 0.4)
                cx = self.dw * (0.18 + 0.32 * n)
                self.figure(t, cx, self.dh + 4 + (1 - u) * 600, self.dh * 0.54, alpha=u)
                self.chip(label, cx, self.dh * 0.41, 32, u=u)
            title = "1 món, 3 phong cách" if extras else "1 món, mặc 3 dịp"
            self.text(title, self.dh * 0.16, 80, u=(t - edges[3]) / 0.4)
            self.chip(
                self.info.get("cta") or "Chọn look bạn thích",
                self.dw / 2,
                self.dh * 0.9,
                48,
                u=(t - edges[3] - 0.8) / 0.4,
                fill=0xFFFF3B52,
            )
            return
        n = 0 if t < edges[1] else 1 if t < edges[2] else 2
        since = t - edges[n]
        self.background(t, n)
        slide = (1 - ease(since / 0.45)) * 700
        if extras:
            self.figure(t, self.dw * 0.38 - slide, self.dh + 4, self.dh * 0.76)
            x, y = self.dw * 0.66 + slide, self.dh * 0.52
            box = skia.Rect.MakeXYWH(x, y, 330, 420)
            self.c.drawRoundRect(box, 34, 34, paint(_WHITE, 0.95))
            self.show(extras[n % len(extras)], box.centerX(), box.centerY(), 290, 380)
        elif n == 1:
            self.closeup(t, 0.34, 1.75, 0.5 - slide / 3000)
        else:
            self.figure(
                t,
                self.dw * 0.5 + (slide if n else -slide),
                self.dh + 4,
                self.dh * (0.8 if n == 0 else 0.86),
                angle=0 if n == 0 else 4,
            )
        self.chip(f"Look {n + 1}: {labels[n]}", self.dw / 2, self.dh * 0.11, 58, u=since / 0.25)
        if extras:
            self.text("Phối cùng món này", self.dh * 0.92, 42, _WHITE, u=(since - 0.5) / 0.4)
        self.c.drawPaint(paint(_WHITE, 0.6 * math.exp(-since * 14) if n else 0.0))

    def t_showcase(self, t: float) -> None:
        self.background(t)
        part = (self.dur - 2.2) / 4
        step = int(t / part)
        since = t - step * part
        if self.has_model and step != 2:
            u = since / part
            if step == 0:
                self.figure(t, self.dw / 2, self.dh + 4, self.dh * (0.76 + 0.05 * ease(u)))
                label = self.info.get("name") or "Mặc lên dáng thế này"
            elif step == 1:
                self.closeup(t, 0.32, 1.6 + 0.2 * ease(u), 0.45 + 0.08 * u)
                label = "Phần cổ và vai khi mặc"
            else:
                cx = self.dw * (0.42 + 0.16 * ease(u))
                self.figure(t, cx, self.dh + 4, self.dh * 0.86)
                label = "Phom dáng khi mặc"
            self.text(label, self.dh * 0.1, 68, u=since / 0.35)
        elif step == 0:
            self.show(
                self.item,
                self.dw / 2,
                self.dh * 0.52,
                self.dw * 0.82,
                self.dh * 0.6,
                -0.8 + ease(since / part) * 1.6,
            )
            self.text(self.info.get("name") or "Ngắm kỹ nhé", self.dh * 0.13, 80, u=since / 0.4)
        else:
            spots = [(0.5, 0.2), (0.45, 0.52), (0.28, 0.8)]
            rx, ry = spots[min(2, step - 1)]
            side = min(self.dw * 0.9, self.dh * 0.54)
            frame = skia.Rect.MakeXYWH((self.dw - side) / 2, self.dh * 0.22, side, side)
            self.c.save()
            self.c.clipRRect(skia.RRect.MakeRectXY(frame, 60, 60), True)
            self.c.drawRect(frame, paint(0xFFF2EFE9))
            zoom = 1.6 + 1.4 * ease(since / 0.8)
            k = side / self.item.w * zoom
            x = frame.centerX() - rx * self.item.w * k + since * 24
            y = frame.centerY() - ry * self.item.h * k
            self.c.drawImageRect(
                self.item.image,
                skia.Rect.MakeXYWH(x, y, self.item.w * k, self.item.h * k),
                _SAMPLING,
            )
            self.c.restore()
            self.c.drawRoundRect(
                frame, 60, 60, paint(_WHITE, Style=skia.Paint.kStroke_Style, StrokeWidth=10)
            )
            labels = [
                "Phần cổ và vai",
                "Chất liệu nhìn gần",
                "Tay áo và gấu" if self.info.get("category") in ("ao", "") else "Đường nét",
            ]
            self.text(labels[min(2, step - 1)], self.dh * 0.14, 68, u=since / 0.35)
        self.end_card(t)

    def t_pov(self, t: float) -> None:
        shake_x, shake_y = math.sin(t * 9.1) * 9, math.cos(t * 7.3) * 11
        beat = self.beat_at(t)
        since = t - self.beats[min(beat, len(self.beats) - 1)]
        self.c.save()
        self.c.translate(shake_x, shake_y)
        self.background(t, beat // 4)
        stage = (beat // 2) % 4
        punch = 1 + 0.2 * math.exp(-max(0.0, since) * 8)
        if t < 2.4 and self.has_model:
            self.closeup(t, 0.34 + 0.12 * ease(t / 2.4), 1.85 - 0.85 * ease(t / 2.4))
        elif t < 2.4:
            zoom = 1.6 - 0.7 * ease(t / 2.4)
            self.show(self.item, self.dw / 2, self.dh * 0.56, self.dw * zoom, self.dh * 0.6 * zoom)
        else:
            self.shot((1, 0, 4, 3)[stage], t, max(0.0, since))
            self.show(
                self.item,
                self.dw * 0.82,
                self.dh * 0.78,
                self.dw * 0.28 * punch,
                self.dh * 0.2 * punch,
                angle=8,
            )
        self.c.restore()
        hook = f"POV: bạn vừa tìm thấy {self.noun} này"
        typed = hook[: max(1, int(len(hook) * min(1.0, t / 1.4)))]
        self.text(typed, self.dh * 0.13, 72, _WHITE)
        if t > 2.4:
            lines = ["mà không ai có", "mặc vào là nổi liền", "lưu lại kẻo quên"]
            self.text(
                lines[(beat // 3) % 3], self.dh * 0.87, 58, _WHITE, u=min(1.0, since / 0.2 + 0.4)
            )
        self.end_card(t, 2.0)

    def reflected(self, t: float, rise: float) -> None:
        """Món đồ nổi lên trên mặt bóng, có hình phản chiếu."""
        y = self.dh * (0.62 - 0.12 * rise)
        tilt = math.sin(t * 0.6) * 0.18
        self.show(self.item, self.dw / 2, y, self.dw * 0.7, self.dh * 0.52, tilt, alpha=rise)
        self.c.save()
        self.c.translate(0, 2 * (y + self.dh * 0.26))
        self.c.scale(1, -1)
        self.show(self.item, self.dw / 2, y, self.dw * 0.7, self.dh * 0.52, tilt, alpha=0.14 * rise)
        self.c.restore()

    def t_luxury(self, t: float) -> None:
        self.background(t)
        gold = 0xFFD8B46A
        self.sparkles(t, 30, gold, 0.8)
        grow = ease(t / 1.6)
        line = paint(gold, 0.9, Style=skia.Paint.kStroke_Style, StrokeWidth=4)
        frame = skia.Rect.MakeXYWH(56, self.dh * 0.07, self.dw - 112, self.dh * 0.86)
        path = skia.Path()
        path.addRect(frame)
        measure = skia.PathMeasure(path, False)
        piece = skia.Path()
        measure.getSegment(0, measure.getLength() * grow, piece, True)
        self.c.drawPath(piece, line)
        rise = ease((t - 0.8) / 2.2)
        if self.has_model:  # đứng trong khung vàng, mép cắt nằm đúng cạnh dưới của khung
            self.c.save()
            self.c.clipRect(frame)
            height = self.dh * (0.7 + 0.04 * ease(t / self.dur))
            self.figure(t, self.dw / 2, frame.bottom() + (1 - rise) * 260, height, alpha=rise)
            self.c.restore()
        else:
            self.reflected(t, rise)
        brand = (self.info.get("brand") or "Bộ sưu tập").upper()
        self.text(brand, self.dh * 0.15, 46, gold, u=(t - 1.2) / 0.8, weight="Bold")
        self.text(
            self.info.get("name") or "Tinh tế trong từng chi tiết",
            self.dh * 0.82,
            56,
            _WHITE,
            u=(t - 3.0) / 0.9,
            weight="Regular",
        )
        self.end_card(t, 2.4)

    def t_beforeafter(self, t: float) -> None:
        before_item = self.a.items[1] if len(self.a.items) > 1 else None
        if not self.has_model:
            before_item = self.a.person or before_item
        wipe = ease((t - self.drop()) / 1.4)
        cut = self.dw * wipe

        def side(after: bool) -> None:
            if after and self.has_model:
                self.background(t)
                self.sparkles(t, 16)
                self.figure(t, self.dw / 2, self.dh + 4, self.dh * 0.79)
                return
            if after:
                self.background(t)
                self.sparkles(t, 16)
                self.show(
                    self.item,
                    self.dw / 2,
                    self.dh * 0.52,
                    self.dw * 0.84,
                    self.dh * 0.6,
                    math.sin(t * 1.4) * 0.15,
                )
                return
            gray = [0.3, 0.6, 0.1, 0, 0, 0.3, 0.6, 0.1, 0, 0, 0.3, 0.6, 0.1, 0, 0, 0, 0, 0, 1, 0]
            self.c.saveLayer(None, skia.Paint(ColorFilter=skia.ColorFilters.Matrix(gray)))
            self.stage.gradient(0xFFD5D4D8, 0xFF8E8D93)
            self.show(
                before_item or self.item, self.dw / 2, self.dh * 0.52, self.dw * 0.84, self.dh * 0.6
            )
            self.c.restore()

        side(False)
        if wipe > 0:
            self.c.save()
            self.c.clipRect(skia.Rect.MakeWH(cut, self.dh))
            side(True)
            self.c.restore()
            if wipe < 1:
                self.c.drawRect(skia.Rect.MakeXYWH(cut - 6, 0, 12, self.dh), paint(_WHITE))
                self.c.drawCircle(cut, self.dh / 2, 56, paint(_WHITE))
        self.chip(
            "TRƯỚC" if wipe < 0.5 else "SAU",
            self.dw / 2,
            self.dh * 0.12,
            60,
            u=1.0,
            fill=0xFF2B2B33 if wipe < 0.5 else 0xFFFF3B52,
        )
        self.text(
            "Thêm một chút màu cho tủ đồ" if wipe >= 0.5 else "Nhạt quá...",
            self.dh * 0.88,
            56,
            u=1.0,
        )
        self.end_card(t)

    def t_fan(self, t: float) -> None:
        marks = self.beats[4::4] or [2.0, 4.0]
        passed = [m for m in marks if m <= t + 0.18]
        look = len(passed)
        self.shot((0, 6, 3, 0, 1, 5)[look % 6], t, max(0.0, t - (passed[-1] if passed else 0.0)))
        near = min((t - m for m in marks), key=abs, default=9.0)
        if abs(near) < 0.28:  # cánh quạt quét qua che đúng lúc đổi cảnh
            x = self.dw * (0.5 + near / 0.28 * 1.1)
            self.c.save()
            self.c.translate(x, self.dh / 2)
            self.c.rotate(t * 1400)
            for k in range(3):
                self.c.save()
                self.c.rotate(k * 120)
                blade = skia.Path()
                blade.moveTo(0, 0)
                blade.cubicTo(
                    self.dh * 0.34,
                    -self.dh * 0.3,
                    self.dh * 0.66,
                    -self.dh * 0.04,
                    self.dh * 0.6,
                    self.dh * 0.2,
                )
                blade.cubicTo(self.dh * 0.4, self.dh * 0.3, self.dh * 0.14, self.dh * 0.14, 0, 0)
                self.c.drawPath(blade, paint(0xFFEDEDF2, 0.97))
                self.c.restore()
            self.c.drawCircle(0, 0, 80, paint(0xFFB8B8C2))
            self.c.restore()
        labels = [
            "Góc 1: toàn thân",
            "Góc 2: nghiêng",
            "Góc 3: phá cách",
            "Góc 4: cận",
            "Góc 5: bộ ba",
        ]
        self.text(labels[look % len(labels)], self.dh * 0.11, 60, u=1.0)
        self.end_card(t)


def _star(cx: float, cy: float, r: float) -> Any:
    path = skia.Path()
    for i in range(8):
        radius = r if i % 2 == 0 else r * 0.28
        a = math.pi * i / 4
        point = (cx + radius * math.cos(a), cy + radius * math.sin(a))
        if i:
            path.lineTo(*point)
        else:
            path.moveTo(*point)
    path.close()
    return path


def render_promos(jobs: list[dict[str, Any]], ffmpeg: str) -> None:
    fonts, canvases, assets = Fonts(), {}, {}
    for job in jobs:
        w, h, fps = int(job["width"]), int(job["height"]), int(job["fps"])
        if (w, h) not in canvases:  # tạo mới sẽ đổi ngữ cảnh GPU hiện hành: chỉ tạo một lần
            canvases[w, h] = Canvas(w, h)
        canvas = canvases[w, h]
        key = json.dumps([job["photos"], job.get("person"), bool(job.get("animate"))])
        if key not in assets:
            assets[key] = Assets(job)
        out = Path(job["out"])
        cmd = [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-s",
            f"{w}x{h}",
            "-r",
            str(fps),
            "-i",
            "-",
        ]
        if job.get("audio"):
            cmd += [
                "-i",
                job["audio"],
                "-af",
                "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-ar",
                "48000",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-shortest",
            ]
        cmd += [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(out),
        ]
        encoder = subprocess.Popen(cmd, stdin=subprocess.PIPE)  # noqa: S603
        try:
            assert encoder.stdin is not None  # noqa: S101
            for i in range(round(float(job["duration"]) * fps)):
                with canvas.surface as c:
                    promo = Promo(job, assets[key], c, fonts)
                    c.save()
                    c.scale(promo.scale, promo.scale)
                    promo.draw(i / fps)
                    c.restore()
                encoder.stdin.write(canvas.frame().tobytes())
            encoder.stdin.close()
            if encoder.wait(timeout=600) != 0:
                raise RuntimeError("ffmpeg không mã hóa được video")
        finally:
            if encoder.poll() is None:
                encoder.kill()


# --- ghép: nhạc, giọng, dựng song song ---------------------------------------------------------
def _soundtrack(
    ffmpeg: str, job: dict[str, Any], voices: list[dict[str, Any]], user: Any, work: Path
) -> tuple[list[float], str | None, float]:
    """(mốc nhịp, file tiếng hoặc None, thời lượng). Giọng đọc làm video dài thêm nếu cần."""
    template = job["template"]
    base, default = TEMPLATES[template]
    choice = str(job.get("music") or "auto")
    spoken = [
        audio.load_audio(ffmpeg, Path(v["path"]))
        for v in voices
        if Path(v.get("path", "")).is_file()
    ]
    seconds = max(float(base), sum(len(s) / audio.SR for s in spoken) + 1.6)
    seed = int(job.get("seed") or 1)
    bed = None
    if choice == "custom" and user is not None:
        samples, bpm, first = user
        repeat = np.resize(samples, int(seconds * audio.SR))
        bed, beats = repeat, music.beat_grid(bpm, seconds, first)
    else:
        style = default if choice in ("auto", "none", "custom") else choice
        bed, beats = music.compose_track(style, seconds, seed)
    if template == "transform":
        bed = music.add_drop(bed, min(beats, key=lambda b: abs(b - seconds * 0.42)), seed)
    if choice == "none":
        bed = None
    if bed is None and not spoken:
        return beats, None, seconds
    placed = []
    if spoken:
        placed.append((0.35, spoken[0]))
        if len(spoken) > 1:
            placed.append((seconds - len(spoken[-1]) / audio.SR - 0.25, spoken[-1]))
    effects = [(max(0.0, b - 0.1), "whoosh") for b in beats[4::4]]
    total = bed if bed is not None else np.zeros(int(seconds * audio.SR))
    if spoken:
        mixed, _ = audio.mix(seconds, placed, effects[:3], total, seed)
    else:  # chỉ nhạc: để nhạc to, không hạ như khi có giọng
        mixed = total.copy()
        fade = int(0.6 * audio.SR)
        mixed[-fade:] *= np.linspace(1, 0, fade)
    wav = work / f"{job['id']}.wav"
    audio.write_wav(wav, mixed)
    return beats, str(wav), seconds


def compose_promo(payload: dict[str, Any]) -> dict[str, Any]:
    ffmpeg = mc.find_tool("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("Chưa có ffmpeg")
    clock = time.monotonic()
    photos: list[str] = payload["photos"]
    person = payload.get("person") or ""
    preview = bool(payload.get("preview"))
    aspect = str(payload.get("aspect") or "9:16")
    w, h = _SIZES.get(aspect, _SIZES["9:16"])
    fps = 30
    if preview:
        w, h, fps = w // 3, h // 3, 15
    work = mc.new_work_dir()
    warm = Assets(
        {"photos": photos, "person": person}
    )  # tách nền một lần; tiến trình con đọc cache
    user = None
    if payload.get("music") == "custom" and payload.get("music_file"):
        samples = audio.load_audio(ffmpeg, Path(payload["music_file"]))
        bpm, grid = music.detect_beats(samples[: audio.SR * 60])
        user = (samples, bpm, grid[0] if grid else 0.0)
    jobs = []
    for n, spec in enumerate(payload["items"]):
        template = spec["template"] if spec.get("template") in TEMPLATES else "commercial"
        job = {
            "id": f"{n:02d}-{template}",
            "template": template,
            "style": spec.get("style") or payload.get("style") or "trending",
            "photos": photos,
            "person": person,
            "animate": bool(payload.get("animate")),
            "info": payload.get("info") or {},
            "mode": payload.get("mode") or "text",
            "music": payload.get("music") or "auto",
            "seed": int(spec.get("seed") or payload.get("seed") or 1),
            "width": w,
            "height": h,
            "fps": fps,
        }
        voices = (payload.get("voices") or {}).get(template) or []
        beats, wav, seconds = _soundtrack(
            ffmpeg, job, voices if job["mode"] == "voice" else [], user, work
        )
        job.update(
            beats=beats, audio=wav, duration=round(seconds, 3), out=str(work / f"{job['id']}.mp4")
        )
        jobs.append(job)

    def run(chunk: list[dict[str, Any]], n: int) -> None:
        spec_path = work / f"promo{n}.json"
        spec_path.write_text(json.dumps({"kind": "promo", "job": chunk}), encoding="utf-8")
        code, err = mc.run(
            [sys.executable, "-m", "providers.local_studio.render_cli", str(spec_path)],
            cwd=_ROOT,
            timeout=1200,
        )
        if code != 0 or not all(Path(j["out"]).is_file() for j in chunk):
            raise RuntimeError(f"Dựng video lỗi (mã {code}): {err}")

    chunks = [jobs[n::_WORKERS] for n in range(_WORKERS) if jobs[n::_WORKERS]]
    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        list(pool.map(run, chunks, range(len(chunks))))
    videos = [
        {
            "path": j["out"],
            "template": j["template"],
            "style": j["style"],
            "duration_sec": j["duration"],
        }
        for j in jobs
    ]
    return {"videos": videos, "color": warm.color, "seconds": round(time.monotonic() - clock, 1)}
