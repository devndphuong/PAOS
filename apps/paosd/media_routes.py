"""API kho ảnh/clip và nút tắt toàn bộ (ADR-0040)."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse

from apps.paosd import killswitch
from apps.paosd.media_store import MediaError, MediaStore


def register_media_routes(app: FastAPI, media: MediaStore) -> None:
    def _bad(exc: MediaError) -> HTTPException:
        return HTTPException(status_code=400, detail=str(exc))

    @app.get("/v1/media")
    async def list_media() -> list[dict[str, Any]]:
        return media.list()

    @app.put("/v1/media/{name}")
    async def upload_media(name: str, request: Request) -> dict[str, Any]:
        try:
            return await media.save(name, request.stream())
        except MediaError as exc:
            raise _bad(exc) from exc

    @app.get("/v1/media/{name}/raw")
    async def media_raw(name: str) -> FileResponse:
        try:
            return FileResponse(media.path_of(name))
        except MediaError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/v1/media/{name}")
    async def delete_media(name: str) -> dict[str, str]:
        try:
            media.delete(name)
        except MediaError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"deleted": name}

    @app.post("/v1/shutdown-all")
    async def shutdown_all(x_paos_action: str = Header(default="")) -> dict[str, str]:
        # Header riêng buộc trình duyệt preflight: trang web lạ không tự bấm nút này được.
        if x_paos_action != "shutdown-all":
            raise HTTPException(status_code=403, detail="Thiếu header X-PAOS-Action: shutdown-all")
        killswitch.spawn_killall()
        return {"status": "stopping"}
