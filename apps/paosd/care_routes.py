"""API cho lịch chạy, thùng rác và sao lưu (ADR-0061, ADR-0062)."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from apps.paosd.approvals import ApprovalClosed, ApprovalMissing
from apps.paosd.backup import BackupError, BackupStore
from apps.paosd.media_store import MediaError
from apps.paosd.records import RecordMissing, RecordRefused
from apps.paosd.scheduler import DEFAULT_GRACE_SEC, ScheduleError, ScheduleMissing, Scheduler
from apps.paosd.tenancy import BrandMissing, DirectoryError
from apps.paosd.trash import Trash, TrashError, TrashMissing
from apps.paosd.vault import VaultError
from kernel.errors import PaosError

_STATUS: dict[type[Exception], int] = {
    TrashMissing: 404,
    ScheduleMissing: 404,
    ApprovalMissing: 404,
    ApprovalClosed: 409,
    VaultError: 409,
    RecordMissing: 404,
    RecordRefused: 400,
    BrandMissing: 404,
    DirectoryError: 400,
    TrashError: 409,
    BackupError: 500,
    ScheduleError: 400,
    MediaError: 400,
}


class NewSchedule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    intent: str
    spec: dict[str, Any]
    workflow_ref: str | None = None
    priority: int = Field(default=5, ge=0, le=9)
    run_at: datetime | None = None
    cron: str | None = Field(default=None, max_length=100)
    timezone: str = Field(default="", max_length=60)
    grace_sec: int = Field(default=DEFAULT_GRACE_SEC, ge=60, le=30 * 86_400)


def register_errors(app: FastAPI) -> None:
    for kind, status in _STATUS.items():

        async def _handle(_request: Request, exc: Exception, code: int = status) -> JSONResponse:
            return JSONResponse({"detail": str(exc)}, status_code=code)

        app.add_exception_handler(kind, _handle)


def register_care_routes(
    app: FastAPI, scheduler: Scheduler, trash: Trash, backups: BackupStore
) -> None:
    register_errors(app)

    @app.get("/v1/schedules")
    async def list_schedules() -> list[dict[str, Any]]:
        return await scheduler.list()

    @app.post("/v1/schedules")
    async def add_schedule(body: NewSchedule) -> dict[str, Any]:
        try:
            return vars(await scheduler.add(**body.model_dump()))
        except PaosError as exc:
            raise ScheduleError(exc.message) from exc

    @app.post("/v1/schedules/{schedule_id}/pause")
    async def pause(schedule_id: str) -> dict[str, Any]:
        return vars(await scheduler.set_active(schedule_id, False))

    @app.post("/v1/schedules/{schedule_id}/resume")
    async def resume(schedule_id: str) -> dict[str, Any]:
        return vars(await scheduler.set_active(schedule_id, True))

    @app.post("/v1/schedules/{schedule_id}/cancel")
    async def cancel(schedule_id: str) -> dict[str, str]:
        await scheduler.cancel(schedule_id)
        return {"cancelled": schedule_id}

    @app.delete("/v1/schedules/{schedule_id}")
    async def remove(schedule_id: str) -> dict[str, str]:
        await scheduler.remove(schedule_id)
        return {"deleted": schedule_id}

    @app.get("/v1/trash")
    async def list_trash() -> list[dict[str, Any]]:
        return trash.list()

    @app.post("/v1/trash/{item_id}/restore")
    async def restore(item_id: str) -> dict[str, Any]:
        return await trash.restore(item_id)

    @app.get("/v1/backups")
    async def list_backups() -> list[dict[str, Any]]:
        return await asyncio.to_thread(backups.list)

    @app.post("/v1/backups")
    async def create_backup() -> dict[str, Any]:
        return await asyncio.to_thread(backups.create)
