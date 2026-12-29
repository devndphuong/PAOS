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


class Extra(NamedTuple):
    file: str
    female: bool
    hair: str
    long: bool
    size: int
    young: bool = False


_HOME = "https://raw.githubusercontent.com/madjin/vrm-samples/master/vroid/beta/"
CAST = (  # thứ tự là thứ tự ưu tiên khi điểm bằng nhau
    Extra("Sendagaya_Shino", True, "black", True, 15074328),
    Extra("Vivi", True, "brown", False, 18089136, young=True),
    Extra("Victoria_Rubin", True, "blonde", True, 15479480),
    Extra("Sendagaya_Shibu", True, "black", False, 17049284),
    Extra("HairSample_Female", True, "black", True, 17518216),
    Extra("HairSample_Male", False, "black", False, 18481892),
    Extra("Sakurada_Fumiriya", False, "blonde", False, 19342280),
)
_TINT = {  # nhân với màu gốc khi hai người buộc phải chung một mẫu
    "brown": (1.5, 1.05, 0.8), "chestnut": (1.9, 1.05, 0.75), "gray": (2.6, 2.6, 2.7),
    "white": (3.4, 3.4, 3.5), "blonde": (1.1, 1.0, 0.8), "red": (2.2, 0.8, 0.7),
}  # fmt: skip
_CLOTH = ((0.72, 0.86, 1.05), (1.0, 0.8, 0.78), (0.78, 0.98, 0.8))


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
        if best.hair == "black" and look["hair_color"] in _TINT:
            paint["hair"] = _TINT[look["hair_color"]]
        if again:
            paint["cloth"] = _CLOTH[(again - 1) % len(_CLOTH)]
            paint.setdefault("hair", _TINT["brown"])
        if person["age"] == "elder" and best.hair == "black":
            paint["hair"] = _TINT["gray"]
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
