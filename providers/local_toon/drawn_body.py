# ruff: noqa: PLR2004
"""Thân người của nhân vật vẽ sẵn (ADR-0056, vẽ lại ở ADR-0057).

Tay chân là dải thon dần theo xương, có nếp vải ở khớp; bàn tay là một hình liền có ngón; bóng đổ
mềm ở cạnh khuất sáng. Mục tiêu là cùng một nét với gương mặt lấy từ bảng nhân vật."""

from __future__ import annotations

import functools
import itertools
import math
from typing import Any

import skia

from providers.local_toon.acting import Pose
from providers.local_toon.blocking import State
from providers.local_toon.looks import darker, lighter
from providers.local_toon.rig import _HIP, _NECK, _SHOULDER, Rig, _curve, _oval

Point = tuple[float, float]
_UPPER, _FORE = 142.0, 138.0
# bề dày tay áo: vai, khuỷu, cổ tay
_SLEEVE = {
    "suit": (62, 52, 43),
    "blazer": (56, 46, 38),
    "cardigan": (56, 47, 40),
    "hoodie": (66, 58, 48),
    "open_hoodie": (62, 54, 45),
    "sweater": (56, 48, 39),
    "shirt": (60, 51, 42),
    "vest": (60, 51, 42),
    "pinafore": (34, 29, 24),
}
_RIBBED = ("hoodie", "open_hoodie", "sweater", "cardigan")
_SHOE = {
    "boy": (0xFFF4F4F6, 0xFF3F74C4),
    "blond_man": (0xFFF4F4F6, 0xFF4F7C68),
    "girl": (0xFF7A2F34, 0xFF7A2F34),
    "kind_woman": (0xFFF3ECEA, 0xFFEF8C9E),
    "bright_woman": (0xFFF3ECEA, 0xFF4A80C4),
}


def _mix(a: Point, b: Point, k: float) -> Point:
    return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k


def spine(a: Point, b: Point, d: Point) -> list[Point]:
    """Đường xương từ gốc tới ngọn, cong tròn ở khớp giữa."""
    start, end = _mix(a, b, 0.55), _mix(b, d, 0.45)
    out = [_mix(a, start, i / 4) for i in range(4)]
    for i in range(9):
        t = i / 8
        p, q = _mix(start, b, t), _mix(b, end, t)
        out.append(_mix(p, q, t))
    return [*out, *(_mix(end, d, i / 4) for i in range(1, 5))]


def tube(bones: list[Point], widths: tuple[float, float, float]) -> tuple[list[Point], list[Point]]:
    """Hai mép của một ống thon dần dọc theo xương."""
    left, right = [], []
    last = len(bones) - 1
    for i, (x, y) in enumerate(bones):
        (ax, ay), (bx, by) = bones[max(0, i - 1)], bones[min(last, i + 1)]
        size = math.hypot(bx - ax, by - ay) or 1.0
        nx, ny = -(by - ay) / size, (bx - ax) / size
        u = i / last * 2
        a, b, d = widths
        half = (a + (b - a) * u if u < 1 else b + (d - b) * (u - 1)) / 2
        left.append((x + nx * half, y + ny * half))
        right.append((x - nx * half, y - ny * half))
    return left, right


def _through(points: list[Point], close: bool = False) -> Any:
    """Đường mềm qua các điểm."""
    path = skia.Path()
    path.moveTo(*points[0])
    for p, q in itertools.pairwise(points[1:]):
        path.quadTo(*p, *_mix(p, q, 0.5))
    path.lineTo(*points[-1])
    if close:
        path.close()
    return path


def _capsule(a: Point, b: Point, r: float) -> Any:
    bone = skia.Path()
    bone.moveTo(*a)
    bone.lineTo(*b)
    out = skia.Path()
    skia.Paint(
        Style=skia.Paint.kStroke_Style, StrokeWidth=2 * r, StrokeCap=skia.Paint.kRound_Cap
    ).getFillPath(bone, out)
    return out


