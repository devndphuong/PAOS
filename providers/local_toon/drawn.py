# ruff: noqa: PLR2004
"""Nhân vật vẽ sẵn: đầu lấy từ bảng nhân vật của người dùng, thân vẽ cùng nét viền (ADR-0056).

Mắt, mày, miệng cử động trên hình gốc; thân có khớp như mọi nhân vật 2D khác nên đi, ngồi, cầm đồ,
vẫy tay được. Hình do `sheet.py` tách ra, nằm ở thư mục AI trên máy."""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any, NamedTuple

import skia

from providers.local_toon import acting, sheet
from providers.local_toon.acting import Pose
from providers.local_toon.looks import CLOTH, LOOKS, Look, darker, lighter
from providers.local_toon.rig import _HEAD, _HIP, _NECK, _SHOULDER, Rig, _curve

_CHIN = -(_NECK - 9)
_SOFT = skia.SamplingOptions(skia.CubicResampler.Mitchell())
_CLOSED_BY_NATURE = ("happy", "laugh", "loving", "neutral", "shy")
_CREAM, _WHITE = 0xFFF1E7D6, 0xFFF3F1F6


class Model(NamedTuple):
    """Một người trong bảng: hợp hồ sơ nào và mặc gì."""

    name: str
    female: bool
    ages: tuple[str, ...]
    hair: tuple[str, ...]
    wear: str  # kiểu áo
    main: int  # màu áo ngoài
    inner: int  # áo trong hoặc tay áo
    bottoms: int
    brow: int
    accessory: str = "none"
    outfits: tuple[str, ...] = ()  # kiểu áo trong hồ sơ gần với bộ này
    width: float = 1.0
    tie: int = 0


MODELS: dict[str, Model] = {
    "office_man": Model("Anh công sở", False, ("adult", "teen"), ("black", "brown"), "suit",
        0xFF2F3548, _WHITE, 0xFF2A2F40, 0xFF2B2325, outfits=("suit", "uniform"), width=1.16,
        tie=0xFF3568B0),
    "kind_woman": Model("Cô gái hiền", True, ("adult", "teen"), ("brown", "chestnut", "black"),
        "cardigan", 0xFFEF8C9E, 0xFFEFE8F2, 0xFF6B7690, 0xFF4A2E25, outfits=("tshirt", "dress")),
    "blond_man": Model("Chàng trai tóc vàng", False, ("teen", "adult"), ("blonde", "chestnut"),
        "open_hoodie", 0xFF4F7C68, _WHITE, 0xFF46506B, 0xFF7A4E22, outfits=("hoodie", "tshirt"),
        width=1.12),
    "bright_woman": Model("Cô gái tóc vàng", True, ("adult", "teen"), ("blonde", "red"), "sweater",
        0xFF4A80C4, 0, 0xFFE4D8C2, 0xFF6E4A2A, outfits=("shirt", "tshirt")),
    "grandfather": Model("Ông", False, ("elder",), ("gray", "white"), "vest", 0xFF5E4638, _CREAM,
        0xFF5B5550, 0xFF9A979C, "glasses", ("shirt",), 1.16),
    "grandmother": Model("Bà", True, ("elder",), ("gray", "white"), "cardigan", 0xFF9D84BE, _CREAM,
        0xFF6A5A78, 0xFF9A979C, outfits=("dress",), width=1.12),
    "boy": Model("Bé trai", False, ("child",), ("brown", "black"), "hoodie", 0xFFF2BB3D, 0,
        0xFF46608E, 0xFF33241F, outfits=("hoodie",), width=1.04),
    "girl": Model("Bé gái", True, ("child",), ("brown", "black"), "pinafore", 0xFFD04A4A, _WHITE,
        0, 0xFF33241F, outfits=("dress",)),
    "glasses_man": Model("Anh đeo kính", False, ("adult",), ("black", "brown"), "shirt",
        0xFFECEEF6, 0, 0xFF353A48, 0xFF2B2325, "glasses", ("shirt",), 1.14, 0xFF2D4F86),
    "office_woman": Model("Chị công sở", True, ("adult",), ("brown", "black", "chestnut"),
        "blazer", 0xFF363946, _CREAM, 0xFF2F323E, 0xFF4A2E25, outfits=("suit", "uniform", "shirt"),
        width=1.04),
}  # fmt: skip


