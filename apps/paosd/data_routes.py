"""Endpoint xem sản phẩm hoàn thiện + cấu hình nơi lưu dữ liệu cho giao diện (ADR-0038).

Tách khỏi `app.py` cho gọn. Chỉ phục vụ máy cục bộ (paosd nghe 127.0.0.1)."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from apps.paosd import config
from apps.paosd.artifact_store import ArtifactStore

_FOLDERS = ("data", "artifacts")


class ConfigUpdate(BaseModel):
    values: dict[str, Any]


class OpenFolder(BaseModel):
    target: str = "data"
    artifact_id: str | None = None


def _open_in_file_manager(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 — đường dẫn do daemon tự dựng từ cấu hình, không nhận từ client
    else:
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([opener, str(path)])  # noqa: S603


def _exists(paths: dict[str, str]) -> dict[str, bool]:
    return {k: Path(v).exists() for k, v in paths.items()}


def register_data_routes(  # noqa: PLR0915 — mỗi route là 1 hàm con ngắn, số lượng tăng tuyến tính
    app: FastAPI, artifacts: ArtifactStore, workspace_root: Path
) -> None:
    root = workspace_root.resolve()

    def _file_of(path: str) -> Path:
        target = (root / path).resolve()
        if root not in target.parents:  # chặn `..`
            raise HTTPException(status_code=400, detail="Đường dẫn nằm ngoài thư mục dữ liệu")
        return target

    @app.get("/v1/artifacts/{artifact_id}/raw")
    async def artifact_raw(artifact_id: str) -> FileResponse:
        """Trả nguyên file (video/ảnh/audio/văn bản) để trình duyệt phát/hiển thị."""
        record = await artifacts.get(artifact_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"Artifact '{artifact_id}' không tồn tại")
        target = _file_of(record.path)
        if not target.is_file():
            raise HTTPException(status_code=404, detail="File sản phẩm không còn trên đĩa")
        return FileResponse(target, media_type=record.mime, filename=None)

    @app.get("/v1/artifacts/{artifact_id}/location")
    async def artifact_location(artifact_id: str) -> dict[str, Any]:
        record = await artifacts.get(artifact_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"Artifact '{artifact_id}' không tồn tại")
        target = _file_of(record.path)
        return {
            "path": str(target),
            "exists": target.is_file(),
            "bytes": target.stat().st_size if target.is_file() else None,
        }

    @app.get("/v1/config")
    async def get_config() -> dict[str, Any]:
        out = config.describe()
        out["running"] = {
            "data_dir": str(root)
        }  # nơi paosd ĐANG dùng (có thể khác file nếu chưa restart)
        out["restart_needed"] = str(config.resolve().data_dir.resolve()) != str(root)
        out["exists"] = await asyncio.to_thread(_exists, out["derived"])
        return out

    @app.put("/v1/config")
    async def put_config(body: ConfigUpdate) -> dict[str, Any]:
        try:
            config.write_file(body.values)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return await get_config()

    @app.post("/v1/open-folder")
    async def open_folder(body: OpenFolder) -> dict[str, str]:
        """Mở thư mục trong Explorer (chỉ thư mục dữ liệu/artifact, không nhận path tùy ý)."""
        if body.target not in _FOLDERS:
            raise HTTPException(status_code=422, detail=f"target phải là một trong {_FOLDERS}")
        target = root if body.target == "data" else root / "artifacts"
        if body.artifact_id:
            record = await artifacts.get(body.artifact_id)
            if record is None:
                raise HTTPException(status_code=404, detail="Artifact không tồn tại")
            target = _file_of(record.path).parent
        target.mkdir(parents=True, exist_ok=True)
        _open_in_file_manager(target)
        return {"opened": str(target)}

    @app.post("/v1/restart")
    async def restart(request: Request, stop_only: bool = False) -> dict[str, str]:
        """Dừng êm paosd; mặc định tự chạy lại để áp dụng cấu hình mới (`stop_only` = chỉ dừng)."""
        hook = getattr(request.app.state, "request_exit", None)
        if hook is None:
            raise HTTPException(status_code=501, detail="Daemon này không hỗ trợ tự khởi động lại")
        hook(not stop_only)
        return {"status": "stopping" if stop_only else "restarting"}
