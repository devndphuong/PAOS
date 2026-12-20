# ruff: noqa: PLR2004, PLR0917, PLR0915 — hằng số bố cục đọc dễ hơn khi nằm tại chỗ vẽ
"""Dựng "phim bán hàng" 2-3 phút (ADR-0045): mỗi đoạn một kiểu cảnh, dựng song song rồi nối.

Người mẫu chuyển động là đoạn quay THẬT người dùng đưa vào; ô nào trống thì dùng ảnh thay."""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import skia

from providers import media_common as mc
from providers.local_studio import audio
from providers.local_studio.gfx import Canvas, Fonts, caption_chunks, to_skia, word_timings, wrap
from providers.local_studio.lookbook import (
    Item,
    Stage,
    cutout_rgba,
    ease,
    load_item,
    load_rgba,
    mix_color,
)

_ROOT = Path(__file__).resolve().parents[2]
_VERSION = "3"
_SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
_LEAD = 0.2
_WORKERS = 3
_PITCH = {"host": 1.0, "kid": 1.2, "deep": 0.85, "old": 0.93}
_SKITS = ("alive", "chat", "court", "news")
_SAMPLING = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
_WHITE, _INK = 0xFFFFFFFF, 0xFF17171C


def paint(color: int, alpha: float = 1.0, **kw: Any) -> Any:
    p = skia.Paint(Color=color, AntiAlias=True, **kw)
    p.setAlphaf(max(0.0, min(1.0, alpha * ((color >> 24) & 255) / 255)))
    return p


class Clip:
    """Đoạn quay của người dùng: giải mã tuần tự, phủ kín khung, lặp nếu ngắn."""

    def __init__(self, ffmpeg: str, path: str, w: int, h: int, fps: int) -> None:
        self.w, self.h = w, h
        vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={fps}"
        cmd = [ffmpeg, "-v", "error", "-stream_loop", "-1", "-i", path, "-an", "-vf", vf]
        cmd += ["-pix_fmt", "rgba", "-f", "rawvideo", "-"]
        self.proc = subprocess.Popen(  # noqa: S603
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        )
        self.image: Any = None

    def next(self) -> Any:
        raw = self.proc.stdout.read(self.w * self.h * 4) if self.proc.stdout else b""
        if len(raw) == self.w * self.h * 4:
            frame = np.frombuffer(raw, np.uint8).reshape(self.h, self.w, 4)
            self.image = to_skia(frame.copy())
        return self.image

    def close(self) -> None:
        self.proc.kill()
        self.proc.wait()


class Media:
    """Tư liệu dùng chung giữa các đoạn trong một tiến trình (ảnh tách nền nạp một lần)."""

    def __init__(self) -> None:
        self.items: dict[str, Item] = {}
        self.photos: dict[str, Any] = {}

    def item(self, path: str) -> Item:
        if path not in self.items:
            self.items[path] = load_item(Path(path), random.Random(7), [])  # noqa: S311
        return self.items[path]

    def photo(self, path: str) -> Any:
        if path not in self.photos:
            self.photos[path] = to_skia(np.ascontiguousarray(load_rgba(Path(path))))
        return self.photos[path]


