"""API kho ảnh/clip và nút tắt toàn bộ (ADR-0040)."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse

from apps.paosd import killswitch
from apps.paosd.media_store import MediaError, MediaStore
from apps.paosd.trash import Trash
from providers import media_common as mc
from providers.local_docread.adapter import read_document
from providers.local_studio.classify import classify
from providers.local_voice.adapter import voices
from providers.local_voice.install import sample_path

_SAMPLES = Path(__file__).parent / "samples"
_SAMPLE_NAME = re.compile(r"[a-z0-9]+\.mp4")


def _bad(exc: MediaError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def register_story_routes(app: FastAPI, media: MediaStore) -> None:
    """Đường dẫn cho màn Đọc truyện: lấy chữ từ file, danh sách giọng và câu đọc thử."""

    @app.get("/v1/media/{name}/text")
    async def media_text(name: str) -> dict[str, Any]:
        try:
            path = media.path_of(name)
            return await asyncio.to_thread(read_document, path)
        except MediaError as exc:
            raise _bad(exc) from exc
        except Exception as exc:  # file hỏng hoặc định dạng không đọc được
            raise HTTPException(status_code=400, detail=f"Không đọc được file: {exc}") from exc

    @app.get("/v1/voices")
    async def list_voices() -> list[dict[str, Any]]:
        return [{"id": v[1], "name": v[0]} for v in voices(mc.ai_dir())]

    @app.get("/v1/voices/{index}/sample")
    async def voice_sample(index: int) -> FileResponse:
        path = sample_path(mc.ai_dir(), index)
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Chưa có câu đọc thử cho giọng này")
        return FileResponse(path, media_type="audio/wav")


def register_media_routes(app: FastAPI, media: MediaStore, trash: Trash) -> None:
    register_story_routes(app, media)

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

    @app.get("/v1/media/{name}/classify")
    async def classify_media(name: str) -> dict[str, Any]:
        """Đoán loại sản phẩm để chọn sẵn; không tạo video, không gửi ảnh đi đâu."""
        try:
            path = media.path_of(name)
        except MediaError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if mc.stub_only():
            return {"category": None}
        try:
            found = await asyncio.to_thread(classify, path)
        except Exception:  # mô hình hỏng/thiếu thư viện: người dùng tự chọn
            return {"category": None}
        return found or {"category": None}

    @app.delete("/v1/media/{name}")
    async def delete_media(name: str) -> dict[str, str]:
        try:
            await trash.put("media", name, [media.path_of(name)])
        except MediaError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"deleted": name}

    @app.get("/v1/samples/{name}")
    async def sample_video(name: str) -> FileResponse:
        """Video mẫu đi kèm mã nguồn để chọn mẫu (không chạy gì)."""
        path = _SAMPLES / name
        if not _SAMPLE_NAME.fullmatch(name) or not path.is_file():
            raise HTTPException(status_code=404, detail="Không có video mẫu này")
        return FileResponse(path, media_type="video/mp4")

    @app.post("/v1/shutdown-all")
    async def shutdown_all(x_paos_action: str = Header(default="")) -> dict[str, str]:
        # Header riêng buộc trình duyệt preflight: trang web lạ không tự bấm nút này được.
        if x_paos_action != "shutdown-all":
            raise HTTPException(status_code=403, detail="Thiếu header X-PAOS-Action: shutdown-all")
        killswitch.spawn_killall()
        return {"status": "stopping"}
