# ruff: noqa: PLR2004
"""Nhân vật giữ nguyên tranh gốc, cử động bằng cách uốn lưới (ADR-0069).

Mắt, miệng, bàn tay tách thành mảnh riêng; phần còn lại là một tấm lưới. Đầu, tóc, vai, hơi thở đều
là phép dời các nút lưới, nên nét vẽ và tỉ lệ của tranh gốc không đổi."""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np
import skia

from providers.local_lesson import cast

INK = 0xFF1D1716
_LINEAR = skia.SamplingOptions(skia.FilterMode.kLinear)
_STEP = 24


def _smooth(a: float, b: float, x: Any) -> Any:
    k = np.clip((x - a) / (b - a), 0, 1)
    return k * k * (3 - 2 * k)


def _enlarge(rgb: Any) -> Any:
    """Phóng to mà giữ nét sắc; giới hạn theo lân cận để không sinh quầng sáng quanh nét mực."""
    h, w = rgb.shape[:2]
    size = (w * cast.ZOOM, h * cast.ZOOM)
    big = cv2.bilateralFilter(cv2.resize(rgb, size, interpolation=cv2.INTER_LANCZOS4), 7, 22, 5)
    sharp = cv2.addWeighted(big, 1.9, cv2.GaussianBlur(big, (0, 0), 2.2), -0.9, 0)
    near = np.ones((5, 5), np.uint8)
    return np.clip(sharp, cv2.erode(big, near), cv2.dilate(big, near))


def _image(rgb: Any, alpha: Any) -> Any:
    pixels = np.dstack([rgb.astype(np.float32), alpha]).clip(0, 255).astype(np.uint8)
    return skia.Image.fromarray(np.ascontiguousarray(pixels), colorType=skia.kRGBA_8888_ColorType)


def _pen(width: float, color: int = INK) -> Any:
    return skia.Paint(
        Color=color, AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=width,
        StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join,
    )  # fmt: skip


def _crop(key: str) -> Any:
    raw = cv2.imread(str(cast.sheet()))
    if raw is None:
        raise RuntimeError("Thiếu bảng nhân vật (python -m providers.local_lesson.cast <ảnh>)")
    x0, y0, x1, y1 = cast.SPEC[key]["crop"]
    return _enlarge(cv2.cvtColor(raw[y0:y1, x0:x1], cv2.COLOR_BGR2RGB))


def _skin(image: Any, spec: dict[str, Any]) -> Any:
    x, y = spec["skin"]
    return np.median(image[y - 6 : y + 6, x - 6 : x + 6].reshape(-1, 3), 0)


