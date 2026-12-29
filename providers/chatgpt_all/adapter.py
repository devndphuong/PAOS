"""Cho MỌI màn của PAOS dùng ChatGPT thay mô hình trên máy — mặc định TẮT (ADR-0051).

Chỉ khỏe khi người dùng bật công tắc ở Cài đặt; tắt thì chữ của các màn khác không rời máy."""

from __future__ import annotations

from pathlib import Path

from providers.chatgpt import codex
from providers.chatgpt.adapter import ChatGptAdapter
from sdk.provider import Health, load_provider_manifest

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"


class ChatGptAllAdapter(ChatGptAdapter):
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        if not codex.state().get("all_screens"):
            return Health(healthy=False, detail="Người dùng chưa cho mọi màn dùng ChatGPT")
        return await super().health()
