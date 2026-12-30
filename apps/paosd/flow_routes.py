"""Lưu/mở quy trình kéo-nối của người dùng: `<data_dir>/flows/<tên>.json` (ADR-0044)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from apps.paosd.tenancy import brand_dir
from apps.paosd.trash import Trash

_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f.]+')
_MAX_BYTES = 200_000


class FlowBody(BaseModel):
    graph: dict[str, Any]


def register_flow_routes(app: FastAPI, workspace_root: Path, trash: Trash) -> None:
    def folder() -> Path:
        return brand_dir(workspace_root.resolve()) / "flows"

    def path_of(name: str) -> Path:
        cleaned = _UNSAFE.sub("_", name).strip(" _")[:80]
        if not cleaned:
            raise HTTPException(status_code=400, detail="Tên quy trình không hợp lệ")
        return folder() / f"{cleaned}.json"

    @app.get("/v1/flows")
    async def list_flows() -> list[dict[str, Any]]:
        root = folder()
        files = sorted(root.glob("*.json")) if root.is_dir() else []
        return [{"name": f.stem, "graph": json.loads(f.read_text(encoding="utf-8"))} for f in files]

    @app.put("/v1/flows/{name}")
    async def save_flow(name: str, body: FlowBody) -> dict[str, str]:
        text = json.dumps(body.graph, ensure_ascii=False, indent=2)
        if len(text.encode("utf-8")) > _MAX_BYTES:
            raise HTTPException(status_code=400, detail="Quy trình quá lớn")
        target = path_of(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return {"name": target.stem}

    @app.delete("/v1/flows/{name}")
    async def delete_flow(name: str) -> dict[str, str]:
        target = path_of(name)
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Không có quy trình này")
        await trash.put("flow", target.stem, [target])
        return {"deleted": target.stem}
