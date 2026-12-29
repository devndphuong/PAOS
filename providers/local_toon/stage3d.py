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
from providers.local_toon.avatar import Avatar, Model, rot
from providers.local_toon.blocking import Blocking, State
from providers.local_toon.gl3d import Mesh, Painter, camera
from providers.local_toon.stage import _SMOOTH, Stage

_GL_TEXTURE_2D, _GL_RGBA8 = 0x0DE1, 0x8058
_WARMUP = 24  # khung chạy trước mỗi cảnh quay để tóc và tay vào nhịp
_GROWN = {"child": 0.76, "teen": 0.94, "elder": 0.96}
# cỡ cảnh -> (bề cao khung tính bằng mét, thân quay về phía bạn diễn, độ mờ nền)
_SIZE = {
    "wide": (1.32, 40, 2.0), "two": (0.98, 40, 5.0), "medium": (0.84, 34, 7.0),
    "over": (0.8, 58, 11.0), "board": (0.86, 26, 9.0), "close": (0.5, 24, 13.0),
    "react": (0.54, 26, 13.0), "action": (1.9, 40, 1.0),
}  # fmt: skip


class Stage3D(Stage):
    def __init__(self, job: dict[str, Any], surface: Any) -> None:
        super().__init__(job, surface.surface.getCanvas())
        self._gr = surface._gr
        self.painter = Painter(surface._gl, self.w, self.h)
        chosen = cast3d.choose([p for p in job["characters"] if not p.get("offscreen")])
        models: dict[tuple[str, float], Mesh] = {}
        self.meshes: dict[str, Mesh] = {}
        self.paint = {name: paint for name, (_f, paint) in chosen.items()}
        for name, (file, paint) in chosen.items():
            hem = float(paint.get("hem") or 1.0)
            for need, long in ((file, hem), (paint.get("wig") or file, 1.0)):
                if (need, long) not in models:
                    model = Model(cast3d.folder() / f"{need}.vrm")
                    sleeves = cast3d.has_sleeves(need)
                    models[need, long] = Mesh(
                        surface._gl, self.painter.program, model, sleeves, long
                    )
            self.meshes[name] = models[file, hem]
        self.wigs = {n: models[p["wig"], 1.0] for n, (_f, p) in chosen.items() if p.get("wig")}
        self.gap = 0.8 if self.w >= self.h else 0.48
        sizes = {p["name"]: _GROWN.get(p.get("age", ""), 1.0) for p in job["characters"]}
        ages = {p["name"]: p.get("age", "") for p in job["characters"]}
        for scene in self.scenes:
            names = list(scene["actors"])
            first = -self.gap * (len(names) - 1) / 2
            scene["bodies"] = {
                n: Avatar(self.meshes[n].model, first + self.gap * i, sizes[n])
                for i, n in enumerate(names)
            }
            scene["blocking"] = self._blocking(scene, {n: b.x for n, b in scene["bodies"].items()})
            for name, body in scene["bodies"].items():
                old = ages[name] == "elder"
                body.stoop, body.droop = (0.2, 0.2) if old else (0.0, 0.0)
            scene["wigs"] = {
                n: Avatar(self.wigs[n].model, scene["bodies"][n].x, sizes[n])
                for n in names if n in self.wigs
            }  # fmt: skip
            for wig in scene["wigs"].values():
                wig.hair_only = True
        self._lights: dict[str, dict[str, Any]] = {}
        self._shot: Any = None
        self._time = 0.0

    def _blocking(self, scene: dict[str, Any], home: dict[str, float]) -> Blocking:
        inside = [x for x in self.job["lines"] if scene["start"] <= x["start"] < scene["end"]]
        return Blocking(home, inside, self.gap)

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
    def _frame(  # noqa: PLR0915 — mỗi cỡ cảnh một cách đặt máy
        self, shot: dict[str, Any], t: float
    ) -> dict[str, Any]:
        scene = self.scenes[shot["scene"]]
        bodies, actors = scene["bodies"], scene["actors"]
        kind = shot["kind"]
        focus = [n for n in shot["focus"] if n in bodies] or list(bodies)
        spots = self._spots(scene, t)
        if kind == "over" and (len(focus) < 2 or self.w < self.h):
            kind = "medium"
        if kind == "over" and abs(spots[focus[0]].x - spots[focus[1]].x) < 0.72:
            kind = "two"  # đứng sát nhau thì vai người nghe che hết mặt người nói
        if kind in ("wide", "two") and len(bodies) == 1:
            kind = "medium"
        tall, cheat, blur = _SIZE[kind]
        ratio = self.w / self.h
        if kind not in ("action", "wide"):  # người chưa vào cảnh hay đã đi thì không quay tới
            focus = [n for n in focus if spots[n].present] or focus
        me = bodies[focus[0]]
        side = float(actors[focus[0]].facing)
        if kind == "action":
            return self._follow(shot, t, focus)
        if kind in ("wide", "two"):
            shown = list(bodies) if kind == "wide" else focus
            shown = [n for n in shown if spots[n].present] or shown
            xs = [spots[n].x for n in shown]
            margin = (0.95 if kind == "wide" else 0.72) if ratio >= 1 else 0.42
            tall = max(tall, (max(xs) - min(xs) + margin) / ratio)
            top = max(self._top(bodies[n], spots[n]) for n in shown) + 0.24
            x, yaw = (max(xs) + min(xs)) / 2, 0.0
        else:
            tall *= (1.25 if ratio < 1 else 1.0) * me.size
            now = spots[focus[0]]
            top = self._top(me, now) + 0.23 * me.size
            x = now.x + side * tall * (0.11 if ratio > 1 else 0.02)
            yaw = side * math.radians(cheat * 0.45)
            if kind == "board":
                x, yaw = now.x + side * tall * (0.24 * ratio if ratio > 1 else 0.0), 0.0
                top += 0.0 if ratio > 1 else tall * 0.37  # khung dọc: bảng trên, người dưới
            if kind == "over":
                x, yaw = now.x + side * 0.1, side * math.radians(63)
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

    def _spots(self, scene: dict[str, Any], t: float) -> dict[str, State]:
        return {n: scene["blocking"].state(n, t) for n in scene["bodies"]}

    @staticmethod
    def _top(body: Avatar, now: State) -> float:
        """Đỉnh đầu (trừ tóc) ở độ cao nào khi đứng, ngồi, nằm."""
        seated = now.sit * max(0.0, body.hip_y - 0.5) * body.size
        return float((body.tall - seated) * (1 - now.lie) + 0.75 * now.lie)

    def _follow(self, shot: dict[str, Any], t: float, focus: list[str]) -> dict[str, Any]:
        """Toàn thân, máy chạy theo người đang di chuyển, luôn chừa khoảng trống phía trước mặt."""
        scene = self.scenes[shot["scene"]]
        ratio = self.w / self.h
        seen = [self._track(scene, shot, n, t) for n in focus]
        x = sum(seen) / len(seen)
        room = max(0.0, max(seen) - min(seen))
        # đủ cao cho người cao nhất và cho cú nhảy, chân luôn nằm trong khung
        high = max(scene["bodies"][n].tall for n in focus) + 0.33
        high += 0.2 * any(
            a["action"] == "jump" for a in scene["blocking"].acts if a["start"] < t + 1
        )
        tall = max(high + 0.17, 1.8, (room + 1.0) / ratio)
        u = (t - shot["start"]) / max(0.1, shot["end"] - shot["start"])
        return {
            "target": np.array([x, tall * 0.5 - 0.17, 0.0]),
            "yaw": math.radians(7) * (u - 0.5), "tall": tall * (1.02 - 0.04 * u), "blur": 1.0,
            "cheat": math.radians(40), "kind": "action", "focus": focus,
        }  # fmt: skip

    def _track(self, scene: dict[str, Any], shot: dict[str, Any], name: str, t: float) -> float:
        """Vị trí máy bám theo một người: lấy trung bình nên không giật, không ra khỏi sân."""
        edge = max((abs(b.x) for b in scene["bodies"].values()), default=0.0) + 0.25
        near = [
            scene["blocking"].state(name, min(shot["end"], max(shot["start"], t + d))).x
            for d in (-0.3, 0.0, 0.3, 0.6)
        ]
        return max(-edge, min(edge, sum(near) / len(near)))

    def _scenery(self, place: dict[str, Any], view: dict[str, Any]) -> None:
        image = self._backdrop(place, view["blur"] * image_scale(self.w, self.h))
        zoom = 1.1 + 0.42 * max(0.0, 1.35 - view["tall"])
        if view["kind"] == "over":
            zoom += 0.35
        scale = max(self.w / image.width(), self.h / image.height()) * zoom
        width, height = image.width() * scale, image.height() * scale
        room = width - self.w
        x = -room / 2 + max(-1.0, min(1.0, view["yaw"] / 1.15)) * room / 2
        x -= view["target"][0] * self.w * 0.09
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
            for body in (*scene["bodies"].values(), *scene["wigs"].values()):
                body.reset()
            steps = [(t - (_WARMUP - i) / 30, 1 / 30) for i in range(_WARMUP + 1)]
        self._shot, self._time = shot, t
        plan = scene["blocking"]
        for name, body in scene["bodies"].items():
            for at, dt in steps:
                now = plan.state(name, at)
                body.reach = self._reaches(scene, name, now, at)
                wig = scene["wigs"].get(name)
                if wig is not None:
                    wig.pose(scene["actors"][name].pose(at), dt, view["cheat"], now)
                    wig.stoop = body.stoop
                body.pose(scene["actors"][name].pose(at), dt, view["cheat"], now)
                if wig is not None:
                    wig.wear_on(body)
        place = next(p for p in self.job["places"] if p["id"] == scene["place"])
        self._scenery(place, view)
        self._shadows(scene, view)
        self._people(scene, view, self._light(place), t)
        seen = self.show.at(t)
        if seen:
            heads = self._heads(scene, view)
            self.show.bubble(self.c, seen[0], seen[2], (self.w, self.h), heads)
        self._finish(shot, t)

    def _reaches(  # noqa: PLR0911 — mỗi loại tiếp xúc một cách với tay
        self, scene: dict[str, Any], name: str, now: State, t: float
    ) -> dict[str, tuple[Any, float]]:
        """Điểm thật mà tay phải với tới: tay bạn diễn, vai, tay nắm cửa, sàn nhà."""
        job = now.reach
        if not job or job["k"] <= 0:
            return {}
        body, k = scene["bodies"][name], float(job["k"])
        near = "left" if scene["actors"][name].facing > 0 else "right"
        far = "right" if near == "left" else "left"
        kind = job["kind"]
        if kind == "floor":
            way = 1.0 if near == "left" else -1.0
            return {near: (np.array([now.x + way * 0.2, 0.28, 0.26]), k)}
        if kind in ("open_door", "close_door"):
            way = 1.0 if now.x > 0 else -1.0
            return {near: (np.array([now.x + way * 0.42, 1.0, 0.12]), k)}
        other = scene["bodies"].get(job.get("with") or "")
        if other is None:
            return {}
        there = scene["blocking"].state(job["with"], t)
        way = 1.0 if there.x > now.x else -1.0
        middle = (now.x + there.x) / 2
        chest = min(body.shoulder_y * body.size, other.shoulder_y * other.size)
        if kind == "hug":
            back = there.x + way * 0.08
            return {
                near: (np.array([back, chest - 0.08, -0.13]), k),
                far: (np.array([back, chest - 0.2, 0.17]), k),
            }
        if kind == "pat":
            spot = [there.x - way * 0.13, other.shoulder_y * other.size + 0.03, 0.05]
            tap = 0.03 * abs(math.sin(t * 7))
            return {near: (np.array([spot[0], spot[1] + tap, spot[2]]), k)}
        shake = 0.035 * math.sin(t * 11) if kind == "shake_hands" else 0.0
        offset = 0.035 if kind == "shake_hands" else 0.07
        return {near: (np.array([middle - way * offset, chest - 0.32 + shake, 0.13]), k)}

    def _shadows(self, scene: dict[str, Any], view: dict[str, Any]) -> None:
        """Bóng mềm dưới chân: không có nó thì người trông như lơ lửng trước tranh nền."""
        if view["kind"] not in ("action", "wide", "two"):
            return
        look, lens = camera(view["target"], view["yaw"], 0.03, view["tall"], self.w / self.h)
        for body in scene["bodies"].values():
            now = body.state
            if not now.present:
                continue
            wide = 0.24 + 0.55 * now.lie
            spots = [np.array([now.x + dx, 0.0, 0.0, 1.0]) for dx in (-wide, 0.0, wide)]
            seen = [lens @ (look @ p) for p in spots]
            px = [(p[0] / p[3] * 0.5 + 0.5) * self.w for p in seen]
            y = (0.5 - seen[1][1] / seen[1][3] * 0.5) * self.h
            half = abs(px[2] - px[0]) / 2
            dark = skia.Paint(Color=0xFF0B0A14, AntiAlias=True, Alphaf=0.42 / (1 + 3 * now.hop))
            dark.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, half * 0.16))
            self.c.drawOval(skia.Rect.MakeLTRB(px[1] - half, y - half * 0.2, px[1] + half,
                                               y + half * 0.2), dark)  # fmt: skip

    def _things(self, scene: dict[str, Any], names: list[str], t: float) -> list[tuple[str, Any]]:
        """Đồ đang cầm và đồ đạc đứng trong cảnh, kèm ma trận đặt."""
        out = []
        for item in scene["blocking"].sets:
            if item["kind"] == "door":
                out += self._door(item, scene["blocking"].door(item, t))
            elif item["who"] in names:
                turn = scene["actors"][item["who"]].facing * 0.5 if item["kind"] == "chair" else 0.0
                size = scene["bodies"][item["who"]].size
                flip = -1.0 if scene["actors"][item["who"]].facing < 0 else 1.0
                base = rot("y", turn if item["kind"] == "chair" else (0 if flip > 0 else math.pi))
                spot = [item["x"], 0.0, 0.0]
                if item["kind"] == "chair":  # ghế ở sau lưng, người lùi lại mới ngồi được
                    spot = list(np.array(spot) - base @ np.array([0.0, 0.0, 0.34 * size]))
                out.append((item["kind"], _put(spot, base * size)))
        for name in names:
            body = scene["bodies"][name]
            now = body.state
            if self.paint[name].get("glasses"):
                out.append(("glasses", body.face_anchor()))
            thing = now.prop or ("cane" if body.stoop and now.lie < 0.5 and now.sit < 0.5 else "")
            if not thing:
                continue
            side = body.near if now.prop else ("right" if body.near == "left" else "left")
            spot = body.grip(side)
            if now.prop and now.lift < 1:  # đang rút ra: lớn dần thay vì hiện bụp
                out.append((thing, _put(spot, body._root_turn * max(0.05, now.lift))))
                continue
            if thing == "cane":  # gậy chống từ lòng bàn tay thẳng xuống sàn
                tall = np.diag([1.0, max(0.3, spot[1]) / 0.74, 1.0])
                out.append((thing, _put(spot, body._root_turn @ tall)))
                continue
            out.append((thing, _put(spot, body._root_turn)))
        return out

    @staticmethod
    def _door(item: dict[str, Any], opened: float) -> list[tuple[str, Any]]:
        side = item["side"]
        x = item["x"] + side * 0.42
        hinge = _put([x + 0.4 * side, 0.0, -0.12], rot("y", math.pi if side > 0 else 0.0))
        swing = _put([0, 0, 0], rot("y", side * math.radians(80) * opened))
        return [("frame", _put([x, 0.0, -0.12], np.eye(3))), ("door", hinge @ swing)]

    def _people(
        self, scene: dict[str, Any], view: dict[str, Any], light: dict[str, Any], t: float
    ) -> None:
        everyone = [n for n, b in scene["bodies"].items() if b.state.present]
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
            group = []
            for n in names:
                wig = scene["wigs"].get(n)
                extra = {"wig_on": (wig, self.wigs[n])} if wig is not None else {}
                group.append((scene["bodies"][n], self.meshes[n], {**self.paint[n], **extra}))
            things = self._things(scene, names, t)
            textures.append((self.painter.draw(i, group, cam, light, things), blur))
        self._gr.resetContext()
        for texture, blur in textures:
            self._lay(texture, blur)

    def _heads(self, scene: dict[str, Any], view: dict[str, Any]) -> list[float]:
        """Chỗ đứng theo chiều ngang của khung (điểm ảnh) của những người đang được quay."""
        look, lens, *_ = camera(view["target"], view["yaw"], 0.03, view["tall"], self.w / self.h)
        out = []
        for name, body in scene["bodies"].items():
            alone = view["kind"] in ("medium", "close", "react", "board", "over")
            if body.state.present and (not alone or name in view["focus"][:1]):
                p = lens @ (look @ np.array([body.state.x, 1.4, 0.0, 1.0]))
                out.append((float(p[0] / p[3]) + 1) / 2 * self.w)
        return out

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


def _put(at: Any, turn: Any) -> Any:
    out = np.eye(4)
    out[:3, :3], out[:3, 3] = turn, at
    return out


def image_scale(width: int, height: int) -> float:
    return 1.0 if min(width, height) >= 1080 else 0.8


def make_stage(job: dict[str, Any], surface: Any) -> Stage:
    if job["style"] == "anime3d":
        if not surface.gpu:
            raise RuntimeError("Phong cách 3D cần card đồ họa; hãy chọn một phong cách 2D")
        return Stage3D(job, surface)
    return Stage(job, surface.surface.getCanvas())