class Scene:
    def __init__(self, job: dict[str, Any], media: Media, ffmpeg: str, c: Any, fonts: Fonts):
        self.job, self.media, self.c, self.fonts = job, media, c, fonts
        self.seg: dict[str, Any] = job["segment"]
        self.data: dict[str, Any] = self.seg.get("data") or {}
        self.kind = str(self.seg.get("kind") or "model")
        self.dur = float(job["duration"])
        self.index = int(job["index"])
        w, h = int(job["width"]), int(job["height"])
        self.scale = min(w, h) / 1080
        self.dw, self.dh = w / self.scale, h / self.scale
        self.lead = media.item(job["photos"][0])
        self.colors = self.lead.palette
        self.words = word_timings(
            str(self.seg.get("line") or ""), float(job.get("voice_sec") or 0), _LEAD
        )
        self.clip: Clip | None = None
        self.source = self._resolve(str(self.seg.get("media") or "auto"))
        if self.source[0] == "clip":
            self.clip = Clip(ffmpeg, self.source[1], w, h, int(job["fps"]))
        self.stage = Stage(c, self.dw, self.dh, fonts)

    def close(self) -> None:
        if self.clip is not None:
            self.clip.close()

    def _resolve(self, ref: str) -> tuple[str, str]:
        photos: list[str] = self.job["photos"]
        clips: dict[str, str] = self.job.get("clips") or {}
        person = self.job.get("model_photo") or ""
        kind, _, name = ref.partition(":")
        if kind == "photo":
            return "product", photos[int(name or 0) % len(photos)]
        if kind == "clip" and name in clips:
            return "clip", clips[name]
        # ô quay còn trống: mượn đoạn khác, rồi ảnh người mẫu, cuối cùng là ảnh sản phẩm
        if clips:
            ordered = [clips[k] for k in sorted(clips)]
            return "clip", ordered[self.index % len(ordered)]
        if person and self.index % 2 == 0:
            return "person", person
        return "product", photos[self.index % len(photos)]

    # --- khối vẽ chung -------------------------------------------------------------------------
    def text_block(
        self,
        value: str,
        cx: float,
        y: float,
        size: float,
        color: int = _WHITE,
        width: float = 900,
        alpha: float = 1.0,
        weight: str = "ExtraBold",
        max_lines: int = 4,
    ) -> float:
        """Chữ căn giữa tự xuống dòng, thu nhỏ cho vừa. Trả chiều cao đã dùng."""
        if not value:
            return 0.0
        while True:
            font = self.fonts.get(size, weight)
            lines = wrap(value, font, width)
            if len(lines) <= max_lines or size < 24:
                break
            size *= 0.92
        for i, line in enumerate(lines):
            self.c.drawString(
                line,
                cx - font.measureText(line) / 2,
                y + i * size * 1.22,
                font,
                paint(color, alpha),
            )
        return len(lines) * size * 1.22

    def box(
        self, x: float, y: float, w: float, h: float, color: int, radius: float = 30, **kw: Any
    ) -> None:
        self.c.drawRoundRect(skia.Rect.MakeXYWH(x, y, w, h), radius, radius, paint(color, **kw))

    def backdrop(self, dark: bool = False) -> None:
        base = self.colors[min(1, len(self.colors) - 1)]
        if dark:
            self.stage.gradient(mix_color(base, 0xFF101018, 0.72), 0xFF07070B)
        else:
            self.stage.gradient(0xFFF6F3EE, mix_color(base, 0xFFEDE7DD, 0.72))

    def cover(
        self, image: Any, zoom: float = 1.0, dx: float = 0, dy: float = 0, p: Any = None
    ) -> None:
        k = max(self.dw / image.width(), self.dh / image.height()) * zoom
        w, h = image.width() * k, image.height() * k
        rect = skia.Rect.MakeXYWH((self.dw - w) / 2 + dx, (self.dh - h) / 2 + dy, w, h)
        self.c.drawImageRect(image, rect, _SAMPLING, p)

    def full(self, t: float, p: Any = None) -> None:
        """Tư liệu chính phủ kín khung: đoạn quay, ảnh người mẫu, hoặc ảnh sản phẩm trên nền."""
        u = t / self.dur
        kind, path = self.source
        if kind == "clip" and self.clip is not None:
            image = self.clip.next()
            if image is not None:
                self.cover(image, 1.0 + 0.05 * u, p=p)
                return
        if kind == "person":
            self.cover(self.media.photo(path), 1.04 + 0.1 * u, dy=30 - 60 * u, p=p)
            return
        # mỗi đoạn một kiểu trưng bày để không lặp: xoay 3D, cận thân áo, sân khấu tối
        item = self.media.item(path if kind == "product" else self.job["photos"][0])
        look = self.index % 3
        self.backdrop(dark=look == 2)
        if look == 1:
            self.stage.fit(
                item, self.dw / 2, self.dh * 0.6 - 60 * u, self.dw * 1.25, self.dh * 0.86
            )
            return
        if look == 2:
            self.stage.spotlight(self.dw / 2, self.dh * 0.36, self.dh * 0.45, 0x55FFF4DC)
        self.stage.theta = math.sin(t * 1.1) * 0.45
        width = min(self.dw * 0.8, self.dh * 0.56 * item.w / item.h)
        self.stage.plane(item, 0, math.sin(t * 1.6) * 14, width * (0.95 + 0.08 * u))
        self.stage.theta = 0.0

    def head(self, t: float, y: float | None = None, size: float = 68) -> None:
        value = str(self.seg.get("head") or "")
        if not value:
            return
        y = self.dh * 0.1 if y is None else y
        font = self.fonts.get(size)
        width = min(self.dw * 0.9, font.measureText(value) + 80)
        u = ease(t / 0.35)
        self.box((self.dw - width) / 2, y - size * 1.05, width, size * 1.5, 0xCC111116, 40, alpha=u)
        self.text_block(
            value, self.dw / 2, y + (1 - u) * 24, size, width=width - 60, alpha=u, max_lines=1
        )

    def subtitles(self, t: float) -> None:
        for chunk in caption_chunks(self.words):
            if not chunk[0]["start"] <= t < chunk[-1]["end"] + 0.2:
                continue
            font = self.fonts.get(52)
            lines = wrap(" ".join(w["w"] for w in chunk), font, self.dw * 0.84)
            y = self.dh * 0.84
            index = 0
            for line in lines:
                parts = line.split()
                x = (self.dw - font.measureText(line)) / 2
                for part in parts:
                    word = chunk[min(index, len(chunk) - 1)]
                    active = word["start"] <= t < word["end"]
                    wide = font.measureText(part)
                    if active:
                        self.box(x - 8, y - 48, wide + 16, 64, self.colors[0] | 0xFF000000, 14)
                    outline = paint(0xCC000000, Style=skia.Paint.kStroke_Style, StrokeWidth=9)
                    self.c.drawString(part, x, y, font, outline)
                    self.c.drawString(part, x, y, font, paint(_WHITE))
                    x += font.measureText(part + " ")
                    index += 1
                y += 68
            return

    def mini(self, cx: float, cy: float, w: float, h: float, bob: float = 0.0) -> None:
        self.stage.fit(self.lead, cx, cy + bob, w, h)

    def character(self, n: int, cx: float, cy: float, size: float, t: float, talking: bool) -> None:
        """Một mảng họa tiết biến thành nhân vật: nhún nhảy, có mắt và miệng."""
        hop = abs(math.sin(t * (6.0 if talking else 2.2) + n)) * (34 if talking else 14)
        squash = 1 + 0.06 * math.sin(t * 9 + n) * (1 if talking else 0.3)
        self.c.save()
        self.c.translate(cx, cy - hop)
        self.c.rotate(math.sin(t * 3 + n * 2) * (7 if talking else 3))
        self.c.scale(1 / squash, squash)
        if self.lead.patches:
            part = self.lead.patches[n % len(self.lead.patches)]
            k = size / max(part.w, part.h)
            rect = skia.Rect.MakeXYWH(-part.w * k / 2, -part.h * k / 2, part.w * k, part.h * k)
            shade = skia.ImageFilters.DropShadow(8, 18, 14, 14, 0x66000000)
            self.c.drawImageRect(part.image, rect, _SAMPLING, skia.Paint(ImageFilter=shade))
        else:
            self.c.drawCircle(0, 0, size / 2, paint(self.colors[n % len(self.colors)]))
        eye, gap = size * 0.11, size * 0.16
        look = math.sin(t * 1.7 + n) * eye * 0.3
        for side in (-1, 1):
            self.c.drawCircle(side * gap, -size * 0.08, eye, paint(_WHITE))
            self.c.drawCircle(
                side * gap,
                -size * 0.08,
                eye,
                paint(_INK, Style=skia.Paint.kStroke_Style, StrokeWidth=4),
            )
            self.c.drawCircle(side * gap + look, -size * 0.07, eye * 0.5, paint(_INK))
        opening = (0.02 + 0.09 * abs(math.sin(t * 13))) * size if talking else 0.025 * size
        mouth = skia.Rect.MakeXYWH(-size * 0.11, size * 0.1, size * 0.22, opening)
        self.c.drawOval(mouth, paint(0xFF5A1020))
        self.c.restore()

    def bubble(
        self, text: str, cx: float, y: float, width: float, size: float = 46, alpha: float = 1.0
    ) -> float:
        font = self.fonts.get(size, "Bold")
        lines = wrap(text, font, width - 70)
        height = len(lines) * size * 1.22 + 56
        self.box(cx - width / 2, y, width, height, _WHITE, 40, alpha=alpha)
        for i, line in enumerate(lines):
            self.c.drawString(
                line,
                cx - font.measureText(line) / 2,
                y + 62 + i * size * 1.22,
                font,
                paint(_INK, alpha),
            )
        return height

    # --- từng kiểu đoạn ------------------------------------------------------------------------
    def draw(self, t: float) -> None:
        getattr(self, f"k_{self.kind}", self.k_model)(t)
        if self.kind not in ("chat", "comment", "alive", "offer"):
            self.subtitles(t)
        # thanh tiến độ cả phim + nhãn tiểu phẩm
        done = (self.index + t / self.dur) / max(1, int(self.job["count"]))
        self.box(0, 0, self.dw * done, 10, self.colors[0] | 0xFF000000, 0)
        if self.kind in _SKITS:
            font = self.fonts.get(28, "Bold")
            self.box(30, 34, font.measureText("Tiểu phẩm") + 40, 50, 0x99000000, 25)
            self.c.drawString("Tiểu phẩm", 50, 69, font, paint(_WHITE))
        brand = str(self.job.get("brand") or "")
        if brand:
            font = self.fonts.get(32, "Bold")
            self.c.drawString(brand, 40, self.dh - 44, font, paint(_WHITE, 0.85))
        fade = 1 - ease(t / 0.18)
        if fade > 0 and self.index:  # đoạn đầu không lóe: khung đầu là ảnh bìa video
            self.c.drawPaint(paint(_WHITE, 0.8 * fade))

    def k_model(self, t: float) -> None:
        self.full(t)
        self.head(t)

    def k_hook(self, t: float) -> None:
        self.full(t)
        self.c.drawPaint(paint(0x80000000))
        value = str(self.seg.get("head") or "")
        u = ease(t / 0.4)
        self.c.save()
        self.c.translate(self.dw / 2, self.dh * 0.42)
        pop = 0.7 + 0.3 * u + 0.02 * math.sin(t * 5)
        self.c.scale(pop, pop)
        self.text_block(value, 0, 0, 120, width=self.dw * 0.88, alpha=u, max_lines=3)
        self.c.restore()

    def k_chapter(self, t: float) -> None:
        self.backdrop(dark=True)
        self.stage.spotlight(self.dw / 2, self.dh * 0.62, self.dh * 0.4, 0x55FFF4DC)
        self.mini(self.dw / 2, self.dh * 0.64, self.dw * 0.6, self.dh * 0.36, math.sin(t * 2) * 16)
        self.text_block(
            str(self.seg.get("head")),
            self.dw / 2,
            self.dh * 0.24,
            96,
            width=self.dw * 0.86,
            alpha=ease(t / 0.4),
        )
        for i in range(3):
            on = t > (i + 1) * self.dur / 4
            self.c.drawCircle(
                self.dw / 2 + (i - 1) * 70, self.dh * 0.4, 16, paint(_WHITE, 1.0 if on else 0.25)
            )

    def k_detail(self, t: float) -> None:
        if self.source[0] == "clip":
            self.k_model(t)
            return
        self.backdrop(dark=True)
        item = self.lead
        rx, ry = self.data.get("region") or (0.5, 0.5)
        zoom = 1.2 + (float(self.data.get("zoom") or 2.6) - 1.2) * ease(t / 1.2)
        side = min(self.dw * 0.92, self.dh * 0.56)
        left, top = (self.dw - side) / 2, self.dh * 0.2
        frame = skia.Rect.MakeXYWH(left, top, side, side)
        self.c.save()
        self.c.clipRRect(skia.RRect.MakeRectXY(frame, 48, 48), True)
        self.c.drawPaint(paint(0xFFF4F1EC))
        k = side / item.w * zoom
        x = left + side / 2 - rx * item.w * k + math.sin(t * 0.9) * 14
        y = top + side / 2 - ry * item.h * k
        self.c.drawImageRect(
            item.image, skia.Rect.MakeXYWH(x, y, item.w * k, item.h * k), _SAMPLING
        )
        self.c.restore()
        ring = paint(self.colors[0] | 0xFF000000, Style=skia.Paint.kStroke_Style, StrokeWidth=10)
        self.c.drawCircle(self.dw / 2, top + side / 2, side * 0.2 + 10 * math.sin(t * 4), ring)
        self.c.drawRoundRect(
            frame, 48, 48, paint(_WHITE, Style=skia.Paint.kStroke_Style, StrokeWidth=8)
        )
        inset = min(220.0, self.dh * 0.14)
        self.box(self.dw - inset - 40, top + side - inset * 0.3, inset, inset * 1.15, _WHITE, 24)
        self.stage.fit(
            item,
            self.dw - inset / 2 - 40,
            top + side - inset * 0.3 + inset * 0.57,
            inset * 0.9,
            inset,
            shadow=0,
        )
        self.head(t)

    def k_alive(self, t: float) -> None:
        self.backdrop(dark=True)
        self.stage.spotlight(self.dw / 2, self.dh * 0.5, self.dh * 0.5, 0x44FFF4DC)
        self.mini(self.dw / 2, self.dh * 0.52, self.dw * 0.55, self.dh * 0.34)
        speaker = int(self.data.get("speaker") or 0) % 4
        spots = [(0.2, 0.34), (0.8, 0.34), (0.2, 0.72), (0.8, 0.72)]
        talking = _LEAD <= t < _LEAD + float(self.job.get("voice_sec") or 0)
        for n, (x, y) in enumerate(spots):
            if n != speaker:
                self.character(n, self.dw * x, self.dh * y, 210, t, False)
        u = ease(t / 0.4)
        x, y = spots[speaker]
        cx = self.dw * (x + (0.5 - x) * 0.45 * u)
        cy = self.dh * (y + (0.64 - y) * 0.45 * u)
        self.character(speaker, cx, cy, 210 + 170 * u, t, talking)
        self.bubble(str(self.seg.get("line")), self.dw / 2, self.dh * 0.07, self.dw * 0.9, alpha=u)

    def k_court(self, t: float) -> None:
        self.stage.gradient(0xFF4A2A18, 0xFF1E0F08)
        for i in range(9):
            self.box(
                i * self.dw / 9 + 6, self.dh * 0.13, self.dw / 9 - 12, self.dh * 0.55, 0x22FFFFFF, 8
            )
        role = str(self.data.get("role") or "")
        self.box(self.dw * 0.25, self.dh * 0.14, self.dw * 0.5, 80, 0xFFE9C58B, 14)
        self.text_block(role.upper(), self.dw / 2, self.dh * 0.14 + 56, 44, _INK, max_lines=1)
        patch = self.data.get("patch")
        cy = self.dh * 0.47
        if patch is not None and self.lead.patches:
            self.box(self.dw / 2 - 300, cy - 320, 600, 640, 0xFFF4EFE4, 24)
            self.character(int(patch), self.dw / 2, cy, 420, t, False)
        else:
            self.mini(self.dw / 2, cy, self.dw * 0.72, self.dh * 0.42, math.sin(t * 1.5) * 8)
        self.box(0, self.dh * 0.68, self.dw, self.dh * 0.32, 0xFF2B170C, 0)
        self.box(0, self.dh * 0.68, self.dw, 14, 0xFFB98A55, 0)
        self.head(t, self.dh * 0.74, 60)
        stamp = str(self.data.get("stamp") or "")
        if stamp and t > self.dur * 0.45:
            u = ease((t - self.dur * 0.45) / 0.25)
            font = self.fonts.get(130)
            wide = font.measureText(stamp)
            self.c.save()
            self.c.translate(self.dw / 2, cy)
            self.c.rotate(-14)
            self.c.scale(2.4 - 1.4 * u, 2.4 - 1.4 * u)
            red = 0xFFD7263D
            self.c.drawRoundRect(
                skia.Rect.MakeXYWH(-wide / 2 - 40, -120, wide + 80, 170),
                24,
                24,
                paint(red, u, Style=skia.Paint.kStroke_Style, StrokeWidth=14),
            )
            self.c.drawString(stamp, -wide / 2, 10, font, paint(red, u))
            self.c.restore()

    def k_board(self, t: float) -> None:
        self.stage.gradient(0xFF9A7248, 0xFF6E4E2F)
        rng = random.Random(5)  # noqa: S311
        for _ in range(500):
            self.c.drawCircle(
                rng.uniform(0, self.dw),
                rng.uniform(0, self.dh),
                rng.uniform(2, 5),
                paint(0x33000000),
            )
        clues = int(self.data.get("clues") or 1)
        spots = [(0.25, 0.27, -8), (0.74, 0.31, 6), (0.27, 0.64, 5), (0.73, 0.66, -6)]
        hub = (self.dw / 2, self.dh * 0.47)
        for n in range(clues):
            x, y, _a = spots[n]
            grow = ease((t - 0.3) / 0.8) if n == clues - 1 else 1.0
            end = (hub[0] + (self.dw * x - hub[0]) * grow, hub[1] + (self.dh * y - hub[1]) * grow)
            self.c.drawLine(
                hub[0],
                hub[1],
                end[0],
                end[1],
                paint(0xFFD7263D, Style=skia.Paint.kStroke_Style, StrokeWidth=8),
            )
        self.box(hub[0] - 170, hub[1] - 200, 340, 400, _WHITE, 12)
        if clues >= 4:
            self.mini(hub[0], hub[1], 310, 370)
        else:
            self.text_block("?", hub[0], hub[1] + 90, 260, 0xFF333340, max_lines=1)
        for n in range(clues):
            x, y, angle = spots[n]
            u = ease((t - 0.5) / 0.4) if n == clues - 1 else 1.0
            self.c.save()
            self.c.translate(self.dw * x, self.dh * y)
            self.c.rotate(angle)
            self.c.scale(1.5 - 0.5 * u, 1.5 - 0.5 * u)
            self.box(-150, -170, 300, 340, _WHITE, 8, alpha=u)
            if n == 2:
                self.c.drawLine(
                    0,
                    -110,
                    0,
                    -50,
                    paint(0xFFB98A55, Style=skia.Paint.kStroke_Style, StrokeWidth=10),
                )
                self.c.drawPath(
                    _hanger(0, -10, 100),
                    paint(_INK, u, Style=skia.Paint.kStroke_Style, StrokeWidth=10),
                )
            else:
                self.character(n, 0, -10, 220, 0.0, False)
            self.c.drawCircle(0, -160, 18, paint(0xFFD7263D))
            self.c.restore()
        self.head(t)

    def k_quiz(self, t: float) -> None:
        self.backdrop(dark=True)
        self.mini(self.dw / 2, self.dh * 0.3, self.dw * 0.5, self.dh * 0.26, math.sin(t * 2) * 10)
        self.head(t, self.dh * 0.1)
        options = [str(o) for o in self.data.get("options") or []]
        answer = int(self.data.get("answer", -1))
        reveal = answer >= 0 and t > self.dur - 1.3
        left = max(0.0, self.dur - 1.3 - t)
        ring = paint(0xFFFFD60A, Style=skia.Paint.kStroke_Style, StrokeWidth=14)
        cx, cy = self.dw / 2, self.dh * 0.485
        self.c.drawArc(
            skia.Rect.MakeXYWH(cx - 60, cy - 60, 120, 120),
            -90,
            360 * min(1.0, left / max(1.0, self.dur - 1.3)),
            False,
            ring,
        )
        self.text_block(str(min(9, math.ceil(left))), cx, cy + 24, 66, max_lines=1)
        for i, option in enumerate(options[:3]):
            y = self.dh * 0.55 + i * min(130.0, self.dh * 0.085)
            u = ease((t - 0.2 - i * 0.15) / 0.3)
            color = 0xFF1FA463 if reveal and i == answer else _WHITE
            self.box(
                self.dw * 0.1 + (1 - u) * 500,
                y,
                self.dw * 0.8,
                104,
                color,
                52,
                alpha=1.0 if not reveal or i == answer else 0.35,
            )
            self.text_block(
                f"{'ABC'[i]}.  {option}",
                self.dw / 2 + (1 - u) * 500,
                y + 68,
                46,
                _WHITE if color != _WHITE else _INK,
                width=self.dw * 0.72,
                max_lines=1,
            )

    def k_stats(self, t: float) -> None:
        self.backdrop(dark=True)
        self.mini(self.dw / 2, self.dh * 0.36, self.dw * 0.6, self.dh * 0.32, math.sin(t * 2) * 12)
        self.head(t)
        level = self.data.get("level")
        if level:
            label = "MAX" if int(level) > 9 else f"LV {level}"
            self.box(self.dw - 230, self.dh * 0.16, 180, 90, 0xFFFFD60A, 45)
            self.text_block(label, self.dw - 140, self.dh * 0.16 + 62, 48, _INK, max_lines=1)
        for i, (name, value) in enumerate(self.data.get("stats") or []):
            y = self.dh * 0.58 + i * 130
            u = ease((t - 0.3 - i * 0.25) / 0.9)
            font = self.fonts.get(40, "Bold")
            self.c.drawString(str(name), 100, y, font, paint(_WHITE))
            if isinstance(value, int | float):
                shown = f"{round(value * u)}"
                self.c.drawString(
                    shown, self.dw - 100 - font.measureText(shown), y, font, paint(_WHITE)
                )
                self.box(100, y + 20, self.dw - 200, 34, 0x33FFFFFF, 17)
                self.box(
                    100,
                    y + 20,
                    (self.dw - 200) * min(1.0, value / 100) * u,
                    34,
                    self.colors[min(2, len(self.colors) - 1)] | 0xFF000000,
                    17,
                )
            else:
                self.box(100, y + 18, self.dw - 200, 80, 0x22FFFFFF, 24, alpha=1.0)
                self.text_block(
                    str(value), self.dw / 2, y + 72, 42, width=self.dw - 240, alpha=u, max_lines=1
                )

    def k_palette(self, t: float) -> None:
        self.backdrop()
        self.mini(self.dw / 2, self.dh * 0.4, self.dw * 0.7, self.dh * 0.4, math.sin(t * 1.5) * 10)
        self.head(t)
        width = (self.dw - 160) / len(self.colors)
        for i, color in enumerate(self.colors):
            u = ease((t - 0.3 - i * 0.18) / 0.4)
            self.box(
                80 + i * width + 8,
                self.dh * 0.66 + (1 - u) * 300,
                width - 16,
                190,
                color | 0xFF000000,
                24,
                alpha=u,
            )

    def k_chat(self, t: float) -> None:
        self.stage.gradient(0xFF2B2440, 0xFF0F0C1C)
        x, w = self.dw * 0.07, self.dw * 0.86
        top, bottom = self.dh * 0.09, self.dh * 0.93
        self.box(x, top, w, bottom - top, 0xFFF2F2F7, 70)
        self.box(x, top, w, 130, _WHITE, 70)
        self.c.drawCircle(x + 90, top + 66, 40, paint(self.colors[0] | 0xFF000000))
        self.c.drawString(
            "Hội bạn thân", x + 155, top + 82, self.fonts.get(42, "Bold"), paint(_INK)
        )
        messages = self.data.get("messages") or []
        font = self.fonts.get(40, "Bold")
        blocks = []
        for who, text in messages:
            lines = wrap(str(text), font, w * 0.66)
            blocks.append((int(who), lines, len(lines) * 50 + 44))
        y = bottom - 60
        for i in range(len(blocks) - 1, -1, -1):
            who, lines, height = blocks[i]
            newest = i == len(blocks) - 1
            u = ease((t - 0.45) / 0.3) if newest else 1.0
            wide = max(font.measureText(line) for line in lines) + 60
            bx = x + w - wide - 30 if who else x + 30
            y -= height + 22
            if y < top + 150:
                break
            if newest and u <= 0:
                for dot in range(3):
                    self.c.drawCircle(
                        bx + 40 + dot * 34,
                        y + height / 2 + 8 * math.sin(t * 14 + dot),
                        11,
                        paint(0xFF9A9AA5),
                    )
                continue
            self.box(bx, y + (1 - u) * 40, wide, height, 0xFF2F6FED if who else _WHITE, 34, alpha=u)
            for n, line in enumerate(lines):
                self.c.drawString(
                    line,
                    bx + 30,
                    y + 54 + n * 50 + (1 - u) * 40,
                    font,
                    paint(_WHITE if who else _INK, u),
                )

    def k_versus(self, t: float) -> None:
        half = self.dh / 2
        for i, key in enumerate(("a", "b")):
            base = self.colors[(i * 2) % len(self.colors)]
            top = i * half
            self.box(0, top, self.dw, half, mix_color(base, 0xFF15151C, 0.25), 0)
            u = ease((t - 0.1 - i * 0.2) / 0.5)
            slide = (1 - u) * (self.dw if i else -self.dw)
            self.stage.fit(
                self.lead, self.dw / 2 + slide, top + half * 0.45, self.dw * 0.55, half * 0.66
            )
            self.box(self.dw * 0.12 + slide, top + half * 0.8, self.dw * 0.76, 96, _WHITE, 48)
            self.text_block(
                f"{'AB'[i]}.  {self.data.get(key, '')}",
                self.dw / 2 + slide,
                top + half * 0.8 + 64,
                48,
                _INK,
                width=self.dw * 0.68,
                max_lines=1,
            )
        grow = 1 + 0.06 * math.sin(t * 6)
        self.c.drawCircle(self.dw / 2, half, 90 * grow, paint(0xFFFFD60A))
        self.text_block("VS", self.dw / 2, half + 32, 90, _INK, max_lines=1)
        self.head(t, self.dh * 0.07, 54)

    def k_eras(self, t: float) -> None:
        era = str(self.data.get("era") or "film")
        matrices = {
            "80s": [1.1, 0, 0.2, 0, 0, 0, 0.85, 0.1, 0, 0, 0.1, 0.1, 1.2, 0, 0.02, 0, 0, 0, 1, 0],
            "film": [
                0.39,
                0.60,
                0.15,
                0,
                0.03,
                0.31,
                0.62,
                0.13,
                0,
                0.01,
                0.24,
                0.47,
                0.14,
                0,
                0,
                0,
                0,
                0,
                1,
                0,
            ],
            "y2k": [
                1.35,
                -0.2,
                -0.1,
                0,
                0.02,
                -0.1,
                1.3,
                -0.1,
                0,
                0.02,
                -0.1,
                -0.2,
                1.45,
                0,
                0.04,
                0,
                0,
                0,
                1,
                0,
            ],
            "mono": [0.3, 0.6, 0.1, 0, 0, 0.3, 0.6, 0.1, 0, 0, 0.3, 0.6, 0.1, 0, 0, 0, 0, 0, 1, 0],
            "future": [
                0.6,
                0.1,
                0.1,
                0,
                0,
                0.1,
                1.0,
                0.2,
                0,
                0.04,
                0.2,
                0.3,
                1.3,
                0,
                0.1,
                0,
                0,
                0,
                1,
                0,
            ],
        }
        grade = skia.Paint(ColorFilter=skia.ColorFilters.Matrix(matrices[era]))
        self.c.saveLayer(None, grade)
        self.full(t)
        self.c.restore()
        rng = random.Random(int(t * 24))  # noqa: S311
        if era == "80s":
            for y in range(0, int(self.dh), 9):
                self.box(0, y, self.dw, 3, 0x33000000, 0)
            self.box(0, (t * 420) % self.dh, self.dw, 26, 0x33FF4FD8, 0)
        elif era == "film":
            for _ in range(700):
                self.c.drawCircle(
                    rng.uniform(0, self.dw), rng.uniform(0, self.dh), 2, paint(0x55FFFFFF)
                )
        elif era == "y2k":
            for i in range(14):
                spin = random.Random(i)  # noqa: S311
                size = 20 + 24 * abs(math.sin(t * 3 + i))
                self.c.drawPath(
                    _star(spin.uniform(40, self.dw - 40), spin.uniform(200, self.dh - 300), size),
                    paint(0xFFFFF27A),
                )
        elif era == "future":
            grid = paint(0x6600E5FF, Style=skia.Paint.kStroke_Style, StrokeWidth=3)
            horizon = self.dh * 0.72
            for i in range(-8, 9):
                self.c.drawLine(self.dw / 2 + i * 30, horizon, self.dw / 2 + i * 210, self.dh, grid)
            for i in range(9):
                y = horizon + (((i + t * 1.5) % 9) / 9) ** 2 * (self.dh - horizon)
                self.c.drawLine(0, y, self.dw, y, grid)
        self.head(t)

    def k_news(self, t: float) -> None:
        self.full(t)
        u = ease(t / 0.4)
        self.box(0, self.dh * 0.68, self.dw * u, 108, 0xFFC8102E, 0)
        self.text_block(
            str(self.seg.get("head")), self.dw / 2, self.dh * 0.68 + 74, 56, alpha=u, max_lines=1
        )
        self.box(0, self.dh * 0.68 + 108, self.dw, 62, 0xF5101018, 0)
        ticker = f"  •  {self.job.get('name', '')}  •  BẢN TIN TỦ ĐỒ" * 4
        self.c.drawString(
            ticker,
            -((t * 160) % 700),
            self.dh * 0.68 + 150,
            self.fonts.get(34, "Bold"),
            paint(_WHITE),
        )
        self.box(40, 110, 190, 66, 0xFFC8102E, 12)
        self.c.drawCircle(78, 143, 12, paint(_WHITE, 0.4 + 0.6 * abs(math.sin(t * 3))))
        self.c.drawString("TIN MỚI", 100, 156, self.fonts.get(32), paint(_WHITE))

    def k_calendar(self, t: float) -> None:
        self.full(t)
        u = ease(t / 0.45)
        y = 90 - (1 - u) * 300
        self.box(60, y, 420, 260, _WHITE, 36)
        self.box(60, y, 420, 82, 0xFFD7263D, 36)
        self.text_block("LỊCH PHỐI", 270, y + 58, 38, max_lines=1)
        self.text_block(str(self.seg.get("head")), 270, y + 170, 72, _INK, width=380, max_lines=1)
        day = int(self.data.get("day") or 0)
        for i in range(7):
            self.c.drawCircle(
                120 + i * 50, y + 218, 14, paint(0xFFD7263D if i <= day else 0xFFD0D0D8)
            )

    def k_comment(self, t: float) -> None:
        self.backdrop()
        self.head(t, self.dh * 0.09, 50)
        u = ease(t / 0.4)
        self.box(60, self.dh * 0.13, 96, 96, self.colors[0] | 0xFF000000, 48, alpha=u)
        self.text_block("?", 108, self.dh * 0.13 + 70, 60, max_lines=1)
        self.bubble(
            str(self.data.get("question") or ""),
            self.dw / 2 + 70,
            self.dh * 0.13,
            self.dw * 0.74,
            alpha=u,
        )
        self.mini(
            self.dw / 2, self.dh * 0.48, self.dw * 0.55, self.dh * 0.3, math.sin(t * 1.8) * 10
        )
        words = str(self.seg.get("line")).split()
        spoken = max(0.5, float(self.job.get("voice_sec") or 1))
        shown = " ".join(words[: max(1, int(len(words) * min(1.0, (t - _LEAD) / spoken)))])
        if t > _LEAD:
            self.bubble(shown, self.dw / 2, self.dh * 0.68, self.dw * 0.88, 44)

    def k_offer(self, t: float) -> None:
        if self.source[0] == "clip":
            self.full(t)
            self.c.drawPaint(paint(0x59000000))
        else:
            self.backdrop(dark=True)
            self.mini(
                self.dw / 2, self.dh * 0.36, self.dw * 0.72, self.dh * 0.38, math.sin(t * 2) * 12
            )
        self.text_block(
            str(self.job.get("name") or "").upper(), self.dw / 2, self.dh * 0.11, 72, max_lines=2
        )
        y = self.dh * 0.63
        price, sale = str(self.job.get("price") or ""), str(self.job.get("sale") or "")
        if sale and price:
            self.text_block(price, self.dw / 2, y, 54, 0xFFD0D0D8, max_lines=1)
            wide = self.fonts.get(54).measureText(price)
            self.box(
                (self.dw - wide) / 2 - 10,
                y - 24,
                (wide + 20) * ease((t - 0.4) / 0.4),
                8,
                0xFFFF3B52,
                4,
            )
        shown = sale or price
        if shown:
            self.text_block(shown, self.dw / 2, y + 140, 130, 0xFFFFD60A, max_lines=1)
        if self.job.get("sizes"):
            self.text_block(f"Size: {self.job['sizes']}", self.dw / 2, y + 215, 40, max_lines=1)
        cta = str(self.job.get("cta") or "")
        pulse = 1 + 0.04 * math.sin(t * 7)
        wide = min(self.dw * 0.86, self.fonts.get(56).measureText(cta) + 110) * pulse
        self.box((self.dw - wide) / 2, y + 260, wide, 120 * pulse, 0xFFFF3B52, 60)
        self.text_block(cta, self.dw / 2, y + 338, 56, width=wide - 60, max_lines=1)


