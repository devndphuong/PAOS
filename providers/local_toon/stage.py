# ruff: noqa: PLR2004
"""Sân khấu: bối cảnh, máy quay, ánh sáng theo phong cách và phụ đề (ADR-0051)."""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import skia

from providers.local_studio.gfx import ease_in_out, load_rgb, to_skia
from providers.local_toon import drawn, things2d
from providers.local_toon.acting import Actor
from providers.local_toon.blocking import Blocking, State
from providers.local_toon.boards import Boards
from providers.local_toon.captions import Captions
from providers.local_toon.looks import CLOTH, LOOKS, SKIN, Look, lighter
from providers.local_toon.rig import SHOWN, Rig
from providers.local_toon.showing import Showing

SPACING = 425.0
METRE = 531.0  # một mét bằng bao nhiêu đơn vị nhân vật 2D
_SMOOTH = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
# bề cao khung hình (đơn vị nhân vật) theo cỡ cảnh
_FRAME = {"close": 430.0, "react": 470.0, "medium": 640.0, "over": 700.0, "two": 700.0}


def positions(names: list[str], look: Look) -> dict[str, float]:
    gap = SPACING * (1.12 if look.head > 1.3 else 1.0)
    first = -gap * (len(names) - 1) / 2
    return {name: first + gap * i for i, name in enumerate(names)}


def _built_in(width: int, height: int, tone: int) -> Any:
    """Nền dựng sẵn (phòng có cửa sổ) khi không vẽ được bối cảnh."""
    surface = skia.Surface(width, height)
    c = surface.getCanvas()
    c.clear(lighter(tone, 0.72))
    floor = skia.Paint(Color=lighter(tone, 0.4))
    c.drawRect(skia.Rect.MakeLTRB(0, height * 0.72, width, height), floor)
    glass = skia.Paint(Color=0xFFCDE9F3, AntiAlias=True)
    frame = skia.Paint(Color=0xFFFFFFFF, AntiAlias=True)
    for x in (0.18, 0.62):
        box = skia.Rect.MakeXYWH(width * x, height * 0.14, width * 0.22, height * 0.38)
        c.drawRect(box.makeOutset(10, 10), frame)
        c.drawRect(box, glass)
        c.drawRect(skia.Rect.MakeXYWH(box.centerX() - 4, box.top(), 8, box.height()), frame)
    return surface.makeImageSnapshot()


def _paper(width: int, height: int) -> Any:
    rng = np.random.default_rng(5)
    small = rng.normal(0, 1, (height // 3, width // 3)).astype(np.float32)
    grain = np.kron(small, np.ones((3, 3), np.float32))
    tint = np.clip(249 + grain * 2.2, 0, 255).astype(np.uint8)
    out = np.dstack([tint, tint, (tint * 0.965).astype(np.uint8)])
    return to_skia(np.ascontiguousarray(out))


def _inked(pixels: Any) -> Any:
    """Tranh nền thành nền vẽ tay: mảng màu phẳng, nét mực quanh vật."""
    flat = cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR)
    for _ in range(4):
        flat = cv2.bilateralFilter(flat, 9, 38, 9)
    hsv = cv2.cvtColor(flat, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[..., 1] = np.clip(hsv[..., 1] * 1.18, 0, 255)
    hsv[..., 2] = np.clip(np.round(hsv[..., 2] / 22) * 22 * 1.04 + 6, 0, 255)
    flat = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2RGB)
    grey = cv2.medianBlur(cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY), 7)
    lines = cv2.adaptiveThreshold(
        grey, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 13, 5
    )
    ink = cv2.GaussianBlur(lines, (0, 0), 0.8).astype(np.float32)[..., None] / 255
    return np.ascontiguousarray((flat * (0.32 + 0.68 * ink)).astype(np.uint8))


