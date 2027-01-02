"""API của AI Manager (ADR-0068)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from apps.paosd.ai_manager import AiManager
from kernel.errors import PaosError


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request: str = Field(min_length=2, max_length=20000)
    engine: Literal["", "chatgpt"] = ""
    photos: list[str] = Field(default_factory=list, max_length=30)
    sources: str = Field(default="", max_length=40000)
    english: bool = False  # thêm nghĩa tiếng Anh dưới nghĩa tiếng Việt


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "retry", "drop"]
    checked: list[str] = Field(default_factory=list, max_length=60)
    youtube: Literal["", "both", "shorts", "video"] = ""


Line = Annotated[str, Field(min_length=1, max_length=300)]


class Edit(BaseModel):
    """Chỉ gửi mục cần đổi."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=120)
    punch: str | None = Field(default=None, min_length=1, max_length=40)
    hook: Line | None = None
    points: list[Line] | None = Field(default=None, min_length=2, max_length=3)
    keys: list[Annotated[str, Field(min_length=1, max_length=40)]] | None = None
    pictures: list[Annotated[str, Field(max_length=160)]] | None = Field(default=None, max_length=4)
    cta: Line | None = None
    redraw: list[Literal["hook", "p1", "p2", "p3"]] | None = None


class Caption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=120)
    caption: str = Field(min_length=1, max_length=5000)


class CampaignState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["ACTIVE", "PAUSED", "DONE"]


def register_manager_routes(app: FastAPI, manager: AiManager) -> None:
    @app.post("/v1/manager")
    async def ask(body: Request) -> dict[str, Any]:
        try:
            return await manager.ask(
                body.request.strip(),
                engine=body.engine,
                photos=body.photos,
                sources=body.sources,
                english=body.english,
            )
        except PaosError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc

    @app.get("/v1/manager/report")
    async def report() -> dict[str, str]:
        return {"report": await manager.report()}

    @app.post("/v1/contents/{content_id}/decide")
    async def decide(content_id: str, body: Action) -> dict[str, Any]:
        try:
            return await manager.decide(content_id, body.action, body.checked, body.youtube)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/v1/contents/{content_id}/edit")
    async def edit(content_id: str, body: Edit) -> dict[str, Any]:
        try:
            return await manager.edit(content_id, body.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.patch("/v1/variants/{variant_id}")
    async def caption(variant_id: str, body: Caption) -> dict[str, Any]:
        return await manager.caption(variant_id, body.title, body.caption)

    @app.post("/v1/campaigns/{campaign_id}/state")
    async def campaign_state(campaign_id: str, body: CampaignState) -> dict[str, Any]:
        return await manager.set_campaign(campaign_id, body.state)
