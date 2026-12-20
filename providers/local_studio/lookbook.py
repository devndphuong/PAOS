# ruff: noqa: PLR2004, PLR0917, PLR0915 — hằng số bố cục/thời gian đọc dễ hơn khi nằm tại chỗ vẽ
"""Lookbook thời trang từ ảnh của bạn (ADR-0044): video và bộ 10 ảnh phong cách.

Không AI sinh hình: ảnh được tách nền, còn lại là hình học 3D và đồ họa. Vì vậy trang phục và
khuôn mặt giữ nguyên như ảnh gốc — nhưng cũng không "mặc" áo lên người."""

from __future__ import annotations

import math
import random
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import skia
from PIL import Image, ImageOps

from providers.local_studio import audio
from providers.local_studio.cutout import cut_out
from providers.local_studio.gfx import Canvas, Fonts, fit_lines, to_skia

VIDEO_STYLES = ("burst", "orbit", "runway")
_FOCAL = 2600.0
_SAMPLING = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
_SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
_LIGHT, _DARK = 0xFF1B1B1F, 0xFFF5F3EF


# --- tư liệu ------------------------------------------------------------------------------------
def load_rgba(path: Path, long_side: int = 2000) -> Any:
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
    image.thumbnail((long_side, long_side), Image.LANCZOS)
    return np.array(image)


def plain_background_alpha(rgb: Any) -> Any | None:
    """Ảnh sản phẩm trên nền trơn: tách theo màu nền. None nếu viền ảnh không đồng màu."""
    h, w = rgb.shape[:2]
    edge = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]).astype(np.float32)
    background = np.median(edge, axis=0)
    if float(np.mean(np.abs(edge - background).max(axis=1) < 22)) < 0.85:
        return None
    mask = (np.abs(rgb.astype(np.float32) - background).max(axis=2) > 14).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    big = [c for c in contours if cv2.contourArea(c) > h * w * 0.005]
    if not big:
        return None
    filled = np.zeros((h, w), np.uint8)
    cv2.drawContours(filled, big, -1, 255, thickness=cv2.FILLED)
    return cv2.GaussianBlur(filled, (0, 0), 1.0)


def cutout_rgba(rgba: Any) -> tuple[Any, bool]:
    """(ảnh RGBA đã bỏ nền và cắt sát, có tách được không). Ảnh đã trong suốt thì giữ nguyên."""
    alpha = rgba[..., 3]
    ok = True
    if float((alpha < 250).mean()) < 0.02:
        rgb = np.ascontiguousarray(rgba[..., :3])
        parts = cut_out(rgb)
        found = parts[0][..., 3] if parts is not None else plain_background_alpha(rgb)
        ok = found is not None
        rgba = np.dstack([rgb, found if found is not None else alpha])
    ys, xs = np.where(rgba[..., 3] > 40)
    if len(xs) == 0:
        return rgba, False
    return np.ascontiguousarray(rgba[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]), ok