def _star(cx: float, cy: float, r: float) -> Any:
    path = skia.Path()
    for i in range(8):
        radius = r if i % 2 == 0 else r * 0.3
        a = math.pi * i / 4
        point = (cx + radius * math.cos(a), cy + radius * math.sin(a))
        if i == 0:
            path.moveTo(*point)
        else:
            path.lineTo(*point)
    path.close()
    return path


def _hanger(cx: float, cy: float, size: float) -> Any:
    path = skia.Path()
    path.moveTo(cx, cy - size * 0.45)
    path.lineTo(cx - size, cy + size * 0.2)
    path.lineTo(cx + size, cy + size * 0.2)
    path.close()
    return path


def render_segments(jobs: list[dict[str, Any]], ffmpeg: str) -> None:
    """Dựng nhiều đoạn trong một tiến trình (ảnh chỉ nạp một lần)."""
    media, fonts = Media(), Fonts()
    canvas: Canvas | None = None
    for job in jobs:
        w, h, fps = int(job["width"]), int(job["height"]), int(job["fps"])
        canvas = canvas or Canvas(w, h)
        out = Path(job["out"])
        partial = out.with_name(f"{out.stem}.{os.getpid()}.part.mp4")
        cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}"]
        cmd += ["-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21"]
        cmd += ["-pix_fmt", "yuv420p", "-g", str(fps * 2), str(partial)]
        encoder = subprocess.Popen(cmd, stdin=subprocess.PIPE)  # noqa: S603
        scene: Scene | None = None
        try:
            assert encoder.stdin is not None  # noqa: S101
            with canvas.surface as c:
                scene = Scene(job, media, ffmpeg, c, fonts)
            for i in range(round(float(job["duration"]) * fps)):
                with canvas.surface as c:
                    c.save()
                    c.scale(scene.scale, scene.scale)
                    scene.draw(i / fps)
                    c.restore()
                encoder.stdin.write(canvas.frame().tobytes())
            encoder.stdin.close()
            if encoder.wait(timeout=600) != 0:
                raise RuntimeError("ffmpeg không mã hóa được đoạn")
        finally:
            if scene is not None:
                scene.close()
            if encoder.poll() is None:
                encoder.kill()
        partial.replace(out)


