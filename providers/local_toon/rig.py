# ruff: noqa: PLR2004
"""Nhân vật có khớp vẽ bằng nét vector: đầu xoay, mắt, mày, miệng, tay có khuỷu (ADR-0051).

Đơn vị: người lớn cao khoảng 1000, chân ở (0, 0), trục y hướng LÊN trong tham số và được đổi dấu khi
vẽ. Cùng một hồ sơ luôn ra cùng một người, nên khuôn mặt và trang phục không đổi giữa các cảnh."""

from __future__ import annotations

import math
from typing import Any

import skia

from providers.local_toon import props3d, things2d
from providers.local_toon.acting import Pose
from providers.local_toon.blocking import State
from providers.local_toon.looks import CLOTH, EYES, HAIR, SKIN, Look, darker, lighter

_SHOULDER, _HIP, _NECK, _HEAD = 762.0, 470.0, 792.0, 884.0
_UPPER, _FORE = 148.0, 146.0
SHOWN = "@"  # `State.prop` đặc biệt: đang cầm `Rig.showing`


def _rect(x: float, y: float, a: float, b: float) -> Any:
    return skia.Rect.MakeLTRB(x - a, y - b, x + a, y + b)


def _oval(x: float, y: float, a: float, b: float) -> Any:
    path = skia.Path()
    path.addOval(_rect(x, y, a, b))
    return path


def _curve(*points: tuple[float, ...]) -> Any:
    """(x, y) đầu tiên rồi các đoạn: 2 số = thẳng, 4 = quad, 6 = cubic. Khép kín."""
    path = skia.Path()
    path.moveTo(*points[0])
    for p in points[1:]:
        (path.lineTo if len(p) == 2 else path.quadTo if len(p) == 4 else path.cubicTo)(*p)
    path.close()
    return path


