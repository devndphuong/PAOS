"""Thư viện của màn Hoạt hình (ADR-0054): nhân vật đã lưu, ảnh xem trước, hành động, tiến độ dựng.

Nhân vật là hồ sơ JSON trong `<data_dir>/toon-cast/`; mỗi ngoại hình chỉ vẽ ảnh một lần."""

from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from agents.dialogue import bilingual, native, things, writer
from agents.dialogue.actions import ACTS, PROPS
from agents.dialogue.director import CAMERAS
from apps.paosd.tenancy import brand_dir
from apps.paosd.trash import Trash
from providers import media_common as mc
from providers.local_toon import cast3d, drawn, things2d
from providers.local_toon.produce import progress

_ID = re.compile(r"[a-z0-9-]{6,40}")
_ROOT = Path(__file__).resolve().parents[2]
_FACE = "6"  # đổi khi cách hóa trang đổi để ảnh cũ không bị dùng lại
_drawing = asyncio.Lock()


class Looks(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hair: str = "short"
    hair_color: str = "black"
    outfit: str = "shirt"
    outfit_color: str = "blue"
    accessory: str = "none"
    model: str = ""  # nhân vật vẽ sẵn, dùng ở phong cách "drawn"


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


class Line(BaseModel):
    model_config = ConfigDict(extra="ignore")

    speaker: str
    original: str


class Spoken(BaseModel):
    lines: list[Line] = Field(max_length=200)


class Bilingual(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=60_000)
    translation: str = Field(default="", max_length=60_000)
    language: str = Field(pattern="^(en|ja|ko|zh)$")


class Names(BaseModel):
    model_config = ConfigDict(extra="forbid")

    names: list[str] = Field(max_length=20)
    language: str


class Player(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    gender: str = Field(pattern="^(male|female)$")
    age: str = Field(pattern="^(child|teen|adult|elder)$")
    look: Looks = Field(default_factory=Looks)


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
        "things": [{"id": k, "name": t.words[0]} for k, t in things.THINGS.items()],
        "emotions": list(writer.EMOTIONS),
        "gestures": list(writer.ACTIONS),
        "hair": list(writer.HAIR),
        "hair_colors": list(writer.HAIR_COLORS),
        "outfits": list(writer.OUTFITS),
        "colors": list(writer.COLORS),
        "accessories": list(writer.ACCESSORIES),
        "manners": list(writer.MANNERS),
        "models": [
            {"id": k, "name": m.name, "gender": "female" if m.female else "male", "age": m.ages[0]}
            for k, m in drawn.MODELS.items()
        ]
        if drawn.ready()
        else [],
    }  # fmt: skip


@functools.lru_cache(maxsize=128)
def _thing_picture(key: str) -> bytes:
    return things2d.picture(key)


@functools.lru_cache(maxsize=32)
def _model_picture(keys: tuple[str, ...], width: int, height: int) -> bytes:
    return drawn.snapshot(keys, width, height)


async def _portrait(data_dir: Path, person: Person) -> Path:
    face = {"name": "x", "manner": "warm", **person.model_dump()}
    key = hashlib.sha256(f"{_FACE}{json.dumps(face, sort_keys=True)}".encode()).hexdigest()[:20]
    folder = data_dir / "cache" / "toon" / "faces"
    target = folder / f"{key}.png"
    if target.is_file():
        return target
    if person.look.model in drawn.MODELS and drawn.ready():
        folder.mkdir(parents=True, exist_ok=True)
        target.write_bytes(await asyncio.to_thread(drawn.snapshot, (person.look.model,)))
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


def _register_pictures(app: FastAPI) -> None:
    """Hình nhân vật vẽ sẵn, hình đồ vật, và việc tra tên, tra vật trong lời thoại."""

    @app.get("/v1/toon/models/{key}.png")
    async def model(key: str) -> Response:
        if not drawn.ready() or (key != "group" and key not in drawn.MODELS):
            raise HTTPException(status_code=404, detail="Chưa có nhân vật này")
        group = key == "group"
        keys = ("office_man", "kind_woman", "girl") if group else (key,)
        size = (640, 360) if group else (260, 300)
        data = await asyncio.to_thread(_model_picture, keys, *size)
        return Response(data, media_type="image/png")

    @app.get("/v1/toon/things/{key}.png")
    async def thing(key: str) -> Response:
        if key not in things2d.KEYS:
            raise HTTPException(status_code=404, detail="Chưa có hình của vật này")
        data = await asyncio.to_thread(_thing_picture, key)
        return Response(data, media_type="image/png")

    @app.post("/v1/toon/bilingual")
    def check_translation(body: Bilingual) -> dict[str, Any]:
        """Trong nội dung đã có bản dịch chưa, ghép được bao nhiêu lời, thiếu lời nào."""
        return bilingual.pair(body.text, body.language, body.translation)

    @app.post("/v1/toon/names")
    def names(body: Names) -> dict[str, str]:
        """Cách viết tên nhân vật bằng chữ của ngôn ngữ video."""
        return native.table(body.names, body.language)[0]

    @app.post("/v1/toon/models/cast")
    def cast(people: list[Player]) -> dict[str, str]:
        """Ai đóng vai nào: giữ người đã chọn, còn lại chọn mẫu giống hồ sơ nhất."""
        if not drawn.ready():
            raise HTTPException(status_code=409, detail="Chưa có bảng nhân vật vẽ sẵn")
        return drawn.assign([p.model_dump() for p in people])

    @app.post("/v1/toon/things/find")
    def find_things(body: Spoken) -> list[dict[str, Any] | None]:
        """Vật được nhắc tới ở từng lời, cho kịch bản viết từ trước khi có tính năng này."""
        rows: list[dict[str, Any]] = [x.model_dump() for x in body.lines]
        things.fill(rows)
        return [x["thing"] for x in rows]


def register_library_routes(app: FastAPI, data_dir: Path, trash: Trash | None = None) -> None:
    trash = trash or Trash(None, data_dir)
    _register_pictures(app)

    def folder() -> Path:
        return brand_dir(data_dir) / "toon-cast"

    def _file(character_id: str) -> Path:
        if not _ID.fullmatch(character_id):
            raise HTTPException(status_code=400, detail="Mã nhân vật không hợp lệ")
        return folder() / f"{character_id}.json"

    @app.get("/v1/toon/cast")
    def list_cast() -> list[dict[str, Any]]:
        found = []
        for path in folder().glob("*.json") if folder().is_dir() else []:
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
        folder().mkdir(parents=True, exist_ok=True)
        data = body.model_dump() | {"updated": time.time()}
        partial = path.with_suffix(".part")
        partial.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        partial.replace(path)
        return data

    @app.delete("/v1/toon/cast/{character_id}")
    async def delete_cast(character_id: str) -> dict[str, bool]:
        path = _file(character_id)
        if path.is_file():
            await trash.put("character", character_id, [path])
        return {"ok": True}

    @app.post("/v1/toon/portrait")
    async def portrait(body: Person) -> FileResponse:
        return FileResponse(await _portrait(data_dir, body), media_type="image/png")

    @app.get("/v1/toon/progress/{process_id}")
    def making(process_id: str) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_]{6,60}", process_id):
            raise HTTPException(status_code=400, detail="Mã việc không hợp lệ")
        return progress(process_id)
