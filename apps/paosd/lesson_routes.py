"""Bài học kênh tự soạn hoặc sửa từ bài soạn sẵn (ADR-0071). Mỗi kênh một tệp riêng."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from agents.lesson import bank
from agents.lesson.agent import VOICES
from apps.paosd.channels import HOSTS
from apps.paosd.tenancy import brand_dir
from kernel import ids, scope
from providers.local_lesson.props import names

_FILE = "lessons.json"
_MAX = 300


class LessonBook:
    def __init__(self, data_dir: Path) -> None:
        self._data = data_dir

    def _path(self) -> Path:
        return brand_dir(self._data) / _FILE

    def own(self) -> list[dict[str, Any]]:
        scope.require("read")
        try:
            return list(json.loads(self._path().read_text(encoding="utf-8")))
        except FileNotFoundError:
            return []

    def save(self, lesson: dict[str, Any]) -> dict[str, Any]:
        """Ghi một bài. Bài chưa đạt vẫn lưu làm nháp; `bank.unused` không bao giờ chọn bài nháp."""
        scope.require("write")
        lesson = {**lesson, "id": str(lesson.get("id") or ids.new_id("les"))}
        found = [x for x in self.own() if x["id"] != lesson["id"]]
        if len(found) >= _MAX:
            raise ValueError(f"Mỗi kênh tối đa {_MAX} bài")
        self._write([*found, lesson])
        return lesson

    def drop(self, lesson_id: str) -> None:
        """Bỏ bản của kênh. Bài soạn sẵn cùng mã thì trở lại như gốc."""
        scope.require("write")
        self._write([x for x in self.own() if x["id"] != lesson_id])

    def _write(self, lessons: list[dict[str, Any]]) -> None:
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_text(json.dumps(lessons, ensure_ascii=False, indent=1), encoding="utf-8")
        partial.replace(path)


def problems(lesson: dict[str, Any]) -> list[str]:
    try:
        found = bank.problems(lesson)
    except (KeyError, TypeError, AttributeError):
        return ["bài thiếu mục hoặc sai kiểu dữ liệu"]
    cast = lesson.get("cast") or {}
    found += [
        f"{k}: nhân vật này chưa có giọng" for k in ("you", "other") if cast.get(k) not in VOICES
    ]
    found += [f"không có món đồ {x}" for x in lesson.get("things") or [] if x not in names()]
    return found


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lesson: dict[str, Any] = Field(max_length=40)


def register_lesson_routes(app: FastAPI, book: LessonBook) -> None:
    @app.get("/v1/lessons")
    async def every() -> dict[str, Any]:
        mine = book.own()
        taken = {x["id"] for x in mine}
        rows = [(x, True) for x in mine] + [
            (x, False) for x in bank.lessons() if x["id"] not in taken
        ]
        return {
            "lessons": [{"lesson": x, "own": own, "problems": problems(x)} for x, own in rows],
            "cast": {k: HOSTS[k] for k in VOICES},
            "things": sorted(names()),
            "blank": bank.blank(""),
        }

    @app.post("/v1/lessons")
    async def save(body: Draft) -> dict[str, Any]:
        lesson = body.lesson
        if not re.search(r"\w", str(lesson.get("title") or "")):
            raise HTTPException(status_code=400, detail="Bài cần có tên")
        try:
            kept = book.save(lesson)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"lesson": kept, "problems": problems(kept)}

    @app.delete("/v1/lessons/{lesson_id}")
    async def drop(lesson_id: str) -> dict[str, str]:
        book.drop(lesson_id)
        return {"id": lesson_id}
