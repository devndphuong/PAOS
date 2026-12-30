"""Ollama với model NHỎ (qwen2.5:3b, ~2GB) — chạy được trên GPU 4GB hoặc CPU.

Cùng giao thức với `providers/ollama` (14B cần >9GB bộ nhớ nên máy yếu chạy rất chậm); chỉ khác
model đọc từ provider.yaml của chính nó. Router chọn theo quality_hint + sức khỏe: máy mạnh có
14B (82) thì dùng 14B, không thì 3B (70) thay vì rơi xuống stub."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import yaml

from providers.ollama.adapter import OllamaAdapter
from sdk.provider import load_provider_manifest

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
# viết truyện cần câu chữ tốt hơn: có bản này thì dùng, chậm hơn nhưng vẫn vừa máy yếu (ADR-0057)
_STORYTELLER = "qwen3.5:4b"


class OllamaSmallAdapter(OllamaAdapter):
    manifest = load_provider_manifest(_MANIFEST_PATH)

    def __init__(self, base_url: str = "") -> None:
        super().__init__(base_url)
        self._model = str(yaml.safe_load(_MANIFEST_PATH.read_text(encoding="utf-8"))["model"])

    async def _pick(self, payload: dict[str, Any]) -> str:
        if payload.get("task_class") not in ("story_script", "campaign_ideas"):
            return self._model
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                found = (await client.get(f"{self._base_url}/api/tags")).json()["models"]
        except (httpx.HTTPError, ValueError, KeyError):
            return self._model
        return _STORYTELLER if any(m.get("name") == _STORYTELLER for m in found) else self._model
