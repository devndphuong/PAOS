"""Kho nhân vật 3D CC0 và tủ đồ: thân, tóc, màu, nếp nhăn, râu, kính ghép theo hồ sơ (ADR-0054).

Tải: `python -m providers.local_toon.cast3d`. Mỗi file tự ghi giấy phép bên trong; bộ cài đọc lại và
từ chối file không phải CC0."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from providers import media_common as mc
from providers.local_toon.looks import CLOTH, HAIR


class Extra(NamedTuple):
    file: str
    female: bool
    size: int
    hair: str  # màu tóc gốc
    styles: tuple[str, ...]  # kiểu tóc trong hồ sơ mà mẫu này có
    wear: tuple[str, ...]  # kiểu áo trong hồ sơ mà mẫu này có
    ages: tuple[str, ...]  # thân này hợp tuổi nào
    white: bool = False  # áo gốc màu trắng: nhuộm cả áo; ngược lại chỉ nhuộm mảng tối
    sleeves: bool = False  # áo dài tay


_HOME = "https://raw.githubusercontent.com/madjin/vrm-samples/master/vroid/beta/"
_GROWN = ("adult", "elder")
CAST = (  # thứ tự là thứ tự ưu tiên khi điểm bằng nhau
    Extra("HairSample_Female", True, 17518216, "black", ("twin", "ponytail"),
          ("dress", "aodai", "shirt", "suit", "hoodie", "tshirt"), _GROWN, True, True),
    Extra("Sendagaya_Shino", True, 15074328, "black", ("long",), ("uniform", "shirt", "tshirt"),
          ("teen",)),
    Extra("Sendagaya_Shibu", True, 17049284, "black", ("bob", "short"),
          ("uniform", "hoodie", "suit"), ("teen",)),
    Extra("Victoria_Rubin", True, 15479480, "blonde", ("curly",), ("dress",), ("teen", "adult"),
          sleeves=True),
    Extra("Vivi", True, 18089136, "brown", ("bun",), ("dress", "tshirt"), ("child",), sleeves=True),
    Extra("HairSample_Male", False, 18481892, "black", ("short", "side", "curly", "bald"),
          ("hoodie", "tshirt", "aodai", "dress"), ("child", "teen", "adult", "elder"), True, True),
    Extra("Sakurada_Fumiriya", False, 19342280, "blonde", ("spiky",), ("shirt", "suit", "uniform"),
          ("teen", "adult", "elder")),
)  # fmt: skip
_SPARE = ("chestnut", "brown", "black", "blonde", "red")


def _rgb(color: int, lift: float = 0.0) -> tuple[float, ...]:
    parts = [((color >> shift) & 255) / 255 for shift in (16, 8, 0)]
    return tuple(round(lift + (1 - lift) * x, 3) for x in parts)


def folder() -> Path:
    return mc.ai_dir() / "avatars" / "vrm"


def ready() -> bool:
    return all((folder() / f"{x.file}.vrm").is_file() for x in CAST)


def has_sleeves(file: str) -> bool:
    return any(x.file == file and x.sleeves for x in CAST)


def _body(person: dict[str, Any], used: list[str]) -> Extra:
    """Thân hợp tuổi trước, hợp kiểu áo sau, chưa ai mặc sau nữa."""

    def score(x: Extra) -> int:
        worn = person["look"].get("outfit") in x.wear
        return 20 * (person["age"] in x.ages) + 6 * worn - 4 * used.count(x.file)

    return max((x for x in CAST if x.female == (person["gender"] == "female")), key=score)


def _hair(person: dict[str, Any], used: list[str]) -> Extra:
    """Kiểu tóc theo hồ sơ; hai người không trùng kiểu khi kho còn kiểu khác."""
    style = person["look"]["hair"]

    def score(x: Extra) -> int:
        return 6 * (style in x.styles) - 5 * used.count(x.file)

    return max((x for x in CAST if x.female == (person["gender"] == "female")), key=score)


def choose(people: list[dict[str, Any]]) -> dict[str, tuple[str, dict[str, Any]]]:
    """Tên nhân vật -> (mẫu thân, cách hóa trang). Cùng hồ sơ thì luôn ra cùng một người."""
    bodies: list[str] = []
    wigs: list[str] = []
    dyes: list[str] = []
    out = {}
    for person in people:
        look, age = person["look"], person["age"]
        body = _body(person, bodies)
        wig = _hair(person, wigs)
        dye = look["hair_color"]
        if age == "elder" and dye not in ("gray", "white"):
            dye = "gray"
        if (wig.file, dye) in zip(wigs, dyes, strict=True):  # trùng cả kiểu lẫn màu tóc
            dye = next(c for c in _SPARE if (wig.file, c) not in zip(wigs, dyes, strict=True))
        bodies.append(body.file)
        wigs.append(wig.file)
        dyes.append(dye)
        paint: dict[str, Any] = {}
        if wig.file != body.file:
            paint["wig"] = wig.file
        if dye != wig.hair or wig.file != body.file:
            paint["hair"] = _rgb(HAIR[dye])
        color = CLOTH.get(look.get("outfit_color") or "", CLOTH["white"])
        if body.white:
            paint["cloth"] = _rgb(color, 0.12)
        elif age not in ("child", "teen") or bodies.count(body.file) > 1:
            paint["vest"] = _rgb(color)
        if body.wear[0] == "dress" and body.white:
            paint["hem"] = 1.95 if age == "elder" else 1.25
        beard = look.get("accessory") if look.get("accessory") in ("beard", "mustache") else ""
        if age == "elder" or beard:
            paint["face"] = (age == "elder", beard, _rgb(HAIR[dye]))
        if look.get("accessory") == "glasses":
            paint["glasses"] = True
        out[person["name"]] = (body.file, paint)
    return out


def install(log: Callable[[str], None]) -> None:
    from providers.local_toon.avatar import Model  # noqa: PLC0415
    from providers.local_tryon.install import fetch  # noqa: PLC0415

    folder().mkdir(parents=True, exist_ok=True)
    for extra in CAST:
        target = folder() / f"{extra.file}.vrm"
        if not target.is_file():
            fetch(f"{_HOME}{extra.file}.vrm", target, extra.size, None, log)
        if Model(target).vrm["meta"].get("licenseName") != "CC0":
            target.unlink()
            raise RuntimeError(f"{extra.file} không còn ghi giấy phép CC0, không dùng")
    log("✓ Nhân vật 3D sẵn sàng")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    os.environ.setdefault("PAOS_AI_DIR", str(mc.ai_dir()))
    install(lambda m: print(m, flush=True))  # noqa: T201
