"""Dự án video review (ADR-0049): một file JSON mỗi dự án trong `<data_dir>/reviews/`.

Kịch bản và phân cảnh sống ở đây — nguồn duy nhất cho việc vẽ tranh và dựng video, nên đóng ứng
dụng giữa chừng vẫn mở lại làm tiếp được."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

_ID = re.compile(r"[a-z0-9-]{6,40}")
_MAX_BYTES = 2 * 1024 * 1024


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


def register_review_routes(app: FastAPI, data_dir: Path) -> None:
    root = data_dir / "reviews"

    def _file(review_id: str) -> Path:
        if not _ID.fullmatch(review_id):
            raise HTTPException(status_code=400, detail="Mã dự án không hợp lệ")
        return root / f"{review_id}.json"

    @app.get("/v1/reviews")
    async def list_reviews() -> list[dict[str, Any]]:
        found = []
        for path in root.glob("*.json") if root.is_dir() else []:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            found.append(
                {
                    "id": data.get("id"),
                    "title": data.get("title") or "Chưa đặt tên",
                    "updated": data.get("updated", 0),
                    "scenes": len(data.get("scenes") or []),
                    "done": bool(data.get("export")),
                }
            )
        return sorted(found, key=lambda x: -x["updated"])

    @app.get("/v1/reviews/{review_id}")
    async def read_review(review_id: str) -> dict[str, Any]:
        path = _file(review_id)
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Không có dự án này")
        return dict(json.loads(path.read_text(encoding="utf-8")))

    @app.put("/v1/reviews/{review_id}")
    async def save_review(review_id: str, body: ReviewProject) -> dict[str, Any]:
        path = _file(review_id)
        if body.id != review_id:
            raise HTTPException(status_code=400, detail="Mã dự án không khớp")
        body.updated = time.time()
        text = body.model_dump_json()
        if len(text.encode("utf-8")) > _MAX_BYTES:
            raise HTTPException(status_code=413, detail="Dự án quá lớn: rút bớt tư liệu dán vào")
        root.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_text(text, encoding="utf-8")
        partial.replace(path)
        return {"ok": True, "updated": body.updated}

    @app.delete("/v1/reviews/{review_id}")
    async def delete_review(review_id: str) -> dict[str, Any]:
        _file(review_id).unlink(missing_ok=True)
        return {"ok": True}