class Rig:
    def __init__(self, person: dict[str, Any], index: int, look: Look) -> None:
        wear = person["look"]
        self.look = look
        self.age = person["age"]
        self.female = person["gender"] == "female"
        self.style = wear["hair"]
        self.hair = HAIR[wear["hair_color"]]
        if self.age == "elder" and wear["hair_color"] in ("black", "brown"):
            self.hair = HAIR["gray"]
        self.outfit = wear["outfit"]
        self.cloth = CLOTH[wear["outfit_color"]]
        self.extra = wear["accessory"]
        self.skin = SKIN[index % len(SKIN)]
        self.iris = EYES[index % len(EYES)]
        size = {"child": 0.7, "teen": 0.94, "adult": 1.0, "elder": 0.95}[self.age]
        self.size = size * (0.96 if self.female else 1.0)
        self.head = look.head * {"child": 1.42, "teen": 1.24}.get(self.age, 1.18)
        self.legs = look.body * (0.82 if self.age == "child" else 0.95)
        self.width = 0.9 if self.female or self.age == "child" else 1.0
        if look.old:  # dáng mập tròn, người lớn tuổi đậm người hơn
            self.width *= 1.46 if self.age == "elder" else 1.3
        self.sleeve = self.cloth  # áo gi-lê, áo yếm có tay áo khác màu
        self.drop = 18.0  # khớp vai thấp hơn vai áo bao nhiêu
        self.bottoms = 0  # màu quần váy; 0 = theo kiểu áo
        self.showing: dict[str, Any] = {}  # vật đang giơ ra cho người xem thấy
        self.c: Any = None

    @property
    def face_height(self) -> float:
        """Độ cao tâm khuôn mặt (để máy quay ngắm đúng)."""
        return (
            _HEAD * 1.0 - (1 - self.legs) * _SHOULDER + 60 * (self.head - 1) - 46 * self.look.old
        ) * self.size

    @property
    def top(self) -> float:
        return self.face_height + (172 if self.look.old else 150) * self.head * self.size

    # --- nét cơ bản -------------------------------------------------------------------------
    def _ink(self, color: int) -> int:
        return self.look.ink or darker(color, 0.55)

    def fill(self, path: Any, color: int, shade: tuple[float, float] | None = (-13, -9)) -> None:
        """Tô một mảng: màu gốc, mảng tối ở mép phải dưới, rồi viền theo phong cách."""
        self.c.drawPath(path, skia.Paint(Color=color, AntiAlias=True))
        if self.look.shade and shade is not None:
            moved = skia.Path(path)
            moved.offset(*shade)
            self.c.save()
            self.c.clipPath(path, skia.ClipOp.kIntersect, True)
            self.c.clipPath(moved, skia.ClipOp.kDifference, True)
            self.c.drawColor(darker(color, self.look.shade))
            self.c.restore()
        if self.look.line:
            self.c.drawPath(path, self._pen(self._ink(color), self.look.line))

    @staticmethod
    def _pen(color: int, width: float, a: float = 1.0) -> Any:
        color = (int(255 * min(1.0, max(0.0, a))) << 24) | (color & 0xFFFFFF)
        return skia.Paint(
            Color=color,
            AntiAlias=True,
            Style=skia.Paint.kStroke_Style,
            StrokeWidth=width,
            StrokeCap=skia.Paint.kRound_Cap,
            StrokeJoin=skia.Paint.kRound_Join,
        )

    def limb(self, points: list[tuple[float, float]], width: float, color: int) -> None:
        path = skia.Path()
        path.moveTo(*points[0])
        for p in points[1:]:
            path.lineTo(*p)
        if self.look.line:
            self.c.drawPath(path, self._pen(self._ink(color), width + 2 * self.look.line))
        self.c.drawPath(path, self._pen(color, width))
        if self.look.shade:
            low = skia.Path(path)
            low.offset(width * 0.4, width * 0.12)
            self.c.save()
            outline = skia.Path()
            self._pen(color, width).getFillPath(path, outline)
            self.c.clipPath(outline, skia.ClipOp.kIntersect, True)
            self.c.drawPath(low, self._pen(darker(color, self.look.shade * 0.85), width * 0.5))
            self.c.restore()

    def stroke(
        self, points: list[tuple[float, ...]], width: float, color: int, a: float = 1
    ) -> None:
        path = skia.Path()
        path.moveTo(*points[0])
        for p in points[1:]:
            (path.lineTo if len(p) == 2 else path.quadTo if len(p) == 4 else path.cubicTo)(*p)
        self.c.drawPath(path, self._pen(color, width, a))

    def dot(self, x: float, y: float, a: float, b: float, color: int, alpha: float = 1.0) -> None:
        color = (int(255 * min(1.0, max(0.0, alpha))) << 24) | (color & 0xFFFFFF)
        self.c.drawOval(_rect(x, y, a, b), skia.Paint(Color=color, AntiAlias=True))

    # --- cả người ---------------------------------------------------------------------------
    def _doing(self, pose: Pose, now: State) -> None:
        """Việc toàn thân đổi dáng thế nào trong tranh 2D: quay mặt theo hướng đi, cầm, với tay."""
        if now.turning > 0.5:
            pose.turn, pose.gaze = 0.9 * now.heading, 0.8 * now.heading
            swing = 46 * now.gait * math.sin(now.phase)
            pose.near = (pose.near[0] + swing, pose.near[1] + abs(swing) * 0.3)
            pose.far = (pose.far[0] - swing, pose.far[1] + abs(swing) * 0.3)
        pose.hop += now.hop * 531 + 12 * now.gait * abs(math.sin(now.phase))
        pose.lean += (0.16 if now.run else 0.04) * now.gait * now.heading
        pose.lean += 0.5 * now.crouch * pose.facing
        if now.prop:
            pose.far = pose.near if pose.near[1] > 560 else pose.far
            pose.near, pose.hand = (118.0, 620.0), "fist"
        k = float(now.reach.get("k", 0)) if now.reach else 0.0
        if k > 0.05:
            low = now.reach["kind"] == "floor"
            goal = (150.0, 330.0) if low else (238.0, 668.0)
            pose.near = tuple(a + (b - a) * k for a, b in zip(pose.near, goal, strict=True))  # type: ignore[assignment]

    def _thing(self, name: str, x: float, y: float) -> None:
        """Đồ vật vẽ phẳng từ chính các khối của bản 3D, nên hai phong cách cùng một món đồ."""
        parts = sorted(props3d.THINGS[name], key=lambda p: p[1][2])
        for kind, (cx, cy, _z), (w, h, _d), color in parts:
            px, py = x + cx * 531, y - cy * 531
            half = (
                (w * 265, h * 265)
                if kind == "box"
                else (w * 531, h * (265 if kind == "tube" else 531))
            )
            path = skia.Path()
            box = _rect(px, py, *half)
            if kind == "ball":
                path.addOval(box)
            else:
                path.addRoundRect(box, 5, 5)
            self.fill(path, 0xFF000000 | color)

    def draw(self, canvas: Any, pose: Pose, x: float, now: State | None = None) -> None:
        now = now or State()
        self._doing(pose, now)
        self.c = canvas
        canvas.save()
        canvas.translate(x, 0)
        canvas.scale(self.size, self.size)
        self.dot(0, 4, 150 * self.width, 20, 0xFF1A1420, 0.22)
        drop = (1 - self.legs) * _HIP  # chibi: chân ngắn lại, thân thấp xuống
        canvas.translate(0, -pose.hop)
        sink = 190 * now.sit + 150 * now.crouch
        if now.sit > 0.02:
            self._thing("chair", 0, 0)
        self._legs(pose, drop + sink, now)
        canvas.translate(0, drop + sink)
        canvas.translate(pose.sway, -_HIP)
        canvas.rotate(math.degrees(pose.lean) + pose.sway * 0.08)
        canvas.translate(0, _HIP)
        squash = 1 - (1 - self.legs) * 0.55
        canvas.translate(0, -_HIP)
        canvas.scale(1, squash)
        canvas.translate(0, _HIP)
        self._hair_back(pose)
        self._torso(pose)
        self._arm(pose, pose.far, -pose.facing, "rest" if pose.far[1] < 560 else pose.hand)
        # đầu to đặt sát vai: tay buông thì vẽ trước đầu, không thì vai áo đè lên cằm
        under = self.look.old and pose.near[1] < 780
        if under:
            self._arm(pose, pose.near, pose.facing, pose.hand)
        self._head(pose)
        if not under:
            self._arm(pose, pose.near, pose.facing, pose.hand)
        if now.prop == SHOWN:
            things2d.draw(canvas, self.showing, pose.near[0] * pose.facing, -pose.near[1] + 62, 176)
        elif now.prop:
            self._thing(now.prop, pose.near[0] * pose.facing, -pose.near[1])
        canvas.restore()

    def _legs(self, pose: Pose, drop: float, now: State) -> None:
        hip = -(_HIP - drop) - 12
        long_wear = self.outfit in ("dress", "aodai")
        trousers = {"suit": darker(self.cloth, 0.12), "aodai": 0xFFF4F2EE}.get(
            self.outfit, 0xFF46506B if not self.female else 0xFF56617E
        )
        trousers = self.bottoms or trousers
        for side in (-1, 1):
            foot = 44 * side * self.width
            beat = now.phase + (0 if side > 0 else math.pi)
            step = (150 if now.run else 92) * math.cos(beat) * now.gait * now.heading
            lift = (70 if now.run else 34) * max(0.0, -math.sin(beat)) * now.gait
            bent = 62 * (now.sit + now.crouch) + lift
            foot += step + 16 * side * now.sit
            color = self.skin if self.outfit == "dress" else trousers
            top = (pose.sway + 34 * side, hip)
            f = pose.facing if now.turning < 0.5 else (1 if now.heading > 0 else -1)
            knee = ((top[0] + foot) / 2 + bent * f, (hip - 30 - lift) / 2)
            joints = [top, knee, (foot, -30 - lift)] if bent > 4 else [top, (foot, -30 - lift)]
            thick = 1.3 if self.look.old else 1.0
            self.limb(joints, (52 if not long_wear else 34) * thick, color)
            self.c.save()
            self.c.translate(0, -lift)
            shoe = _curve(
                (foot - 27 * f, 0),
                (foot - 31 * f, -40, foot + 6 * f, -36),
                (foot + 42 * f, -28, foot + 42 * f, 0),
            )
            self.fill(shoe, 0xFF3A3440 if self.outfit != "tshirt" else 0xFFF1EEEA)
            self.c.restore()

    def _torso(self, pose: Pose) -> None:
        w = self.width
        lift = pose.breath * 3
        sh, hip = -(_SHOULDER + lift), -_HIP
        waist = 66 * w if self.female else 80 * w
        flare = {"dress": 150, "aodai": 104}.get(self.outfit, 82 * w)
        bottom = {"dress": hip + 170, "aodai": hip + 300, "hoodie": hip + 34}.get(
            self.outfit, hip + 22
        )
        body = _curve(
            (-46, sh - 14),
            (-112 * w, sh - 8, -114 * w, sh + 46),
            (-100 * w, sh + 120, -waist, hip - 90, -waist, hip - 60),
            (-waist, hip, -flare, bottom),
            (0, bottom + 14, flare, bottom),
            (waist, hip, waist, hip - 60),
            (waist, hip - 90, 100 * w, sh + 120, 114 * w, sh + 46),
            (112 * w, sh - 8, 46, sh - 14),
        )
        self.fill(body, self.cloth, (-20, -6))
        self.limb([(0, -_NECK - 20), (0, sh + 4)], 50 * w, self.skin)
        self.dot(4, -_NECK + 10, 24 * w, 10, darker(self.skin, 0.22), 0.8)  # bóng cằm trên cổ
        self._clothes(sh, hip, w)

    def _clothes(  # noqa: PLR0912 — mỗi kiểu áo một nhánh vẽ
        self, sh: float, hip: float, w: float
    ) -> None:
        dark = darker(self.cloth, 0.28)
        light = lighter(self.cloth, 0.55)
        if self.outfit == "suit":
            self.fill(_curve((-40, sh - 16), (0, sh + 170), (40, sh - 16)), 0xFFF7F5F1, None)
            self.fill(
                _curve(
                    (-11, sh + 12), (11, sh + 12), (15, sh + 130), (0, sh + 152), (-15, sh + 130)
                ),
                0xFFB5483F,
                None,
            )
            for s in (-1, 1):
                self.fill(_curve((s * 44, sh - 16), (s * 78, sh + 70), (0, sh + 176)), dark, None)
            self.stroke([(0, sh + 178), (0, hip + 14)], 3, dark)
        elif self.outfit in ("shirt", "uniform"):
            for s in (-1, 1):
                self.fill(
                    _curve((0, sh + 26), (s * 52, sh + 34), (s * 46, sh - 18), (s * 18, sh - 10)),
                    light,
                    None,
                )
            self.stroke([(0, sh + 30), (0, hip + 14)], 3, dark)
            for i in range(4):
                self.dot(8, sh + 70 + i * 52, 5, 5, light)
            if self.outfit == "uniform":
                self.fill(
                    _curve(
                        (-14, sh + 24),
                        (14, sh + 24),
                        (20, sh + 100),
                        (0, sh + 118),
                        (-20, sh + 100),
                    ),
                    0xFFC24A45,
                    None,
                )
        elif self.outfit == "hoodie":
            self.fill(
                _curve((-60, sh - 10), (0, sh + 72, 60, sh - 10), (0, sh + 20, -60, sh - 10)),
                dark,
                None,
            )
            for s in (-1, 1):
                self.stroke([(s * 18, sh + 32), (s * 20, sh + 104)], 5, light)
            self.stroke(
                [(-52 * w, hip - 30), (-40 * w, hip - 84), (40 * w, hip - 84), (52 * w, hip - 30)],
                4,
                dark,
            )
        elif self.outfit == "aodai":
            self.fill(
                _curve(
                    (-28, sh - 26),
                    (0, sh - 8, 28, sh - 26),
                    (30, sh - 4),
                    (0, sh + 12, -30, sh - 4),
                ),
                self.cloth,
                None,
            )
            self.stroke([(10, sh + 6), (60 * w, sh + 70), (70 * w, hip - 60)], 3, dark)
        else:
            self.stroke(
                [(-42, sh - 14), (0, sh + 34, 42, sh - 14)],
                9,
                lighter(self.cloth, 0.2) if self.outfit == "tshirt" else dark,
            )
            if self.outfit == "dress":
                self.stroke([(-66 * w, hip - 58), (0, hip - 46, 66 * w, hip - 58)], 10, dark)
        if self.extra == "bow" and self.outfit not in ("suit", "uniform"):
            for s in (-1, 1):
                self.fill(
                    _curve((0, sh + 30), (s * 34, sh + 10), (s * 34, sh + 52)), 0xFFD9534A, None
                )

    # --- tay --------------------------------------------------------------------------------
    def _arm(self, pose: Pose, goal: tuple[float, float], side: int, hand: str) -> None:
        w = self.width
        sx, sy = 96 * w * side, -(_SHOULDER - self.drop + pose.breath * 3)
        tx, ty = goal[0] * side, -goal[1]
        if (
            goal[1] > 800 and goal[0] > 150 and self.head > 1.3
        ):  # đầu to: giơ tay sang bên, không che mặt
            tx, ty = goal[0] * 1.45 * side, -(_SHOULDER + 70 + (goal[1] - 985) * 0.3)
        elif goal[1] > 800:  # tay chạm mặt đi theo đầu, kể cả khi đầu to
            ty = -(_HEAD + (goal[1] - _HEAD) * self.head + 30 * (self.head - 1))
            tx += 10 * pose.turn
        dx, dy = tx - sx, ty - sy
        full = _UPPER + _FORE
        far = max(min(math.hypot(dx, dy), full * 0.995), 40.0)
        # với gần thì cánh tay hướng về phía người xem: trông ngắn lại thay vì gập nhọn
        slack = 1.03 if goal[1] < 500 else 1.22  # buông xuôi thì tay gần thẳng
        near = min(1.0, max(0.62, slack * far / full))
        upper, fore = _UPPER * near, _FORE * near
        angle = math.atan2(dy, dx)
        cos = (upper**2 + far**2 - fore**2) / (2 * upper * far)
        bend = math.acos(max(-1.0, min(1.0, cos)))
        # khuỷu luôn chĩa ra ngoài và xuống dưới
        options = [angle + bend, angle - bend]
        elbow = max(
            options,
            key=lambda a: (
                math.cos(a) * side
                + (3.0 if 780 < goal[1] < 880 and goal[0] < 60 else 1.1) * math.sin(a)
            ),
        )
        ex, ey = sx + upper * math.cos(elbow), sy + upper * math.sin(elbow)
        hx, hy = sx + far * math.cos(angle), sy + far * math.sin(angle)
        short = self.outfit in ("tshirt", "dress", "uniform")
        sleeve = self.sleeve
        if short:
            mx, my = sx + (ex - sx) * 0.62, sy + (ey - sy) * 0.62
            self.limb([(sx, sy), (ex, ey), (hx, hy)], 33 * w, self.skin)
            self.limb([(sx, sy), (mx, my)], 50 * w, sleeve)
            self._shoulder(sx, sy, side, 50 * w)
        else:
            cx, cy = ex + (hx - ex) * 0.88, ey + (hy - ey) * 0.88
            self._hand(hx, hy, math.atan2(hy - ey, hx - ex), hand, side)
            self.limb([(sx, sy), (ex, ey), (cx, cy)], 46 * w, sleeve)
            self._shoulder(sx, sy, side, 46 * w)
            return
        self._hand(hx, hy, math.atan2(hy - ey, hx - ex), hand, side)

    def _shoulder(self, x: float, y: float, side: int, width: float) -> None:
        """Xóa đường viền chỗ tay nối thân để vai liền một mảng áo."""
        inner = _oval(x - side * width * 0.3, y + width * 0.06, width * 0.5, width * 0.5)
        self.c.drawPath(inner, skia.Paint(Color=self.sleeve, AntiAlias=True))

    def _hand(self, x: float, y: float, angle: float, kind: str, side: int) -> None:
        c = self.c
        c.save()
        c.translate(x, y)
        c.rotate(math.degrees(angle))
        flip = side if math.cos(angle) >= 0 else -side
        c.scale(1, flip)
        fingers = {
            "open": ((40, -20), (47, -7), (46, 7), (38, 19)),
            "point": ((54, -8),),
        }.get(kind, ())
        bones = [((10, fy * 0.7), (fx, fy)) for fx, fy in fingers]
        if kind == "open":
            bones.append(((4, -12), (18, -34)))
        ink = self._ink(self.skin)
        if self.look.line:  # viền trước, tô sau: các ngón liền với bàn tay
            for a, b in bones:
                self.stroke([a, b], 13 + 2 * self.look.line, ink)
        palm = _oval(12, 0, 24, 21)
        self.fill(palm, self.skin, None)
        for a, b in bones:
            self.stroke([a, b], 13, self.skin)
        for (_, _), (fx, fy) in bones[1:3]:
            self.stroke([(28, fy + 6), (fx - 3, fy + 7)], 1.8, ink, 0.45)
        if kind in ("fist", "rest", "point"):
            for fy in (-6, 6):
                self.stroke([(24, fy), (33, fy)], 2.4, self._ink(self.skin), 0.5)
        c.restore()

    # --- đầu --------------------------------------------------------------------------------
    def _enter_head(self, pose: Pose) -> None:
        c = self.c
        c.translate(0, -_NECK)
        c.rotate(math.degrees(pose.roll))
        squash = 1 - (1 - self.legs) * 0.55
        c.scale(self.head, self.head / squash)
        c.translate(0, _NECK - pose.breath * 3 / self.head + pose.nod * 9)
        if self.look.old:  # đầu đặt sát vai, không có cổ dài
            c.translate(0, 34)

    def _hair_back(self, pose: Pose) -> None:
        c = self.c
        c.save()
        self._enter_head(pose)
        y = -_HEAD
        lag = -pose.sway * 0.8 - pose.turn * 9 + 5 * math.sin(pose.t * 1.6)
        back = darker(self.hair, 0.2)
        if self.look.old and self.age == "elder" and self.female:  # tóc uốn bồng kiểu bà cụ
            puff = _oval(lag * 0.3, y - 66, 116, 92)
            for i in range(9):
                a = math.pi * (0.94 + 1.12 * i / 8)
                curl = _oval(112 * math.cos(a) + lag * 0.5, y - 58 + 96 * math.sin(a), 38, 35)
                puff = skia.Op(puff, curl, skia.PathOp.kUnion_PathOp)
            self.fill(puff, self.hair, None)
        if self.style == "long":
            self.fill(
                _curve(
                    (-104, y - 20),
                    (-124, y + 90, -112 + lag, y + 215),
                    (-70 + lag, y + 252, -34 + lag, y + 226),
                    (34 + lag, y + 226),
                    (70 + lag, y + 252, 112 + lag, y + 215),
                    (124, y + 90, 104, y - 20),
                ),
                back,
                None,
            )
        elif self.style == "bob":
            self.fill(
                _curve(
                    (-106, y - 20),
                    (-122, y + 60, -100, y + 112),
                    (0, y + 134, 100, y + 112),
                    (122, y + 60, 106, y - 20),
                ),
                back,
                None,
            )
        elif self.style == "ponytail":
            s = -pose.facing
            self.fill(
                _curve(
                    (s * 40, y - 92),
                    (s * 150, y - 120, s * 158 + lag, y + 10),
                    (s * 162 + lag, y + 100, s * 112 + lag, y + 158),
                    (s * 118 + lag, y + 40, s * 60, y - 20),
                ),
                back,
            )
        elif self.style == "twin":
            for s in (-1, 1):
                self.fill(
                    _curve(
                        (s * 78, y - 50),
                        (s * 172, y - 60, s * 158 + lag, y + 70),
                        (s * 150 + lag, y + 140, s * 120 + lag, y + 170),
                        (s * 122 + lag, y + 60, s * 84, y + 6),
                    ),
                    back,
                )
        elif self.style == "bun":
            self.fill(_oval(-pose.turn * 14, y - 126, 46, 42), self.hair)
        c.restore()

    def _head(self, pose: Pose) -> None:
        c = self.c
        c.save()
        self._enter_head(pose)
        y = -_HEAD
        turn = pose.turn
        chin = 97 if self.age != "child" else 90
        jaw = 50 if self.female or self.age == "child" else 60
        for s in (-1, 1):
            shift = -turn * 9
            self.fill(_oval(s * 90 + shift, y + 14, 15, 21), self.skin, None)
            self.stroke(
                [(s * 91 + shift, y + 5), (s * 85 + shift, y + 14, s * 91 + shift, y + 23)],
                3,
                darker(self.skin, 0.3),
                0.7,
            )
        lean = turn * 9
        face = _curve(
            (-92, y - 24),
            (-96, y + 44, -jaw - 16 + lean, y + 70, -jaw * 0.62 + lean, y + chin - 12),
            (lean * 1.3, y + chin + 9, jaw * 0.62 + lean, y + chin - 12),
            (jaw + 16 + lean, y + 70, 96, y + 44, 92, y - 24),
            (90, y - 104, -90, y - 104, -92, y - 24),
        )
        self.fill(face, self.skin, (-12, -6))
        c.save()
        c.clipPath(face, skia.ClipOp.kIntersect, True)
        self._blush(pose, y)
        c.restore()
        self._face(pose, y)
        self._hair_front(pose, y)
        self._brows(pose, y)
        self._extras(pose, y)
        c.restore()

    def _blush(self, pose: Pose, y: float) -> None:
        for s in (-1, 1):
            x = pose.turn * 25 + s * 57 * (1 + 0.18 * s * pose.turn)
            tint = pose.face["blush"] * (0.3 if self.look.old else 0.55)
            self.dot(x, y + 46 + pose.nod * 7, 21, 11, 0xFFF0776C, tint)

    def _face(self, pose: Pose, y: float) -> None:
        cx = pose.turn * 25
        dip = pose.nod * 7
        if self.look.old:
            self._old_face(pose, cx, y + dip)
            return
        for s in (-1, 1):
            # mắt ở phía quay đi hẹp lại: đầu trông có khối
            squeeze = 1 - 0.2 * max(0.0, pose.turn * s)
            self._eye(pose, cx + s * 43 * squeeze, y + 10 + dip, s, squeeze)
        nose = cx * 1.3
        self.stroke(
            [
                (nose - 2 * pose.facing, y + 38 + dip),
                (nose + 5 * pose.facing, y + 45 + dip, nose - 3 * pose.facing, y + 48 + dip),
            ],
            3.4,
            darker(self.skin, 0.38),
            0.8,
        )
        self._mouth(pose, cx * 0.95, y + 68 + dip)
        if self.extra in ("beard", "mustache"):
            self._beard(pose, cx * 1.1, y + 60 + dip, y)
        if self.age == "elder":
            for s in (-1, 1):
                self.stroke(
                    [
                        (cx + s * 32, y + 48 + dip),
                        (cx + s * 44, y + 60 + dip, cx + s * 40, y + 74 + dip),
                    ],
                    2.6,
                    darker(self.skin, 0.3),
                    0.6,
                )

    def _old_face(self, pose: Pose, cx: float, y: float) -> None:
        """Mặt kiểu phim hoạt hình vẽ tay: hai mắt trứng sát nhau, con ngươi đen, mũi tròn."""
        ink, f = self.look.ink, pose.face
        for s in (-1, 1):
            x = cx + s * 27 * (1 - 0.16 * max(0.0, pose.turn * s))
            w = 22 * (1 - 0.18 * max(0.0, pose.turn * s))
            h = 27 * min(1.15, f["eye"])
            if f["shut"] > 0.5 or pose.emotion == "cry":  # cười tít hoặc nhắm chặt
                bend = -20 if f["shut"] > 0.5 else 16
                self.stroke([(x - w * 0.8, y + 2), (x, y + 2 + bend, x + w * 0.8, y + 2)], 6, ink)
                continue
            if pose.emotion == "scared":  # nhắm nghiền hình > <
                self.stroke(
                    [(x - s * -14, y - 12), (x + s * -10, y + 2), (x - s * -14, y + 16)], 6, ink
                )
                continue
            if pose.lids < 0.3:
                self.stroke([(x - w * 0.8, y + 4), (x, y + 12, x + w * 0.8, y + 4)], 6, ink)
                continue
            self.dot(x, y, w, h, 0xFFFFFFFF)
            self.c.drawOval(_rect(x, y, w, h), self._pen(ink, 4.6))
            px = x - s * 5 + pose.gaze * 7 + pose.turn * 2
            small = 5.4 if pose.emotion == "surprised" else 9.2
            self.dot(px, y + 4 + f["drop"] * 4, small, small * 1.3, ink)
            self.dot(px + 2, y + 1 + f["drop"] * 4, 2.2, 2.6, 0xFFFFFFFF)
            if self.female and self.age != "elder":
                self.stroke([(x + s * (w - 3), y - 17), (x + s * (w + 9), y - 27)], 4.6, ink)
        nose = cx * 1.35
        self.dot(nose, y + 38, 11, 9, darker(self.skin, 0.06))
        self.c.drawArc(_rect(nose, y + 38, 11, 9), 200, 250, False, self._pen(ink, 3.6))
        self._mouth(pose, cx * 0.95, y + 68)
        if self.extra in ("beard", "mustache"):
            self._beard(pose, cx * 1.1, y + 60, y)
        if self.age == "elder":
            for s in (-1, 1):
                self.stroke(
                    [(cx + s * 36, y + 46), (cx + s * 50, y + 60, cx + s * 44, y + 78)], 3.4, ink
                )
                self.stroke(
                    [(cx + s * 22, y + 37), (cx + s * 34, y + 43, cx + s * 46, y + 36)], 2.8, ink
                )

    def _eye(self, pose: Pose, x: float, y: float, s: int, squeeze: float) -> None:
        f = pose.face
        big = 1.14 if self.age == "child" else 1.0
        w = (25.5 if self.female else 22.5) * squeeze * big
        h = (34 if self.female else 28.5) * big * f["eye"]
        lids = pose.lids
        lash = 0xFF2A2230
        if f["shut"] > 0.5 and lids > 0.2:  # cười tít mắt
            self.stroke([(x - w, y + 8), (x, y - 20, x + w, y + 8)], 7, lash)
            return
        if lids < 0.25:
            self.stroke([(x - w, y + 6), (x, y + 17, x + w, y + 6)], 6.5, lash)
            return
        top = h * (0.25 + 0.75 * lids)
        slant = -f["tilt"] * 5 * s  # khóe mắt đổi theo cảm xúc
        white = _curve(
            (x - w, y + slant * 0.6 + 2),
            (x - w * 0.8, y - top, x + w * 0.8, y - top, x + w, y - slant * 0.6 + 2),
            (x + w * 0.85, y + h * 0.86, x - w * 0.85, y + h * 0.86, x - w, y + slant * 0.6 + 2),
        )
        c = self.c
        c.drawPath(white, skia.Paint(Color=0xFFFFFFFF, AntiAlias=True))
        c.save()
        c.clipPath(white, skia.ClipOp.kIntersect, True)
        ix = x + pose.gaze * 5.5 + pose.turn * 2
        iy = y + 1 + pose.face["drop"] * 3
        r = (18.6 if self.female else 16.2) * big * (0.86 if f["eye"] > 1.15 else 1.0)
        self.dot(ix, iy, r, r * 1.28, darker(self.iris, 0.45))
        self.dot(ix, iy + r * 0.34, r * 0.8, r * 0.86, lighter(self.iris, 0.22))
        self.dot(ix, iy + 1, r * 0.46, r * 0.6, 0xFF17131C)
        self.dot(x, y - top * 0.95, w * 1.2, 11, 0xFF6C6488, 0.35)  # bóng mi
        self.dot(ix - 5, iy - 8, 5.2, 6.2, 0xFFFFFFFF)
        self.dot(ix + 5, iy + 9, 2.8, 3.2, 0xFFFFFFFF, 0.9)
        if f["tear"] > 0.1:
            self.dot(x, y + h * 0.62, w, 6, 0xFFBFE4FF, 0.85 * f["tear"])
        c.restore()
        lid = y - top * 0.75
        self.stroke(
            [
                (x - w - 1, y + slant * 0.6),
                (x - w * 0.7, lid - 3, x + w * 0.7, lid - 3, x + w + 1, y - slant * 0.6),
            ],
            6.6 if self.female else 5.4,
            lash,
        )
        if self.female:
            self.stroke(
                [(x + s * (w + 1), y - slant * 0.6 * s), (x + s * (w + 8), y - 8)], 4.4, lash
            )
        self.stroke(
            [(x - w * 0.5, y + h * 0.66), (x, y + h * 0.72, x + w * 0.5, y + h * 0.66)],
            2.4,
            lash,
            0.55,
        )

    def _brows(self, pose: Pose, y: float) -> None:
        f = pose.face
        cx = pose.turn * 25
        color = darker(self.hair, 0.15) if self.style != "bald" else 0xFF8C8C94
        if self.look.old and self.age != "elder":
            color = self.look.ink
        lift = f["brow"] * 13
        for s in (-1, 1):
            x = cx + s * (30 if self.look.old else 43) * (1 - 0.2 * max(0.0, pose.turn * s))
            inner, outer = f["tilt"] * 12, -f["tilt"] * 5
            base = y - 38 - lift + pose.nod * 6
            # nhướng một bên mày khi suy nghĩ
            if pose.emotion == "thinking" and s == pose.facing:
                base -= 9
            self.stroke(
                [
                    (x - s * 21, base - inner),
                    (x, base - 7 - inner * 0.35, x + s * 22, base + 3 - outer),
                ],
                6.2 if self.female else 8.6,
                color,
            )

    def _mouth(self, pose: Pose, x: float, y: float) -> None:
        f = pose.face
        smile, opening = f["smile"], pose.mouth
        if pose.emotion == "surprised" and opening < 0.3:
            opening = 0.3
        elif pose.emotion == "laugh" and opening < 0.55:
            opening = 0.55
        elif pose.emotion == "cry" and opening < 0.3:
            opening = 0.3
        half = 20 + 5 * smile * (1 if smile > 0 else 0.4) + 7 * pose.wide
        ink = self.look.ink if self.look.old else 0xFF6A2B33
        if opening < 0.07:
            self.stroke(
                [(x - half, y - smile * 6), (x, y + smile * 9, x + half, y - smile * 6)], 5, ink
            )
            return
        half = max(10.0, half * (1 - 0.18 * opening))
        deep = 6 + 33 * opening * (1 - 0.18 * abs(pose.wide))
        corner = y - smile * 6
        upper = y - 3 - 5 * opening + (4 * smile if smile > 0 else 0)
        shape = _curve(
            (x - half, corner),
            (x - half * 0.4, upper, x + half * 0.4, upper, x + half, corner),
            (x + half * 0.92, y + deep, x - half * 0.92, y + deep, x - half, corner),
        )
        c = self.c
        c.drawPath(shape, skia.Paint(Color=0xFF7E2733, AntiAlias=True))
        c.save()
        c.clipPath(shape, skia.ClipOp.kIntersect, True)
        self.dot(x, y + deep * 0.78, half * 0.72, deep * 0.36, 0xFFE8808A)
        if opening > 0.2:
            teeth = skia.Rect.MakeLTRB(x - half, upper - 8, x + half, upper + 7 + 3 * opening)
            c.drawRoundRect(teeth, 5, 5, skia.Paint(Color=0xFFFFFFFF, AntiAlias=True))
        c.restore()
        c.drawPath(shape, self._pen(ink, 3.4))

    def _beard(self, pose: Pose, x: float, my: float, y: float) -> None:
        color = lighter(self.hair, 0.08)
        if self.extra == "beard":
            c = self.c
            c.save()
            hole = _oval(x, my + 10, 30, 14 + 18 * pose.mouth)
            c.clipPath(hole, skia.ClipOp.kDifference, True)
            self.fill(
                _curve(
                    (-84, y + 30),
                    (-70, y + 96, -30, y + 128, x, y + 130),
                    (30, y + 128, 70, y + 96, 84, y + 30),
                    (50, y + 62, x + 26, my - 12),
                    (x, my - 16, x - 26, my - 12),
                    (-50, y + 62, -84, y + 30),
                ),
                color,
            )
            c.restore()
        for s in (-1, 1):
            self.fill(
                _curve(
                    (x, my - 9),
                    (x + s * 20, my - 17, x + s * 36, my + 3),
                    (x + s * 14, my + 4, x, my - 3),
                ),
                color,
                None,
            )

    # --- tóc trước, phụ kiện, ký hiệu cảm xúc -------------------------------------------------
    def _hair_front(self, pose: Pose, y: float) -> None:
        t = pose.turn * 13
        hair = self.hair
        if self.style == "bald":
            for s in (-1, 1):
                self.fill(
                    _curve(
                        (s * 95, y - 26),
                        (s * 106, y + 10, s * 92, y + 30),
                        (s * 84, y, s * 86, y - 30),
                    ),
                    hair,
                )
            return
        top = y - 118
        crown = [
            (-101, y + 10),
            (-124, y - 70, -84, top - 2, t * 0.4, top - 4),
            (84, top - 2, 124, y - 70, 101, y + 10),
        ]
        fringe: dict[str, list[tuple[float, ...]]] = {
            "long": [
                (92, y - 30, 74 + t, y - 50),
                (40 + t, y - 40, 6 + t, y - 76),
                (-30 + t, y - 34, -72 + t, y - 40),
                (-94, y - 20, -101, y + 10),
            ],
            "bob": [
                (94, y - 34, 82 + t, y - 32),
                (54 + t, y - 22, 30 + t, y - 34),
                (0 + t, y - 22, -30 + t, y - 34),
                (-54 + t, y - 22, -82 + t, y - 32),
                (-94, y - 34, -101, y + 10),
            ],
            "ponytail": [
                (92, y - 40, 66 + t, y - 60),
                (20 + t, y - 34, -46 + t, y - 78),
                (-60 + t, y - 40, -84 + t, y - 34),
                (-94, y - 14, -101, y + 10),
            ],
            "twin": [
                (94, y - 34, 72 + t, y - 36),
                (40 + t, y - 30, 10 + t, y - 70),
                (-20 + t, y - 30, -70 + t, y - 36),
                (-94, y - 34, -101, y + 10),
            ],
            "bun": [
                (90, y - 50, 60 + t, y - 74),
                (10 + t, y - 60, -56 + t, y - 76),
                (-90, y - 50, -101, y + 10),
            ],
            "side": [
                (92, y - 40, 84 + t, y - 54),
                (30 + t, y - 30, -52 + t, y - 84),
                (-64 + t, y - 52, -86 + t, y - 44),
                (-92, y - 24, -101, y + 10),
            ],
            "short": [
                (90, y - 40, 78 + t, y - 56),
                (40 + t, y - 54),
                (28 + t, y - 38),
                (0 + t, y - 58),
                (-20 + t, y - 40),
                (-44 + t, y - 60),
                (-80 + t, y - 52),
                (-92, y - 30, -101, y + 10),
            ],
            "spiky": [
                (92, y - 34),
                (76 + t, y - 60),
                (52 + t, y - 26),
                (30 + t, y - 62),
                (2 + t, y - 22),
                (-20 + t, y - 62),
                (-48 + t, y - 28),
                (-68 + t, y - 60),
                (-90, y - 34),
                (-101, y + 10),
            ],
            "curly": [
                (88, y - 30, 74 + t, y - 48),
                (56 + t, y - 30, 36 + t, y - 50),
                (16 + t, y - 30, -6 + t, y - 50),
                (-26 + t, y - 30, -46 + t, y - 50),
                (-66 + t, y - 32, -84 + t, y - 46),
                (-92, y - 20, -101, y + 10),
            ],
        }
        if self.style == "spiky":
            crown = [
                (-101, y + 10),
                (-128, y - 40),
                (-108, y - 66),
                (-122, y - 104),
                (-74, top + 6),
                (-60, top - 34),
                (-18, top - 2),
                (14, top - 40),
                (40, top),
                (86, top - 18),
                (92, y - 80),
                (126, y - 70),
                (101, y + 10),
            ]
        elif self.style == "curly":
            crown = [
                (-101, y + 10),
                (-136, y - 14, -112, y - 44),
                (-138, y - 84, -92, y - 96),
                (-88, top - 26, -42, top - 6),
                (-6, top - 40, 28, top - 8),
                (74, top - 26, 86, y - 94),
                (134, y - 84, 112, y - 44),
                (136, y - 14, 101, y + 10),
            ]
        self.fill(_curve(*crown, *fringe[self.style]), hair, (-10, -12))
        if self.style not in ("curly", "spiky"):  # vệt sáng trên tóc
            self.stroke(
                [(-62 + t, y - 84), (-20 + t, y - 104, 34 + t, y - 96)],
                8,
                lighter(hair, 0.35),
                0.75,
            )
        if self.female and self.style in ("long", "twin", "ponytail", "bun"):
            for s in (-1, 1):  # lọn tóc mai
                low = 76 if self.style == "long" else 48
                self.fill(
                    _curve(
                        (s * 102, y - 10),
                        (s * 108, y + 30, s * 90, y + low),
                        (s * 86, y + 20, s * 88, y - 24),
                    ),
                    hair,
                    None,
                )
        if self.extra == "bow" and self.outfit in ("suit", "uniform"):
            self.dot(-66, y - 92, 14, 14, 0xFFD9534A)

    def _extras(self, pose: Pose, y: float) -> None:
        cx, dip = pose.turn * 25, pose.nod * 7
        if self.extra == "glasses":
            for s in (-1, 1):
                x = cx + s * (36 if self.look.old else 43) * (1 - 0.2 * max(0.0, pose.turn * s))
                self.c.drawOval(
                    _rect(
                        x, y + (2 if self.look.old else 11) + dip, 34, 36 if self.look.old else 33
                    ),
                    self._pen(0xFF2C2A36, 5),
                )
                self.stroke([(x + s * 34, y + 8 + dip), (s * 94, y + 4)], 4.5, 0xFF2C2A36)
            self.stroke(
                [(cx - 9, y + 7 + dip), (cx, y + 1 + dip, cx + 9, y + 7 + dip)], 4.5, 0xFF2C2A36
            )
        elif self.extra == "cap":
            self.fill(
                _curve(
                    (-104, y - 52),
                    (-108, y - 140, 108, y - 140, 104, y - 52),
                    (0, y - 78, -104, y - 52),
                ),
                self.cloth,
            )
            f = pose.facing
            self.fill(
                _curve(
                    (f * 10, y - 66),
                    (f * 90, y - 78, f * 156, y - 42),
                    (f * 90, y - 50, f * 10, y - 58),
                ),
                darker(self.cloth, 0.25),
                None,
            )
        self._tears(pose, y)
        if self.look.marks:
            self._marks(pose, y)

    def _tears(self, pose: Pose, y: float) -> None:
        tear = pose.face["tear"]
        if tear < 0.2:
            return
        cx = pose.turn * 25
        for i, s in enumerate((-1, 1)):
            fall = (pose.t * 0.9 + i * 0.45) % 1.0
            x = cx + s * 50
            self.stroke([(x, y + 32), (x + s * 5, y + 62)], 6, 0xFFA9DBFF, 0.6 * tear)
            self.dot(x + s * 6, y + 40 + 64 * fall, 6.5, 9, 0xFFBDE6FF, tear * (1 - fall * 0.6))

    def _marks(self, pose: Pose, y: float) -> None:
        f, s = pose.face, -pose.facing
        if f["sweat"] > 0.2:
            slide = (pose.t * 0.45) % 1.0
            x, sy = s * 82, y - 62 + 40 * slide
            drop = _curve(
                (x, sy - 17),
                (x + 13, sy + 4, x + 8, sy + 14, x, sy + 14),
                (x - 8, sy + 14, x - 13, sy + 4, x, sy - 17),
            )
            self.c.drawPath(
                drop,
                skia.Paint(Color=0xFF9BD6F5, AntiAlias=True, Alphaf=f["sweat"] * (1 - slide**3)),
            )
        if f["anger"] > 0.3:
            beat = 1 + 0.14 * math.sin(pose.t * 11)
            for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                x, my = s * 74, y - 96
                self.stroke(
                    [
                        (x + dx * 5 * beat, my + dy * 19 * beat),
                        (
                            x + dx * 6 * beat,
                            my + dy * 6 * beat,
                            x + dx * 19 * beat,
                            my + dy * 5 * beat,
                        ),
                    ],
                    6,
                    0xFFD8372F,
                    f["anger"],
                )
        if pose.emotion == "loving":
            for i in range(3):
                k = (pose.t * 0.42 + i / 3) % 1.0
                x, hy = s * (96 + 16 * math.sin(pose.t * 2 + i * 2)), y - 70 - 110 * k
                r = 13 * (0.6 + 0.6 * k)
                heart = _curve(
                    (x, hy + r),
                    (x - 2 * r, hy - r * 0.4, x - r * 0.7, hy - r * 1.4, x, hy - r * 0.4),
                    (x + r * 0.7, hy - r * 1.4, x + 2 * r, hy - r * 0.4, x, hy + r),
                )
                self.c.drawPath(
                    heart,
                    skia.Paint(Color=0xFFEE6A85, AntiAlias=True, Alphaf=math.sin(math.pi * k)),
                )