def _join(*parts: Any) -> Any:
    out = parts[0]
    for part in parts[1:]:
        out = skia.Op(out, part, skia.PathOp.kUnion_PathOp)
    return out


@functools.cache
def hand_shape(kind: str) -> tuple[Any, tuple[tuple[Point, ...], ...]]:
    """(hình bàn tay, các nét ngón) nằm ngang, cổ tay ở gốc, ngón cái phía trên."""
    if kind == "open":
        palm = _curve(
            (-8, -12), (4, -19, 24, -19), (33, -8, 32, 8), (28, 19, 12, 18), (0, 16, -8, 12)
        )
        fingers = [
            _capsule((24, -13), (53, -21), 6.2),
            _capsule((28, -5), (62, -8), 6.4),
            _capsule((28, 5), (60, 6), 6.2),
            _capsule((23, 13), (50, 19), 5.4),
            _capsule((6, -12), (27, -34), 6.6),
        ]
        return _join(palm, *fingers), (((14, 2), (20, 8), (25, 9)),)
    if kind == "point":
        palm = _curve(
            (-8, -12), (6, -19, 26, -17), (38, -12, 38, 2), (36, 17, 18, 18), (2, 17, -8, 12)
        )
        lines = (
            ((26, 0), (33, 0), (37, 1)),
            ((24, 8), (31, 9), (35, 9)),
            ((8, -6), (18, -2), (25, -6)),
        )
        return _join(palm, _capsule((24, -11), (64, -14), 6.2)), lines
    if kind == "fist":
        palm = _curve(
            (-8, -12), (6, -21, 26, -19), (41, -14, 41, 1), (39, 18, 20, 20), (2, 18, -8, 12)
        )
        lines = (
            ((29, -8), (36, -8), (40, -7)),
            ((29, 1), (36, 1), (41, 2)),
            ((26, 9), (33, 10), (38, 10)),
            ((8, -8), (18, -1), (27, -5)),
        )
        return palm, lines
    # buông lỏng: các ngón khép hờ, ngón cái áp phía trước
    palm = _curve(
        (-8, -11),
        (4, -17, 18, -15),
        (36, -14, 50, -6),
        (59, 0, 51, 6),
        (42, 13, 24, 15),
        (6, 16, -8, 11),
    )
    lines = (((34, -1), (44, 0), (52, 1)), ((31, 6), (39, 7), (45, 8)))
    return _join(palm, _capsule((8, -9), (30, -17), 5.6)), lines


