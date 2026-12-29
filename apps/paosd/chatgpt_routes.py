"""Nối ChatGPT (ADR-0051): trạng thái, cài Codex CLI, mở trang đăng nhập, công tắc, câu thử."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict

from providers import media_common as mc
from providers.chatgpt import codex
from providers.chatgpt.adapter import ChatGptAdapter
from sdk.provider import CallContext, ProviderError


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    all_screens: bool


def _guard(action: str) -> None:
    # header riêng buộc trình duyệt hỏi trước: trang web lạ không tự bấm các nút này được
    if action != "chatgpt":
        raise HTTPException(status_code=403, detail="Thiếu header X-PAOS-Action: chatgpt")


def register_chatgpt_routes(app: FastAPI) -> None:
    @app.get("/v1/chatgpt")
    async def status() -> dict[str, Any]:
        off = mc.stub_only()
        installed = not off and codex.binary() is not None
        saved = codex.state()
        return {
            "installed": installed,
            "signed_in": installed and await asyncio.to_thread(codex.signed_in),
            "all_screens": bool(saved.get("all_screens")),
            "last_at": saved.get("last_at"),
            "last_error": saved.get("last_error") or "",
        }

    @app.put("/v1/chatgpt")
    async def choose(body: Choice, x_paos_action: str = Header(default="")) -> dict[str, Any]:
        _guard(x_paos_action)
        codex.remember(all_screens=body.all_screens)
        return await status()

    @app.post("/v1/chatgpt/install")
    async def install(x_paos_action: str = Header(default="")) -> dict[str, Any]:
        _guard(x_paos_action)
        try:
            await asyncio.to_thread(codex.install, lambda _m: None)
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return await status()

    @app.post("/v1/chatgpt/login")
    async def login(x_paos_action: str = Header(default="")) -> dict[str, Any]:
        _guard(x_paos_action)
        try:
            await asyncio.to_thread(codex.start_login)
        except (RuntimeError, OSError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"ok": True}

    @app.post("/v1/chatgpt/test")
    async def test(x_paos_action: str = Header(default="")) -> dict[str, Any]:
        _guard(x_paos_action)
        ctx = CallContext("chatgpt-test", "settings", None, None, None, "public", asyncio.Event())
        try:
            out = await ChatGptAdapter().invoke(
                "text.assist@1", {"prompt": "Chào bằng một câu tiếng Việt thật ngắn."}, ctx
            )
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail=f"{exc.message}. {exc.hint}") from exc
        return {"text": out["text"]}
