# ruff: noqa: PLR2004
"""Sân khấu 3D: máy quay phối cảnh, góc qua vai, ánh sáng theo màu bối cảnh (ADR-0052).

Diễn xuất, phụ đề, chuyển cảnh dùng chung với sân khấu 2D (`stage.Stage`)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import skia

from providers.local_studio.gfx import ease_in_out, load_rgb
from providers.local_toon import cast3d
from providers.local_toon.avatar import Avatar, Model
from providers.local_toon.gl3d import Mesh, Painter, camera
from providers.local_toon.stage import _SMOOTH, Stage

_GL_TEXTURE_2D, _GL_RGBA8 = 0x0DE1, 0x8058
_WARMUP = 24  # khung chạy trước mỗi cảnh quay để tóc và tay vào nhịp
_GROWN = {"child": 0.76, "teen": 0.94, "elder": 0.96}
# cỡ cảnh -> (bề cao khung tính bằng mét, thân quay về phía bạn diễn, độ mờ nền)
_SIZE = {
    "wide": (1.32, 40, 2.0), "two": (0.98, 40, 5.0), "medium": (0.84, 34, 7.0),
    "over": (0.8, 58, 11.0), "board": (0.86, 26, 9.0), "close": (0.5, 24, 13.0),
    "react": (0.54, 26, 13.0),
}  # fmt: skip


class Stage3D(Stage):
    def __init__(self, job: dict[str, Any], surface: Any) -> None:
        super().__init__(job, surface.surface.getCanvas())
        self._gr = surface._gr
        self.painter = Painter(surface._gl, self.w, self.h)
        chosen = cast3d.choose([p for p in job["characters"] if not p.get("offscreen")])
        models: dict[str, Mesh] = {}
        self.meshes: dict[str, Mesh] = {}
        self.paint = {name: paint for name, (_f, paint) in chosen.items()}
        for name, (file, _paint) in chosen.items():
            if file not in models:
                model = Model(cast3d.folder() / f"{file}.vrm")
                sleeves = cast3d.has_sleeves(file)
                models[file] = Mesh(surface._gl, self.painter.program, model, sleeves)
            self.meshes[name] = models[file]
        self.gap = 0.8 if self.w >= self.h else 0.48
        sizes = {p["name"]: _GROWN.get(p.get("age", ""), 1.0) for p in job["characters"]}
        for scene in self.scenes:
            names = list(scene["actors"])
            first = -self.gap * (len(names) - 1) / 2
            scene["bodies"] = {
                n: Avatar(self.meshes[n].model, first + self.gap * i, sizes[n])
                for i, n in enumerate(names)
            }
        self._lights: dict[str, dict[str, Any]] = {}
        self._shot: Any = None
        self._time = 0.0

    # --- ánh sáng ---------------------------------------------------------------------------
    def _light(self, place: dict[str, Any]) -> dict[str, Any]:
        """Hướng và màu nắng đọc từ chính tranh nền, nên người và cảnh cùng một không khí."""
        if place["id"] not in self._lights:
            path = Path(str(place.get("image") or ""))
            side, tone, dark = -1.0, np.array([1.0, 0.98, 0.95]), 1.0
            if path.is_file():
                small = cv2.resize(load_rgb(path, 320), (32, 18), interpolation=cv2.INTER_AREA)
                pixels = small.astype(float) / 255
                luma = pixels.mean(2)
                side = -1.0 if luma[:, :16].mean() >= luma[:, 16:].mean() else 1.0
                bright = pixels[luma >= np.quantile(luma, 0.75)].mean(0)
                tone = bright / max(0.05, bright.max())
                dark = float(np.clip(0.72 + 0.6 * luma.mean(), 0.82, 1.0))
            sun = (1 - 0.35) + 0.35 * tone
            sun = sun / sun.mean() * dark
            fill = (0.75 + 0.25 * tone) * np.array([0.93, 0.93, 1.03]) * dark * 0.95
            way = np.array([side * 0.5, 0.5, 0.72])
            self._lights[place["id"]] = {
                "light": way / np.linalg.norm(way),
                "sun": np.clip(sun, 0, 1.12),
                "fill": fill,
                "rim": 0.4 + 0.6 * tone,
            }
        return self._lights[place["id"]]

    # --- máy quay ---------------------------------------------------------------------------
    def _frame(self, shot: dict[str, Any], t: float) -> dict[str, Any]:
        scene = self.scenes[shot["scene"]]
        bodies, actors = scene["bodies"], scene["actors"]
        kind = shot["kind"]
        focus = [n for n in shot["focus"] if n in bodies] or list(bodies)
        if kind == "over" and (len(focus) < 2 or self.w < self.h):
            kind = "medium"
        if kind in ("wide", "two") and len(bodies) == 1:
            kind = "medium"
        tall, cheat, blur = _SIZE[kind]
        ratio = self.w / self.h
        me = bodies[focus[0]]
        side = float(actors[focus[0]].facing)
        if kind in ("wide", "two"):
            shown = list(bodies) if kind == "wide" else focus
            xs = [bodies[n].x for n in shown]
            margin = (0.95 if kind == "wide" else 0.72) if ratio >= 1 else 0.42
            tall = max(tall, (max(xs) - min(xs) + margin) / ratio)
            top = max(bodies[n].tall for n in shown) + 0.24
            x, yaw = (max(xs) + min(xs)) / 2, 0.0
        else:
            tall *= (1.25 if ratio < 1 else 1.0) * me.size
            top = me.tall + 0.23 * me.size
            x = me.x + side * tall * (0.11 if ratio > 1 else 0.02)
            yaw = side * math.radians(cheat * 0.45)
            if kind == "board":
                x, yaw = me.x + side * tall * (0.24 * ratio if ratio > 1 else 0.0), 0.0
                top += 0.0 if ratio > 1 else tall * 0.37  # khung dọc: bảng trên, người dưới
            if kind == "over":
                x, yaw = me.x + side * 0.1, side * math.radians(63)
        y = top - tall * (0.5 - (0.05 if kind in ("close", "react") else 0.08))
        u = (t - shot["start"]) / max(0.1, shot["end"] - shot["start"])
        move, k = shot["move"], ease_in_out(u)
        if move == "push":
            tall *= 1 - 0.09 * u
        elif move == "pull":
            tall *= 0.92 + 0.1 * k
        elif move == "pan":
            yaw += math.radians(9) * (k - 0.5)
        yaw += math.radians(3.2) * (u - 0.5)  # máy luôn trôi nhẹ: thấy rõ chiều sâu
        y += 0.0035 * math.sin(t * 0.8)
        return {
            "target": np.array([x, y, 0.0]), "yaw": yaw, "tall": tall, "blur": blur,
            "cheat": math.radians(cheat), "kind": kind, "focus": focus,
        }  # fmt: skip

    def _scenery(self, place: dict[str, Any], view: dict[str, Any]) -> None:
        image = self._backdrop(place, view["blur"] * image_scale(self.w, self.h))
        zoom = 1.1 + 0.42 * max(0.0, 1.35 - view["tall"])
        if view["kind"] == "over":
            zoom += 0.35
        scale = max(self.w / image.width(), self.h / image.height()) * zoom
        width, height = image.width() * scale, image.height() * scale
        room = width - self.w
        x = -room / 2 + max(-1.0, min(1.0, view["yaw"] / 1.15)) * room / 2
        x -= view["target"][0] * self.w * 0.05
        x = min(0.0, max(-room, x))
        y = (self.h - height) * 0.45
        self.c.drawImageRect(image, skia.Rect.MakeXYWH(x, y, width, height), _SMOOTH)

    # --- một khung hình ---------------------------------------------------------------------
    def draw(self, shot: dict[str, Any], t: float) -> None:
        if self._bare(shot, t):
            return
        scene = self.scenes[shot["scene"]]
        view = self._frame(shot, t)
        fresh = self._shot is not shot
        steps = [(t, max(1e-3, t - self._time))]
        if fresh:
            for body in scene["bodies"].values():
                body.reset()
            steps = [(t - (_WARMUP - i) / 30, 1 / 30) for i in range(_WARMUP + 1)]
        self._shot, self._time = shot, t
        for name, body in scene["bodies"].items():
            for at, dt in steps:
                body.pose(scene["actors"][name].pose(at), dt, view["cheat"])
        place = next(p for p in self.job["places"] if p["id"] == scene["place"])
        self._scenery(place, view)
        self._people(scene, view, self._light(place))
        self._finish(shot, t)

    def _people(self, scene: dict[str, Any], view: dict[str, Any], light: dict[str, Any]) -> None:
        everyone = list(scene["bodies"])
        kind, focus = view["kind"], view["focus"]
        layers = [(everyone, 0.0)]
        if kind in (
            "medium",
            "close",
            "react",
            "board",
        ):  # một người một khung, không để ai bị cắt nửa mặt
            layers = [(focus[:1], 0.0)]
        elif kind == "over":  # vai người nghe ở tiền cảnh, mờ như ống kính thật
            layers = [(focus[:1], 0.0), (focus[1:2], 9.0 * self.unit)]
        # máy quay sang bên thì đèn chính đi theo một phần, mặt người nói không chìm trong bóng
        turn = view["yaw"] * 0.75
        x, y, z = light["light"]
        way = np.array(
            [x * math.cos(turn) + z * math.sin(turn), y, z * math.cos(turn) - x * math.sin(turn)]
        )
        light = {**light, "light": way}
        cam = camera(view["target"], view["yaw"], 0.03, view["tall"], self.w / self.h)
        self.c.flush() if hasattr(self.c, "flush") else None
        self._gr.flushAndSubmit()
        textures = []
        for i, (names, blur) in enumerate(layers):
            group = [(scene["bodies"][n], self.meshes[n], self.paint[n]) for n in names]
            textures.append((self.painter.draw(i, group, cam, light), blur))
        self._gr.resetContext()
        for texture, blur in textures:
            self._lay(texture, blur)

    def _lay(self, texture: Any, blur: float) -> None:
        info = skia.GrGLTextureInfo(_GL_TEXTURE_2D, texture.glo, _GL_RGBA8)
        back = skia.GrBackendTexture(self.w, self.h, skia.GrMipmapped.kNo, info)
        image = skia.Image.MakeFromTexture(
            self._gr,
            back,
            skia.kBottomLeft_GrSurfaceOrigin,
            skia.kRGBA_8888_ColorType,
            skia.kPremul_AlphaType,
        )
        paint = skia.Paint()
        if blur:
            paint.setImageFilter(skia.ImageFilters.Blur(blur, blur))
        self.c.drawImage(image, 0, 0, skia.SamplingOptions(), paint)
        if not blur:  # quầng sáng nhẹ quanh vùng sáng, hòa người vào cảnh
            size = 16 * self.unit
            glow = skia.Paint(Alphaf=0.16, BlendMode=skia.BlendMode.kScreen)
            glow.setImageFilter(skia.ImageFilters.Blur(size, size))
            self.c.drawImage(image, 0, 0, skia.SamplingOptions(), glow)


def image_scale(width: int, height: int) -> float:
    return 1.0 if min(width, height) >= 1080 else 0.8


def make_stage(job: dict[str, Any], surface: Any) -> Stage:
    if job["style"] == "anime3d":
        if not surface.gpu:
            raise RuntimeError("Phong cách 3D cần card đồ họa; hãy chọn một phong cách 2D")
        return Stage3D(job, surface)
    return Stage(job, surface.surface.getCanvas())
