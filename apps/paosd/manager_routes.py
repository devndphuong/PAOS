"""API của AI Manager (ADR-0068)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from apps.paosd.ai_manager import AiManager
from kernel.errors import PaosError


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request: str = Field(min_length=2, max_length=2000)
    engine: Literal["", "chatgpt"] = ""
    photos: list[str] = Field(default_factory=list, max_length=30)


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "retry", "drop"]
    checked: list[str] = Field(default_factory=list, max_length=60)


class CampaignState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["ACTIVE", "PAUSED", "DONE"]


def register_manager_routes(app: FastAPI, manager: AiManager) -> None:
    @app.get("/v1/manager")
    async def messages() -> list[dict[str, Any]]:
        return await manager.messages()

    @app.post("/v1/manager")
    async def ask(body: Request) -> dict[str, Any]:
        try:
            return await manager.ask(body.request.strip(), engine=body.engine, photos=body.photos)
        except PaosError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc

    @app.get("/v1/manager/report")
    async def report() -> dict[str, str]:
        return {"report": await manager.report()}

    @app.post("/v1/contents/{content_id}/decide")
    async def decide(content_id: str, body: Action) -> dict[str, Any]:
        try:
            return await manager.decide(content_id, body.action, body.checked)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/v1/campaigns/{campaign_id}/state")
    async def campaign_state(campaign_id: str, body: CampaignState) -> dict[str, Any]:
        return await manager.set_campaign(campaign_id, body.state)
