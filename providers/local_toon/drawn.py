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
from providers.local_toon.drawn_body import Body
from providers.local_toon.looks import CLOTH, LOOKS, Look, darker, lighter
from providers.local_toon.rig import _HEAD, _NECK, Rig, _curve, _oval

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
    # đọc hẳn vào bộ nhớ: mở thẳng từ đường dẫn thì Windows khóa tệp, không tách lại bảng được
    data = skia.Data.MakeWithCopy(Path(path).read_bytes())
    return skia.Image.MakeFromEncoded(data).withDefaultMipmaps()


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


class Drawn(Body):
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
        self.head = 1.42 if self.age == "child" else 1.18

    # --- áo ---------------------------------------------------------------------------------
    def _neckline(self, sh: float, wide: float, deep: float = 34) -> None:
        """Khoảng da ở cổ áo, có nét xương quai xanh."""
        shape = _curve(
            (-wide, sh - 26),
            (-wide * 0.92, sh + deep * 0.6, 0, sh + deep),
            (wide * 0.92, sh + deep * 0.6, wide, sh - 26),
        )
        self.fill(shape, self.skin, None)
        if deep > 30:
            for s in (-1, 1):
                self.stroke(
                    [(s * 9, sh + deep * 0.42), (s * 20, sh + deep * 0.3, s * 27, sh + 3)],
                    2.0,
                    darker(self.skin, 0.32),
                    0.7,
                )

    def _inside(self, sh: float, bottom: float, top: float, low: float) -> None:
        """Áo trong thấy qua áo khoác mở."""
        inner = _curve(
            (-top, sh - 24),
            (-low - 6, sh + 120, -low, bottom + 20),
            (low, bottom + 20),
            (low + 6, sh + 120, top, sh - 24),
        )
        self.cloth_fill(inner, self.model.inner)
        self.fold(
            [(low * 0.75, sh + 150), (low * 0.35, sh + 178, low * 0.5, sh + 214)],
            self.model.inner,
            2.2,
        )

    def _tie(self, sh: float, low: float) -> None:
        tie = self.model.tie
        blade = _curve(
            (-8, sh + 34),
            (8, sh + 34),
            (13, sh + 90, 19, low - 24),
            (0, low),
            (-19, low - 24),
            (-13, sh + 90, -8, sh + 34),
        )
        self.cloth_fill(blade, tie, line=False)
        if self.model.wear == "suit":  # sọc chéo như trong ảnh
            self.c.save()
            self.c.clipPath(blade, skia.ClipOp.kIntersect, True)
            for i in range(9):
                y = sh + 52 + 36 * i
                self.stroke([(-24, y + 15), (24, y - 13)], 5, lighter(tie, 0.42))
            self.c.restore()
        self.c.drawPath(blade, self._pen(self._ink(tie), 2.8))
        knot = _curve(
            (-14, sh + 10), (0, sh + 5, 14, sh + 10), (9, sh + 36), (0, sh + 40, -9, sh + 36)
        )
        self.cloth_fill(knot, tie)

    def _lapels(self, sh: float, meet: float, bottom: float) -> None:
        for s in (-1, 1):
            lapel = _curve(
                (s * 34, sh - 24),
                (s * 60, sh + 10, s * 70, sh + 52),
                (s * 50, sh + 62),
                (s * 62, sh + 82),
                (s * 44, sh + 150, 0, meet),
                (s * 22, sh + 96, s * 27, sh + 24),
            )
            self.cloth_fill(lapel, lighter(self.cloth, 0.05), s)
        self.stroke([(0, meet), (3, bottom + 20)], self.look.line * 0.85, self._ink(self.cloth))
        for y in (meet + 22, meet + 64):
            self.dot(11, y, 5.4, 5.4, darker(self.cloth, 0.5))
            self.dot(10, y - 1.4, 3, 2.6, lighter(self.cloth, 0.35))

    def _pocket(self, hip: float) -> None:
        w = self.width
        for s in (-1, 1):
            self.stroke(
                [(s * 40 * w, hip - 14), (s * 76 * w, hip - 20)], 2.8, self._ink(self.cloth)
            )
            self.fold([(s * 40 * w, hip - 6), (s * 75 * w, hip - 12)], self.cloth, 2.2)

    def _wear_suit(self, sh: float, hip: float, bottom: float) -> None:
        shirt = _curve((-44, sh - 24), (0, hip - 48), (44, sh - 24))
        self.cloth_fill(shirt, self.model.inner)
        self._tie(sh, hip - 30)
        self._lapels(sh, hip - 62, bottom)
        self._pocket(hip)

    def _wear_blazer(self, sh: float, hip: float, bottom: float) -> None:
        self.cloth_fill(_curve((-42, sh - 24), (0, hip - 36), (42, sh - 24)), self.model.inner)
        self._neckline(sh, 33, 44)
        self._lapels(sh, hip - 58, bottom)
        self._pocket(hip)

    def _wear_cardigan(self, sh: float, hip: float, bottom: float) -> None:
        self._inside(sh, bottom, 38, 30)
        self._neckline(sh, 36, 42)
        for s in (-1, 1):  # nẹp áo và cúc
            edge = [(s * 40, sh - 26), (s * 45, sh + 110, s * 38, bottom + 20)]
            self.stroke(edge, 17, self._ink(self.cloth))
            self.stroke(edge, 17 - 2 * self.look.line * 0.8, lighter(self.cloth, 0.1))
        for i in range(4):
            self.dot(-43 + i * 0.8, sh + 120 + 58 * i, 4.6, 4.6, darker(self.cloth, 0.4))
        w = self.width
        for s in (-1, 1):
            pocket = [(s * 56 * w, hip - 26), (s * 58 * w, hip + 34), (s * 88 * w, hip + 30)]
            self.fold(pocket, self.cloth, 2.4)  # type: ignore[arg-type]
            self.fold([(s * 55 * w, hip - 26), (s * 84 * w, hip - 28)], self.cloth, 3)

    def _wear_open_hoodie(self, sh: float, hip: float, bottom: float) -> None:
        self._inside(sh, bottom, 42, 38)
        self._neckline(sh, 38, 40)
        w = self.width
        for s in (-1, 1):
            side = [(s * 46, sh - 10), (s * 50, sh + 120, s * 43, bottom + 20)]
            self.stroke(side, self.look.line, self._ink(self.cloth))
            self.stroke(
                [(s * 51, sh + 20), (s * 55, sh + 130, s * 49, bottom + 20)],
                2.6,
                lighter(self.cloth, 0.4),
                0.8,
            )
            self.stroke([(s * 62, sh + 40), (s * 68, sh + 100, s * 63, sh + 150)], 4.2, 0xFFECE9E2)
            self.stroke([(s * 63, sh + 146), (s * 62, sh + 158)], 6, darker(self.cloth, 0.45))
            self.fold(
                [(s * 60, hip - 2), (s * 70 * w, hip - 40, s * 84 * w, hip - 66)], self.cloth, 3
            )
        self._ribs(bottom)

    def _wear_hoodie(self, sh: float, hip: float, bottom: float) -> None:
        w, ink = self.width, self._ink(self.cloth)
        pouch = _curve(
            (-56 * w, bottom - 20),
            (-54 * w, hip - 30),
            (-34 * w, hip - 72),
            (34 * w, hip - 72),
            (54 * w, hip - 30),
            (56 * w, bottom - 20),
        )
        self.cloth_fill(pouch, lighter(self.cloth, 0.04), line=False)
        self.c.drawPath(pouch, self._pen(ink, 2.8))
        for s in (-1, 1):
            self.stroke([(s * 17, sh + 58), (s * 21, sh + 100, s * 18, sh + 128)], 4.4, 0xFFFFF3D2)
            self.stroke([(s * 18, sh + 124), (s * 17.5, sh + 134)], 6, darker(self.cloth, 0.4))
        self._ribs(bottom)

    def _ribs(self, bottom: float) -> None:
        """Bo gấu áo."""
        w = self.width
        self.stroke(
            [(-96 * w, bottom - 22), (0, bottom - 10, 96 * w, bottom - 22)],
            2.8,
            self._ink(self.cloth),
        )
        for i in range(-7, 8):
            x = i * 12 * w
            self.fold([(x, bottom - 15), (x * 1.01, bottom + 3)], self.cloth, 1.8)

    def _wear_sweater(self, sh: float, hip: float, bottom: float) -> None:
        self._neckline(sh, 45, 27)
        band = [(-49, sh - 24), (-40, sh + 33, 0, sh + 35), (40, sh + 33, 49, sh - 24)]
        self.stroke(band, 13, self._ink(self.cloth))
        self.stroke(band, 13 - 1.7 * self.look.line, lighter(self.cloth, 0.08))
        self.fold([(-30, hip - 96), (0, hip - 82, 34, hip - 92)], self.cloth)
        self._ribs(bottom)

    def _wear_shirt(self, sh: float, hip: float, bottom: float) -> None:
        w = self.width
        self.fold([(0, sh + 30), (0, bottom)], self.cloth, 2.4)
        for s in (-1, 1):
            self.fold(
                [(s * 60 * w, hip - 6), (s * 46 * w, hip - 40, s * 52 * w, hip - 74)], self.cloth
            )
        self.fold(
            [
                (38 * w, sh + 92),
                (72 * w, sh + 92),
                (70 * w, sh + 132),
                (54 * w, sh + 140),
                (39 * w, sh + 132),
                (38 * w, sh + 92),
            ],
            self.cloth,
            2.4,
        )
        self._tie(sh, hip - 34)
        belt = _curve(
            (-100 * w, hip - 8),
            (0, hip + 2, 100 * w, hip - 8),
            (100 * w, hip + 24),
            (-100 * w, hip + 24),
        )
        self.fill(belt, 0xFF3B2C28, None)
        self.fill(
            _curve((-12, hip - 4), (12, hip - 4), (12, hip + 18), (-12, hip + 18)), 0xFFC9B27A, None
        )

    def _wear_vest(self, sh: float, hip: float, bottom: float) -> None:
        shirt = self.model.inner
        self.cloth_fill(
            _curve((-48, sh - 24), (-20, sh + 80, 0, sh + 130), (20, sh + 80, 48, sh - 24)), shirt
        )
        self.fold([(0, sh + 20), (0, sh + 122)], shirt, 2.2)
        for y in (48, 86):
            self.dot(0, sh + y, 4, 4, darker(shirt, 0.35))
        edge = [(-52, sh - 24), (-24, sh + 86, 0, sh + 138), (24, sh + 86, 52, sh - 24)]
        self.stroke(edge, 13, self._ink(self.cloth))
        self.stroke(edge, 13 - 1.7 * self.look.line, lighter(self.cloth, 0.1))
        self.fold([(-40, hip - 90), (0, hip - 74, 42, hip - 88)], self.cloth)
        self._ribs(bottom)

    def _wear_pinafore(self, sh: float, hip: float, bottom: float) -> None:
        blouse = _curve(
            (-130, sh - 40),
            (-130, sh + 70),
            (-62, sh + 80),
            (0, sh + 72, 62, sh + 80),
            (130, sh + 70),
            (130, sh - 40),
        )
        self.cloth_fill(blouse, self.model.inner)
        for s in (-1, 1):  # quai yếm có cúc
            strap = _curve(
                (s * 48, sh - 30), (s * 76, sh - 30), (s * 66, sh + 98), (s * 42, sh + 98)
            )
            self.cloth_fill(strap, self.cloth)
            self.dot(s * 54, sh + 88, 5.4, 5.4, 0xFFF3D9A0)
        band = _curve(
            (-100, hip - 72),
            (0, hip - 60, 100, hip - 72),
            (100, hip - 50),
            (0, hip - 38, -100, hip - 50),
        )
        self.cloth_fill(band, darker(self.cloth, 0.1))
        for x in (-78, -46, -16, 16, 46, 78):  # nếp váy
            self.fold(
                [(x * 0.74, hip - 36), (x * 1.2, hip + 60, x * 1.62, bottom + 8)], self.cloth, 2.8
            )
        self.stroke(
            [(-140, bottom - 16), (0, bottom - 4, 140, bottom - 16)],
            2.6,
            lighter(self.cloth, 0.4),
            0.8,
        )

    def _collar(self, sh: float) -> None:
        """Cổ áo nằm trên cổ, vẽ sau thân."""
        wear = self.model.wear
        if wear in ("suit", "shirt", "vest"):
            color = self.cloth if wear == "shirt" else self.model.inner
            for s in (-1, 1):
                flap = _curve(
                    (s * 2, sh + 12),
                    (s * 16, sh + 34, s * 34, sh + 46),
                    (s * 48, sh + 24, s * 52, sh - 4),
                    (s * 44, sh - 24, s * 28, sh - 34),
                    (s * 22, sh - 8, s * 2, sh + 12),
                )
                self.cloth_fill(flap, color, s)
        elif wear == "pinafore":  # cổ sen và nơ
            for s in (-1, 1):
                flap = _curve(
                    (0, sh + 16),
                    (s * 18, sh + 50, s * 52, sh + 34),
                    (s * 70, sh + 10, s * 30, sh - 28),
                    (s * 20, sh - 4, 0, sh + 16),
                )
                self.cloth_fill(flap, self.model.inner, s)
            bow = 0xFF454A62
            for s in (-1, 1):
                tail = _curve(
                    (0, sh + 26),
                    (s * 22, sh + 50, s * 24, sh + 82),
                    (s * 14, sh + 76),
                    (s * 6, sh + 82),
                )
                self.cloth_fill(tail, bow, s)
                loop = _curve(
                    (0, sh + 24),
                    (s * 20, sh + 2, s * 38, sh + 8),
                    (s * 44, sh + 26, s * 36, sh + 42),
                    (s * 18, sh + 44, 0, sh + 24),
                )
                self.cloth_fill(loop, bow, s)
            self.fill(_oval(0, sh + 26, 8, 9), bow, None)
        elif wear in ("open_hoodie", "hoodie"):  # mũ trùm nằm quanh cổ
            low = 46 if wear == "hoodie" else 34
            for s in (-1, 1):
                hood = _curve(
                    (s * 3, sh + low),
                    (s * 40, sh + 44, s * 74, sh + 18),
                    (s * 104, sh - 14, s * 84, sh - 42),
                    (s * 62, sh - 60, s * 34, sh - 40),
                    (s * 40, sh, s * 3, sh + low),
                )
                self.cloth_fill(hood, lighter(self.cloth, 0.03), s)
                self.fold([(s * 30, sh + 22), (s * 62, sh + 10, s * 74, sh - 22)], self.cloth)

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
            bend = 9 * smile + 2.5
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
