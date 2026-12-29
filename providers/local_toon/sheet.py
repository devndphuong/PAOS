# ruff: noqa: PLR2004
"""Tách bảng nhân vật vẽ sẵn thành các đầu cử động được (ADR-0056).

`python -m providers.local_toon.sheet anh.png`: từ một ảnh 10 nhân vật, mỗi người ra một hình đầu
đã gỡ mắt, mày, miệng, vài mảnh mắt, và `cast.json` ghi vị trí từng nét. Hình nằm ở thư mục AI trên
máy, không nằm trong kho mã: ảnh gốc là của người dùng."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, NamedTuple

import cv2
import numpy as np

from providers import media_common as mc

_ZOOM = 3  # phóng lớn để cận mặt vẫn nét
UNIT = 0.86  # một điểm ảnh của bảng gốc bằng bao nhiêu đơn vị nhân vật
_INK = (34, 27, 27)
Point = tuple[float, float]


class Eye(NamedTuple):
    at: Point
    size: Point  # nửa bề ngang, nửa bề cao của vùng mắt
    opened: bool = True  # trong ảnh gốc mắt đang mở


class Cut(NamedTuple):
    key: str
    box: tuple[int, int, int, int]
    chin: Point
    eyes: tuple[Eye, Eye]
    brows: tuple[tuple[Point, Point, Point], tuple[Point, Point, Point]]  # đuôi/đầu mày, đỉnh giữa
    mouth: tuple[float, float, float, float]  # tâm, nửa ngang, nửa cao vùng miệng
    jaw: tuple[Point, ...]  # đường viền hàm, từ tai trái sang tai phải
    below: tuple[Point, ...]  # khép vùng bỏ đi dưới hàm (cổ, áo, tay); rỗng nếu dùng `neck`
    skin: Point  # nơi lấy màu da
    hair_only_below: float = 9999.0  # dưới mức này chỉ giữ những gì mang màu tóc
    hidden_brow: bool = False  # mày nằm lẫn trong tóc: không gỡ, không vẽ lại
    neck: tuple[Point, ...] = ()  # tóc dài hai bên cổ: chỉ bỏ đúng vùng này
    hand: tuple[Point, ...] = ()  # bàn tay che tóc: sơn lại thành tóc
    scuff: tuple[Point, ...] = ()  # vết tay trên cằm: tô lại da
    lenses: tuple[tuple[Point, ...], ...] = ()  # gọng kính sát mắt: vẽ lại sau khi gỡ mắt


SHEET = (
    Cut("office_man", (15, 0, 300, 290), (163, 271),
        (Eye((128, 151), (26, 26)), Eye((204, 162), (23, 24))),
        (((107, 122), (130, 112), (157, 121)), ((194, 131), (212, 125), (231, 136))),
        (158, 222, 32, 22),
        ((99, 226), (109, 241), (127, 255), (148, 265), (163, 268), (176, 262), (193, 247),
         (210, 229), (221, 211)),
        ((240, 215), (300, 215), (300, 300), (15, 300), (15, 243), (70, 243)), (150, 195)),
    Cut("kind_woman", (300, 25, 625, 330), (471, 291),
        (Eye((430, 186), (32, 28)), Eye((507, 184), (30, 28))),
        (((402, 150), (424, 140), (446, 147)), ((489, 143), (504, 137), (524, 143))),
        (472, 249, 28, 20),
        ((404, 243), (425, 267), (448, 283), (471, 291), (494, 282), (512, 268), (522, 259)),
        (), (470, 215), 296,
        neck=((441, 278), (455, 287), (471, 292), (487, 287), (500, 277), (500, 340), (441, 340)),
        hand=((350, 296), (362, 276), (385, 266), (412, 270), (430, 288), (441, 298), (441, 314),
              (426, 322), (410, 317), (394, 326), (376, 319), (358, 326))),
    Cut("blond_man", (640, 0, 890, 275), (771, 262),
        (Eye((730, 148), (24, 25)), Eye((802, 141), (24, 24))),
        (((701, 128), (722, 114), (743, 119)), ((777, 117), (798, 107), (826, 119))),
        (772, 213, 31, 20),
        ((702, 196), (714, 220), (731, 239), (752, 254), (771, 260), (790, 255), (812, 237),
         (826, 218), (833, 197)),
        ((890, 200), (890, 280), (640, 280), (640, 206)), (765, 185)),
    Cut("bright_woman", (921, 25, 1240, 412), (1099, 278),
        (Eye((1069, 171), (27, 24)), Eye((1147, 187), (20, 13), False)),
        (((1050, 146), (1080, 136), (1104, 144)), ((1138, 151), (1153, 146), (1169, 158))),
        (1102, 236, 26, 19),
        ((1044, 238), (1058, 252), (1078, 266), (1099, 275), (1117, 264), (1137, 246),
         (1155, 222), (1163, 195)),
        (), (1105, 205), 268,
        neck=((1043, 247), (1060, 262), (1080, 273), (1097, 278), (1101, 285), (1101, 310),
              (1125, 322), (1131, 345), (1058, 345), (1044, 322), (1040, 296))),
    Cut("grandfather", (1270, 15, 1512, 280), (1398, 271),
        (Eye((1354, 150), (25, 13), False), Eye((1433, 150), (25, 13), False)),
        (((1334, 128), (1356, 112), (1378, 120)), ((1412, 121), (1432, 113), (1455, 131))),
        (1393, 218, 37, 9),
        ((1319, 200), (1321, 215), (1330, 234), (1346, 253), (1370, 267), (1398, 271),
         (1425, 266), (1448, 250), (1462, 228), (1467, 205)),
        ((1512, 216), (1512, 290), (1270, 290), (1270, 212)), (1398, 175)),
    Cut("grandmother", (12, 512, 290, 785), (187, 769),
        (Eye((145, 666), (24, 14), False), Eye((224, 662), (20, 13), False)),
        (((122, 641), (145, 622), (166, 625)), ((205, 623), (222, 616), (240, 629))),
        (187, 726, 28, 18),
        ((102, 722), (118, 742), (140, 757), (165, 767), (188, 769), (205, 762), (225, 744),
         (243, 722), (251, 700)),
        ((290, 700), (290, 800), (60, 800), (112, 757), (116, 750)), (170, 690)),
    Cut("boy", (345, 540, 612, 810), (481, 798),
        (Eye((443, 700), (28, 28)), Eye((522, 704), (31, 28))),
        (((440, 657), (450, 651), (467, 653)), ((512, 658), (528, 652), (543, 656))),
        (483, 759, 32, 21),
        ((410, 745), (420, 762), (440, 780), (462, 793), (481, 798), (500, 793), (525, 780),
         (545, 762), (552, 742)),
        ((553, 760), (612, 766), (612, 820), (345, 820), (345, 730), (372, 733), (383, 750),
         (405, 757)), (500, 725)),
    Cut("girl", (596, 568, 948, 812), (771, 794),
        (Eye((735, 702), (24, 12), False), Eye((817, 710), (23, 13), False)),
        (((722, 665), (738, 659), (757, 663)), ((810, 664), (828, 662), (840, 670))),
        (772, 756, 29, 20),
        ((702, 735), (712, 758), (730, 778), (750, 789), (771, 794), (793, 787), (815, 773),
         (832, 752), (840, 735)),
        ((862, 760), (862, 815), (672, 815), (672, 790), (690, 760)), (775, 727), 9999, True),
    Cut("glasses_man", (950, 498, 1200, 775), (1079, 748),
        (Eye((1035, 657), (26, 18)), Eye((1111, 640), (26, 18))),
        (((1008, 627), (1030, 617), (1052, 624)), ((1079, 613), (1100, 602), (1130, 605))),
        (1090, 709, 28, 12),
        ((1018, 698), (1030, 716), (1045, 730), (1062, 743), (1079, 748), (1098, 741),
         (1120, 724), (1140, 702), (1150, 682)),
        ((1200, 684), (1200, 790), (950, 790), (950, 712)), (1060, 690),
        scuff=((1036, 722), (1060, 722), (1108, 722), (1098, 741), (1079, 748), (1062, 743)),
        lenses=(
            ((1003, 650), (1020, 641), (1052, 637), (1062, 644), (1062, 664), (1052, 677),
             (1022, 680), (1010, 670)),
            ((1081, 632), (1096, 624), (1130, 618), (1140, 624), (1139, 645), (1128, 657),
             (1092, 662), (1082, 652)),
        )),
    Cut("office_woman", (1278, 508, 1528, 770), (1361, 757),
        (Eye((1337, 655), (27, 24)), Eye((1409, 661), (26, 24))),
        (((1318, 618), (1335, 614), (1350, 622)), ((1386, 624), (1404, 619), (1432, 626))),
        (1370, 718, 25, 18),
        ((1311, 690), (1315, 710), (1330, 733), (1347, 750), (1361, 757), (1385, 751),
         (1408, 741), (1428, 727)),
        ((1431, 735), (1440, 731), (1450, 725), (1528, 725), (1528, 780), (1278, 780),
         (1278, 700)), (1375, 690)),
)  # fmt: skip


def folder() -> Path:
    return mc.ai_dir() / "avatars" / "drawn"


def _outside(image: Any, eyes: Any) -> Any:
    """Nền trắng nối liền với mép ảnh. `eyes`: vùng mắt, lòng trắng ở đó không phải nền."""
    h, w = image.shape[:2]
    near = np.min(image, axis=2) > 236
    label = cv2.connectedComponents(near.astype(np.uint8), connectivity=4)[1]
    edge = np.concatenate([label[0], label[-1], label[:, 0], label[:, -1]])
    out = np.isin(label, np.unique(edge[edge > 0])).astype(np.uint8)
    # nền lọt giữa các lọn tóc
    count, label, stats, _c = cv2.connectedComponentsWithStats((near & (out == 0)).astype(np.uint8))
    for i in range(1, count):
        x, y = stats[i, cv2.CC_STAT_LEFT], stats[i, cv2.CC_STAT_TOP]
        patch = image[label == i]
        flat = (
            np.median(patch) > 238
            and not eyes[label == i].any()
            and stats[i, cv2.CC_STAT_AREA] > 40
        )
        if flat and (x < w * 0.27 or x > w * 0.75 or y > h * 0.8):
            out[label == i] = 1
    return out


def _hairy(image: Any, skin: Any) -> Any:
    """Điểm mang màu tóc: tối, hoặc đậm màu hơn hẳn da."""
    lab = cv2.cvtColor(image, cv2.COLOR_RGB2LAB).astype(int)
    tone = cv2.cvtColor(np.uint8([[skin]]), cv2.COLOR_RGB2LAB).astype(int)[0, 0]
    blue = lab[..., 2] < 126
    warm = (lab[..., 2] > tone[2] + 5) & (lab[..., 1] < tone[1] + 22)
    dark = (lab[..., 0] < 105) & (lab[..., 2] > 128) & (lab[..., 1] < 146)
    seed = ((warm | dark) & ~blue).astype(np.uint8)
    seed = cv2.morphologyEx(seed, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return cv2.dilate(seed, np.ones((5, 5), np.uint8))


def _smooth(points: tuple[Point, ...], closed: bool = False) -> Any:
    """Đường cong mềm qua các điểm."""
    p = [points[-1], *points, points[0], points[1]] if closed else [points[0], *points, points[-1]]
    q, out = np.array(p, float), []
    for i in range(1, len(q) - 2):
        for t in np.linspace(0, 1, 12, endpoint=False):
            a, b, c, d = q[i - 1 : i + 3]
            out.append(
                0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2
                       + (3 * b - a - 3 * c + d) * t**3)
            )  # fmt: skip
    return np.array([*out, q[-2]])


def _blend(image: Any, area: Any, color: Any, soft: float) -> None:
    k = cv2.GaussianBlur(area.astype(np.float32), (0, 0), soft)[..., None]
    image[:] = (image * (1 - k) + np.array(color, np.float32) * k).astype(np.uint8)


def _level(cut: Cut) -> float:
    """Độ nghiêng của đầu trong ảnh gốc."""
    (ax, ay), (bx, by) = cut.eyes[0].at, cut.eyes[1].at
    return math.atan2(by - ay, bx - ax)


class _Frame:
    """Đổi điểm trên bảng gốc sang ảnh đã phóng, dựng thẳng, gốc ở cằm."""

    def __init__(self, cut: Cut) -> None:
        self.cut = cut
        x0, y0, x1, y1 = cut.box
        self.w, self.h = (x1 - x0 + 60) * _ZOOM, (y1 - y0 + 60) * _ZOOM
        self.pin = ((cut.chin[0] - x0 + 30) * _ZOOM, (cut.chin[1] - y0 + 30) * _ZOOM)
        self.turn = cv2.getRotationMatrix2D(self.pin, math.degrees(_level(cut)), 1.0)

    def raw(self, p: Point) -> Point:
        return (p[0] - self.cut.box[0] + 30) * _ZOOM, (p[1] - self.cut.box[1] + 30) * _ZOOM

    def pixels(self, points: Any) -> Any:
        return np.array([self.raw(p) for p in points]).round().astype(np.int32)

    def fill(self, points: Any) -> Any:
        mask = np.zeros((self.h, self.w), np.uint8)
        cv2.fillPoly(mask, [self.pixels(points)], 1)
        return mask

    def upright(self, p: Point) -> Point:
        x, y = self.turn @ np.array([*self.raw(p), 1.0])
        return float(x), float(y)

    def unit(self, p: Point) -> list[float]:
        x, y = self.upright(p)
        return [round((v - o) / _ZOOM * UNIT, 2) for v, o in zip((x, y), self.pin, strict=True)]


def _regrow(sharp: Any, alpha: Any, hand: tuple[Point, ...], at: _Frame) -> Any:
    """Sơn tóc lên chỗ bàn tay che, trả độ phủ mới."""
    hair = np.median(sharp[int(at.h * 0.3) : int(at.h * 0.36), at.w // 2 - 90 : at.w // 2 + 90],
                     axis=(0, 1))  # fmt: skip
    mask = at.fill(hand)
    _blend(sharp, mask, hair * 0.88, 2.0)
    left, right = hand[0], hand[4]
    for k in (0.15, 0.36, 0.55, 0.78):  # vài sợi tóc cho mảng sơn khỏi trơ
        x = left[0] + (right[0] - left[0]) * k
        lock = np.zeros((at.h, at.w), np.uint8)
        strand = _smooth(((x + 5, hand[2][1] + 2), (x + 1, right[1]), (x - 3, 316.0)))
        cv2.polylines(lock, [at.pixels(strand)], False, 1, int(1.6 * _ZOOM), cv2.LINE_AA)
        _blend(sharp, lock, hair * 0.45, 0.6)
    alpha = np.maximum(alpha, cv2.GaussianBlur(mask.astype(np.float32), (0, 0), 1.0))
    hem = np.zeros((at.h, at.w), np.uint8)  # viền đuôi tóc
    cv2.polylines(hem, [at.pixels(_smooth(hand[6:]))], False, 1, int(3 * _ZOOM))
    _blend(sharp, hem, _INK, 0.8)
    alpha = np.maximum(alpha, hem)
    return alpha


def _prepare(sheet: Any, cut: Cut, at: _Frame) -> tuple[Any, Any, Any]:
    x0, y0, x1, y1 = cut.box
    tile = cv2.copyMakeBorder(
        sheet[y0:y1, x0:x1], 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=(253, 253, 253)
    )
    sx, sy = int(cut.skin[0] - x0 + 30), int(cut.skin[1] - y0 + 30)
    skin = np.median(tile[sy - 4 : sy + 5, sx - 4 : sx + 5].reshape(-1, 3), axis=0)
    eyes = np.zeros(tile.shape[:2], np.uint8)
    for eye in cut.eyes:
        centre = (int(eye.at[0] - x0 + 30), int(eye.at[1] - y0 + 30))
        cv2.circle(eyes, centre, int(max(eye.size) + 6), 1, -1)
    gone = _outside(tile, eyes)
    level = int(cut.hair_only_below - y0 + 30)
    if level < tile.shape[0]:
        keep = _hairy(tile, skin)
        gone[level:][keep[level:] == 0] = 1
    big = cv2.resize(tile, (at.w, at.h), interpolation=cv2.INTER_LANCZOS4)
    big = cv2.bilateralFilter(big, 9, 28, 5)
    sharp = cv2.addWeighted(big, 1.7, cv2.GaussianBlur(big, (0, 0), 2.2), -0.7, 0)
    alpha = cv2.resize((1 - gone).astype(np.float32), (at.w, at.h), interpolation=cv2.INTER_CUBIC)
    alpha = cv2.GaussianBlur(alpha, (0, 0), 2.4)
    alpha = np.clip((alpha - 0.5) * 3.2 + 0.32, 0, 1)
    if cut.hand:
        alpha = _regrow(sharp, alpha, cut.hand, at)
    jaw = _smooth(cut.jaw)
    gone_too = at.fill(cut.neck or (*(tuple(p) for p in jaw), *cut.below))
    alpha *= 1 - cv2.GaussianBlur(gone_too.astype(np.float32), (0, 0), 1.0)
    count, label, stats, _c = cv2.connectedComponentsWithStats((alpha > 0.3).astype(np.uint8))
    large = [i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] > 0.03 * at.w * at.h]
    own = np.isin(label, large).astype(np.uint8)
    alpha *= cv2.dilate(own, np.ones((7, 7), np.uint8))  # bỏ vụn của người bên cạnh
    edge = np.zeros((at.h, at.w), np.uint8)
    cv2.polylines(edge, [at.pixels(jaw)], False, 255, int(3.1 * _ZOOM), cv2.LINE_AA)
    k = edge.astype(np.float32) / 255
    _blend(sharp, k, _INK, 0.6)
    return sharp, np.maximum(alpha, k), skin


def _oval(at: _Frame, centre: Point, size: Point, turn: float) -> Any:
    mask = np.zeros((at.h, at.w), np.uint8)
    x, y = at.raw(centre)
    axes = (int(size[0] * _ZOOM), int(size[1] * _ZOOM))
    cv2.ellipse(mask, (int(x), int(y)), axes, math.degrees(turn), 0, 360, 1, -1, cv2.LINE_AA)
    return mask


def _dust(art: Any, area: Any, skin: Any) -> None:
    """Vệt mi, mẩu mày còn sót quanh mắt: đốm nhỏ, sẫm hơn da và không dính vào tóc."""
    marks = (art.astype(int).sum(axis=2) < float(np.sum(skin)) - 85).astype(np.uint8)
    count, label, stats, _c = cv2.connectedComponentsWithStats(marks)
    for i in range(1, count):
        small = stats[i, cv2.CC_STAT_AREA] < 60 * _ZOOM * _ZOOM
        if small and area[label == i].mean() > 0.7:
            spot = cv2.dilate((label == i).astype(np.uint8), np.ones((9, 9), np.uint8))
            _blend(art, spot, skin, 1.2)


def _extract(sheet: Any, cut: Cut, out: Path) -> dict[str, Any]:
    at = _Frame(cut)
    art, alpha, skin = _prepare(sheet, cut, at)
    tilt = _level(cut)
    straight = lambda a: cv2.warpAffine(a, at.turn, (at.w, at.h), flags=cv2.INTER_CUBIC)  # noqa: E731
    eyes = []
    for i, eye in enumerate(cut.eyes):
        if eye.opened:  # giữ mắt vẽ tay làm một mảnh riêng, mép tan vào da
            soft = cv2.GaussianBlur(
                _oval(at, eye.at, (eye.size[0] - 1.5, eye.size[1] - 1.5), tilt).astype(np.float32),
                (0, 0), 3.0,
            )  # fmt: skip
            piece = straight(np.dstack([art, (soft * 255).astype(np.uint8)]))
            cx, cy = at.upright(eye.at)
            rx, ry = int((eye.size[0] + 3) * _ZOOM), int((eye.size[1] + 3) * _ZOOM)
            crop = piece[int(cy) - ry : int(cy) + ry, int(cx) - rx : int(cx) + rx]
            _save(out / f"{cut.key}-eye{i}.png", crop)
        eyes.append(
            {"at": at.unit(eye.at), "size": [round(v * UNIT, 2) for v in eye.size],
             "opened": eye.opened}
        )  # fmt: skip
    dense = cv2.dilate(  # mảng tóc dày: không được gỡ mắt lấn vào
        cv2.morphologyEx(
            (art.astype(int).sum(axis=2) < 420).astype(np.uint8), cv2.MORPH_OPEN,
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13 * _ZOOM, 13 * _ZOOM)),
        ),
        np.ones((3 * _ZOOM, 3 * _ZOOM), np.uint8),
    )  # fmt: skip
    for eye in cut.eyes:
        dense = dense * (1 - _oval(at, eye.at, (eye.size[0] * 0.8, eye.size[1] * 0.8), tilt))
        _blend(art, _oval(at, eye.at, eye.size, tilt) * (1 - dense), skin, 2.0)
        _dust(art, _oval(at, eye.at, (eye.size[0] * 1.4, eye.size[1] * 1.75), tilt), skin)
    mx, my, mw, mh = cut.mouth
    _blend(art, _oval(at, (mx, my), (mw * 1.12, mh * 1.2), tilt), skin, 2.4)
    for lens in cut.lenses:
        rim = np.zeros((at.h, at.w), np.uint8)
        cv2.polylines(rim, [at.pixels(_smooth(lens, True))], True, 1, int(2.6 * _ZOOM))
        _blend(art, rim, (38, 48, 58), 0.7)
    if cut.scuff:
        _blend(art, at.fill(cut.scuff), skin, 1.5)
        edge = np.zeros((at.h, at.w), np.uint8)
        cv2.polylines(edge, [at.pixels(_smooth(cut.jaw))], False, 1, int(3.1 * _ZOOM), cv2.LINE_AA)
        _blend(art, edge, _INK, 0.6)
    if not cut.hidden_brow:
        thick = cv2.morphologyEx(  # mảng tóc dày, trừ sợi mày mảnh
            (art.astype(int).sum(axis=2) < 420).astype(np.uint8), cv2.MORPH_OPEN,
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9 * _ZOOM, 9 * _ZOOM)),
        )  # fmt: skip
        thick = cv2.dilate(thick, np.ones((4 * _ZOOM, 4 * _ZOOM), np.uint8))
        for brow in cut.brows:
            mask = np.zeros((at.h, at.w), np.uint8)
            line = np.array([at.raw(p) for p in brow], np.int32)
            cv2.polylines(mask, [line], False, 1, 12 * _ZOOM, cv2.LINE_AA)
            _blend(art, mask * (1 - thick), skin, 1.2)
    whole = straight(np.dstack([art, (alpha * 255).astype(np.uint8)]))
    _save(out / f"{cut.key}.png", whole)
    return {
        "size": [round(at.w / _ZOOM * UNIT, 2), round(at.h / _ZOOM * UNIT, 2)],
        "pin": [round(v / _ZOOM * UNIT, 2) for v in at.pin],
        "eyes": eyes,
        "brows": [[at.unit(p) for p in b] for b in cut.brows],
        "show_brows": not cut.hidden_brow,
        "mouth": [*at.unit((mx, my)), round(mw * UNIT, 2), round(mh * UNIT, 2)],
        "skin": 0xFF000000 | sum(int(v) << b for v, b in zip(skin, (16, 8, 0), strict=True)),
    }


def _save(path: Path, image: Any) -> None:
    done, data = cv2.imencode(".png", cv2.cvtColor(image, cv2.COLOR_RGBA2BGRA))
    if not done:
        raise RuntimeError(f"Không ghi được {path.name}")
    path.write_bytes(data.tobytes())


def build(source: Path) -> Path:
    raw = np.frombuffer(source.read_bytes(), np.uint8)
    image = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if image is None or image.shape[:2] != (1024, 1536):
        raise ValueError("Cần ảnh bảng nhân vật 1536 x 1024")
    sheet = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    out = folder()
    out.mkdir(parents=True, exist_ok=True)
    cast = {cut.key: _extract(sheet, cut, out) for cut in SHEET}
    (out / "cast.json").write_text(json.dumps(cast, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))  # noqa: T201