@functools.lru_cache(maxsize=2)
def _read(path: str, _changed: int) -> dict[str, Any]:
    return dict(json.loads(Path(path).read_text(encoding="utf-8")))


def _marks() -> dict[str, Any]:
    """Vị trí nét mặt; bảng vừa tách lại thì đọc bản mới, không phải khởi động lại."""
    path = sheet.folder() / "cast.json"
    return _read(str(path), path.stat().st_mtime_ns) if path.is_file() else {}


def ready() -> bool:
    return set(MODELS) <= set(_marks())


@functools.lru_cache(maxsize=64)
def _load(path: str, _changed: int) -> Any:
    return skia.Image.open(path).withDefaultMipmaps()


def _picture(name: str) -> Any:
    return _load(str(sheet.folder() / f"{name}.png"), _version())


def _version() -> int:
    return (sheet.folder() / "cast.json").stat().st_mtime_ns


def choose(person: dict[str, Any], used: list[str]) -> str:
    """Người trong bảng giống hồ sơ nhất, chưa ai đóng thì hơn. `look.model` là người dùng chọn."""
    look = person["look"]
    if look.get("model") in MODELS:
        return str(look["model"])

    def score(key: str) -> int:
        m = MODELS[key]
        return (
            40 * (person["age"] in m.ages) + 30 * (m.female == (person["gender"] == "female"))
            - 12 * used.count(key) + 5 * (look.get("hair_color") in m.hair)
            + 4 * (look.get("accessory") == m.accessory) + 3 * (look.get("outfit") in m.outfits)
        )  # fmt: skip

    return max(MODELS, key=score)


def snapshot(keys: tuple[str, ...], width: int = 260, height: int = 300) -> bytes:
    """Ảnh bán thân PNG cho màn hình chọn; nhiều người thì đứng cạnh nhau."""
    surface = skia.Surface(width, height)
    c = surface.getCanvas()
    c.clear(0xFFEAF1F6)
    step = width / len(keys)
    for i, key in enumerate(keys):
        m = MODELS[key]
        look = {"hair": "short", "hair_color": "black", "outfit": "shirt", "outfit_color": "blue",
                "accessory": "none"}  # fmt: skip
        person = {"age": m.ages[0], "gender": "female" if m.female else "male", "look": look}
        rig = Drawn(person, i, LOOKS["drawn"], key)
        face = dict(zip(acting._KEYS, acting._FACE["happy"], strict=True))
        scale = min(height / 520, step / 330) / (rig.size * rig.head / 1.18)
        c.save()
        c.translate(step * (i + 0.5), height * 0.47 + rig.face_height * scale)
        c.scale(scale, scale)
        rig.draw(c, Pose(face=face, mouth=0.4, emotion="happy"), 0)
        c.restore()
    return bytes(surface.makeImageSnapshot().encodeToData())


def assign(people: list[dict[str, Any]]) -> dict[str, str]:
    """Tên -> mẫu. Người dùng đã chọn thì giữ; còn lại tránh trùng mặt khi còn mẫu hợp tuổi."""
    used = [str(p["look"]["model"]) for p in people if p["look"].get("model") in MODELS]
    out = {}
    for person in people:
        key = choose(person, used)
        if person["look"].get("model") != key:
            used.append(key)
        out[person["name"]] = key
    return out


def company(people: list[dict[str, Any]], look: Look) -> dict[str, Rig]:
    if not ready():  # chưa tách bảng nhân vật thì vẫn ra video, bằng nhân vật vẽ nét
        return {p["name"]: Rig(p, i, look) for i, p in enumerate(people)}
    parts = assign(people)
    keys = list(parts.values())
    return {
        p["name"]: Drawn(p, i, look, keys[i], again=keys[i] in keys[:i])
        for i, p in enumerate(people)
    }


