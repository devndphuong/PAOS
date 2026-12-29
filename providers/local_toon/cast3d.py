"""Kho nhân vật 3D CC0 và cách chọn người cho vai (ADR-0052).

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
    hair: str
    long: bool
    size: int
    young: bool = False
    white: bool = False  # áo quần gốc màu trắng
    sleeves: bool = False  # áo dài tay


_HOME = "https://raw.githubusercontent.com/madjin/vrm-samples/master/vroid/beta/"
CAST = (  # thứ tự là thứ tự ưu tiên khi điểm bằng nhau
    Extra("Sendagaya_Shino", True, "black", True, 15074328),
    Extra("Vivi", True, "brown", False, 18089136, young=True, sleeves=True),
    Extra("Victoria_Rubin", True, "blonde", True, 15479480, sleeves=True),
    Extra("Sendagaya_Shibu", True, "black", False, 17049284),
    Extra("HairSample_Female", True, "black", True, 17518216, white=True, sleeves=True),
    Extra("HairSample_Male", False, "black", False, 18481892, white=True, sleeves=True),
    Extra("Sakurada_Fumiriya", False, "blonde", False, 19342280),
)
_CLOTH = ((0.72, 0.86, 1.05), (1.0, 0.8, 0.78), (0.78, 0.98, 0.8))


def has_sleeves(file: str) -> bool:
    return any(x.file == file and x.sleeves for x in CAST)


def _rgb(color: int, lift: float = 0.0) -> tuple[float, ...]:
    parts = [((color >> shift) & 255) / 255 for shift in (16, 8, 0)]
    return tuple(round(lift + (1 - lift) * x, 3) for x in parts)


def folder() -> Path:
    return mc.ai_dir() / "avatars" / "vrm"


def ready() -> bool:
    return all((folder() / f"{x.file}.vrm").is_file() for x in CAST)


def choose(people: list[dict[str, Any]]) -> dict[str, tuple[str, dict[str, Any]]]:
    """Tên nhân vật -> (mẫu 3D, màu đổi thêm). Không ai trùng ai khi kho còn người."""
    used: dict[str, int] = {}
    out = {}
    for person in people:
        look = person["look"]
        female = person["gender"] == "female"
        long = look["hair"] in ("long", "ponytail", "twin")
        young = person["age"] in ("child", "teen")

        def score(
            x: Extra, look: dict[str, Any] = look, long: bool = long, young: bool = young
        ) -> int:
            fit = 3 * (x.hair == look["hair_color"]) + (x.long == long)
            return fit - 10 * used.get(x.file, 0) - 20 * (x.young and not young) + 2 * x.young

        best = max((x for x in CAST if x.female == female), key=score)
        paint: dict[str, Any] = {}
        again = used.get(best.file, 0)
        dye = look["hair_color"]
        if person["age"] == "elder" and dye not in ("gray", "white"):
            dye = "gray"
        if again and dye == best.hair:
            dye = "chestnut"
        if dye != best.hair:
            paint["hair"] = _rgb(HAIR[dye])
        if best.white and not again:  # áo trắng của mẫu nhuộm được đúng màu áo của vai
            paint["cloth"] = _rgb(CLOTH.get(look.get("outfit_color") or "", CLOTH["white"]), 0.12)
        elif again:
            paint["cloth"] = _CLOTH[(again - 1) % len(_CLOTH)]
        used[best.file] = again + 1
        out[person["name"]] = (best.file, paint)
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
