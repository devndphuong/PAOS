"""API xóa dữ liệu, theo dõi việc đã giao và thông báo (ADR-0076)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from apps.paosd.eraser import Eraser, Linked
from apps.paosd.notifier import NoteMissing, Notifier
from apps.paosd.process_admin import ProcessBusy, ProcessMissing
from apps.paosd.tracking import Tracker
from apps.paosd.trash import Trash


class Named(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=200)  # gõ lại đúng tên để xác nhận


class Keep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: Literal[0, 1, 3, 7, 30]


def _errors(app: FastAPI) -> None:
    def answer(status: int) -> Callable[[Request, Exception], Awaitable[JSONResponse]]:
        async def _reply(_request: Request, exc: Exception) -> JSONResponse:
            return JSONResponse(status_code=status, content={"detail": str(exc)})

        return _reply

    for kind, status in ((Linked, 409), (ProcessBusy, 409), (ProcessMissing, 404),
                         (NoteMissing, 404)):  # fmt: skip
        app.add_exception_handler(kind, answer(status))


def register_erase_routes(app: FastAPI, eraser: Eraser, trash: Trash) -> None:
    _errors(app)

    @app.delete("/v1/processes/{pid}")
    async def process(pid: int) -> dict[str, Any]:
        return await eraser.process(pid)

    @app.delete("/v1/artifacts/{artifact_id}")
    async def artifact(artifact_id: str) -> dict[str, Any]:
        return await eraser.artifact(artifact_id)

    @app.delete("/v1/contents/{content_id}")
    async def content(content_id: str) -> dict[str, Any]:
        return await eraser.content(content_id)

    @app.delete("/v1/campaigns/{campaign_id}")
    async def campaign(campaign_id: str) -> dict[str, Any]:
        return await eraser.campaign(campaign_id)

    @app.delete("/v1/manager/{message_id}")
    async def message(message_id: str) -> dict[str, Any]:
        return await eraser.message(message_id)

    @app.delete("/v1/publications/{publication_id}")
    async def publication(publication_id: str) -> dict[str, Any]:
        return await eraser.publication(publication_id)

    @app.delete("/v1/own-videos/{video_id}")
    async def own_video(video_id: str) -> dict[str, Any]:
        try:
            return await eraser.own_video(video_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Không có video này") from exc

    @app.delete("/v1/brands/{brand_id}")
    async def brand(brand_id: str, body: Named) -> dict[str, Any]:
        try:
            return await eraser.brand(brand_id, body.name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Không có kênh này") from exc

    @app.delete("/v1/organizations/{org_id}")
    async def organization(org_id: str, body: Named) -> dict[str, Any]:
        try:
            return await eraser.organization(org_id, body.name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Không có khách hàng này") from exc

    @app.delete("/v1/knowledge/nodes/{node_id}")
    async def knowledge(node_id: str) -> dict[str, Any]:
        try:
            return await eraser.knowledge(node_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Không có mục tri thức này") from exc

    @app.delete("/v1/trash")
    async def empty() -> dict[str, int]:
        return {"deleted": await trash.empty()}


def register_tracking_routes(app: FastAPI, tracker: Tracker, notifier: Notifier) -> None:
    @app.get("/v1/manager")
    async def messages() -> list[dict[str, Any]]:
        return await tracker.all()

    @app.get("/v1/manager/work/{message_id}")
    async def detail(message_id: str) -> dict[str, Any]:
        return await tracker.detail(message_id)

    @app.post("/v1/manager/work/{message_id}/{action}")
    async def act(message_id: str, action: Literal["stop", "resume"]) -> dict[str, Any]:
        try:
            return await (tracker.stop if action == "stop" else tracker.resume)(message_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/v1/notifications")
    async def notes() -> dict[str, Any]:
        return await notifier.all()

    @app.post("/v1/notifications/read")
    async def read_all() -> dict[str, bool]:
        await notifier.read()
        return {"ok": True}

    @app.post("/v1/notifications/{notification_id}/read")
    async def read(notification_id: str) -> dict[str, bool]:
        await notifier.read(notification_id)
        return {"ok": True}

    @app.put("/v1/notifications/keep")
    async def keep(body: Keep) -> dict[str, int]:
        await notifier.keep(body.days)
        return {"days": body.days}

    @app.delete("/v1/notifications")
    async def clear() -> dict[str, int]:
        return {"deleted": await notifier.remove()}

    @app.delete("/v1/notifications/{notification_id}")
    async def remove(notification_id: str) -> dict[str, int]:
        return {"deleted": await notifier.remove(notification_id)}