# --- ghép phim ------------------------------------------------------------------------------------
def _cache() -> Path:
    base = os.environ.get("PAOS_DATA_DIR")
    path = Path(base) / "cache" / "film" if base else Path(tempfile.gettempdir()) / "paos-film"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _stamp(path: str) -> str:
    stat = Path(path).stat()
    return f"{path}:{stat.st_size}:{stat.st_mtime_ns}"


def _voice_audio(ffmpeg: str, path: str, pitch: float, work: Path, index: int) -> Any:
    source = Path(path)
    if pitch != 1.0:  # đổi cao độ để tạo giọng nhân vật, giữ nguyên tốc độ đọc
        out = work / f"v{index}.wav"
        rate = f"asetrate={int(audio.SR * pitch)}"
        chain = f"aresample={audio.SR},{rate},aresample={audio.SR},atempo={1 / pitch:.4f}"
        code, err = mc.run([ffmpeg, "-y", "-v", "error", "-i", path, "-af", chain, str(out)])
        if code != 0:
            raise RuntimeError(f"đổi giọng lỗi: {err}")
        source = out
    return audio.load_audio(ffmpeg, source)


def _assemble(
    ffmpeg: str, parts: list[dict[str, Any]], out: Path, work: Path, seed: int, music: bool
) -> float:
    """Nối các đoạn đã dựng và trộn tiếng (giọng, nhạc, tiếng động) cho đúng dãy đó."""
    start, voices, effects = 0.0, [], []
    for part in parts:
        if part["voice"] is not None:
            voices.append((start + _LEAD, part["voice"]))
        effects.append((max(0.0, start - 0.15), "whoosh"))
        if part["kind"] in ("chat", "comment"):
            effects.append((start + 0.45, "pop"))
        if part["kind"] in ("hook", "court", "chapter"):
            effects.append((start + 0.15, "hit"))
        if part["kind"] == "offer":
            effects.append((start + 0.3, "shimmer"))
        start += part["duration"]
    total = round(start, 3)
    bed = audio.music(total, 100, "major", True, seed) if music else None
    mixed, _ = audio.mix(total, voices, effects, bed, seed)
    wav = work / f"{out.stem}.wav"
    audio.write_wav(wav, mixed)
    listing = work / f"{out.stem}.txt"
    listing.write_text("".join(f"file '{p['path'].as_posix()}'\n" for p in parts), encoding="utf-8")
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing)]
    cmd += ["-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy"]
    cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "160k"]
    cmd += ["-shortest", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=900, check=True)  # noqa: S603
    return total


