"""API xem chi tiết / đổi tên / xóa (ADR-0041)."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from apps.paosd.process_admin import ProcessAdmin, ProcessBusy, ProcessMissing


class Rename(BaseModel):
    name: str = Field(min_length=1, max_length=120)


def register_process_routes(app: FastAPI, admin: ProcessAdmin) -> None:
    async def _run(work: Awaitable[dict[str, Any]]) -> dict[str, Any]:
        try:
            return await work
        except ProcessMissing as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ProcessBusy as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/v1/processes/{pid}/detail")
    async def detail(pid: int) -> dict[str, Any]:
        return await _run(admin.detail(pid))

    @app.patch("/v1/processes/{pid}")
    async def rename(pid: int, body: Rename) -> dict[str, Any]:
        return await _run(admin.rename(pid, body.name.strip()))

    @app.delete("/v1/processes/{pid}")
    async def delete(pid: int) -> dict[str, Any]:
        return await _run(admin.delete(pid))

    @app.delete("/v1/artifacts/{artifact_id}")
    async def delete_artifact(artifact_id: str) -> dict[str, Any]:
        return await _run(admin.delete_artifact(artifact_id))