class Body(Rig):
    """Phần thân; `Drawn` thêm đầu. Cần `model`, `key`, `sleeve`, `bottoms` đã đặt sẵn."""

    model: Any
    key: str

    # --- mảng màu ---------------------------------------------------------------------------
    def cloth_fill(self, path: Any, color: int, side: float = 1.0, line: bool = True) -> None:
        """Vải: sáng nhẹ ở trên bên trái, tối dần về phía khuất, bóng mép mềm."""
        box = path.getBounds()
        c = self.c
        shader = skia.GradientShader.MakeLinear(
            [skia.Point(box.left(), box.top()), skia.Point(box.right(), box.bottom())],
            [lighter(color, 0.09), color, darker(color, 0.07)],
            [0.0, 0.45, 1.0],
        )
        c.drawPath(path, skia.Paint(Shader=shader, AntiAlias=True))
        c.save()
        c.clipPath(path, skia.ClipOp.kIntersect, True)
        shade = skia.Path(path)
        shade.offset(-min(34.0, box.width() * 0.2) * side, -8)
        outer = skia.Path()
        outer.addRect(box.makeOutset(60, 60))
        soft = skia.Paint(Color=darker(color, 0.17), AntiAlias=True)
        soft.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 2.2))
        c.drawPath(skia.Op(outer, shade, skia.PathOp.kDifference_PathOp), soft)
        c.restore()
        if line:
            c.drawPath(path, self._pen(self._ink(color), self.look.line))

    def fold(self, points: list[tuple[float, ...]], color: int, width: float = 2.6) -> None:
        """Nếp vải: nét mảnh cùng tông, không phải viền đen."""
        self.stroke(points, width, darker(color, 0.42), 0.8)

    # --- tay --------------------------------------------------------------------------------
    def _bones(self, pose: Pose, goal: Point, side: int) -> list[Point]:
        w = self.width
        root = (88 * w * side, -(_SHOULDER - 36 + pose.breath * 3))
        tx, ty = goal[0] * side, -goal[1]
        if goal[1] > 800 and goal[0] > 150 and self.head > 1.3:  # đầu to: giơ tay sang bên
            tx, ty = goal[0] * 1.4 * side, -(_SHOULDER + 70 + (goal[1] - 985) * 0.3)
        elif goal[1] > 800:
            ty = -(884 + (goal[1] - 884) * self.head + 30 * (self.head - 1))
            tx += 10 * pose.turn
        dx, dy = tx - root[0], ty - root[1]
        full = _UPPER + _FORE
        far = max(48.0, min(math.hypot(dx, dy), full * 0.995))
        near = min(1.0, max(0.66, (1.012 if goal[1] < 500 else 1.2) * far / full))
        upper, fore = _UPPER * near, _FORE * near
        angle = math.atan2(dy, dx)
        cos = (upper**2 + far**2 - fore**2) / (2 * upper * far)
        bend = math.acos(max(-1.0, min(1.0, cos)))
        low = 3.0 if 740 < goal[1] < 880 and goal[0] < 60 else 1.1
        elbow = max(
            (angle + bend, angle - bend), key=lambda a: math.cos(a) * side + low * math.sin(a)
        )
        joint = root[0] + upper * math.cos(elbow), root[1] + upper * math.sin(elbow)
        tip = root[0] + far * math.cos(angle), root[1] + far * math.sin(angle)
        return spine(root, joint, tip)

    def _arm(self, pose: Pose, goal: Point, side: int, hand: str) -> None:
        if goal[1] >= 500:  # tay buông đã vẽ sau lưng áo, lúc vẽ thân
            self._limb_arm(pose, goal, side, hand)

    def _limb_arm(self, pose: Pose, goal: Point, side: int, hand: str) -> None:
        if goal[1] < 500:
            goal = (88 * self.width + 24, 478.0)
        elif 780 < goal[1] < 830:  # tay chống cằm, không che miệng
            goal = (goal[0] + 8, 752)
        elif 830 <= goal[1] < 860:  # tay che miệng, không che mắt
            goal = (4, 798)
        bones = self._bones(pose, goal, side)
        wear = self.model.wear
        tip, before = bones[-1], bones[-3]
        angle = math.atan2(tip[1] - before[1], tip[0] - before[0])
        self._palm(tip, angle, hand, side)
        if wear == "pinafore":
            self._bare_arm(bones)
            return
        sizes = tuple(v * (0.5 + 0.5 * self.width) for v in _SLEEVE[wear])
        cut = len(bones) - 1
        left, right = tube(bones[:cut], sizes)  # type: ignore[arg-type]
        self._sleeve(left, right, self.sleeve)
        self._cuff(bones, sizes[2], self.sleeve)
        self._root(bones[0], sizes[0] / 2)

    def _root(self, at: Point, half: float) -> None:
        """Tay giơ trước ngực: xóa viền đầu tay áo ở phía thân cho vai liền một mảng."""
        body = getattr(self, "_outline", None)
        if body is None or self.sleeve != self.cloth:
            return
        c = self.c
        c.save()
        c.clipPath(body, skia.ClipOp.kIntersect, True)
        inner = _oval(at[0] * 0.86, at[1] + 4, half + 1, half + 3)
        soft = skia.Paint(Color=self.cloth, AntiAlias=True)
        soft.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 2.5))
        c.drawPath(inner, soft)
        c.restore()

    def _sleeve(self, left: list[Point], right: list[Point], color: int) -> None:
        """Ống tay (hay ống quần): bóng chạy dọc cạnh khuất, không đổ cả mảng."""
        cap = _mix(left[0], right[0], 0.5)
        half = math.dist(left[0], cap)
        m = len(left) // 2  # hai nửa rời nhau: khuỷu gập gắt thì mép trong không tự cắt chính nó
        joint = _mix(left[m], right[m], 0.5)
        turn = math.dist(left[m], joint)
        whole = _join(
            _through([*left[: m + 1], *right[: m + 1][::-1]], close=True),
            _through([*left[m:], *right[m:][::-1]], close=True),
            _oval(*joint, turn, turn),
            _oval(*cap, half, half),
        )
        c = self.c
        c.drawPath(whole, skia.Paint(Color=color, AntiAlias=True))
        middle = len(left) // 2
        a, b = left[middle], right[middle]
        dark, light = (left, right) if a[0] + a[1] * 0.5 > b[0] + b[1] * 0.5 else (right, left)
        c.save()
        c.clipPath(whole, skia.ClipOp.kIntersect, True)
        for near, far, tone, blur in (
            (
                [_mix(p, q, 0.34) for p, q in zip(dark, light, strict=True)],
                dark,
                darker(color, 0.17),
                2.4,
            ),
            (
                [_mix(q, p, 0.16) for p, q in zip(dark, light, strict=True)],
                light,
                lighter(color, 0.13),
                4.0,
            ),
        ):
            paint = skia.Paint(Color=tone, AntiAlias=True)
            paint.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
            wide = [_mix(p, q, 1.5) for p, q in zip(near, far, strict=True)]
            c.drawPath(_through([*near, *wide[::-1]], close=True), paint)
        c.restore()
        c.drawPath(whole, self._pen(self._ink(color), self.look.line))

    def _cuff(self, bones: list[Point], size: float, color: int) -> None:
        """Bo tay áo; áo vest thì ló một viền sơ mi."""
        wear = self.model.wear
        a, b = bones[-3], bones[-1]
        if wear in _RIBBED:
            left, right = tube(
                [_mix(a, b, 0.42), _mix(a, b, 0.7), b], (size, size * 0.92, size * 0.86)
            )
            self.cloth_fill(_through([*left, *right[::-1]], close=True), darker(color, 0.05))
        elif wear in ("suit", "blazer"):
            left, right = tube([_mix(a, b, 0.62), _mix(a, b, 0.8), b], (size * 0.8,) * 3)
            self.cloth_fill(_through([*left, *right[::-1]], close=True), 0xFFF6F4F7)
        else:
            left, right = tube([_mix(a, b, 0.45), _mix(a, b, 0.7), b], (size * 0.95,) * 3)
            self.cloth_fill(_through([*left, *right[::-1]], close=True), color)

    def _bare_arm(self, bones: list[Point]) -> None:
        left, right = tube(bones, tuple(v * 1.16 for v in _SLEEVE["pinafore"]))  # type: ignore[arg-type]
        self._sleeve(left, right, self.skin)
        puff = bones[: len(bones) // 2 - 1]
        left, right = tube(puff, (58, 78, 60))
        self._sleeve(left, right, self.sleeve)
        a, b = left[-1], right[-1]
        self.fold([_mix(a, b, 0.3), _mix(left[-4], right[-4], 0.36)], self.sleeve)
        self.fold([_mix(a, b, 0.68), _mix(left[-4], right[-4], 0.62)], self.sleeve)

    def _palm(self, at: Point, angle: float, kind: str, side: int) -> None:
        shape, lines = hand_shape(kind if kind in ("open", "point", "fist") else "rest")
        c = self.c
        c.save()
        c.translate(*at)
        c.rotate(math.degrees(angle))
        flip = side if math.cos(angle) >= 0 else -side
        if kind == "rest" or kind not in ("open", "point", "fist"):
            flip = -side  # tay buông: ngón cái hướng ra trước
        grow = 1.08 if self.female or self.age == "child" else 1.2
        c.scale(grow, grow * flip)
        c.drawPath(shape, skia.Paint(Color=self.skin, AntiAlias=True))
        c.save()
        c.clipPath(shape, skia.ClipOp.kIntersect, True)
        self.dot(8, 17 * flip, 40, 9, darker(self.skin, 0.13), 0.75)
        c.restore()
        c.drawPath(shape, self._pen(self._ink(self.skin), self.look.line / grow))
        for line in lines:
            a, b, d = line
            self.stroke([a, (*b, *d)], 2.1, self._ink(self.skin), 0.65)
        c.restore()

    # --- chân -------------------------------------------------------------------------------
    def _legs(self, pose: Pose, drop: float, now: State) -> None:
        hip = -(_HIP - drop) - 12
        bare = self.model.wear == "pinafore"
        color = self.skin if bare else self.bottoms
        w = self.width
        sizes = (34.0, 30.0, 25.0) if bare else (76 * w, 58 * w, 50 * w)
        f = pose.facing if now.turning < 0.5 else (1 if now.heading > 0 else -1)
        if not bare:
            seat = _curve(
                (-76 * w + pose.sway, hip - 60),
                (76 * w + pose.sway, hip - 60),
                (78 * w + pose.sway, hip + 26),
                (0, hip + 50, -78 * w + pose.sway, hip + 26),
            )
            self.cloth_fill(seat, color)
        for side in (-1, 1):
            beat = now.phase + (0 if side > 0 else math.pi)
            step = (150 if now.run else 92) * math.cos(beat) * now.gait * now.heading
            lift = (70 if now.run else 34) * max(0.0, -math.sin(beat)) * now.gait
            bent = 62 * (now.sit + now.crouch) + lift
            foot = 40 * side * w + step + 16 * side * now.sit
            top = (pose.sway + 37 * side * w, hip)
            knee = ((top[0] + foot) / 2 + (bent + 2) * f, (hip - 34 - lift) / 2)
            ankle = (foot, -30.0 - lift)
            self._shoe(foot, -lift, f)
            bones = spine(top, knee, ankle)
            left, right = tube(bones, sizes)
            self._sleeve(left, right, color)
            if bare:
                sock_l, sock_r = tube(bones[-4:], (30.0, 29.0, 28.0))
                self.cloth_fill(_through([*sock_l, *sock_r[::-1]], close=True), 0xFFF8F6F8)
                continue
            self.fold(
                [_mix(left[3], right[3], 0.52), (*bones[8], *_mix(left[-3], right[-3], 0.5))],
                color,
                2.2,
            )
            for k in (-1, -3):  # vải dồn ở cổ chân
                a, b = left[k], right[k]
                self.fold(
                    [
                        _mix(a, b, 0.1),
                        (*_mix(_mix(a, b, 0.4), (a[0], a[1] + 9), 0.4), *_mix(a, b, 0.62)),
                    ],
                    color,
                    2.2,
                )

    def _shoe(self, foot: float, base: float, f: int) -> None:
        upper, trim = _SHOE.get(self.key, (0xFF39303A, 0xFF39303A))
        shoe = _curve(
            (foot - 26 * f, base - 5),
            (foot - 30 * f, base - 42, foot - 4 * f, base - 42),
            (foot + 16 * f, base - 40, foot + 26 * f, base - 25),
            (foot + 52 * f, base - 20, foot + 50 * f, base - 5),
        )
        self.cloth_fill(shoe, upper)
        sole = skia.Path()
        sole.addRoundRect(
            skia.Rect.MakeLTRB(
                min(foot - 29 * f, foot + 53 * f),
                base - 9,
                max(foot - 29 * f, foot + 53 * f),
                base + 1,
            ),
            4,
            4,
        )
        light = upper == 0xFF39303A
        self.fill(sole, 0xFF2A2329 if light else 0xFFFFFFFF, None)
        if trim != upper:
            self.stroke([(foot + 2 * f, base - 34), (foot + 13 * f, base - 12)], 5, trim)

    # --- thân -------------------------------------------------------------------------------
    def _torso(self, pose: Pose) -> None:
        for goal, side in ((pose.far, -pose.facing), (pose.near, pose.facing)):
            if goal[1] < 500:
                self._limb_arm(pose, goal, side, "rest")
        w = self.width
        sh, hip = -(_SHOULDER + pose.breath * 3), -_HIP
        wear = self.model.wear
        waist = (72 if self.female else 86) * w
        long = {"pinafore": 170, "cardigan": 78, "blazer": 56, "suit": 62, "shirt": 10}.get(
            wear, 30
        )
        flare = {"pinafore": 142, "cardigan": 94, "blazer": 92, "shirt": 80}.get(wear, 90) * w
        bottom = hip + long
        body = _curve(
            (-36, sh - 18),
            (-62 * w, sh - 6, -84 * w, sh),
            (-112 * w, sh + 8, -110 * w, sh + 46),
            (-104 * w, sh + 96, -96 * w, sh + 130),
            (-waist - 2, hip - 120, -waist, hip - 58),
            (-waist - 3, hip - 8, -flare, bottom - 4),
            (-flare * 0.5, bottom + 9, 0, bottom + 8),
            (flare * 0.5, bottom + 9, flare, bottom - 4),
            (waist + 3, hip - 8, waist, hip - 58),
            (waist + 2, hip - 120, 96 * w, sh + 130),
            (104 * w, sh + 96, 110 * w, sh + 46),
            (112 * w, sh + 8, 84 * w, sh),
            (62 * w, sh - 6, 36, sh - 18),
        )
        self.cloth_fill(body, self.cloth)
        self._throat(sh)
        self._outline = body
        c = self.c
        c.save()
        c.clipPath(body, skia.ClipOp.kIntersect, True)
        getattr(self, f"_wear_{wear}")(sh, hip, bottom)
        for s in (-1, 1):  # nếp từ nách và ở eo
            tone = self.cloth
            self.fold([(s * 97 * w, sh + 122), (s * 88 * w, sh + 134, s * 80 * w, sh + 136)], tone)
            self.fold(
                [(s * waist, hip - 74), (s * waist * 0.8, hip - 62, s * waist * 0.66, hip - 66)],
                tone,
            )
        c.restore()
        c.drawPath(body, self._pen(self._ink(self.cloth), self.look.line))
        hide = 19 if self.female or self.age == "child" else 25  # vạch áo cắt ngang cổ
        band = skia.Rect.MakeLTRB(-hide, sh - 21, hide, sh - 14)
        c.drawRect(band, skia.Paint(Color=self.skin, AntiAlias=True))
        if self.sleeve == self.cloth:  # vai áo liền một mảng, chỉ còn nét ở nách
            for goal, side in ((pose.far, -pose.facing), (pose.near, pose.facing)):
                if goal[1] < 500:
                    patch = _oval(side * 103 * w, sh + 58, 13, 42)
                    soft = skia.Paint(Color=self.cloth, AntiAlias=True)
                    soft.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 5))
                    c.drawPath(patch, soft)
        self._collar(sh)

    def _throat(self, sh: float) -> None:
        half = 21 if self.female or self.age == "child" else 27
        neck = _curve(
            (-half, -_NECK - 26),
            (half, -_NECK - 26),
            (half + 1, sh - 26, half + 22, sh - 10),
            (0, sh + 26, -half - 22, sh - 10),
            (-half - 1, sh - 26, -half, -_NECK - 26),
        )
        self.fill(neck, self.skin, None)
        c = self.c
        c.save()
        c.clipPath(neck, skia.ClipOp.kIntersect, True)
        shade = _curve(
            (-half - 8, -_NECK - 30),
            (half + 8, -_NECK - 30),
            (half + 8, -_NECK + 20),
            (4, -_NECK + 40, -half - 8, -_NECK + 12),
        )
        c.drawPath(shade, skia.Paint(Color=darker(self.skin, 0.17), AntiAlias=True))
        c.restore()

    def _collar(self, sh: float) -> None:
        raise NotImplementedError