class Puppet:
    def __init__(self, key: str, context: Any = None) -> None:
        spec = self.spec = cast.SPEC[key]
        image = _crop(key)
        self.h, self.w = image.shape[:2]
        image, self.alpha = self._cut_out(image)
        base = image.copy()
        self.skin = _skin(image, spec)
        self.eyes = [self._eye(image, base, i) for i in range(len(spec["eyes"]))]
        if spec.get("mirror_eye"):
            self.eyes[1] = {**self.eyes[0], "mirror": True, "at": spec["eyes"][1][0]}
        own = self._mouth(image, base)
        self.mouth = {**own, "turn": 0.0}
        if spec.get("mouth_from"):
            other, scale, turn = spec["mouth_from"]
            source = _crop(other)
            piece = Puppet._piece(
                source, cast.SPEC[other]["mouth"], _skin(source, cast.SPEC[other])
            )
            self.mouth = {**piece, "scale": scale, "turn": turn, "at": own["at"]}
        self.hand = self._hand(image, base) if spec.get("hand") else None
        self.base = _image(base, self.alpha)
        info = skia.ImageInfo.MakeN32Premul(self.w, self.h)
        self.flat = (
            skia.Surface.MakeRenderTarget(context, skia.Budgeted.kNo, info)
            if context
            else skia.Surface(self.w, self.h)
        )
        self._mesh()

    # --- tách mảnh --------------------------------------------------------------------------
    def _cut_out(self, image: Any) -> tuple[Any, Any]:
        spec = self.spec
        low = image.min(2).astype(int)
        limit = spec.get("white", 232)
        count, label = cv2.connectedComponents((low > limit).astype(np.uint8), connectivity=4)
        sides = np.r_[label[0], label[: int(self.h * 0.55), 0], label[: int(self.h * 0.55), -1]]
        rim = set(np.unique(sides)) - {0}
        outside = np.isin(label, list(rim))
        for i in range(1, count):  # khe hở giữa các lọn tóc cũng là nền, trừ lòng trắng và răng
            ys, xs = np.where(label == i)
            if i in rim or len(ys) <= 160 or np.median(low[ys, xs]) <= 246:
                continue
            if ys.mean() < spec["hole_y"] and not self._on_face(xs.mean(), ys.mean()):
                outside |= label == i
        if spec.get("drop_green"):  # áo của người đứng cạnh lấn vào ô
            red, green = image[..., 0].astype(int), image[..., 1].astype(int)
            strip = (green > red + 6) & (
                green >= image[..., 2].astype(int)
            )  # xanh lá, không phải lam
            strip[:, spec["drop_green"] :] = False
            outside |= cv2.dilate(strip.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        inside = (~outside).astype(np.uint8)
        _, parts, stats, _ = cv2.connectedComponentsWithStats(
            cv2.erode(inside, np.ones((5, 5), np.uint8))
        )
        main = (parts == 1 + np.argmax(stats[1:, 4])).astype(np.uint8)
        inside &= cv2.dilate(main, np.ones((9, 9), np.uint8))
        depth = cv2.distanceTransform(inside, cv2.DIST_L2, 5)
        alpha = np.where(depth > 7, 1.0, np.clip((245 - low) / 130.0, 0, 1) * (inside > 0))
        alpha = cv2.GaussianBlur(alpha.astype(np.float32), (0, 0), 0.8)
        alpha = np.clip((alpha - 0.12) / 0.88, 0, 1)
        color = image.astype(np.float32)
        band = (depth <= 7) & (alpha > 0.02)  # gỡ màu giấy trắng lẫn trong mép nét
        part = np.maximum(alpha, 0.25)[..., None]
        color[band] = np.clip((color - (1 - part) * 252) / part, 0, 255)[band]
        return color.astype(np.uint8), alpha * 255

    def _on_face(self, x: float, y: float) -> bool:
        spots = [(at, size) for at, size, _ in self.spec["eyes"]]
        if any(abs(x - at[0]) < size[0] and abs(y - at[1]) < size[1] for at, size in spots):
            return True
        a0, b0, a1, b1 = self.spec["mouth"]
        return bool(a0 < x < a1 and b0 < y < b1)

    @staticmethod
    def _shape(piece: Any, skin: Any, keep: Any = None) -> Any:
        """Mặt nạ một bộ phận: mảng khác màu da lớn nhất, lấp kín bên trong."""
        mask = (np.abs(piece.astype(int) - skin).sum(2) > 46).astype(np.uint8)
        if keep is not None:
            mask &= keep
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        found, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        shape = np.zeros_like(mask)
        cv2.drawContours(shape, sorted(found, key=cv2.contourArea)[-1:], -1, 1, -1)
        return shape

    @staticmethod
    def _piece(image: Any, box: Any, skin: Any, keep: Any = None) -> dict[str, Any]:
        a0, b0, a1, b1 = box
        piece = image[b0:b1, a0:a1]
        shape = Puppet._shape(piece, skin, keep)
        ys, xs = np.where(shape)
        soft = cv2.GaussianBlur(shape.astype(np.float32), (0, 0), 1.1) * 255
        middle = (a0 + (xs.min() + xs.max()) / 2, b0 + (ys.min() + ys.max()) / 2)
        return {
            "image": _image(piece, soft), "corner": (a0, b0), "middle": middle, "at": middle,
            "size": (xs.max() - xs.min(), ys.max() - ys.min()), "shape": shape, "scale": 1.0,
        }  # fmt: skip

    def _eye(self, image: Any, base: Any, i: int) -> dict[str, Any]:
        (x, y), (rx, ry), _lid = self.spec["eyes"][i]
        box = (x - rx - 8, y - ry - 8, x + rx + 8, y + ry + 8)
        keep = np.zeros((box[3] - box[1], box[2] - box[0]), np.uint8)
        middle = (rx + 8, ry + 8)
        cv2.ellipse(keep, middle, (rx, ry), 0, 0, 360, 1, -1)
        made = self._piece(image, box, self.skin, keep)
        wide = cv2.dilate(made["shape"], np.ones((13, 13), np.uint8))
        around = np.zeros_like(keep)
        cv2.ellipse(around, middle, (rx + 5, ry + 5), 0, 0, 360, 1, -1)
        soft = cv2.GaussianBlur((wide & around).astype(np.float32), (0, 0), 2)[..., None]
        area = base[box[1] : box[3], box[0] : box[2]]
        area[:] = (area * (1 - soft) + self.skin * soft).astype(np.uint8)
        return made

    def _mouth(self, image: Any, base: Any) -> dict[str, Any]:
        box = self.spec["mouth"]
        made = self._piece(image, box, self.skin)
        a0, b0, a1, b1 = box
        pad = 24
        area = image[b0 - pad : b1 + pad, a0 - pad : a1 + pad]
        small = cv2.resize(area, None, fx=1 / 6, fy=1 / 6, interpolation=cv2.INTER_AREA)
        wide = cv2.dilate(made["shape"], np.ones((25, 25), np.uint8))
        hole = cv2.copyMakeBorder(wide, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        hole = cv2.resize(hole, small.shape[1::-1], interpolation=cv2.INTER_NEAREST)
        hole = cv2.dilate(hole, np.ones((3, 3), np.uint8))
        filled = cv2.GaussianBlur(cv2.inpaint(small, hole, 5, cv2.INPAINT_NS), (0, 0), 1.2)
        filled = cv2.resize(filled, area.shape[1::-1], interpolation=cv2.INTER_CUBIC)
        soft = cv2.GaussianBlur(wide.astype(np.float32), (0, 0), 4)[..., None]
        spot = base[b0:b1, a0:a1]
        spot[:] = (spot * (1 - soft) + filled[pad:-pad, pad:-pad] * soft).astype(np.uint8)
        return made

    def _hand(self, image: Any, base: Any) -> Any:
        """Bàn tay vẫy của `kind_woman`: tách rời rồi vẽ lại tóc, cổ, áo phía sau."""
        outline = np.array([
            (130, 890), (150, 880), (178, 890), (160, 810), (172, 796), (196, 800), (192, 770),
            (206, 752), (232, 764), (244, 752), (268, 752), (290, 780), (330, 880), (372, 930),
            (388, 870), (408, 858), (436, 864), (438, 900), (440, 1010), (420, 1080), (396, 1170),
            (296, 1150), (290, 1100), (236, 1000), (140, 915),
        ])  # fmt: skip
        near = np.zeros(image.shape[:2], np.uint8)
        cv2.fillPoly(near, [outline], 1)
        near = cv2.dilate(near, np.ones((7, 7), np.uint8))
        flesh = (np.abs(image.astype(int) - self.skin).sum(2) < 70).astype(np.uint8) & near
        flesh[1175:] = 0
        count, label, stats, _ = cv2.connectedComponentsWithStats(
            cv2.morphologyEx(flesh, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        )
        body = np.isin(label, [i for i in range(1, count) if stats[i][4] > 500]).astype(np.uint8)
        body = cv2.morphologyEx(body, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        hand = cv2.dilate(body, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))
        gone = cv2.dilate(hand, np.ones((13, 13), np.uint8))
        gone[1100:] = 0
        behind = self._behind(image)
        soft = np.clip(cv2.GaussianBlur(gone.astype(np.float32), (0, 0), 6), 0, 1)
        soft = np.maximum(soft, hand * (np.arange(len(hand))[:, None] < 1085))[..., None]
        base[:] = (base * (1 - soft) + behind * soft).astype(np.uint8)
        return _image(image, cv2.GaussianBlur(hand.astype(np.float32), (0, 0), 1.2) * 255)

    @staticmethod
    def _behind(image: Any) -> Any:
        spots = ((285, 735), (120, 1010), (500, 930), (500, 1110))
        colors = [
            [float(v) for v in np.median(image[y - 5 : y + 5, x - 5 : x + 5].reshape(-1, 3), 0)]
            for x, y in spots
        ]
        hair, coat, neck, blouse = colors
        out = np.zeros_like(image)
        out[:] = coat

        def area(points: list[tuple[int, int]], color: list[float]) -> None:
            cv2.fillPoly(out, [np.array(points)], color, cv2.LINE_AA)

        def line(points: list[tuple[int, int]], width: int) -> None:
            cv2.polylines(out, [np.array(points)], False, (38, 26, 24), width, cv2.LINE_AA)

        area([(398, 600), (700, 600), (700, 1300), (452, 1300), (430, 1060)], neck)
        area([(424, 1022), (520, 1070), (700, 1070), (700, 1300), (452, 1300)], blouse)
        area([(0, 0), (402, 0), (402, 885), (300, 898), (200, 880), (130, 893), (0, 880)], hair)
        line([(402, 700), (402, 885), (300, 898), (200, 880), (130, 893)], 6)
        line([(400, 890), (414, 980), (428, 1060)], 6)
        line([(424, 1022), (470, 1052), (530, 1068)], 5)
        for x in (190, 250, 318):
            line([(x, 700), (x + 6, 884)], 2)
        return out

    # --- lưới -------------------------------------------------------------------------------
    def _mesh(self) -> None:
        spec = self.spec
        xs = np.linspace(0, self.w, self.w // _STEP + 1)
        ys = np.linspace(0, self.h, self.h // _STEP + 1)
        x, y = np.meshgrid(xs, ys)
        nx, ny = len(xs), len(ys)
        self.x, self.y = x, y
        self.index: list[int] = []
        for j in range(ny - 1):
            for i in range(nx - 1):
                a = j * nx + i
                self.index += [a, a + 1, a + nx, a + 1, a + nx + 1, a + nx]
        cx, cy, rx, ry = spec["head"]
        self.dome = np.sqrt(np.clip(1 - ((x - cx) / rx) ** 2 - ((y - cy) / ry) ** 2, 0, 1))
        self.on_head = 1 - _smooth(*spec["w"], y)
        if spec.get("still"):  # nắm tay giơ cạnh mặt không đi theo đầu
            edge, top = spec["still"]
            fist = (1 - _smooth(edge - 30, edge + 20, x)) * _smooth(top - 30, top + 20, y)
            self.on_head = self.on_head * (1 - fist)
        side = _smooth(150, 330, np.abs(x - cx))
        self.hair = _smooth(cy + 60, cy + 430, y) * self.on_head**0.5 * side
        self.brow = sum(
            np.exp(-(((x - a) / 62) ** 2 + ((y - b) / 26) ** 2)) for a, b in spec["brow"]
        )
        self.points = [
            skia.Point(float(a), float(b)) for a, b in zip(x.ravel(), y.ravel(), strict=True)
        ]

    def _bend(self, p: dict[str, Any]) -> tuple[Any, Any]:
        on, dome, calm = self.on_head, self.dome, self.spec.get("calm", 1.0)
        nx, ny = self.spec["neck"]
        tilt = math.radians(p["tilt"] * calm) * on + math.radians(p["sway"]) * self.hair
        x = self.x + p["yaw"] * calm * (30 * dome - 10 * on * (1 - dome))
        y = self.y + p["pitch"] * calm * 26 * dome - self.brow * p["brow"] * 22
        dx, dy = x - nx, y - ny
        x = nx + dx * np.cos(tilt) - dy * np.sin(tilt) + p["hx"] * on + p["sway"] * 7 * self.hair
        y = ny + dx * np.sin(tilt) + dy * np.cos(tilt) + p["hy"] * on
        body, breath = 1 - on, p["breath"]
        y = y - breath * 7 * np.clip(1 - (self.y - 1150) / 500, 0, 1)
        x = x + (self.x - nx) * 0.006 * breath * body
        y = y - p["shrug"] * 34 * np.exp(-(((self.y - 960) / 210) ** 2)) * body
        return x, y

    # --- vẽ ---------------------------------------------------------------------------------
    def _draw_eyes(self, c: Any, p: dict[str, Any]) -> None:
        for eye, (_at, _size, lid) in zip(self.eyes, self.spec["eyes"], strict=True):
            left, dip, right = lid
            opened = max(0.0, p["eye"])
            if p["lid"] == "happy" or opened < 0.16:
                path, level = skia.Path(), (left[1] + right[1]) / 2
                path.moveTo(*left)
                path.quadTo(dip[0], level + (-46 if p["lid"] == "happy" else 30), *right)
                c.drawPath(path, _pen(11))
                continue
            (mx, my), (w, h), (ax, ay) = eye["middle"], eye["size"], eye["at"]
            flip = -1 if eye.get("mirror") else 1
            c.save()
            c.translate(ax + p["gx"] * 9, ay + h * 0.22 + p["gy"] * 7)
            c.scale(flip * (1 + (max(1.0, opened) - 1) * 0.55), opened)
            c.translate(-mx, -(my + h * 0.22))
            level = my - h * 0.5 + h * 0.42 * p["flat"]
            heavy = p["flat"] > 0.12  # mi mắt sụp: ánh nhìn tỉnh queo
            if heavy:
                c.clipRect(skia.Rect.MakeLTRB(mx - w, level, mx + w, my + h))
            c.drawImage(eye["image"], *eye["corner"], _LINEAR)
            if heavy:
                path = skia.Path()
                path.moveTo(mx - w * 0.47, level + 9)
                path.quadTo(mx, level - 9, mx + w * 0.47, level + 9)
                c.drawPath(path, _pen(11))
            c.restore()

    def _draw_mouth(self, c: Any, p: dict[str, Any]) -> None:
        (ax, ay), opened, kind = self.mouth["at"], p["open"], p["mouth"]
        path = skia.Path()
        if kind == "line":
            path.moveTo(ax - 26, ay)
            path.quadTo(ax, ay - 4, ax + 26, ay)
            c.drawPath(path, _pen(7))
        elif kind == "wave":
            path.moveTo(ax - 46, ay + 4)
            for j in range(4):
                bump = -16 if j % 2 == 0 else 24
                path.quadTo(ax - 46 + 23 * j + 11.5, ay + bump, ax - 46 + 23 * (j + 1), ay + 4)
            c.drawPath(path, _pen(7))
        elif kind == "o":
            r = 20 + 26 * opened
            ring = skia.Rect.MakeLTRB(ax - r * 0.8, ay - r, ax + r * 0.8, ay + r)
            c.drawOval(ring, skia.Paint(Color=0xFFB8433F, AntiAlias=True))
            c.drawOval(ring, _pen(7))
        elif opened < 0.13:
            a, b, d = self.spec["line"]
            smile = p["smile"]
            path.moveTo(a[0] + (1 - smile) * 18, a[1] + 6)
            level = (a[1] + d[1]) / 2 + 4 + 44 * smile
            path.quadTo(b[0], level, d[0] - (1 - smile) * 18, d[1] + 6)
            c.drawPath(path, _pen(7))
        else:
            (mx, my), (_w, h), size = self.mouth["middle"], self.mouth["size"], self.mouth["scale"]
            c.save()
            c.translate(ax, ay - h * size * 0.5 + 8 + 10 * (1 - opened))
            c.rotate(self.mouth["turn"])
            wide = 0.62 + 0.38 * p["wide"] + 0.1 * opened
            c.scale(size * wide, size * (0.22 + 0.86 * opened))
            c.translate(-mx, -(my - h * 0.5))
            c.drawImage(self.mouth["image"], *self.mouth["corner"], _LINEAR)
            c.restore()

    def _draw_blush(self, c: Any, strength: float) -> None:
        eyes = self.spec["eyes"]
        if strength < 0.02 or not eyes:
            return
        paint = skia.Paint(Color=0xFFFF7A7A, AntiAlias=True, Alphaf=min(1.0, 0.42 * strength))
        paint.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 14))
        for x, y in (
            (eyes[0][2][0][0] + 10, eyes[0][2][1][1] + 72),
            (eyes[1][2][2][0] - 10, eyes[1][2][1][1] + 66),
        ):
            c.drawOval(skia.Rect.MakeLTRB(x - 46, y - 20, x + 46, y + 20), paint)

    def draw(self, canvas: Any, p: dict[str, Any]) -> None:
        """Vẽ ở hệ trục của tranh gốc; người gọi tự đặt chỗ và tỉ lệ. `p` xem `acting.REST`."""
        flat = self.flat.getCanvas()
        flat.clear(0)
        flat.drawImage(self.base, 0, 0)
        self._draw_blush(flat, p["blush"])
        self._draw_eyes(flat, p)
        self._draw_mouth(flat, p)
        x, y = self._bend(p)
        points = [skia.Point(float(a), float(b)) for a, b in zip(x.ravel(), y.ravel(), strict=True)]
        mesh = skia.Vertices(
            skia.Vertices.kTriangles_VertexMode, points, self.points, None, self.index
        )
        paint = skia.Paint(AntiAlias=True)
        edge = skia.TileMode.kDecal
        paint.setShader(self.flat.makeImageSnapshot().makeShader(edge, edge, _LINEAR))
        canvas.drawVertices(mesh, paint, skia.BlendMode.kSrcOver)
        if self.hand is not None:
            i = int(np.argmin((self.x - 342) ** 2 + (self.y - 1140) ** 2))
            canvas.save()
            canvas.translate(
                x.ravel()[i] - self.x.ravel()[i] + 342, y.ravel()[i] - self.y.ravel()[i] + 1140
            )
            canvas.rotate(p["wave"])
            canvas.translate(-342, -1140)
            canvas.drawImage(self.hand, 0, 0, _LINEAR)
            canvas.restore()