def short_cut(
    parts: list[dict[str, Any]], number: int, limit: float = 34.0
) -> list[dict[str, Any]]:
    """Bản ngắn số `number`: đoạn mở đầu, đoạn được đánh dấu, lời chốt; không quá `limit` giây."""
    chosen = [p for p in parts if number in p["short"]]
    while len(chosen) > 3 and sum(p["duration"] for p in chosen) > limit:
        del chosen[len(chosen) // 2 - (0 if len(chosen) > 4 else 1) or 1]
    return chosen


def compose_film(payload: dict[str, Any]) -> dict[str, Any]:
    ffmpeg = mc.find_tool("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("Chưa có ffmpeg")
    clock = time.monotonic()
    segments: list[dict[str, Any]] = payload["segments"]
    photos: list[str] = payload["photos"]
    clips: dict[str, str] = payload.get("clips") or {}
    voices: dict[str, dict[str, Any]] = payload.get("voices") or {}
    info: dict[str, str] = payload.get("info") or {}
    seed = int(payload.get("seed") or 1)
    w, h = _SIZES.get(str(payload.get("aspect")), _SIZES["9:16"])
    fps = 30
    if payload.get("preview"):
        w, h, fps = w // 2, h // 2, 15
    work, cache = mc.new_work_dir(), _cache()
    warnings: list[str] = []
    for path in photos[:1]:  # báo sớm nếu ảnh chính không tách được nền
        _rgba, ok = cutout_rgba(load_rgba(Path(path)))
        if not ok:
            warnings.append("ảnh sản phẩm đầu tiên không tách được nền")
    stamps = [_stamp(p) for p in [*photos, *clips.values()]]
    if payload.get("model_photo"):
        stamps.append(_stamp(payload["model_photo"]))

    jobs, parts = [], []
    for i, segment in enumerate(segments):
        voice = voices.get(str(i)) or {}
        spoken = float(voice.get("duration_sec") or 0) / _PITCH.get("host", 1.0)
        floor = 6.0 if segment.get("kind") == "quiz" else 4.0
        duration = round(round(max(floor, spoken + _LEAD + 1.1) * fps) / fps, 4)
        job = {
            "segment": {k: segment.get(k) for k in ("kind", "head", "line", "media", "data")},
            "index": i,
            "count": len(segments),
            "duration": duration,
            "voice_sec": spoken,
            "photos": photos,
            "clips": clips,
            "model_photo": payload.get("model_photo") or "",
            "width": w,
            "height": h,
            "fps": fps,
            **{k: info.get(k, "") for k in ("name", "brand", "price", "sale", "sizes", "cta")},
        }
        key = hashlib.sha256(
            json.dumps([job, stamps, _VERSION], sort_keys=True).encode("utf-8")
        ).hexdigest()[:24]
        job["out"] = str(cache / f"{key}.mp4")
        jobs.append(job)
        sound = None
        if voice.get("path") and Path(voice["path"]).is_file():
            pitch = _PITCH.get(str(segment.get("voice")), 1.0)
            sound = _voice_audio(ffmpeg, voice["path"], pitch, work, i)
        parts.append(
            {
                "path": Path(job["out"]),
                "duration": duration,
                "voice": sound,
                "kind": segment.get("kind"),
                "short": segment.get("short") or [],
            }
        )

    missing = [j for j in jobs if not Path(j["out"]).is_file()]

    def run(chunk: list[dict[str, Any]], n: int) -> None:
        spec = work / f"film{n}.json"
        spec.write_text(json.dumps({"kind": "film", "job": chunk}), encoding="utf-8")
        code, err = mc.run(
            [sys.executable, "-m", "providers.local_studio.render_cli", str(spec)],
            cwd=_ROOT,
            timeout=1800,
        )
        if code != 0 or not all(Path(j["out"]).is_file() for j in chunk):
            raise RuntimeError(f"Dựng đoạn phim lỗi (mã {code}): {err}")

    chunks = [missing[n::_WORKERS] for n in range(_WORKERS) if missing[n::_WORKERS]]
    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        list(pool.map(run, chunks, range(len(chunks))))

    out = work / "phim.mp4"
    total = _assemble(ffmpeg, parts, out, work, seed, music=True)
    shorts = []
    for number in (1, 2, 3):
        chosen = short_cut(parts, number)
        if len(chosen) < 2:
            continue
        path = work / f"ban-ngan-{number}.mp4"
        seconds = _assemble(ffmpeg, chosen, path, work, seed + number, music=True)
        shorts.append({"path": str(path), "name": path.name, "duration_sec": seconds})
    warnings.append(f"dựng {len(missing)}/{len(jobs)} đoạn trong {time.monotonic() - clock:.0f}s")
    return {
        "video": {"path": str(out), "duration_sec": total},
        "shorts": shorts,
        "warnings": warnings,
    }