class Stage:
    def __init__(self, job: dict[str, Any], canvas: Any) -> None:
        self.c = canvas
        self.w, self.h = int(job["width"]), int(job["height"])
        self.style = job["style"]
        self.look = LOOKS.get(self.style, LOOKS["anime"])
        self.job = job
        self.unit = min(self.w, self.h) / 1080
        self.colors = {p["name"]: CLOTH[p["look"]["outfit_color"]] for p in job["characters"]}
        plain = ("white", "gray", "black")
        self.tints = {
            p["name"]: 0xFFFFD257
            if p["look"]["outfit_color"] in plain
            else lighter(self.colors[p["name"]], 0.34)
            for p in job["characters"]
        }
        self.captions = Captions(job, self.tints)
        self.boards = Boards(job)
        self.show = Showing(job["lines"])
        seen = [p for p in job["characters"] if not p.get("offscreen")]
        self.rigs: dict[str, Rig] = (
            drawn.company(seen, self.look)
            if self.style == "drawn"
            else {p["name"]: Rig(p, i, self.look) for i, p in enumerate(seen)}
        )
        self.scenes = [self._scene(s) for s in job["scenes"]]
        self.images: dict[tuple[str, int], Any] = {}
        self.paper = _paper(self.w, self.h) if self.style == "watercolor" else None

    def _scene(self, scene: dict[str, Any]) -> dict[str, Any]:
        spots = positions(scene["people"], self.look)
        manners = {p["name"]: p["manner"] for p in self.job["characters"]}
        actors = {}
        for name, x in spots.items():
            others = {k: v for k, v in spots.items() if k != name}
            facing = 1 if x < 0 or (x == 0 and len(spots) == 1) else -1
            actor = Actor(name, x, facing, manners[name], float(self.job["energy"]), others)
            actor.prepare(
                [n for n in self.job["lines"] if scene["start"] <= n["start"] < scene["end"]]
            )
            actors[name] = actor
        metres = {n: a.x / METRE for n, a in actors.items()}
        inside = [n for n in self.job["lines"] if scene["start"] <= n["start"] < scene["end"]]
        plan = Blocking(metres, inside, SPACING / METRE, 1.0 + 0.35 * self.look.head)
        return {**scene, "actors": actors, "blocking": plan}

    def _spot(self, scene: dict[str, Any], name: str, t: float) -> float:
        """Chỗ đứng lúc t, theo đơn vị nhân vật 2D."""
        return float(scene["blocking"].state(name, t).x * METRE)

    def _here(self, scene: dict[str, Any], name: str, t: float) -> bool:
        return bool(scene["blocking"].state(name, t).present)

    # --- máy quay ---------------------------------------------------------------------------
    def camera(  # noqa: PLR0912, PLR0915
        self, shot: dict[str, Any], t: float
    ) -> tuple[float, float, float]:
        """(tâm x, tâm y (âm = lên), bề cao khung) tại giây t."""
        scene = self.scenes[shot["scene"]]
        kind = shot["kind"]
        focus = [n for n in shot["focus"] if n in scene["actors"]] or list(scene["actors"])
        wide = kind in ("wide", "action")
        kind = "wide" if wide else kind
        shown = list(scene["actors"]) if wide else focus
        ratio = self.w / self.h
        if kind in ("wide", "two") and len(shown) > 1:
            xs = [self._spot(scene, n, t) for n in shown if self._here(scene, n, t)]
            xs = xs or [scene["actors"][n].x for n in shown]
            beside = self._beside(scene, shot)
            if beside:  # chừa chỗ cho vật đang được chỉ tới
                half = max(120.0, things2d.tall(beside[0]["key"]) * 0.45)
                xs += [beside[1] - half, beside[1] + half]
            tops = max(self.rigs[n].top for n in shown)
            cx = (min(xs) + max(xs)) / 2
            margin = (400 if wide else 330) * self.look.head**0.5
            need = (max(xs) - min(xs) + margin) / ratio
            tall = max(need, tops * 0.98 if wide else min(_FRAME["two"] + 60, tops * 0.86))
            cy = -(tops + 0.07 * tall) + tall / 2
            if tall > tops * 1.12:  # thấy cả chân: đứng ở phần dưới khung, trên mặt sàn
                cy = -tall * 0.36
        else:
            rig, me = self.rigs[focus[0]], scene["actors"][focus[0]]
            scale = rig.size * rig.head / 1.18
            tall = _FRAME.get(kind, 640.0) * scale
            if ratio < 1:
                tall = max(tall * 1.25, 330 * scale / ratio)
            if kind == "board" and ratio < 1:  # bảng ở nửa trên, người ở nửa dưới
                tall *= 1.35
            if wide:
                tall = rig.top * 0.98
            here = self._spot(scene, focus[0], t)
            cx = here + me.facing * tall * (0.1 if ratio > 1 else 0.03)
            if kind == "over" and len(focus) > 1:  # lấy cả vai người nghe
                cx = here + (self._spot(scene, focus[1], t) - here) * 0.34
            cy = -rig.face_height + tall * (0.06 if kind in ("close", "react") else 0.13)
            if kind == "board":
                cx = here + me.facing * tall * (0.24 * ratio if ratio >= 1 else 0.0)
                cy -= tall * (0.0 if ratio >= 1 else 0.2)
            if kind in ("medium", "over") and len(focus) > 1:  # người cao hơn không bị cụt đầu
                highest = max(self.rigs[n].top for n in focus)
                cy = min(cy, max(-highest - 10 + tall / 2, cy - 110))
        u = (t - shot["start"]) / max(0.1, shot["end"] - shot["start"])
        k = ease_in_out(u) if shot["move"] in ("pan", "pull") else u
        move = shot["move"]
        if move == "push":
            tall *= 1 - 0.07 * k
        elif move == "pull":
            tall *= 0.93 + 0.1 * k
        elif move == "pan":
            tall *= 1.08 - 0.08 * k
            cx += (k - 0.5) * 60
        elif move == "drift":
            cx += (k - 0.5) * 34
        cx += 1.6 * math.sin(t * 0.9)
        return cx, cy, tall

    # --- nền --------------------------------------------------------------------------------
    def _backdrop(self, place: dict[str, Any], blur: float) -> Any:
        level = round(blur)
        key = (place["id"], level)
        if key not in self.images:
            path = Path(str(place.get("image") or ""))
            if path.is_file():
                pixels = load_rgb(path, 1600)
                image = to_skia(_inked(pixels) if self.look.old else pixels)
            else:
                tone = next(iter(self.colors.values()))
                image = _built_in(max(960, self.w // 2), max(540, self.h // 2), tone)
            if level:
                surface = skia.Surface(image.width(), image.height())
                soft = skia.ImageFilters.Blur(level, level, skia.TileMode.kClamp)
                surface.getCanvas().drawImage(image, 0, 0, _SMOOTH, skia.Paint(ImageFilter=soft))
                image = surface.makeImageSnapshot()
            self.images[key] = image
        return self.images[key]

    def _background(self, shot: dict[str, Any], cam: tuple[float, float, float]) -> None:
        scene = self.scenes[shot["scene"]]
        place = next(p for p in self.job["places"] if p["id"] == scene["place"])
        cx, cy, tall = cam
        zoom = 1000 / tall
        blur = self.look.blur + max(0.0, zoom - 1.15) * 5
        image = self._backdrop(place, blur)
        # nền ở xa: phóng và trôi ít hơn nhân vật nên có chiều sâu
        scale = max(self.w / image.width(), self.h / image.height()) * (1.1 + 0.32 * (zoom - 0.8))
        width, height = image.width() * scale, image.height() * scale
        px = self.h / tall * 0.35
        x = (self.w - width) / 2 - cx * px
        y = (self.h - height) * 0.55 - (cy + 560) * px * 0.5
        x = min(0.0, max(self.w - width, x))
        y = min(0.0, max(self.h - height, y))
        self.c.drawImageRect(image, skia.Rect.MakeXYWH(x, y, width, height), _SMOOTH)
        veil = {"vector": 0x26FFFFFF, "chibi": 0x30FFF6EE, "watercolor": 0x40FFFDF6}.get(self.style)
        if veil:  # nền nhạt đi để nhân vật nổi lên
            self.c.drawColor(veil)

    def _view(self, shot: dict[str, Any], t: float, blur: float) -> None:
        """Chỉ khung cảnh: máy quay lướt chậm trên tranh, bụi sáng bay cho cảnh có hơi thở."""
        scene = self.scenes[shot["scene"]]
        place = next(p for p in self.job["places"] if p["id"] == scene["place"])
        image = self._backdrop(place, blur)
        u = (t - shot["start"]) / max(0.1, shot["end"] - shot["start"])
        zoom = {"push": 1.08 + 0.1 * u, "pull": 1.18 - 0.1 * u}.get(shot["move"], 1.14)
        slide = {"pan": u - 0.5, "drift": 0.5 - u}.get(shot["move"], 0.0)
        scale = max(self.w / image.width(), self.h / image.height()) * zoom
        width, height = image.width() * scale, image.height() * scale
        x = (self.w - width) * (0.5 + 0.85 * slide)
        self.c.drawImageRect(
            image, skia.Rect.MakeXYWH(x, (self.h - height) * 0.45, width, height), _SMOOTH
        )
        for i in range(26):
            depth = 0.4 + 0.6 * ((i * 37) % 23) / 23
            px = ((i * 0.618 + t * 0.012 * depth) % 1.0) * self.w
            py = ((i * 0.377 - t * 0.02 * depth) % 1.0) * self.h
            glow = 0.10 + 0.12 * (0.5 + 0.5 * math.sin(t * 1.3 + i))
            mote = skia.Paint(Color=0xFFFFF3D6, AntiAlias=True, Alphaf=glow * depth)
            mote.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 3 * self.unit))
            self.c.drawCircle(px, py, (3 + 5 * depth) * self.unit, mote)

    def _beside(self, scene: dict[str, Any], shot: dict[str, Any]) -> tuple[Any, float] | None:
        homes = {n: a.x for n, a in scene["actors"].items()}
        return self.show.floor(homes, shot["start"] + 0.3, shot["end"] - 0.1)

    def _colors_of(self, name: str) -> tuple[int, int]:
        """(màu da, màu tay áo) của người đang chỉ vào vật."""
        rig = self.rigs.get(name)
        if rig is None:
            return SKIN[0], self.colors.get(name, CLOTH["blue"])
        return rig.skin, rig.sleeve

    def _close_up(self, shot: dict[str, Any], t: float) -> None:
        """Cảnh cận món đồ đang được nói tới."""
        self._view({**shot, "move": "hold"}, t, 11.0)
        who = self._colors_of(shot["focus"][0] if shot["focus"] else "")
        self.show.close_up(self.c, shot, t, (self.w, self.h), who)
        self._finish(shot, t)

    def _bare(self, shot: dict[str, Any], t: float) -> bool:
        """Cảnh không có người: vẽ xong ở đây và trả True."""
        if shot["kind"] == "thing":
            self._close_up(shot, t)
            return True
        scene = self.scenes[shot["scene"]]
        if any(n in scene["actors"] for n in shot["focus"]) or (
            shot["kind"] not in ("scenery", "board") and scene["actors"]
        ):
            return False
        self._view(shot, t, 9.0 if shot["kind"] == "board" else 0.0)
        self._finish(shot, t)
        return True

    # --- một khung hình ---------------------------------------------------------------------
    def draw(self, shot: dict[str, Any], t: float) -> None:
        if self._bare(shot, t):
            return
        c = self.c
        cam = self.camera(shot, t)
        cx, cy, tall = cam
        scale = self.h / tall
        self._background(shot, cam)
        acted = math.floor(t * self.look.fps + 1e-6) / self.look.fps
        layer = skia.Paint()
        if self.style == "watercolor":  # rìa màu loang nhẹ như thấm giấy
            noise = skia.PerlinNoiseShader.MakeFractalNoise(0.012, 0.012, 2, 3)
            layer.setImageFilter(
                skia.ImageFilters.DisplacementMap(
                    skia.ColorChannel.kR, skia.ColorChannel.kG, 9 * self.unit,
                    skia.ImageFilters.Image(self._noise(noise)), skia.ImageFilters.Offset(0, 0),
                )
            )  # fmt: skip
        c.saveLayer(None, layer) if self.style == "watercolor" else c.save()
        c.translate(self.w / 2, self.h / 2)
        c.scale(scale, scale)
        c.translate(-cx, -cy)
        actors = self.scenes[shot["scene"]]["actors"]
        half = tall * self.w / self.h / 2 + 260
        plan = self.scenes[shot["scene"]]["blocking"]
        for item in plan.sets:
            if item["kind"] == "door":
                self._door(item, plan.door(item, t))
        speaker = shot["focus"][0] if shot["focus"] else ""
        seen = self.show.at(t)
        beside = self._beside(self.scenes[shot["scene"]], shot)
        if beside and seen and seen[0] is beside[0]:
            self.show.stand(c, beside[0], beside[1], seen[2])
        for name in sorted(actors, key=lambda n: n == speaker):  # người nói đứng trước
            actor = actors[name]
            now: State = self.scenes[shot["scene"]]["blocking"].state(name, acted)
            spot = now.x * METRE
            alone = shot["kind"] in ("close", "react", "board") and name != speaker
            if now.present and abs(spot - cx) < half and not alone:  # cận mặt chỉ có một người
                pose = actor.pose(acted)
                now = self._pointing(name, pose, now, seen, beside)
                self.rigs[name].draw(c, pose, spot, now)
        c.restore()
        self._finish(shot, t)

    def _pointing(self, name: str, pose: Any, now: State, seen: Any, beside: Any) -> State:
        """Người giữ vật thì giơ lên; người nói về vật ở xa thì quay sang và chỉ đúng về phía đó."""
        if not seen or now.prop or now.turning > 0.5 or seen[0]["place"] == "said":
            return now
        thing, speaker, _age = seen
        if not self.show.on_floor(thing):
            if thing["holder"] == name:
                self.rigs[name].showing = thing
                return replace(now, prop=SHOWN)
            return now
        if name == speaker and beside and thing.get("point", True):
            way = 1 if beside[1] >= now.x * METRE else -1
            pose.facing, pose.turn, pose.gaze = way, 0.45 * way, 0.8 * way
            pose.near, pose.hand = (232.0, 712.0), "point"
        return now

    def _door(self, item: dict[str, Any], opened: float) -> None:
        """Cửa vẽ phẳng: cánh hẹp lại khi mở ra như nhìn nghiêng."""
        rig = next(iter(self.rigs.values()))
        rig.c = self.c
        x = (item["x"] + item["side"] * 0.42) * METRE
        rig._thing("frame", x, 0)
        self.c.save()
        self.c.translate(x + 0.4 * METRE * item["side"], 0)
        self.c.scale(-item["side"] * max(0.14, math.cos(math.radians(82) * opened)), 1)
        rig._thing("door", 0, 0)
        self.c.restore()

    def _noise(self, shader: Any) -> Any:
        if ("noise", 0) not in self.images:
            surface = skia.Surface(self.w, self.h)
            surface.getCanvas().drawPaint(skia.Paint(Shader=shader))
            self.images[("noise", 0)] = surface.makeImageSnapshot()
        return self.images[("noise", 0)]

    def _finish(self, shot: dict[str, Any], t: float) -> None:
        c = self.c
        if self.paper is not None:
            c.drawImage(self.paper, 0, 0, _SMOOTH, skia.Paint(BlendMode=skia.BlendMode.kMultiply))
        if self.style == "comic":
            self._halftone()
        if self.style == "cinematic":
            self._cinema()
        if shot["kind"] == "board":
            card = self.job["cards"][shot["card"]]
            card = {**card, "start": min(card["start"], shot["start"] + 0.1)}
            actors = self.scenes[shot["scene"]]["actors"]
            me = next((actors[n] for n in shot["focus"] if n in actors), None)
            self.boards.draw(c, card, t, float(me.facing) if me else 1.0, me is None)
        gone = 0.0
        if shot.get("transition") in ("fade", "open"):
            gone = 1 - (t - shot["start"]) / 0.45
        if shot.get("last"):
            gone = max(gone, 1 - (shot["end"] - t) / 0.45)
        if gone > 0:
            c.drawColor((int(255 * min(1.0, gone)) << 24) | 0x0E0C12)
        if self.job.get("subtitles", True):
            self.captions.draw(c, t, shot["kind"] == "board")

    def _halftone(self) -> None:
        if ("dots", 0) not in self.images:
            size = max(6, round(11 * self.unit))
            tile = skia.Surface(size, size)
            tile.getCanvas().drawCircle(
                size / 2, size / 2, size * 0.24, skia.Paint(Color=0x30201830, AntiAlias=True)
            )
            shader = tile.makeImageSnapshot().makeShader(
                skia.TileMode.kRepeat, skia.TileMode.kRepeat, _SMOOTH
            )
            fade = skia.GradientShader.MakeLinear(
                [skia.Point(0, self.h), skia.Point(0, self.h * 0.35)], [0xFFFFFFFF, 0x00FFFFFF]
            )
            self.images[("dots", 0)] = skia.Shaders.Blend(skia.BlendMode.kDstIn, shader, fade)
        self.c.drawPaint(skia.Paint(Shader=self.images[("dots", 0)]))

    def _cinema(self) -> None:
        if ("light", 0) not in self.images:
            self.images[("light", 0)] = skia.GradientShader.MakeRadial(
                skia.Point(self.w * 0.5, self.h * 0.42), max(self.w, self.h) * 0.72,
                [0x00000000, 0x00000000, 0xA0060410], [0.0, 0.5, 1.0],
            )  # fmt: skip
            self.images[("warm", 0)] = skia.GradientShader.MakeLinear(
                [skia.Point(self.w, 0), skia.Point(self.w * 0.3, self.h * 0.7)],
                [0x46FFB866, 0x00FFB866],
            )
        self.c.drawPaint(
            skia.Paint(Shader=self.images[("warm", 0)], BlendMode=skia.BlendMode.kScreen)
        )
        self.c.drawPaint(skia.Paint(Shader=self.images[("light", 0)]))
        if self.w > self.h:
            bar = self.h * 0.07
            black = skia.Paint(Color=0xFF000000)
            self.c.drawRect(skia.Rect.MakeWH(self.w, bar), black)
            self.c.drawRect(skia.Rect.MakeLTRB(0, self.h - bar, self.w, self.h), black)