class Drawn(Rig):
    def __init__(
        self, person: dict[str, Any], index: int, look: Look, key: str, again: bool = False
    ) -> None:
        super().__init__(person, index, look)
        m = MODELS[key]
        self.key, self.model, self.mark = key, m, _marks()[key]
        self.female = m.female
        self.age = person["age"] if person["age"] in m.ages else m.ages[0]
        self.skin = int(self.mark["skin"])
        # hai người dùng chung một mẫu thì khác màu áo
        self.cloth = CLOTH[person["look"]["outfit_color"]] if again else m.main
        self.sleeve = m.inner if m.wear in ("vest", "pinafore") else self.cloth
        self.bottoms = m.bottoms
        self.outfit = "dress" if m.wear == "pinafore" else "shirt"
        self.style, self.extra = "drawn", "none"
        self.width = m.width
        self.size = {"child": 0.7, "teen": 0.95, "adult": 1.0, "elder": 0.95}[self.age] * (
            0.96 if m.female else 1.0
        )
        self.drop = 32.0
        self.head = 1.42 if self.age == "child" else 1.18

    def limb(self, points: list[tuple[float, float]], width: float, color: int) -> None:
        """Khuỷu tay, đầu gối cong tròn thay vì gập góc."""
        if len(points) == 3:
            a, b, d = points
            start = (a[0] + (b[0] - a[0]) * 0.6, a[1] + (b[1] - a[1]) * 0.6)
            end = (b[0] + (d[0] - b[0]) * 0.4, b[1] + (d[1] - b[1]) * 0.4)
            bend = []
            for i in range(9):
                t = i / 8
                k = ((1 - t) ** 2, 2 * t * (1 - t), t * t)
                bend.append(
                    (k[0] * start[0] + k[1] * b[0] + k[2] * end[0],
                     k[0] * start[1] + k[1] * b[1] + k[2] * end[1])
                )  # fmt: skip
            points = [a, *bend, d]
        super().limb(points, width, color)

    def _arm(self, pose: Pose, goal: tuple[float, float], side: int, hand: str) -> None:
        if goal[1] < 500:  # buông tay sát người
            goal = (96 * self.width + 20, goal[1] - 12)
        elif 780 < goal[1] < 830:  # tay chống cằm, không che miệng
            goal = (goal[0] + 8, 752)
        super()._arm(pose, goal, side, hand)

    # --- thân -------------------------------------------------------------------------------
    def _torso(self, pose: Pose) -> None:
        w = self.width
        sh, hip = -(_SHOULDER + pose.breath * 3), -_HIP
        waist = (70 if self.female else 84) * w
        long = {"pinafore": 168, "cardigan": 74, "blazer": 52, "suit": 58}.get(self.model.wear, 26)
        flare = {"pinafore": 138, "cardigan": 96, "blazer": 92}.get(self.model.wear, 88) * w
        bottom = hip + long
        self._body = _curve(
            (-44, sh - 16),
            (-108 * w, sh - 6, -114 * w, sh + 50),
            (-100 * w, sh + 130, -waist, hip - 90, -waist, hip - 56),
            (-waist, hip, -flare, bottom),
            (0, bottom + 12, flare, bottom),
            (waist, hip, waist, hip - 56),
            (waist, hip - 90, 100 * w, sh + 130, 114 * w, sh + 50),
            (108 * w, sh - 6, 44, sh - 16),
        )
        self.fill(self._body, self.cloth, (-20, -6))
        neck = 40 if self.female or self.age == "child" else 50
        self.limb([(0, -_NECK - 20), (0, sh + 2)], neck, self.skin)
        self.dot(2, -_NECK + 14, neck * 0.56, 15, darker(self.skin, 0.2))  # bóng cằm trên cổ
        c = self.c
        c.save()
        c.clipPath(self._body, skia.ClipOp.kIntersect, True)
        getattr(self, f"_wear_{self.model.wear}")(sh, hip, bottom)
        c.restore()
        c.drawPath(self._body, self._pen(self._ink(self.cloth), self.look.line))
        self._collar(sh)

    def _open_front(self, sh: float, bottom: float, top: float, low: float) -> None:
        """Áo khoác mở, thấy áo trong."""
        inner = _curve((-top, sh - 24), (-low, bottom + 20), (low, bottom + 20), (top, sh - 24))
        self.fill(inner, self.model.inner, (-10, 0))
        self._neckline(sh, 34)

    def _neckline(self, sh: float, wide: float, deep: float = 34) -> None:
        self.fill(
            _curve((-wide, sh - 26), (-wide * 0.9, sh + deep * 0.5, 0, sh + deep),
                   (wide * 0.9, sh + deep * 0.5, wide, sh - 26)),
            self.skin, None,
        )  # fmt: skip

    def _tie(self, sh: float, hip: float) -> None:
        tie = self.model.tie
        blade = _curve((-9, sh + 30), (9, sh + 30), (19, hip - 50), (0, hip - 26), (-19, hip - 50))
        self.fill(blade, tie, None)
        if self.model.wear == "suit":  # sọc chéo như trong ảnh
            self.c.save()
            self.c.clipPath(blade, skia.ClipOp.kIntersect, True)
            for i in range(9):
                y = sh + 44 + 34 * i
                self.stroke([(-24, y + 16), (24, y - 14)], 7, lighter(tie, 0.35))
            self.c.restore()
            self.c.drawPath(blade, self._pen(self._ink(tie), 3.4))
        self.fill(_curve((-15, sh + 6), (15, sh + 6), (9, sh + 33), (-9, sh + 33)), tie, None)

    def _wear_suit(self, sh: float, hip: float, bottom: float) -> None:
        self.fill(_curve((-46, sh - 24), (0, hip - 52), (46, sh - 24)), self.model.inner, None)
        self._tie(sh, hip)
        self._lapels(sh, hip - 48, bottom)
        w = self.width
        self.stroke([(38 * w, hip - 18), (74 * w, hip - 22)], 3.4, self._ink(self.cloth))

    def _wear_blazer(self, sh: float, hip: float, bottom: float) -> None:
        self.fill(_curve((-44, sh - 24), (0, hip - 40), (44, sh - 24)), self.model.inner, None)
        self._neckline(sh, 32, 40)
        self._lapels(sh, hip - 40, bottom)

    def _lapels(self, sh: float, meet: float, bottom: float) -> None:
        for s in (-1, 1):
            self.fill(
                _curve((s * 38, sh - 24), (s * 72, sh + 52), (s * 54, sh + 66), (s * 62, sh + 84),
                       (0, meet), (s * 30, sh + 40)),
                lighter(self.cloth, 0.07), None,
            )  # fmt: skip
        self.stroke([(0, meet), (0, bottom + 20)], 3.6, self._ink(self.cloth))
        self.dot(9, meet + 26, 5, 5, lighter(self.cloth, 0.3))

    def _wear_cardigan(self, sh: float, hip: float, bottom: float) -> None:
        self._open_front(sh, bottom, 40, 36)
        for s in (-1, 1):  # nẹp áo
            edge = [(s * 40, sh - 24), (s * 36, bottom + 20)]
            self.stroke(edge, 15, self._ink(self.cloth))
            self.stroke(edge, 9, lighter(self.cloth, 0.12))
        del hip

    def _wear_open_hoodie(self, sh: float, hip: float, bottom: float) -> None:
        self._open_front(sh, bottom, 44, 46)
        for s in (-1, 1):
            self.stroke([(s * 45, sh + 40), (s * 46, bottom + 20)], 4.2, self._ink(self.cloth))
            self.stroke([(s * 58, sh + 44), (s * 60, sh + 148)], 4, darker(self.cloth, 0.4))
            self.stroke([(s * 62, hip - 14), (s * 96, hip - 74)], 3.4, self._ink(self.cloth))

    def _wear_hoodie(self, sh: float, hip: float, bottom: float) -> None:
        w, ink = self.width, self._ink(self.cloth)
        self.stroke([(-26, sh + 34), (0, sh + 74, 26, sh + 34)], 4, ink)
        pocket = [(-46 * w, bottom), (-44 * w, hip - 40), (-28 * w, hip - 74), (28 * w, hip - 74),
                  (44 * w, hip - 40), (46 * w, bottom)]  # fmt: skip
        self.stroke(pocket, 3.6, ink)

    def _wear_sweater(self, sh: float, hip: float, bottom: float) -> None:
        self._neckline(sh, 46, 26)
        self.stroke([(-52, sh - 22), (-40, sh + 34, 0, sh + 36), (40, sh + 34, 52, sh - 22)], 3.4,
                    self._ink(self.cloth))  # fmt: skip
        self.stroke([(-90 * self.width, hip + 6), (0, hip + 18, 90 * self.width, hip + 6)], 3.2,
                    self._ink(self.cloth))  # fmt: skip
        del bottom

    def _wear_shirt(self, sh: float, hip: float, bottom: float) -> None:
        self.stroke([(0, sh), (0, bottom + 20)], 3, darker(self.cloth, 0.25))
        self._tie(sh, hip)

    def _wear_vest(self, sh: float, hip: float, bottom: float) -> None:
        shirt = self.model.inner
        self.fill(_curve((-50, sh - 24), (0, sh + 128), (50, sh - 24)), shirt, None)
        self.stroke([(0, sh + 14), (0, sh + 122)], 3, darker(shirt, 0.3))
        for y in (44, 84):
            self.dot(0, sh + y, 4.4, 4.4, darker(shirt, 0.25))
        for shift in (0, 11):
            self.stroke([(-52 - shift, sh - 22), (0, sh + 130 + shift * 1.5),
                         (52 + shift, sh - 22)], 3.6, self._ink(self.cloth))  # fmt: skip
        self.stroke([(-96, hip + 8), (0, hip + 20, 96, hip + 8)], 3.2, self._ink(self.cloth))
        del bottom

    def _wear_pinafore(self, sh: float, hip: float, bottom: float) -> None:
        blouse = self.model.inner
        top = _curve((-130, sh - 40), (-130, sh + 60), (-64, sh + 84), (-46, sh + 74),
                     (46, sh + 74), (64, sh + 84), (130, sh + 60), (130, sh - 40))  # fmt: skip
        self.fill(top, blouse, None)
        ink = self._ink(self.cloth)
        for s in (-1, 1):  # quai yếm
            strap = _curve(
                (s * 46, sh - 30), (s * 78, sh - 30), (s * 70, sh + 96), (s * 44, sh + 96)
            )
            self.fill(strap, self.cloth, None)
        self.stroke([(-80, hip - 66), (0, hip - 54, 80, hip - 66)], 4, ink)
        for x in (-62, -22, 22, 62):  # nếp váy
            self.stroke([(x * 0.8, hip - 40), (x * 1.5, bottom + 10)], 3, darker(self.cloth, 0.3))

    def _collar(self, sh: float) -> None:
        """Cổ áo nằm trên cổ, vẽ sau thân."""
        wear = self.model.wear
        if wear in ("suit", "shirt", "vest", "pinafore"):
            color = self.cloth if wear == "shirt" else self.model.inner
            round_ = wear == "pinafore"
            for s in (-1, 1):
                flap = _curve((0, sh + 12), (s * 34, sh + 44), (s * 58, sh + 2), (s * 30, sh - 30))
                if round_:
                    flap = _curve(
                        (0, sh + 14), (s * 22, sh + 52, s * 58, sh + 30),
                        (s * 62, sh, s * 30, sh - 22),
                    )  # fmt: skip
                self.fill(flap, color, None)
            if round_:  # nơ
                bow = 0xFF4A4A5E
                for s in (-1, 1):
                    self.fill(_curve((0, sh + 24), (s * 34, sh + 6), (s * 38, sh + 42)), bow, None)
                    tail = _curve((0, sh + 26), (s * 24, sh + 74), (s * 8, sh + 72))
                    self.fill(tail, bow, None)
                self.dot(0, sh + 25, 8, 8, bow)
        elif wear in ("open_hoodie", "hoodie"):  # mũ trùm nằm quanh cổ
            for s in (-1, 1):
                hood = _curve(
                    (s * 12, sh + (40 if wear == "hoodie" else 30)),
                    (s * 74, sh + 26, s * 92, sh - 12),
                    (s * 84, sh - 50, s * 40, sh - 42),
                    (s * 40, sh - 6, s * 12, sh + (40 if wear == "hoodie" else 30)),
                )
                self.fill(hood, darker(self.cloth, 0.06), (-8, -6))

    # --- đầu --------------------------------------------------------------------------------
    def _hair_back(self, pose: Pose) -> None:
        return None  # tóc nằm liền trong hình đầu

    def _head(self, pose: Pose) -> None:
        c, mark = self.c, self.mark
        c.save()
        self._enter_head(pose)
        c.save()
        c.translate(0, _CHIN)
        (w, h), (px, py) = mark["size"], mark["pin"]
        c.drawImageRect(_picture(self.key), skia.Rect.MakeXYWH(-px, -py, w, h), _SOFT)
        # nét mặt trôi theo hướng quay, hình đầu đứng yên: đầu trông có khối
        dx, dy = pose.turn * 6.5, pose.nod * 5
        c.translate(dx, dy)
        for x, y in ((e["at"][0], e["at"][1]) for e in mark["eyes"]):
            out = 9 if x > 0 else -9
            self.dot(x + out, y + 31, 19, 9, 0xFFF0776C, 0.3 * pose.face["blush"])
        for i in (0, 1):
            self._drawn_eye(pose, i)
        self._drawn_brows(pose)
        self._drawn_mouth(pose)
        c.restore()
        self._tears(pose, -_HEAD - 6)
        if self.look.marks:
            self._marks(pose, -_HEAD - 14)
        c.restore()

    def _drawn_eye(self, pose: Pose, i: int) -> None:
        f, eye = pose.face, self.mark["eyes"][i]
        (x, y), (w, h) = eye["at"], eye["size"]
        ink = self.look.ink
        half = min(w, 20.0)
        resting = not self.mark["eyes"][0]["opened"]  # ông bà, bé gái trong ảnh cười híp mắt
        if f["shut"] > 0.5 or (resting and pose.emotion in _CLOSED_BY_NATURE):
            self.stroke([(x - half, y + 5), (x, y - 13, x + half, y + 5)], 6.2, ink)
            return
        if pose.lids < 0.25:
            self.stroke([(x - half, y + 3), (x, y + 13, x + half, y + 3)], 5.4, ink)
            return
        opened = (0.3 + 0.7 * pose.lids) * min(1.12, max(0.72, f["eye"]))
        gx = pose.gaze * 2.4
        if self.age == "elder":
            self._small_eye(x + gx, y, opened)
            return
        source, flip = self._borrow(i)
        lender = _marks()[source[0]]["eyes"][source[1]]
        lw, lh = (v + 3 * sheet.UNIT for v in lender["size"])
        c = self.c
        c.save()
        c.translate(x + gx, y + h * 0.3 if eye["opened"] else y - 2)
        c.scale(-1 if flip else 1, opened)
        c.translate(0, -h * 0.3 if eye["opened"] else 0)
        box = skia.Rect.MakeLTRB(-lw, -lh, lw, lh)
        c.drawImageRect(_picture(f"{source[0]}-eye{source[1]}"), box, _SOFT)
        c.restore()

    def _borrow(self, i: int) -> tuple[tuple[str, int], bool]:
        """(mảnh mắt dùng cho mắt thứ i, có lật không): mắt nhắm trong ảnh thì mượn mắt mở."""
        if self.mark["eyes"][i]["opened"]:
            return (self.key, i), False
        if self.mark["eyes"][1 - i]["opened"]:
            return (self.key, 1 - i), True
        return ("boy", i), False

    def _small_eye(self, x: float, y: float, opened: float) -> None:
        ink = self.look.ink
        self.dot(x, y + 1, 7.6, 10 * opened, ink)
        self.dot(x - 2.4, y - 3 * opened, 2.3, 2.6 * opened, 0xFFFFFFFF)
        lid = y - 11 * opened
        self.stroke([(x - 17, lid + 7), (x, lid - 6, x + 17, lid + 7)], 4.4, ink)

    def _drawn_brows(self, pose: Pose) -> None:
        if not self.mark["show_brows"]:
            return
        f, ink = pose.face, self.look.ink
        grey = self.age == "elder"
        width = 9.6 if grey else 5.2 if self.female or self.age == "child" else 6.4
        for i, points in enumerate(self.mark["brows"]):
            outer, middle, inner = points if i == 0 else points[::-1]
            lift = -9 * f["brow"] - (7 if pose.emotion == "thinking" and i == 1 else 0)
            a = (outer[0], outer[1] + lift + 4 * f["tilt"])
            b = (middle[0], middle[1] + lift - 3 * f["tilt"])
            d = (inner[0], inner[1] + lift - 11 * f["tilt"])
            top = (2 * b[0] - (a[0] + d[0]) / 2, 2 * b[1] - (a[1] + d[1]) / 2)
            self.stroke([a, (*top, *d)], width, ink if grey else self.model.brow)
            if grey:
                self.stroke([a, (*top, *d)], width - 5, self.model.brow)

    def _drawn_mouth(self, pose: Pose) -> None:
        f, ink = pose.face, self.look.ink
        x, y, w, _h = self.mark["mouth"]
        smile, opening = f["smile"], pose.mouth
        floor = {"surprised": 0.3, "laugh": 0.6, "cry": 0.3}.get(pose.emotion, 0.0)
        opening = max(opening, floor)
        half = min(w, 26.0) * (0.78 + 0.12 * max(0.0, smile) + 0.2 * pose.wide)
        if opening < 0.07:
            bend = 10 * smile
            self.stroke([(x - half, y - bend * 0.5), (x, y + bend, x + half, y - bend * 0.5)], 4,
                        ink)  # fmt: skip
            return
        half = max(9.0, half * (1 - 0.14 * opening))
        deep = 7 + 31 * opening * (1 - 0.18 * abs(pose.wide))
        corner = y - 9 - 4 * smile
        lip = corner + 5 * smile
        if smile < -0.2:  # mếu: khóe miệng trễ xuống, môi trên cong lên
            corner += 9
            lip = corner - 15
            deep *= 0.62
        shape = _curve(
            (x - half, corner), (x, lip + 3, x + half, corner),
            (x + half * 0.9, corner + deep * 1.12, x + half * 0.42, corner + deep * 1.25, x,
             corner + deep * 1.25),
            (x - half * 0.42, corner + deep * 1.25, x - half * 0.9, corner + deep * 1.12, x - half,
             corner),
        )  # fmt: skip
        c = self.c
        c.drawPath(shape, skia.Paint(Color=0xFF8A3A36, AntiAlias=True))
        c.save()
        c.clipPath(shape, skia.ClipOp.kIntersect, True)
        self.dot(x, corner + deep * 1.12, half * 0.82, deep * 0.62, 0xFFE98B7E)
        if opening > 0.16:
            low = lip + 9 + 4 * opening
            teeth = _curve(
                (x - half, corner - 4), (x, lip - 1, x + half, corner - 4),
                (x + half, corner + 3), (x, low, x - half, corner + 3),
            )  # fmt: skip
            c.drawPath(teeth, skia.Paint(Color=0xFFFDFBF7, AntiAlias=True))
        c.restore()
        c.drawPath(shape, self._pen(ink, 3.6))
