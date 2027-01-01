"""Dự án review (ADR-0049), đọc truyện (ADR-0050), hoạt hình (ADR-0053): một file JSON mỗi dự án
trong `<data_dir>/reviews/`, `<data_dir>/stories/`, `<data_dir>/toons/`.

Kịch bản và phân cảnh sống ở đây — nguồn duy nhất cho việc vẽ tranh và dựng video, nên đóng ứng
dụng giữa chừng vẫn mở lại làm tiếp được."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apps.paosd.tenancy import brand_dir
from apps.paosd.trash import Trash

_ID = re.compile(r"[a-z0-9-]{6,40}")
_MAX_BYTES = 4 * 1024 * 1024


class Scene(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = Field(pattern=r"^[a-z0-9]{1,12}$")
    narration: str = Field(max_length=2000)
    prompt: str = Field(default="", max_length=1200)
    image: str = Field(default="", max_length=200)
    seed: int = 1
    duration: float = Field(default=0, ge=0, le=120)


class ReviewProject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9-]{6,40}$")
    title: str = Field(default="", max_length=200)
    author: str = Field(default="", max_length=200)
    category: str = "novel"
    source_text: str = Field(default="", max_length=600_000)
    source_file: str = ""
    cover: str = ""
    settings: dict[str, Any] = Field(default_factory=dict)
    analysis: dict[str, Any] = Field(default_factory=dict)
    coverage: dict[str, Any] = Field(default_factory=dict)
    scenes: list[Scene] = Field(default_factory=list, max_length=24)
    jobs: dict[str, int] = Field(default_factory=dict)  # bước -> pid đang chạy
    export: dict[str, Any] = Field(default_factory=dict)
    updated: float = 0


class StoryScene(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = Field(pattern=r"^[a-z0-9]{1,12}$")
    text: str = Field(max_length=20_000)
    image: str = Field(default="", max_length=200)
    seed: int = 1


class StoryProject(BaseModel):
    """Một TẬP truyện: chữ nguyên văn, hồ sơ nhân vật và phân cảnh."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9-]{6,40}$")
    series: str = Field(default="", max_length=200)
    volume: int = Field(default=1, ge=0, le=100_000)
    volume_title: str = Field(default="", max_length=200)
    genre: str = Field(default="Huyền huyễn", max_length=80)
    text: str = Field(default="", max_length=600_000)
    settings: dict[str, Any] = Field(default_factory=dict)
    bible: dict[str, Any] = Field(default_factory=dict)
    scenes: list[StoryScene] = Field(default_factory=list, max_length=400)
    jobs: dict[str, int] = Field(default_factory=dict)
    export: dict[str, Any] = Field(default_factory=dict)
    updated: float = 0


class ToonProject(BaseModel):
    """Một video hoạt hình: nội dung gốc, kịch bản và đúng bản mà người dùng đã xác nhận."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9-]{6,40}$")
    title: str = Field(default="", max_length=200)
    text: str = Field(default="", max_length=60_000)
    settings: dict[str, Any] = Field(default_factory=dict)
    script: dict[str, Any] = Field(default_factory=dict)
    confirmed: dict[str, Any] = Field(default_factory=dict)
    jobs: dict[str, int] = Field(default_factory=dict)
    export: dict[str, Any] = Field(default_factory=dict)
    updated: float = 0


def _summary(data: dict[str, Any]) -> dict[str, Any]:
    out = {
        "id": data.get("id"),
        "title": data.get("title") or data.get("series") or "Chưa đặt tên",
        "updated": data.get("updated", 0),
        "scenes": len(data.get("scenes") or []),
        "done": bool(data.get("export")),
    }
    if "script" in data:
        out["form"] = (data.get("settings") or {}).get("form")
        made = data.get("export") or {}
        out["done"] = bool(made.get("video") or made.get("outputs"))
        out["jobs"] = data.get("jobs") or {}
        out["lines"] = len(data["script"].get("lines") or [])
    if "series" in data:
        out.update(volume=data.get("volume"), volume_title=data.get("volume_title", ""))
    return out


Runs = Callable[[str], Awaitable[list[str]]]  # xóa video dự án đã dựng, trả thứ phải giữ lại


async def _no_runs(_project_id: str) -> list[str]:
    return []


def register_review_routes(
    app: FastAPI, data_dir: Path, trash: Trash | None = None, runs: Runs = _no_runs
) -> None:
    trash = trash or Trash(None, data_dir)
    _register(app, data_dir, "reviews", "/v1/reviews", ReviewProject, trash, runs)
    _register(app, data_dir, "stories", "/v1/stories", StoryProject, trash, runs)
    _register(app, data_dir, "toons", "/v1/toons", ToonProject, trash, runs)


def _register(  # noqa: PLR0915, PLR0917 — mỗi route là một hàm con ngắn
    app: FastAPI,
    data_dir: Path,
    kind: str,
    url: str,
    schema: type[BaseModel],
    trash: Trash,
    runs: Runs,
) -> None:
    def folder() -> Path:
        return brand_dir(data_dir) / kind

    def _file(project_id: str) -> Path:
        if not _ID.fullmatch(project_id):
            raise HTTPException(status_code=400, detail="Mã dự án không hợp lệ")
        return folder() / f"{project_id}.json"

    def list_projects() -> list[dict[str, Any]]:
        found = []
        for path in folder().glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            found.append(_summary(data))
        return sorted(found, key=lambda x: -x["updated"])

    def read_project(project_id: str) -> dict[str, Any]:
        path = _file(project_id)
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Không có dự án này")
        return dict(json.loads(path.read_text(encoding="utf-8")))

    def save_project(project_id: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            project = schema.model_validate(body)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)[:600]) from exc
        path = _file(project_id)
        data = project.model_dump()
        if data["id"] != project_id:
            raise HTTPException(status_code=400, detail="Mã dự án không khớp")
        data["updated"] = time.time()
        text = json.dumps(data, ensure_ascii=False)
        if len(text.encode("utf-8")) > _MAX_BYTES:
            raise HTTPException(
                status_code=413, detail="Dự án quá lớn: chia truyện thành nhiều tập"
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_text(text, encoding="utf-8")
        partial.replace(path)
        return {"ok": True, "updated": data["updated"]}

    async def delete_project(project_id: str) -> dict[str, Any]:
        path = _file(project_id)
        kept: list[str] = []
        if path.is_file():
            title = _summary(read_project(project_id))["title"]
            kept = await runs(project_id)
            await trash.put("project", f"{kind}: {title}", [path])
        return {"ok": True, "kept": kept}

    app.get(url)(list_projects)
    app.get(url + "/{project_id}")(read_project)
    app.put(url + "/{project_id}")(save_project)
    app.delete(url + "/{project_id}")(delete_project)
