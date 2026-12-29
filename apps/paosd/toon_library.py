"""Thư viện của màn Hoạt hình (ADR-0054): nhân vật đã lưu, ảnh xem trước, hành động, tiến độ dựng.

Nhân vật là hồ sơ JSON trong `<data_dir>/toon-cast/`; mỗi ngoại hình chỉ vẽ ảnh một lần."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from agents.dialogue import writer
from agents.dialogue.actions import ACTS, PROPS
from agents.dialogue.director import CAMERAS
from providers import media_common as mc
from providers.local_toon import cast3d
from providers.local_toon.produce import progress

_ID = re.compile(r"[a-z0-9-]{6,40}")
_ROOT = Path(__file__).resolve().parents[2]
_FACE = "4"  # đổi khi cách hóa trang đổi để ảnh cũ không bị dùng lại
_drawing = asyncio.Lock()


class Looks(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hair: str = "short"
    hair_color: str = "black"
    outfit: str = "shirt"
    outfit_color: str = "blue"
    accessory: str = "none"


class Character(BaseModel):
    """Một nhân vật dùng lại được ở nhiều video: cùng hồ sơ luôn ra cùng một người."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9-]{6,40}$")
    name: str = Field(min_length=1, max_length=40)
    gender: str = Field(pattern="^(male|female)$")
    age: str = Field(pattern="^(child|teen|adult|elder)$")
    manner: str = "warm"
    role: str = Field(default="", max_length=80)
    look: Looks = Field(default_factory=Looks)
    voices: dict[str, str] = Field(default_factory=dict)  # ngôn ngữ -> mã giọng
    updated: float = 0


class Person(BaseModel):
    model_config = ConfigDict(extra="ignore")

    gender: str = Field(pattern="^(male|female)$")
    age: str = Field(pattern="^(child|teen|adult|elder)$")
    look: Looks = Field(default_factory=Looks)


def choices() -> dict[str, Any]:
    """Mọi lựa chọn mà bộ dựng thật sự vẽ và diễn được."""
    return {
        "acts": [
            {"id": k, "name": a.name, "group": a.group, "target": a.target, "prop": a.prop,
             "flat": a.flat}
            for k, a in ACTS.items()
        ],
        "props": [{"id": k, "name": v} for k, v in PROPS.items()],
        "cameras": list(CAMERAS),
        "emotions": list(writer.EMOTIONS),
        "gestures": list(writer.ACTIONS),
        "hair": list(writer.HAIR),
        "hair_colors": list(writer.HAIR_COLORS),
        "outfits": list(writer.OUTFITS),
        "colors": list(writer.COLORS),
        "accessories": list(writer.ACCESSORIES),
        "manners": list(writer.MANNERS),
    }  # fmt: skip


async def _portrait(data_dir: Path, person: Person) -> Path:
    face = {"name": "x", "manner": "warm", **person.model_dump()}
    key = hashlib.sha256(f"{_FACE}{json.dumps(face, sort_keys=True)}".encode()).hexdigest()[:20]
    folder = data_dir / "cache" / "toon" / "faces"
    target = folder / f"{key}.png"
    if target.is_file():
        return target
    if mc.stub_only() or not cast3d.ready():
        raise HTTPException(status_code=409, detail="Chưa tải nhân vật 3D")
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f"{key}.part.png"
    spec = folder / f"{key}.json"
    items = [{"person": face, "out": str(partial)}]
    spec.write_text(json.dumps({"items": items, "width": 320, "height": 380}), encoding="utf-8")
    cmd = [sys.executable, "-m", "providers.local_toon.portrait", str(spec)]
    async with _drawing:  # mỗi lúc một ảnh: card đồ họa còn phải dựng video
        code, err = await asyncio.to_thread(mc.run, cmd, cwd=_ROOT, timeout=120)
    spec.unlink(missing_ok=True)
    if code != 0 or not partial.is_file():
        raise HTTPException(status_code=502, detail=f"Chưa vẽ được nhân vật: {err[-200:]}")
    partial.replace(target)
    return target


def register_library_routes(app: FastAPI, data_dir: Path) -> None:
    folder = data_dir / "toon-cast"

    def _file(character_id: str) -> Path:
        if not _ID.fullmatch(character_id):
            raise HTTPException(status_code=400, detail="Mã nhân vật không hợp lệ")
        return folder / f"{character_id}.json"

    @app.get("/v1/toon/cast")
    def list_cast() -> list[dict[str, Any]]:
        found = []
        for path in folder.glob("*.json") if folder.is_dir() else []:
            try:
                found.append(dict(json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, ValueError):
                continue
        return sorted(found, key=lambda x: str(x.get("name", "")).lower())

    @app.put("/v1/toon/cast/{character_id}")
    def save_cast(character_id: str, body: Character) -> dict[str, Any]:
        if body.id != character_id:
            raise HTTPException(status_code=400, detail="Mã nhân vật không khớp")
        path = _file(character_id)
        folder.mkdir(parents=True, exist_ok=True)
        data = body.model_dump() | {"updated": time.time()}
        partial = path.with_suffix(".part")
        partial.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        partial.replace(path)
        return data

    @app.delete("/v1/toon/cast/{character_id}")
    def delete_cast(character_id: str) -> dict[str, bool]:
        _file(character_id).unlink(missing_ok=True)
        return {"ok": True}

    @app.post("/v1/toon/portrait")
    async def portrait(body: Person) -> FileResponse:
        return FileResponse(await _portrait(data_dir, body), media_type="image/png")

    @app.get("/v1/toon/progress/{process_id}")
    def making(process_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_]{6,60}", process_id):
            raise HTTPException(status_code=400, detail="Mã việc không hợp lệ")
        return progress(process_id)
