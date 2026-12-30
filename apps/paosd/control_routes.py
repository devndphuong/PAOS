"""API duyệt việc, khám sức khỏe, tự bật cùng Windows (ADR-0065, ADR-0066)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from apps.paosd import autostart
from apps.paosd.runner import Runner


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: bool
    note: str = Field(default="", max_length=1000)


class Switch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool


def register_control_routes(
    app: FastAPI, runner: Runner, examine: Callable[[], Awaitable[dict[str, Any]]]
) -> None:
    @app.get("/v1/approvals")
    async def approvals() -> list[dict[str, Any]]:
        return await runner.approvals.pending()

    @app.post("/v1/approvals/{approval_id}")
    async def decide(approval_id: str, body: Decision) -> dict[str, Any]:
        made = await runner.approvals.decide(approval_id, body.approved, body.note.strip())
        await runner.resume_decided()
        return vars(made)

    @app.get("/v1/checkup")
    async def checkup() -> dict[str, Any]:
        return await examine()

    @app.get("/v1/autostart")
    async def autostart_status() -> dict[str, Any]:
        return await asyncio.to_thread(autostart.status)

    @app.put("/v1/autostart")
    async def autostart_turn(body: Switch) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(autostart.turn, body.on)
        except OSError as exc:
            raise HTTPException(status_code=409, detail=f"Không đổi được: {exc}") from exc
