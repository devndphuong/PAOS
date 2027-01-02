# ruff: noqa: PLR2004, PLR0915, PLR0917
"""Dựng MỘT cảnh thành khung hình: lớp ảnh/clip, keyframe + easing, chữ động, phụ đề từng từ,
hạt, chuyển cảnh, chỉnh màu (docs/22 §4-5). Skia vẽ trên GPU (ModernGL), thiếu GPU thì vẽ CPU.

Hệ tọa độ thiết kế: cạnh ngắn = 1080, nên cùng một mã cho 9:16, 16:9, 1:1 và bản xem trước."""

from __future__ import annotations

import math
import random
import subprocess
import sys
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import skia
from PIL import Image, ImageOps

from providers.fonts import family
from providers.local_studio.cutout import cut_out
from providers.local_studio.style import Style, style_of

CLIP_SUFFIXES = {".mp4", ".mov", ".webm", ".m4v"}
_FONT_DIR = Path.home() / ".paos" / "fonts"
_FALLBACK_FONT = r"C:\Windows\Fonts\segoeuib.ttf"
_SAMPLING = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
_TRANS = 0.28  # giây của hiệu ứng vào/ra cảnh


# --- easing ---------------------------------------------------------------------------------
def clamp(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def ease_out(x: float) -> float:
    return 1 - (1 - clamp(x)) ** 3


def ease_in_out(x: float) -> float:
    x = clamp(x)
    return 4 * x**3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def ease_back(x: float) -> float:
    x = clamp(x) - 1
    return 1 + 2.7 * x**3 + 1.7 * x**2


def alpha(color: int, a: float) -> int:
    return (int(((color >> 24) & 255) * clamp(a)) << 24) | (color & 0xFFFFFF)


def paint(color: int, a: float = 1.0, **kwargs: Any) -> Any:
    return skia.Paint(Color=alpha(color, a), AntiAlias=True, **kwargs)


class Fonts:
    def __init__(self) -> None:
        self._faces: dict[str, Any] = {}

    def get(self, size: float, weight: str = "ExtraBold") -> Any:
        if weight not in self._faces:
            path = _FONT_DIR / f"BeVietnamPro-{weight}.ttf"
            source = str(path) if path.is_file() else _FALLBACK_FONT
            face = skia.Typeface.MakeFromFile(source) if Path(source).is_file() else None
            self._faces[weight] = face or skia.Typeface(family("Segoe UI"), skia.FontStyle.Bold())
        return skia.Font(self._faces[weight], size)


def wrap(text: str, font: Any, width: float) -> list[str]:
    lines: list[str] = []
    for word in text.split():
        candidate = f"{lines[-1]} {word}" if lines else word
        if lines and font.measureText(candidate) <= width:
            lines[-1] = candidate
        else:
            lines.append(word)
    if len(lines) > 1 and " " not in lines[-1] and lines[-2].count(" ") >= 2:  # không để chữ lẻ
        head, moved = lines[-2].rsplit(" ", 1)
        lines[-2:] = [head, f"{moved} {lines[-1]}"]
    return lines


def fit_lines(
    fonts: Fonts, text: str, width: float, size: float, max_lines: int
) -> tuple[Any, list[str], float]:
    """Thu nhỏ chữ tới khi vừa khung: không bao giờ tràn."""
    while True:
        font = fonts.get(size)
        lines = wrap(text, font, width)
        widest = max((font.measureText(x) for x in lines), default=0)
        if (len(lines) <= max_lines and widest <= width) or size <= 34:
            return font, lines, size
        size *= 0.92


def word_timings(text: str, duration: float, lead: float = 0.15) -> list[dict[str, Any]]:
    """Ước lượng mốc từng từ theo âm tiết (tiếng Việt: mỗi từ cách bằng dấu cách là 1 âm tiết),
    cộng thêm quãng nghỉ sau dấu câu."""
    words = text.split()
    if not words:
        return []
    weights = [1.0 + (0.8 if w[-1] in ".!?…" else 0.4 if w[-1] in ",;:" else 0) for w in words]
    unit = duration / sum(weights)
    out, t = [], lead
    for word, weight in zip(words, weights, strict=True):
        out.append({"w": word, "start": round(t, 3), "end": round(t + unit * weight, 3)})
        t += unit * weight
    return out


def scene_words(scene: dict[str, Any], lead: float = 0.15) -> list[dict[str, Any]]:
    """Mốc từng từ của một cảnh. Có `cues` (từng câu kèm độ dài thật) thì phụ đề khớp từng câu."""
    cues = scene.get("cues")
    if not cues:
        text = str(scene.get("voice") or "")
        return word_timings(text, float(scene.get("voice_duration") or 0), lead)
    words: list[dict[str, Any]] = []
    at = lead
    for cue in cues:
        spoken = float(cue.get("speech_sec") or cue["duration_sec"])
        words += word_timings(str(cue["text"]), spoken, at)
        at += float(cue["duration_sec"])
    return words


def caption_chunks(words: list[dict[str, Any]], size: int = 6) -> list[list[dict[str, Any]]]:
    """Gom từ thành cụm phụ đề: ngắt ở cuối câu, hoặc ở dấu phẩy khi cụm đã đủ dài."""
    chunks: list[list[dict[str, Any]]] = [[]]
    for word in words:
        chunks[-1].append(word)
        last = word["w"][-1]
        if len(chunks[-1]) >= size or last in ".!?…" or (last in ",;:" and len(chunks[-1]) >= 4):
            chunks.append([])
    done = [x for x in chunks if x]
    # không để một chữ đứng trơ: mượn từ của cụm trước, cụm trước quá ngắn thì gộp
    for i in range(len(done) - 1, 0, -1):
        if len(done[i]) == 1:
            if len(done[i - 1]) > 2:
                done[i].insert(0, done[i - 1].pop())
            else:
                done[i - 1] += done.pop(i)
    return done


def load_rgb(path: Path, long_side: int) -> Any:
    with Image.open(path) as source:
        img = ImageOps.exif_transpose(source).convert("RGB")
        scale = min(1.0, long_side / max(img.size))
        if scale < 1:
            img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
        return np.asarray(img).copy()


def to_skia(arr: Any) -> Any:
    if arr.shape[2] == 3:
        arr = np.dstack([arr, np.full(arr.shape[:2], 255, np.uint8)])
    return skia.Image.fromarray(
        np.ascontiguousarray(arr),
        colorType=skia.kRGBA_8888_ColorType,
        alphaType=skia.kUnpremul_AlphaType,
    )


def _grade_filter(name: str) -> Any:
    matrices = {
        "warm": [1.08, 0, 0, 0, 0.01, 0, 1.0, 0, 0, 0, 0, 0, 0.9, 0, 0, 0, 0, 0, 1, 0],
        "cool": [0.93, 0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 0, 1.1, 0, 0.01, 0, 0, 0, 1, 0],
        "punch": [1.18, 0, 0, 0, -0.07, 0, 1.18, 0, 0, -0.07, 0, 0, 1.18, 0, -0.07, 0, 0, 0, 1, 0],
        "mono": [0.5, 0.45, 0.05, 0, 0, 0.2, 0.75, 0.05, 0, 0, 0.2, 0.4, 0.4, 0, 0, 0, 0, 0, 1, 0],
    }
    return skia.ColorFilters.Matrix(matrices[name]) if name in matrices else None


class Canvas:
    """Bề mặt vẽ: GPU nếu được, không thì CPU. `frame()` trả mảng RGBA cỡ (h, w, 4)."""

    def __init__(self, width: int, height: int) -> None:
        self.out = np.zeros((height, width, 4), np.uint8)
        self._info = skia.ImageInfo.Make(
            width, height, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType
        )
        self.gpu = False
        try:
            import moderngl  # noqa: PLC0415 — chỉ cần khi có GPU

            self._gl = moderngl.create_standalone_context()
            self._gr = skia.GrDirectContext.MakeGL()
            self.surface = skia.Surface.MakeRenderTarget(self._gr, skia.Budgeted.kNo, self._info)
            self.gpu = self.surface is not None
        except Exception as exc:  # không có GPU/driver — vẫn dựng được, chỉ chậm
            sys.stderr.write(f"studio: khong dung duoc GPU ({exc}), ve bang CPU\n")
        if not self.gpu:
            self.surface = skia.Surface(self.out, colorType=skia.kRGBA_8888_ColorType)

    def frame(self) -> Any:
        self.surface.flushAndSubmit()
        if self.gpu:
            self.surface.readPixels(self._info, self.out, self.out.shape[1] * 4, 0, 0)
        return self.out


def keyframe_at(keys: list[dict[str, Any]], u: float) -> tuple[float, float, float]:
    """Nội suy (zoom, x, y) tại `u` (0..1). x/y là phần khung hình, giới hạn trong phần dôi ra
    do phóng to nên không bao giờ lộ viền đen."""
    points = []
    for k in keys:
        zoom = min(3.0, max(1.0, float(k.get("zoom") or 1)))
        room = (zoom - 1) / 2
        x = min(room, max(-room, float(k.get("x") or 0)))
        y = min(room, max(-room, float(k.get("y") or 0)))
        points.append((min(1.0, max(0.0, float(k.get("t") or 0))), zoom, x, y))
    points.sort()
    if u <= points[0][0]:
        return points[0][1], points[0][2], points[0][3]
    for a, b in pairwise(points):
        if u <= b[0]:
            f = ease_in_out((u - a[0]) / max(1e-6, b[0] - a[0]))
            return (
                a[1] + (b[1] - a[1]) * f,
                a[2] + (b[2] - a[2]) * f,
                a[3] + (b[3] - a[3]) * f,
            )
    return points[-1][1], points[-1][2], points[-1][3]


class SceneRenderer:
    def __init__(self, job: dict[str, Any], ffmpeg: str) -> None:
        self.job = job
        self.scene: dict[str, Any] = job["scene"]
        self.style: Style = style_of(job.get("template", "product"))
        self.w, self.h, self.fps = int(job["width"]), int(job["height"]), int(job["fps"])
        self.s = min(self.w, self.h) / 1080
        self.dw, self.dh = self.w / self.s, self.h / self.s
        self.dur = float(self.scene["duration"])
        self.ffmpeg = ffmpeg
        self.fonts = Fonts()
        self.rng = random.Random(f"{job.get('seed', 1)}:{self.scene.get('id')}")  # noqa: S311
        self.warnings: list[str] = []
        self.photo: Any = None
        self.blurred: Any = None
        self.person: Any = None
        self.person_alpha: Any = None
        self._title_in_front: bool | None = None
        self.clean_bg: Any = None
        self._logo_image: Any = None
        self._clip: subprocess.Popen[bytes] | None = None
        self._clip_image: Any = None
        self.effects = self.scene.get("effects")
        if self.effects is None:
            self.effects = [self.style.particles]
        self.words = scene_words(self.scene)
        self._load_media()
        self.flakes = [(self.rng.random(), self.rng.random(), self.rng.random()) for _ in range(90)]

    # --- tư liệu ------------------------------------------------------------------------
    def _load_media(self) -> None:
        source = self.scene.get("path")
        if not source or not Path(source).is_file():
            return
        path = Path(source)
        if path.suffix.lower() in CLIP_SUFFIXES:
            self._open_clip(path)
            return
        rgb = load_rgb(path, int(max(self.w, self.h) * 1.25))
        self.photo = to_skia(rgb)
        tiny = Image.fromarray(rgb).resize((54, max(2, int(54 * rgb.shape[0] / rgb.shape[1]))))
        self.blurred = to_skia(np.asarray(tiny.resize((270, tiny.height * 5), Image.BICUBIC)))
        if self.scene.get("cutout"):
            parts = cut_out(rgb, self.scene.get("box"))
            if parts is None:
                self.warnings.append(f"{self.scene.get('id')}: không tách được chủ thể")
            else:
                self.person, self.clean_bg = to_skia(parts[0]), to_skia(parts[1])
                self.person_alpha = parts[0][..., 3]

    def _open_clip(self, path: Path) -> None:
        vf = (
            f"scale={self.w}:{self.h}:force_original_aspect_ratio=increase,"
            f"crop={self.w}:{self.h},fps={self.fps}"
        )
        cmd = [self.ffmpeg, "-v", "error", "-stream_loop", "-1", "-i", str(path)]
        cmd += ["-an", "-vf", vf, "-pix_fmt", "rgba", "-f", "rawvideo", "-"]
        self._clip = subprocess.Popen(  # noqa: S603
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        )

    def close(self) -> None:
        if self._clip is not None:
            self._clip.kill()
            self._clip.wait()
            self._clip = None

    # --- vẽ -----------------------------------------------------------------------------
    def _cover(self, c: Any, image: Any, zoom: float, dx: float, dy: float, p: Any = None) -> None:
        k = max(self.dw / image.width(), self.dh / image.height()) * zoom
        w, h = image.width() * k, image.height() * k
        rect = skia.Rect.MakeXYWH((self.dw - w) / 2 + dx, (self.dh - h) / 2 + dy, w, h)
        c.drawImageRect(image, rect, _SAMPLING, p)

    def _camera(self, t: float) -> tuple[float, float, float]:
        """(zoom, dx, dy) theo mốc keyframe người dùng đặt, hoặc kiểu máy quay của cảnh."""
        keys = self.scene.get("keyframes")
        if keys:
            zoom, x, y = keyframe_at(keys, t / self.dur)
            return zoom, x * self.dw, y * self.dh
        u = ease_in_out(t / self.dur)
        motion = self.scene.get("motion") or "zoom_in"
        if motion == "zoom_out":
            return 1.16 - 0.12 * u, 0, 0
        if motion in ("pan_left", "pan_right"):
            sign = -1 if motion == "pan_left" else 1
            return 1.14, sign * (u - 0.5) * self.dw * 0.09, 0
        if motion == "tilt_up":
            return 1.14, 0, (u - 0.5) * self.dh * 0.06
        if motion == "punch":
            return 1.04 + 0.16 * (1 - ease_out(t / 0.45)) + 0.05 * u, 0, 0
        return 1.02 + 0.13 * u, 0, 0

    def _background(self, c: Any, t: float) -> None:
        top, bottom = self.style.bg
        shader = skia.GradientShader.MakeLinear([(0, 0), (self.dw, self.dh)], [top, bottom])
        c.drawPaint(skia.Paint(Shader=shader))
        for i in range(3):  # quầng sáng trôi chậm: nền không bao giờ đứng yên
            x = self.dw * (0.2 + 0.3 * i + 0.08 * math.sin(t * 0.7 + i * 2))
            y = self.dh * (0.25 + 0.25 * i + 0.05 * math.cos(t * 0.9 + i))
            glow = skia.GradientShader.MakeRadial(
                (x, y), self.dw * 0.55, [alpha(self.style.accent, 0.22), 0x00000000]
            )
            c.drawPaint(skia.Paint(Shader=glow))

    def _title_box(self) -> tuple[Any, list[str], float, float, float] | None:
        """(font, dòng, cỡ, đỉnh, đáy) của tiêu đề theo tọa độ thiết kế; None nếu không có."""
        text = str(self.scene.get("title") or "").strip()
        if not text:
            return None
        st = self.style
        font, lines, size = fit_lines(self.fonts, text, self.dw * 0.86, st.title_size, 3)
        top = self.dh * float(self.scene.get("title_pos") or st.title_pos)
        return font, lines, size, top, top + (len(lines) - 1) * size * 1.18 + size * 0.38

    def _person_hides_title(self) -> bool:
        """Người to quá thì "chữ nằm sau người" thành mất chữ: khi đó đưa chữ ra trước."""
        if self._title_in_front is None:
            box = self._title_box()
            self._title_in_front = False
            if box and self.person_alpha is not None:
                _font, _lines, size, top, bottom = box
                ih, iw = self.person_alpha.shape
                k = max(self.dw / iw, self.dh / ih)
                left, above = (self.dw - iw * k) / 2, (self.dh - ih * k) / 2
                region = self.person_alpha[
                    max(0, int((top - size - above) / k)) : max(1, int((bottom - above) / k)),
                    max(0, int((self.dw * 0.1 - left) / k)) : int((self.dw * 0.9 - left) / k),
                ]
                self._title_in_front = bool(region.size) and float((region > 127).mean()) > 0.22
        return self._title_in_front

    def _scrim(self, c: Any, top: float, bottom: float) -> None:
        """Dải tối mờ sau tiêu đề để chữ trắng đọc được cả trên nền trắng."""
        a, b = max(0.0, top - 260), bottom + 170
        shade = skia.GradientShader.MakeLinear(
            points=[skia.Point(0, a), skia.Point(0, b)],
            colors=[0x00000000, 0x73000000, 0x73000000, 0x00000000],
            positions=[0.0, 0.3, 0.7, 1.0],
        )
        c.drawRect(skia.Rect.MakeLTRB(0, a, self.dw, b), skia.Paint(Shader=shade))

    def _title(self, c: Any, t: float) -> None:
        box = self._title_box()
        if box is None:
            return
        st = self.style
        font, lines, size, top, bottom = box
        warning = f"{self.scene.get('id')}: tiêu đề quá dài, đã thu nhỏ"
        if size < st.title_size * 0.55 and warning not in self.warnings:
            self.warnings.append(warning)
        if self.photo is not None or self._clip is not None:
            self._scrim(c, top, bottom)
        index = 0
        for li, line in enumerate(lines):
            x = (self.dw - font.measureText(line)) / 2
            y = top + li * size * 1.18
            for word in line.split():
                delay = 0.12 + index * 0.09
                u = clamp((t - delay) / 0.42)
                width = font.measureText(word)
                if u > 0:
                    self._word(c, word, x, y, width, size, font, u)
                x += font.measureText(word + " ")
                index += 1
        bar = ease_out((t - 0.35) / 0.5) * self.dw * 0.22
        y = top + (len(lines) - 1) * size * 1.18 + size * 0.38
        c.drawRoundRect(skia.Rect.MakeXYWH((self.dw - bar) / 2, y, bar, 10), 5, 5, paint(st.accent))

    def _word(
        self, c: Any, word: str, x: float, y: float, w: float, size: float, font: Any, u: float
    ) -> None:
        anim = self.style.title_anim
        c.save()
        a = ease_out(u)
        if anim == "drop":
            c.translate(0, -(1 - ease_back(u)) * size * 0.9)
        elif anim == "slide":
            c.translate(-(1 - ease_out(u)) * self.dw * 0.35, 0)
        elif anim == "pop":
            k = max(0.01, ease_back(u))
            c.translate(x + w / 2, y - size * 0.35)
            c.scale(k, k)
            c.translate(-(x + w / 2), -(y - size * 0.35))
        elif anim == "mask":
            c.clipRect(skia.Rect.MakeLTRB(x - 30, y - size * 1.25, x + w + 30, y + size * 0.3))
            c.translate(0, (1 - ease_out(u)) * size * 1.3)
            a = 1.0
        elif anim == "type":
            word = word[: max(1, int(len(word) * u + 0.5))]
            a = 1.0
        stroke = paint(
            0xFF0B0B10, 0.55 * a, Style=skia.Paint.kStroke_Style, StrokeWidth=size * 0.11
        )
        c.drawString(word, x, y, font, stroke)
        c.drawString(word, x, y, font, paint(self.style.ink, a))
        c.restore()

    def _media(self, c: Any, t: float) -> None:
        zoom, dx, dy = self._camera(t)
        grade = _grade_filter(self.style.grade)
        graded = skia.Paint(ColorFilter=grade, AntiAlias=True) if grade else None
        if self._clip is not None:
            raw = self._clip.stdout.read(self.w * self.h * 4) if self._clip.stdout else b""
            if len(raw) == self.w * self.h * 4:
                frame = np.frombuffer(raw, np.uint8).reshape(self.h, self.w, 4)
                self._clip_image = to_skia(frame.copy())
            if self._clip_image is not None:
                self._cover(c, self._clip_image, zoom, dx, dy, graded)
            self._title(c, t)
            return
        if self.photo is None:
            self._title(c, t)
            return
        if self.person is not None:
            # parallax: nền zoom ít, chữ ở giữa, người zoom nhiều -> chữ nằm SAU người
            self._cover(c, self.clean_bg, 1 + (zoom - 1) * 0.35, dx * 0.3, dy * 0.3, graded)
            c.drawPaint(paint(0xFF000000, 0.12))
            in_front = self._person_hides_title()
            if not in_front:
                self._title(c, t)
            self._cover(c, self.person, 1 + (zoom - 1) * 1.1, dx, dy, graded)
            if in_front:
                self._title(c, t)
            return
        layout = self.scene.get("layout") or self.style.layout
        if layout in ("full", "cinema"):
            ratio = (self.photo.width() / self.photo.height()) / (self.dw / self.dh)
            if 0.66 <= ratio <= 1.5:
                self._cover(c, self.photo, zoom, dx, dy, graded)
            else:
                self._cover(c, self.blurred, 1.25, -dx * 0.5, 0)
                c.drawPaint(paint(0xFF000000, 0.28))
                self._framed(c, t, self.dw * 0.92, self.dh * 0.72, self.dh * 0.54, zoom, 0, graded)
        elif layout == "card":
            self._cover(c, self.blurred, 1.3, -dx, 0)
            c.drawPaint(paint(self.style.bg[0], 0.55))
            tilt = (1 - ease_out(t / 0.7)) * 7 - 1.2
            self._framed(c, t, self.dw * 0.84, self.dh * 0.56, self.dh * 0.54, zoom, tilt, graded)
        else:  # split: ảnh ở trên, bảng chữ ở dưới
            c.save()
            c.clipRect(skia.Rect.MakeWH(self.dw, self.dh * 0.66))
            self._cover(c, self.photo, zoom, dx, dy - self.dh * 0.12, graded)
            c.restore()
            slide = (1 - ease_out(t / 0.5)) * self.dh * 0.34
            panel = skia.Rect.MakeXYWH(0, self.dh * 0.66 + slide, self.dw, self.dh * 0.34)
            c.drawRect(panel, paint(self.style.bg[0], 0.94))
            c.drawRect(skia.Rect.MakeXYWH(0, panel.top(), self.dw, 12), paint(self.style.accent))
        self._title(c, t)

    def _framed(
        self,
        c: Any,
        t: float,
        max_w: float,
        max_h: float,
        center_y: float,
        zoom: float,
        tilt: float,
        p: Any,
    ) -> None:
        img = self.photo
        k = min(max_w / img.width(), max_h / img.height())
        w, h = img.width() * k, img.height() * k
        rise = (1 - ease_out(t / 0.6)) * self.dh * 0.18
        rect = skia.Rect.MakeXYWH((self.dw - w) / 2, center_y - h / 2 + rise, w, h)
        c.save()
        c.rotate(tilt, self.dw / 2, center_y)
        shadow = paint(0xFF000000, 0.45, ImageFilter=skia.ImageFilters.Blur(22, 22))
        c.drawRoundRect(rect.makeOffset(0, 26), 36, 36, shadow)
        clip = skia.Path()
        clip.addRoundRect(rect, 36, 36)
        c.clipPath(clip, True)
        inner = 1 + (zoom - 1) * 0.6
        dw, dh = w * (inner - 1) / 2, h * (inner - 1) / 2
        c.drawImageRect(img, rect.makeOutset(dw, dh), _SAMPLING, p)
        c.restore()

    def _particles(self, c: Any, t: float) -> None:
        kinds = [e for e in self.effects if e in ("snow", "sparkle", "confetti", "dust")]
        for kind in (e for e in self.effects if e in ("rain", "fog", "embers")):
            self._weather(c, t, kind)
        for kind in kinds:
            for i, (rx, ry, rz) in enumerate(self.flakes):
                if kind == "snow":
                    x = rx * self.dw + 46 * math.sin(t * (0.8 + rz) + i)
                    y = (ry * self.dh + t * (90 + 190 * rz)) % self.dh
                    c.drawCircle(x, y, 2.5 + 6 * rz, paint(0xFFFFFFFF, 0.35 + 0.5 * rz))
                elif kind == "dust":
                    x = (rx * self.dw + t * 22 * (rz - 0.5)) % self.dw
                    y = (ry * self.dh - t * 26 * rz) % self.dh
                    c.drawCircle(x, y, 1.5 + 4 * rz, paint(0xFFFFE9B0, 0.18 + 0.25 * rz))
                elif kind == "sparkle" and i < 26:
                    a = max(0.0, math.sin(t * (2 + 3 * rz) + i))
                    x, y, r = rx * self.dw, ry * self.dh, 8 + 20 * rz
                    line = paint(0xFFFFFFFF, a, StrokeWidth=3)
                    c.drawLine(x - r, y, x + r, y, line)
                    c.drawLine(x, y - r, x, y + r, line)
                elif kind == "confetti":
                    colors = (self.style.accent, 0xFFFFFFFF, 0xFF4CC9F0, 0xFFF72585)
                    x = rx * self.dw + 60 * math.sin(t * 2 + i)
                    y = (ry * self.dh * 1.2 + t * (260 + 320 * rz)) % (self.dh * 1.2) - 60
                    c.save()
                    c.rotate((t * 260 * (rz + 0.3) + i * 37) % 360, x, y)
                    c.drawRect(skia.Rect.MakeXYWH(x, y, 22, 10), paint(colors[i % 4], 0.85))
                    c.restore()

    def _weather(self, c: Any, t: float, kind: str) -> None:
        """Khí trời phủ lên tranh đứng yên: mưa xiên, sương trôi, tàn lửa bay lên."""
        for i, (rx, ry, rz) in enumerate(self.flakes):
            if kind == "rain":
                x = (rx * (self.dw + 300) - t * 320 * (0.7 + rz)) % (self.dw + 300) - 150
                y = (ry * self.dh + t * (1500 + 900 * rz)) % self.dh
                drop = 34 + 40 * rz
                line = paint(0xFFDDE8FF, 0.14 + 0.2 * rz, StrokeWidth=1.5 + 1.5 * rz)
                c.drawLine(x, y, x - drop * 0.22, y + drop, line)
            elif kind == "embers":
                x = rx * self.dw + 34 * math.sin(t * (1.2 + rz) + i)
                y = (ry * self.dh - t * (60 + 150 * rz)) % self.dh
                flicker = 0.35 + 0.4 * abs(math.sin(t * (3 + 4 * rz) + i))
                c.drawCircle(x, y, 1.5 + 3.5 * rz, paint(0xFFFF9A3C, flicker))
            elif i < 9:  # sương: vài mảng mờ lớn trôi ngang
                x = (rx * self.dw * 1.6 + t * (26 + 40 * rz)) % (self.dw * 1.6) - self.dw * 0.3
                y = self.dh * (0.35 + 0.6 * ry)
                radius = self.dw * (0.28 + 0.22 * rz)
                glow = skia.GradientShader.MakeRadial(
                    (x, y), radius, [alpha(0xFFCBD5E6, 0.17), 0x00CBD5E6]
                )
                c.drawCircle(x, y, radius, skia.Paint(Shader=glow))

    def _logo(self, c: Any) -> None:
        source = self.job.get("logo")
        if not source or not Path(source).is_file():
            return
        if self._logo_image is None:
            with Image.open(source) as raw:
                mark = raw.convert("RGBA")
                mark.thumbnail((360, 200), Image.LANCZOS)
                self._logo_image = to_skia(np.asarray(mark).copy())
        width = 190.0
        height = width * self._logo_image.height() / self._logo_image.width()
        rect = skia.Rect.MakeXYWH(self.dw - width - 40, 46, width, height)
        c.drawImageRect(self._logo_image, rect, _SAMPLING, skia.Paint(Alphaf=0.92, AntiAlias=True))

    def _pill(
        self, c: Any, text: str, cx: float, cy: float, size: float, fill: int, ink: int, k: float
    ) -> None:
        font, lines, size = fit_lines(self.fonts, text, self.dw * 0.8, size, 1)
        line = " ".join(lines)
        w, h = font.measureText(line) + size * 1.4, size * 1.9
        c.save()
        c.translate(cx, cy)
        c.scale(max(0.01, k), max(0.01, k))
        rect = skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h)
        shadow = paint(0xFF000000, 0.35, ImageFilter=skia.ImageFilters.Blur(14, 14))
        c.drawRoundRect(rect.makeOffset(0, 12), h / 2, h / 2, shadow)
        c.drawRoundRect(rect, h / 2, h / 2, paint(fill))
        c.drawString(line, -font.measureText(line) / 2, size * 0.36, font, paint(ink))
        c.restore()

    def _extras(self, c: Any, t: float) -> None:
        st, sc = self.style, self.scene
        label = str(sc.get("label") or "").strip()
        if label:
            x = self.dw * 0.5 - (1 - ease_out((t - 0.5) / 0.5)) * self.dw
            self._pill(c, label, x, self.dh * 0.285, 46, st.accent, st.on_accent, 1)
        price = str(sc.get("price") or "").strip()
        if price:
            k = ease_back((t - 0.7) / 0.45) if t > 0.7 else 0.0
            if k > 0:
                c.save()
                c.translate(self.dw * 0.74, self.dh * 0.44)
                c.rotate(-12 + 3 * math.sin(t * 4))
                c.scale(k, k)
                star = skia.Path()
                for i in range(24):
                    r = 180 if i % 2 == 0 else 148
                    a = math.pi * i / 12
                    point = (r * math.cos(a), r * math.sin(a))
                    star.moveTo(*point) if i == 0 else star.lineTo(*point)
                star.close()
                c.drawPath(star, paint(st.accent))
                font, lines, size = fit_lines(self.fonts, price, 240, 70, 2)
                for i, line in enumerate(lines):
                    y = (i - (len(lines) - 1) / 2) * size * 1.1 + size * 0.35
                    c.drawString(line, -font.measureText(line) / 2, y, font, paint(st.on_accent))
                c.restore()
        cta = str(sc.get("cta") or "").strip()
        if cta and t > 0.6:
            pulse = 1 + 0.045 * math.sin((t - 0.6) * 7)
            k = ease_back((t - 0.6) / 0.45) * pulse
            self._pill(c, cta, self.dw / 2, self.dh * 0.68, 60, st.accent, st.on_accent, k)
        if sc.get("rating"):
            stars = int(sc["rating"])
            for i in range(5):
                k = ease_back((t - 0.5 - i * 0.12) / 0.3) if t > 0.5 + i * 0.12 else 0.0
                color = st.accent if i < stars else 0xFF777777
                self._star(c, self.dw / 2 + (i - 2) * 96, self.dh * 0.62, 38 * k, color)
        if sc.get("step"):
            k = ease_back((t - 0.2) / 0.4) if t > 0.2 else 0.0
            self._pill(c, f"Bước {sc['step']}", 190, self.dh * 0.07, 44, st.accent, st.on_accent, k)
        if st.layout == "cinema":
            bar = self.dh * 0.085 * ease_out(t / 0.8)
            c.drawRect(skia.Rect.MakeWH(self.dw, bar), paint(0xFF000000))
            c.drawRect(skia.Rect.MakeXYWH(0, self.dh - bar, self.dw, bar), paint(0xFF000000))
        if self.job.get("template") == "news":
            self._ticker(c, t)
        brand = str(self.job.get("brand") or "").strip()
        if brand:
            font = self.fonts.get(34, "Bold")
            lift = 150 if str(self.job.get("ticker") or "").strip() else 56  # chừa chỗ chữ chạy
            c.drawString(brand, 48, self.dh - lift, font, paint(0xFFFFFFFF, 0.8))

    def _ticker(self, c: Any, t: float) -> None:
        text = str(self.job.get("ticker") or "").strip()
        if not text:
            return
        y = self.dh * 0.93
        c.drawRect(skia.Rect.MakeXYWH(0, y, self.dw, 74), paint(self.style.accent))
        font = self.fonts.get(38, "Bold")
        width = font.measureText(text + "   •   ")
        offset = (float(self.scene.get("start", 0)) + t) * 150 % width
        x = -offset
        while x < self.dw:
            c.drawString(text + "   •   ", x, y + 50, font, paint(0xFFFFFFFF))
            x += width

    def _star(self, c: Any, x: float, y: float, r: float, color: int) -> None:
        if r <= 0:
            return
        path = skia.Path()
        for i in range(10):
            radius = r if i % 2 == 0 else r * 0.44
            a = -math.pi / 2 + math.pi * i / 5
            point = (x + radius * math.cos(a), y + radius * math.sin(a))
            path.moveTo(*point) if i == 0 else path.lineTo(*point)
        path.close()
        c.drawPath(path, paint(color))

    def _subtitles(self, c: Any, t: float) -> None:
        if not self.words or not self.job.get("subtitles", True):
            return
        chunks = caption_chunks(self.words)
        current = next((x for x in chunks if t <= x[-1]["end"]), chunks[-1])
        if t < current[0]["start"] - 0.1:
            return
        font, lines, size = fit_lines(
            self.fonts, " ".join(w["w"] for w in current), self.dw * 0.84, 62, 2
        )
        y = self.dh * 0.78
        k = 0
        for line in lines:
            x = (self.dw - font.measureText(line)) / 2
            for word in line.split():
                info = current[k]
                active = info["start"] <= t < info["end"]
                width = font.measureText(word)
                if active:
                    box = skia.Rect.MakeXYWH(x - 12, y - size * 0.98, width + 24, size * 1.3)
                    c.drawRoundRect(box, 16, 16, paint(self.style.accent))
                else:
                    edge = paint(
                        0xFF000000, 0.75, Style=skia.Paint.kStroke_Style, StrokeWidth=size * 0.16
                    )
                    c.drawString(word, x, y, font, edge)
                ink = self.style.on_accent if active else 0xFFFFFFFF
                c.drawString(word, x, y, font, paint(ink))
                x += font.measureText(word + " ")
                k += 1
            y += size * 1.34

    def _transition(self, c: Any, t: float) -> None:
        kind = self.scene.get("transition") or self.style.transition
        enter = 1 - ease_in_out(t / _TRANS)  # 1 -> 0 lúc vào cảnh
        leave = ease_in_out((t - (self.dur - _TRANS)) / _TRANS)  # 0 -> 1 lúc rời cảnh
        cover = max(enter, leave)
        if cover <= 0 or kind == "none":
            return
        if kind == "flash":
            c.drawPaint(paint(0xFFFFFFFF, cover))
        elif kind in ("fade", "zoom"):
            c.drawPaint(paint(0xFF000000, cover))
        elif kind == "slide":
            h = self.dh * cover
            y = 0 if leave > enter else self.dh - h
            c.drawRect(skia.Rect.MakeXYWH(0, y, self.dw, h), paint(self.style.bg[0]))
        elif kind == "circle":
            path = skia.Path()
            path.addRect(skia.Rect.MakeWH(self.dw, self.dh))
            path.addCircle(self.dw / 2, self.dh / 2, math.hypot(self.dw, self.dh) / 2 * (1 - cover))
            path.setFillType(skia.PathFillType.kEvenOdd)
            c.drawPath(path, paint(self.style.accent))
        else:  # wipe: hai dải màu quét chéo
            for i, color in enumerate((self.style.accent, self.style.bg[0])):
                u = clamp(cover * 1.25 - i * 0.25)
                w = (self.dw + 500) * u
                x = -400 if leave > enter else self.dw + 400 - w
                path = skia.Path()
                path.moveTo(x + 200, 0)
                path.lineTo(x + w + 200, 0)
                path.lineTo(x + w - 200, self.dh)
                path.lineTo(x - 200, self.dh)
                path.close()
                c.drawPath(path, paint(color))

    def draw(self, c: Any, t: float) -> None:
        c.save()
        c.scale(self.s, self.s)
        self._background(c, t)
        kind = self.scene.get("transition") or self.style.transition
        if kind == "zoom":
            k = 1 + 0.25 * (1 - ease_out(t / 0.4))
            c.translate(self.dw / 2, self.dh / 2)
            c.scale(k, k)
            c.translate(-self.dw / 2, -self.dh / 2)
        if "shake" in self.effects and t < 0.45:
            c.translate(14 * math.sin(t * 90) * (1 - t / 0.45), 0)
        self._media(c, t)
        shade = skia.GradientShader.MakeLinear(
            [(0, self.dh * 0.6), (0, self.dh)], [0x00000000, 0xB8000000]
        )
        c.drawRect(skia.Rect.MakeLTRB(0, self.dh * 0.6, self.dw, self.dh), skia.Paint(Shader=shade))
        self._particles(c, t)
        self._extras(c, t)
        self._logo(c)
        self._subtitles(c, t)
        progress = (float(self.scene.get("start", 0)) + t) / float(self.job.get("total") or 1)
        c.drawRect(skia.Rect.MakeWH(self.dw * clamp(progress), 9), paint(self.style.accent))
        self._transition(c, t)
        c.restore()

    def frames(self, surface: Canvas) -> Iterator[Any]:
        for i in range(max(1, round(self.dur * self.fps))):
            with surface.surface as c:
                self.draw(c, i / self.fps)
            yield surface.frame()


def render_scene(job: dict[str, Any], ffmpeg: str, out: Path) -> list[str]:
    """Dựng một cảnh ra file mp4 (không tiếng). Trả cảnh báo (vd chữ phải thu nhỏ)."""
    renderer = SceneRenderer(job, ffmpeg)
    surface = Canvas(renderer.w, renderer.h)
    partial = out.with_name(out.stem + ".part.mp4")
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba"]
    cmd += ["-s", f"{renderer.w}x{renderer.h}", "-r", str(renderer.fps), "-i", "-"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    cmd += ["-g", str(renderer.fps * 2), str(partial)]
    encoder = subprocess.Popen(cmd, stdin=subprocess.PIPE)  # noqa: S603
    try:
        assert encoder.stdin is not None  # noqa: S101
        for frame in renderer.frames(surface):
            encoder.stdin.write(frame.tobytes())
        encoder.stdin.close()
        if encoder.wait(timeout=600) != 0:
            raise RuntimeError("ffmpeg không mã hóa được cảnh")
    finally:
        renderer.close()
        if encoder.poll() is None:
            encoder.kill()
    partial.replace(out)
    return sorted(set(renderer.warnings))