def palette_of(rgba: Any, count: int = 5) -> list[int]:
    """Màu chủ đạo của món đồ (ưu tiên màu rực), lấy từ chính ảnh."""
    hsv = cv2.cvtColor(np.ascontiguousarray(rgba[..., :3]), cv2.COLOR_RGB2HSV)
    solid = rgba[..., 3] > 200
    pixels = rgba[..., :3][solid & (hsv[..., 1] > 80)]
    if len(pixels) < 200:
        pixels = rgba[..., :3][solid]
    if len(pixels) < count:
        return [0xFF4A4A55] * count
    sample = pixels[:: max(1, len(pixels) // 3000)].astype(np.float32)
    cv2.setRNGSeed(7)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, labels, centers = cv2.kmeans(sample, count, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    order = np.argsort(-np.bincount(labels.ravel(), minlength=count))
    return [skia.ColorSetRGB(*(int(v) for v in centers[i])) for i in order]


@dataclass
class Patch:
    image: Any
    w: int
    h: int
    home: tuple[float, float]  # lệch khỏi tâm món đồ, theo phần chiều rộng
    angle: float
    radius: float
    lift: float
    spin: float


def patches_of(rgba: Any, rng: random.Random, limit: int = 14) -> list[Patch]:
    """Họa tiết nổi trên món đồ (màu rực hoặc sáng trên nền tối) để cho bay ra."""
    h, w = rgba.shape[:2]
    hsv = cv2.cvtColor(np.ascontiguousarray(rgba[..., :3]), cv2.COLOR_RGB2HSV)
    base = float(np.median(hsv[..., 2][rgba[..., 3] > 200])) if (rgba[..., 3] > 200).any() else 128
    vivid = (hsv[..., 1] > 110) & (hsv[..., 2] > 90)
    bright = (hsv[..., 2] > 175) & (hsv[..., 2] > base + 80)
    mask = ((vivid | bright) & (rgba[..., 3] > 200)).astype(np.uint8)
    mask[: int(h * 0.22)] = 0  # bỏ móc treo/cổ áo
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    usable = [
        i for i in range(1, count) if h * w * 0.0015 <= stats[i, cv2.CC_STAT_AREA] <= h * w * 0.05
    ]
    usable.sort(key=lambda i: -stats[i, cv2.CC_STAT_AREA])
    out = []
    for n, i in enumerate(usable[:limit]):
        x, y, pw, ph = (int(v) for v in stats[i, :4])
        part = rgba[y : y + ph, x : x + pw].copy()
        blob = cv2.dilate(
            (labels[y : y + ph, x : x + pw] == i).astype(np.uint8), np.ones((5, 5), np.uint8)
        )
        part[..., 3] = np.where(blob > 0, part[..., 3], 0)
        out.append(
            Patch(
                image=to_skia(np.ascontiguousarray(part)),
                w=pw,
                h=ph,
                home=((x + pw / 2 - w / 2) / w, (y + ph / 2 - h / 2) / w),
                angle=n * 2.39996,  # góc vàng: rải đều
                radius=rng.uniform(330, 470),
                lift=rng.uniform(-560, 560),
                spin=rng.uniform(-28, 28),
            )
        )
    return out


@dataclass
class Item:
    image: Any
    w: int
    h: int
    palette: list[int]
    patches: list[Patch]
    touches_bottom: bool = False


def load_item(path: Path, rng: random.Random, warnings: list[str]) -> Item:
    raw = load_rgba(path)
    rgba, ok = cutout_rgba(raw)
    if not ok:
        warnings.append(f"{path.name}: không tách được nền, dùng nguyên ảnh")
    bottom = bool((raw[..., 3][-1] > 0).any())
    cut = cut_out(np.ascontiguousarray(raw[..., :3])) if bottom else None
    touches = cut is not None and bool((cut[0][-2:, :, 3] > 127).any())
    return Item(
        image=to_skia(rgba),
        w=rgba.shape[1],
        h=rgba.shape[0],
        palette=palette_of(rgba),
        patches=patches_of(rgba, rng),
        touches_bottom=touches,
    )


# --- vẽ -----------------------------------------------------------------------------------------
def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 4 * x**3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def mix_color(a: int, b: int, f: float) -> int:
    parts = [int(((a >> s) & 255) * (1 - f) + ((b >> s) & 255) * f) for s in (16, 8, 0)]
    return skia.ColorSetRGB(*parts)


class Stage:
    """Sân khấu 3D đơn giản: tâm khung là gốc, máy quay lượn quanh trục đứng."""

    def __init__(self, c: Any, dw: float, dh: float, fonts: Fonts) -> None:
        self.c, self.dw, self.dh, self.fonts = c, dw, dh, fonts
        self.theta = 0.0

    def project(self, x: float, y: float, z: float) -> tuple[float, float, float]:
        rx = x * math.cos(self.theta) + z * math.sin(self.theta)
        rz = -x * math.sin(self.theta) + z * math.cos(self.theta)
        k = _FOCAL / (_FOCAL + rz)
        return self.dw / 2 + rx * k, self.dh / 2 + y * k, k

    def gradient(self, top: int, bottom: int) -> None:
        shade = skia.GradientShader.MakeLinear(
            [skia.Point(0, 0), skia.Point(0, self.dh)], [top, bottom]
        )
        self.c.drawPaint(skia.Paint(Shader=shade))

    def spotlight(self, x: float, y: float, radius: float, color: int) -> None:
        shade = skia.GradientShader.MakeRadial(
            skia.Point(x, y), radius, [color, color & 0x00FFFFFF]
        )
        self.c.drawPaint(skia.Paint(Shader=shade))

    def plane(
        self, item: Item, cx: float, cy: float, width: float, alpha: float = 1.0, shadow: int = 110
    ) -> None:
        """Ảnh đứng trong không gian, xoay theo máy quay (phối cảnh thật)."""
        height = width * item.h / item.w
        corners = []
        for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            sx, sy, _ = self.project(cx + dx * width / 2, cy + dy * height / 2, 0)
            corners.append(skia.Point(sx, sy))
        src = [
            skia.Point(0, 0),
            skia.Point(item.w, 0),
            skia.Point(item.w, item.h),
            skia.Point(0, item.h),
        ]
        matrix = skia.Matrix()
        matrix.setPolyToPoly(src, corners)
        self.c.save()
        self.c.concat(matrix)
        if shadow and alpha > 0.05:
            k = item.w / max(1.0, width)
            shade = skia.ImageFilters.DropShadowOnly(
                18 * k, 34 * k, 26 * k, 26 * k, skia.ColorSetARGB(int(shadow * alpha), 0, 0, 0)
            )
            self.c.drawImage(item.image, 0, 0, _SAMPLING, skia.Paint(ImageFilter=shade))
        self.c.drawImage(item.image, 0, 0, _SAMPLING, skia.Paint(Alphaf=alpha, AntiAlias=True))
        self.c.restore()

    def image(
        self, item: Item, cx: float, cy: float, width: float, angle: float = 0.0, shadow: int = 90
    ) -> None:
        """Vẽ phẳng theo tọa độ khung (cho ảnh bảng tĩnh)."""
        height = width * item.h / item.w
        self.c.save()
        self.c.translate(cx, cy)
        self.c.rotate(angle)
        rect = skia.Rect.MakeXYWH(-width / 2, -height / 2, width, height)
        p = skia.Paint(AntiAlias=True)
        if shadow:
            p.setImageFilter(
                skia.ImageFilters.DropShadow(12, 24, 20, 20, skia.ColorSetARGB(shadow, 0, 0, 0))
            )
        self.c.drawImageRect(item.image, rect, _SAMPLING, p)
        self.c.restore()

    def fit(self, item: Item, cx: float, cy: float, box_w: float, box_h: float, **kw: Any) -> None:
        width = min(box_w, box_h * item.w / item.h)
        self.image(item, cx, cy, width, **kw)

    def text(
        self,
        value: str,
        y: float,
        size: float,
        color: int,
        u: float = 1.0,
        x: float | None = None,
        width: float = 0.86,
        weight: str = "ExtraBold",
    ) -> None:
        if not value or u <= 0:
            return
        font, lines, real = fit_lines(self.fonts, value, self.dw * width, size, 2)
        if weight != "ExtraBold":
            font = self.fonts.get(real, weight)
        p = skia.Paint(Color=color, AntiAlias=True)
        p.setAlphaf(ease(u))
        for i, line in enumerate(lines):
            left = (self.dw - font.measureText(line)) / 2 if x is None else x
            self.c.drawString(line, left, y + i * real * 1.14 + (1 - ease(u)) * 40, font, p)

    def swatches(self, colors: list[int], cx: float, y: float, r: float, u: float = 1.0) -> None:
        for i, color in enumerate(colors):
            grow = ease((u - i * 0.12) / 0.6)
            x = cx + (i - (len(colors) - 1) / 2) * r * 2.6
            self.c.drawCircle(
                x, y, r * grow + 4 * grow, skia.Paint(Color=0xFFFFFFFF, AntiAlias=True)
            )
            self.c.drawCircle(x, y, r * grow, skia.Paint(Color=color, AntiAlias=True))


@dataclass
class Show:
    outfits: list[Item]
    model: Item | None
    title: str
    subtitle: str
    style: str
    seconds: float
    dust: list[tuple[float, float, float, float, int]]

    @property
    def finale(self) -> float:
        """Đoạn cuối ghép người mẫu (hoặc cả bộ đồ)."""
        return min(3.2, self.seconds * 0.34)


def _dust(stage: Stage, show: Show, strength: float) -> None:
    for x, y, z, r, color in show.dust:
        sx, sy, k = stage.project(x, y, z)
        p = skia.Paint(Color=color, AntiAlias=True)
        p.setAlphaf(0.55 * strength)
        stage.c.drawCircle(sx, sy, r * k, p)


def _burst(stage: Stage, show: Show, item: Item, t: float, span: float) -> None:
    """Họa tiết bung khỏi món đồ rồi đứng yên, máy quay lượn quanh."""
    burst = ease((t - 0.5) / 0.8) * (1 - ease((t - (span - 0.8)) / 0.7))
    stage.theta = math.sin((t - 0.8) * 0.85) * 0.6 * burst
    stage.gradient(0xFFF4F1EC, 0xFFCBC3B8)
    _dust(stage, show, burst)
    size = min(760.0, stage.dh * 0.52 * item.w / item.h)
    flying = []
    for n, part in enumerate(item.patches):
        hx, hy = part.home[0] * size, part.home[1] * size
        tx, tz = math.cos(part.angle) * part.radius, math.sin(part.angle) * part.radius
        u = ease((t - 0.5 - n * 0.03) / 0.8) * (1 - ease((t - (span - 0.8)) / 0.7))
        x, y, z = hx + (tx - hx) * u, hy + (part.lift - hy) * u, -8 + (tz + 8) * u
        depth = -x * math.sin(stage.theta) + z * math.cos(stage.theta)
        flying.append((depth, x, y, z, u, part))
    flying.sort(key=lambda f: -f[0])

    def draw_patch(x: float, y: float, z: float, u: float, part: Patch) -> None:
        if u <= 0.01:
            return
        sx, sy, k = stage.project(x, y, z)
        scale = size / item.w * (1 + 0.55 * u) * k
        stage.c.save()
        stage.c.translate(sx, sy)
        stage.c.rotate(part.spin * u)
        rect = skia.Rect.MakeXYWH(
            -part.w * scale / 2, -part.h * scale / 2, part.w * scale, part.h * scale
        )
        shade = skia.Paint(ImageFilter=skia.ImageFilters.DropShadow(10, 22, 16, 16, 0x55000000))
        stage.c.drawImageRect(part.image, rect, _SAMPLING, shade)
        stage.c.restore()

    for depth, *rest in flying:
        if depth > 0:
            draw_patch(*rest)
    stage.plane(item, 0, 30, size * (0.85 + 0.15 * ease(t / 0.7)))
    for depth, *rest in flying:
        if depth <= 0:
            draw_patch(*rest)


def _orbit(stage: Stage, show: Show, item: Item, t: float, span: float) -> None:
    """Món đồ trên bục, máy quay lượn, đèn sân khấu, hạt sáng lơ lửng."""
    stage.theta = math.sin(t / span * math.pi * 2 - math.pi / 2) * 0.55
    base = item.palette[0]
    stage.gradient(mix_color(base, 0xFF0B0C12, 0.75), 0xFF050507)
    stage.spotlight(stage.dw / 2, stage.dh * 0.34, stage.dh * 0.5, 0x66FFF4DC)
    _dust(stage, show, 1.0)
    size = min(760.0, stage.dh * 0.52 * item.w / item.h)
    floor = 30 + size * item.h / item.w / 2
    sx, sy, k = stage.project(0, floor + 30, 0)
    ring = skia.Paint(
        Color=0x55FFE9C5, AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=5
    )
    stage.c.drawOval(skia.Rect.MakeXYWH(sx - 430 * k, sy - 70 * k, 860 * k, 140 * k), ring)
    bob = math.sin(t * 2.0) * 12
    stage.plane(item, 0, 30 + bob, size * (0.9 + 0.1 * ease(t / 0.9)), shadow=170)


def _runway(stage: Stage, show: Show, item: Item, t: float, span: float, index: int) -> None:
    """Món đồ lướt ngang qua sàn diễn với số thứ tự cỡ lớn."""
    color = item.palette[min(1, len(item.palette) - 1)]
    stage.gradient(mix_color(color, 0xFFFFFFFF, 0.72), mix_color(color, 0xFFFFFFFF, 0.35))
    big = stage.fonts.get(520)
    number = f"{index + 1:02d}"
    ghost = skia.Paint(Color=0xFFFFFFFF, AntiAlias=True)
    ghost.setAlphaf(0.45)
    drift = (t / span - 0.5) * 160
    stage.c.drawString(
        number, (stage.dw - big.measureText(number)) / 2 - drift, stage.dh * 0.34, big, ghost
    )
    enter, leave = ease(t / 0.55), ease((t - (span - 0.45)) / 0.45)
    x = stage.dw / 2 + (1 - enter) * stage.dw - leave * stage.dw
    stage.fit(item, x + drift * 0.3, stage.dh * 0.52, stage.dw * 0.82, stage.dh * 0.58)


def _finale(stage: Stage, show: Show, t: float) -> None:
    stage.theta = 0.0
    lead = show.outfits[0]
    stage.gradient(0xFFF4F1EC, mix_color(lead.palette[0], 0xFFF4F1EC, 0.6))
    u = ease(t / 0.8)
    wide = stage.dw > stage.dh
    n = len(show.outfits)
    area_w = stage.dw * (0.42 if show.model else 0.9)
    for i, item in enumerate(show.outfits[:4]):
        col, row = (i % 2, i // 2) if n > 1 else (0, 0)
        cell_w = area_w / (2 if n > 1 else 1)
        left = stage.dw * 0.03 if show.model else stage.dw * 0.05
        cx = left + cell_w * (col + 0.5) - (1 - u) * 400
        cy = stage.dh * (0.36 if wide else 0.3) + row * stage.dh * 0.26
        stage.fit(item, cx, cy, cell_w * 0.96, stage.dh * (0.48 if n == 1 else 0.24))
    if show.model:
        model = show.model
        height = stage.dh * (0.82 if wide else 0.66)
        width = min(stage.dw * (0.5 if wide else 0.78), height * model.w / model.h)
        tall = width * model.h / model.w
        cy = stage.dh - tall / 2 + 4 if model.touches_bottom else stage.dh * 0.55
        cx = stage.dw - width / 2 - stage.dw * 0.01 + (1 - u) * 700
        stage.image(model, cx, cy, width, shadow=70)
    stage.swatches(lead.palette, stage.dw / 2, stage.dh * 0.17, 30, (t - 0.6) / 0.8)


def draw_frame(stage: Stage, show: Show, t: float) -> None:
    end = show.seconds - show.finale
    if t < end:
        span = end / len(show.outfits)
        index = min(len(show.outfits) - 1, int(t / span))
        item, local = show.outfits[index], t - index * span
        style = show.style
        if style == "burst" and len(item.patches) >= 4:
            _burst(stage, show, item, local, span)
        elif style == "runway":
            _runway(stage, show, item, local, span, index)
        else:
            _orbit(stage, show, item, local, span)
        ink = _DARK if style == "orbit" or (style == "burst" and len(item.patches) < 4) else _LIGHT
        stage.theta = 0.0
        stage.text(show.title, stage.dh * 0.1, 84, ink, (t - 0.15) / 0.5)
        stage.text(show.subtitle, stage.dh * 0.9, 50, ink, (t - 0.9) / 0.5, weight="Bold")
        flash = 1 - ease(local / 0.25) if index else 0.0
        if flash > 0:
            stage.c.drawPaint(skia.Paint(Color=skia.ColorSetARGB(int(200 * flash), 255, 255, 255)))
    else:
        local = t - end
        _finale(stage, show, local)
        stage.text(show.title, stage.dh * 0.09, 84, _LIGHT, local / 0.5)
        stage.text(show.subtitle, stage.dh * 0.135, 46, _LIGHT, (local - 0.5) / 0.5, weight="Bold")


# --- đầu ra -------------------------------------------------------------------------------------
def render_video(job: dict[str, Any], ffmpeg: str, out: Path) -> dict[str, Any]:
    warnings: list[str] = []
    seed = int(job.get("seed") or 7)
    rng = random.Random(seed)  # noqa: S311
    outfits = [load_item(Path(p), rng, warnings) for p in job["outfits"]]
    model = load_item(Path(job["model"]), rng, warnings) if job.get("model") else None
    style = job.get("style") if job.get("style") in VIDEO_STYLES else "burst"
    if style == "burst" and any(len(i.patches) < 4 for i in outfits):
        warnings.append("món đồ ít họa tiết nổi: cảnh đó chuyển sang kiểu xoay quanh")
    seconds = min(30.0, max(5.0, float(job.get("seconds") or 9)))
    w, h = _SIZES.get(str(job.get("aspect")), _SIZES["9:16"])
    fps = 30
    if job.get("preview"):
        w, h, fps = w // 2, h // 2, 15
    colors = outfits[0].palette
    show = Show(
        outfits=outfits,
        model=model,
        title=str(job.get("title") or "").strip().upper(),
        subtitle=str(job.get("subtitle") or "").strip(),
        style=str(style),
        seconds=seconds,
        dust=[
            (
                rng.uniform(-700, 700),
                rng.uniform(-960, 960),
                rng.uniform(-700, 700),
                rng.uniform(3, 9),
                rng.choice(colors),
            )
            for _ in range(140)
        ],
    )
    wav = out.with_suffix(".wav")
    _soundtrack(show, wav, seed)
    scale = min(w, h) / 1080
    canvas = Canvas(w, h)
    fonts = Fonts()
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}"]
    cmd += ["-r", str(fps), "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast"]
    cmd += ["-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest"]
    cmd += ["-movflags", "+faststart", str(out)]
    encoder = subprocess.Popen(cmd, stdin=subprocess.PIPE)  # noqa: S603
    try:
        assert encoder.stdin is not None  # noqa: S101
        for i in range(round(seconds * fps)):
            with canvas.surface as surface:
                surface.save()
                surface.scale(scale, scale)
                draw_frame(Stage(surface, w / scale, h / scale, fonts), show, i / fps)
                surface.restore()
            encoder.stdin.write(canvas.frame().tobytes())
        encoder.stdin.close()
        if encoder.wait(timeout=600) != 0:
            raise RuntimeError("ffmpeg không mã hóa được video")
    finally:
        if encoder.poll() is None:
            encoder.kill()
    wav.unlink(missing_ok=True)
    return {"duration_sec": seconds, "warnings": warnings}


def _soundtrack(show: Show, wav: Path, seed: int) -> None:
    end = show.seconds - show.finale
    span = end / len(show.outfits)
    effects = [(0.4, "hit")]
    effects += [(i * span - 0.15, "whoosh") for i in range(1, len(show.outfits))]
    effects += [(end - 0.2, "whoosh"), (end + 0.6, "shimmer")]
    bed = audio.music(show.seconds, 104, "major", True, seed)
    mixed, _voice = audio.mix(show.seconds, [], effects, bed, seed)
    audio.write_wav(wav, mixed)


# --- 10 ảnh phong cách ---------------------------------------------------------------------------
@dataclass
class Board:
    stage: Stage
    item: Item
    model: Item | None
    title: str
    subtitle: str

    def pair(self, cy: float, item_w: float = 560, model_x: float = 0.72) -> None:
        """Món đồ lớn bên trái, người mẫu (nếu có) neo đáy bên phải."""
        s = self.stage
        if self.model is None:
            s.fit(self.item, s.dw / 2, cy, s.dw * 0.82, s.dh * 0.62)
            return
        s.fit(self.item, s.dw * 0.34, cy - 60, item_w, s.dh * 0.55)
        height = s.dh * 0.52
        width = min(s.dw * 0.56, height * self.model.w / self.model.h)
        tall = width * self.model.h / self.model.w
        y = s.dh - tall / 2 + 4 if self.model.touches_bottom else s.dh * 0.68
        s.image(self.model, s.dw * model_x, y, width)


def _b_minimal(b: Board) -> None:
    b.stage.gradient(0xFFFBFAF8, 0xFFEDEAE4)
    b.stage.text(b.title, 140, 72, _LIGHT)
    b.stage.text(b.subtitle, 215, 38, _LIGHT, weight="Bold")
    b.pair(720)


def _b_magazine(b: Board) -> None:
    s = b.stage
    s.gradient(mix_color(b.item.palette[0], 0xFFFFFFFF, 0.55), 0xFFF2EEE7)
    head = s.fonts.get(230)
    word = "LOOK"
    s.c.drawString(
        word,
        (s.dw - head.measureText(word)) / 2,
        250,
        head,
        skia.Paint(Color=0xFFFFFFFF, AntiAlias=True),
    )
    b.pair(690, 600)
    s.c.drawRect(skia.Rect.MakeXYWH(0, 1180, s.dw, 170), skia.Paint(Color=0xE61B1B1F))
    s.text(b.title, 1262, 58, _DARK)
    s.text(b.subtitle, 1320, 34, _DARK, weight="Bold")


def _b_block(b: Board) -> None:
    s = b.stage
    s.c.drawPaint(skia.Paint(Color=b.item.palette[min(1, len(b.item.palette) - 1)]))
    s.c.drawRect(skia.Rect.MakeXYWH(0, 0, s.dw, 420), skia.Paint(Color=b.item.palette[0]))
    b.pair(660)
    s.text(b.title, 160, 80, 0xFFFFFFFF)
    s.text(b.subtitle, 1290, 40, 0xFFFFFFFF, weight="Bold")


def _b_polaroid(b: Board) -> None:
    s = b.stage
    s.gradient(0xFFD9D2C5, 0xFFB9AF9E)
    cards = [(b.item, 370, 560, -7.0), (b.model or b.item, 730, 780, 6.0)]
    for item, x, y, angle in cards:
        s.c.save()
        s.c.translate(x, y)
        s.c.rotate(angle)
        frame = skia.Paint(Color=0xFFFFFFFF, AntiAlias=True)
        frame.setImageFilter(skia.ImageFilters.DropShadow(10, 20, 18, 18, 0x66000000))
        s.c.drawRect(skia.Rect.MakeXYWH(-270, -350, 540, 700), frame)
        s.c.clipRect(skia.Rect.MakeXYWH(-245, -325, 490, 560))
        s.c.drawRect(skia.Rect.MakeXYWH(-245, -325, 490, 560), skia.Paint(Color=0xFFEFECE6))
        s.fit(item, 0, -45, 460, 520, shadow=0)
        s.c.restore()
    s.text(b.title, 1230, 60, _LIGHT)
    s.text(b.subtitle, 1300, 36, _LIGHT, weight="Bold")


def _b_tag(b: Board) -> None:
    s = b.stage
    s.gradient(0xFFF7F4EE, 0xFFE9E3D8)
    b.pair(600)
    tag = skia.Paint(Color=b.item.palette[0], AntiAlias=True)
    s.c.drawRoundRect(skia.Rect.MakeXYWH(60, 1080, 960, 220), 36, 36, tag)
    s.c.drawCircle(120, 1140, 18, skia.Paint(Color=0xFFF7F4EE, AntiAlias=True))
    s.text(b.title, 1175, 68, 0xFFFFFFFF, width=0.74)
    s.text(b.subtitle or "Hàng mới về", 1255, 38, 0xFFFFFFFF, weight="Bold")


def _b_collage(b: Board) -> None:
    s = b.stage
    s.gradient(0xFFEFE6D8, 0xFFE2D5C0)
    rng = random.Random(3)  # noqa: S311
    for color in b.item.palette:
        s.c.save()
        s.c.translate(rng.uniform(120, 960), rng.uniform(220, 1100))
        s.c.rotate(rng.uniform(-30, 30))
        s.c.drawRect(
            skia.Rect.MakeXYWH(-130, -90, 260, 180), skia.Paint(Color=color, AntiAlias=True)
        )
        s.c.restore()
    b.pair(690)
    for n, part in enumerate(b.item.patches[:6]):
        x, y = 120 + (n % 2) * 840, 320 + (n // 2) * 260
        scale = 190 / max(part.w, part.h)
        s.c.save()
        s.c.translate(x, y)
        s.c.rotate(part.spin)
        rect = skia.Rect.MakeXYWH(
            -part.w * scale / 2, -part.h * scale / 2, part.w * scale, part.h * scale
        )
        shade = skia.Paint(ImageFilter=skia.ImageFilters.DropShadow(6, 12, 8, 8, 0x66000000))
        s.c.drawImageRect(part.image, rect, _SAMPLING, shade)
        s.c.restore()
    s.text(b.title, 140, 76, _LIGHT)


def _b_dark(b: Board) -> None:
    s = b.stage
    s.gradient(mix_color(b.item.palette[0], 0xFF0B0C12, 0.8), 0xFF040406)
    s.spotlight(s.dw / 2, 500, 760, 0x77FFF4DC)
    b.pair(680)
    s.text(b.title, 140, 72, _DARK)
    s.text(b.subtitle, 1290, 40, _DARK, weight="Bold")


def _b_stripes(b: Board) -> None:
    s = b.stage
    s.c.drawPaint(skia.Paint(Color=0xFFF6F2EA))
    for i, x in enumerate(range(-200, 1280, 150)):
        color = b.item.palette[i % len(b.item.palette)]
        p = skia.Paint(Color=color, AntiAlias=True)
        p.setAlphaf(0.35)
        s.c.save()
        s.c.translate(x, 0)
        s.c.skew(-0.25, 0)
        s.c.drawRect(skia.Rect.MakeXYWH(0, 0, 70, s.dh + 40), p)
        s.c.restore()
    s.c.drawRoundRect(
        skia.Rect.MakeXYWH(150, 60, 780, 140), 70, 70, skia.Paint(Color=0xFFFFFFFF, AntiAlias=True)
    )
    s.text(b.title, 155, 60, _LIGHT, width=0.66)
    b.pair(720)


def _b_type(b: Board) -> None:
    s = b.stage
    base = b.item.palette[0]
    s.c.drawPaint(skia.Paint(Color=mix_color(base, 0xFFFFFFFF, 0.2)))
    font = s.fonts.get(150)
    word = (b.title or "NEW") + "  "
    ghost = skia.Paint(Color=0xFFFFFFFF, AntiAlias=True)
    ghost.setAlphaf(0.18)
    for row in range(9):
        s.c.drawString(word * 4, -row * 120 - 40, 160 + row * 160, font, ghost)
    b.pair(690)
    s.text(b.subtitle, 1290, 42, 0xFFFFFFFF, weight="Bold")


def _b_palette(b: Board) -> None:
    s = b.stage
    s.c.drawPaint(skia.Paint(Color=0xFFFFFFFF))
    s.fit(b.item, 540, 520, 760, 800)
    font = s.fonts.get(28, "Bold")
    ink = skia.Paint(Color=_LIGHT, AntiAlias=True)
    for i, color in enumerate(b.item.palette):
        x = 70 + i * 192
        s.c.drawRoundRect(
            skia.Rect.MakeXYWH(x, 990, 172, 190), 22, 22, skia.Paint(Color=color, AntiAlias=True)
        )
        code = f"#{color & 0xFFFFFF:06X}"
        s.c.drawString(code, x + (172 - font.measureText(code)) / 2, 1225, font, ink)
    s.text("BẢNG MÀU PHỐI ĐỒ", 110, 52, _LIGHT)
    s.text(b.subtitle or b.title, 1300, 38, _LIGHT, weight="Bold")


BOARDS: tuple[tuple[str, Callable[[Board], None]], ...] = (
    ("01-toi-gian", _b_minimal),
    ("02-tap-chi", _b_magazine),
    ("03-khoi-mau", _b_block),
    ("04-polaroid", _b_polaroid),
    ("05-nhan-gia", _b_tag),
    ("06-cat-dan", _b_collage),
    ("07-studio-toi", _b_dark),
    ("08-soc-mau", _b_stripes),
    ("09-chu-lon", _b_type),
    ("10-bang-mau", _b_palette),
)


def render_boards(job: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """10 ảnh 1080x1350; nhiều món thì chia lần lượt cho các ảnh."""
    warnings: list[str] = []
    rng = random.Random(int(job.get("seed") or 7))  # noqa: S311
    outfits = [load_item(Path(p), rng, warnings) for p in job["outfits"]]
    model = load_item(Path(job["model"]), rng, warnings) if job.get("model") else None
    canvas = Canvas(1080, 1350)
    fonts = Fonts()
    images = []
    for i, (name, paint_board) in enumerate(BOARDS):
        with canvas.surface as surface:
            stage = Stage(surface, 1080, 1350, fonts)
            paint_board(
                Board(
                    stage,
                    outfits[i % len(outfits)],
                    model,
                    str(job.get("title") or "").strip().upper(),
                    str(job.get("subtitle") or "").strip(),
                )
            )
        path = out_dir / f"{name}.jpg"
        Image.fromarray(canvas.frame()).convert("RGB").save(path, quality=92)
        images.append({"path": str(path), "name": path.name})
    return {"images": images, "warnings": warnings}
