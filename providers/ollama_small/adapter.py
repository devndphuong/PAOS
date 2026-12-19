"""Ollama với model NHỎ (qwen2.5:3b, ~2GB) — chạy được trên GPU 4GB hoặc CPU.

Cùng giao thức với `providers/ollama` (14B cần >9GB bộ nhớ nên máy yếu chạy rất chậm); chỉ khác
model đọc từ provider.yaml của chính nó. Router chọn theo quality_hint + sức khỏe: máy mạnh có
14B (82) thì dùng 14B, không thì 3B (70) thay vì rơi xuống stub."""

from __future__ import annotations

from pathlib import Path

import yaml

from providers.ollama.adapter import OllamaAdapter
from sdk.provider import load_provider_manifest

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"


class OllamaSmallAdapter(OllamaAdapter):
    manifest = load_provider_manifest(_MANIFEST_PATH)

    def __init__(self, base_url: str = "http://localhost:11434") -> None:
        super().__init__(base_url)
        self._model = str(yaml.safe_load(_MANIFEST_PATH.read_text(encoding="utf-8"))["model"])
