"""Adapter mỏng cho Ollama (doc 19 P-M0-4, lát 4c) — MNT-02: <= 200 dòng.

health() timeout 3s, invoke() timeout 180s (lần gọi đầu Ollama nạp model mất
30-60s — R19). stream: false ở M0 (R20).
"""

from __future__ import annotations

import asyncio
import os
from http import HTTPStatus
from pathlib import Path
from typing import Any

import httpx
import yaml

from providers.media_common import stub_only
from providers.ollama.program import small_card
from sdk.provider import CallContext, Estimate, Health, ProviderError, load_provider_manifest

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_HEALTH_TIMEOUT_S = 3.0
_INVOKE_TIMEOUT_S = 180.0


def _load_model_tag() -> str:
    data = yaml.safe_load(_MANIFEST_PATH.read_text(encoding="utf-8"))
    tag: str = data["model"]
    return tag


class OllamaAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    def __init__(self, base_url: str = "") -> None:
        self._base_url = base_url or os.environ.get("PAOS_OLLAMA_URL") or "http://localhost:11434"
        self._model = _load_model_tag()
        self._cpu_only = os.environ.get("PAOS_OLLAMA_CPU", "") not in ("", "0")

    async def health(self) -> Health:
        if stub_only():  # test/CI: không phụ thuộc Ollama cài trên máy
            return Health(healthy=False, detail="PAOS_STUB_ONLY")
        try:
            async with httpx.AsyncClient(timeout=_HEALTH_TIMEOUT_S) as client:
                resp = await client.get(f"{self._base_url}/api/tags")
            if resp.status_code != HTTPStatus.OK:
                return Health(healthy=False, detail=f"HTTP {resp.status_code}")
            try:  # Ollama chạy nhưng model chưa pull → KHÔNG khỏe, để Router chọn provider khác
                models = resp.json().get("models")
            except (ValueError, AttributeError):
                return Health(healthy=True)
            names = {m.get("name") for m in models or []}
            if models is not None and self._model not in names:
                return Health(healthy=False, detail=f"Model {self._model} chưa pull")
            return Health(healthy=True)
        except httpx.HTTPError as exc:
            return Health(healthy=False, detail=str(exc))

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        # KHÔNG gọi ra ngoài (doc 04 §2.2) — ước lượng tĩnh dựa trên quality_hint.
        return Estimate(cost=0.0, latency_ms=15_000, confidence=0.6)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        if capability != "text.generate@1":
            raise ProviderError(
                "INVALID_INPUT",
                f"OllamaAdapter không hỗ trợ capability {capability}",
                hint="OllamaAdapter chỉ implement text.generate@1 ở M0",
                context={"capability": capability},
            )
        model = await self._pick(payload)
        body = {
            "model": model,
            "prompt": payload["prompt"],
            "stream": False,
            "think": False,
            "options": {
                "temperature": payload.get("temperature", 0.7),
                "num_predict": payload.get("max_tokens", 2048),
            },
        }
        if "system" in payload:
            body["system"] = payload["system"]
        if "json_schema" in payload:  # Ollama ép đầu ra đúng khuôn; cần ngữ cảnh đủ cho tư liệu
            body["format"] = payload["json_schema"]
            body["options"]["num_ctx"] = 8192

        try:
            resp = await self._post_generate(body)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                "PROVIDER_TIMEOUT",
                f"Ollama không phản hồi sau {_INVOKE_TIMEOUT_S:.0f}s",
                retryable=True,
                hint="Lần gọi đầu Ollama nạp model có thể mất 30-60s — thử lại; "
                "nếu vẫn treo, kiểm `ollama ps`",
                context={"model": self._model},
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                "PROVIDER_DOWN",
                f"Không kết nối được Ollama tại {self._base_url}",
                retryable=True,
                hint="Khởi động Ollama (`ollama serve`) hoặc bật provider dự phòng",
                context={"base_url": self._base_url},
            ) from exc

        if resp.status_code == HTTPStatus.NOT_FOUND:
            raise ProviderError(
                "NOT_FOUND",
                f"Model {self._model} chưa được pull",
                hint=f"Chạy `ollama pull {self._model}`",
                context={"model": self._model},
            )
        if resp.status_code != HTTPStatus.OK:
            raise ProviderError(
                "PROVIDER_DOWN",
                f"Ollama trả HTTP {resp.status_code}",
                retryable=True,
                hint="Kiểm `ollama serve` còn sống không, hoặc xem log Ollama",
                context={"status_code": resp.status_code},
            )

        data = resp.json()
        return {
            "text": data.get("response", ""),
            "usage": {
                "in_tokens": data.get("prompt_eval_count", 0),
                "out_tokens": data.get("eval_count", 0),
            },
            "meta": {"model": model},
        }

    async def _pick(self, payload: dict[str, Any]) -> str:
        """Mô hình cho việc này; lớp con đổi được theo loại việc."""
        return self._model

    async def _post_generate(self, body: dict[str, Any]) -> httpx.Response:
        """Gọi /api/generate. GPU cũ (vd GTX 1050, Pascal) có thể làm llama-server sập với lỗi
        CUDA (HTTP 500): chuyển sang CPU (`num_gpu: 0`), nhớ cho các lần sau;
        `PAOS_OLLAMA_CPU=1` ép CPU ngay từ đầu. Không thử Vulkan: nó làm sập Windows (ADR-0058)."""
        # CPU chỉ ~8 token/giây: việc sinh dài cần chờ lâu hơn
        wait = max(_INVOKE_TIMEOUT_S, body["options"]["num_predict"] / 4)
        async with httpx.AsyncClient(timeout=wait) as client:
            if self._cpu_only or await asyncio.to_thread(small_card):
                self._cpu_only = True
                body["options"]["num_gpu"] = 0
            resp = await client.post(f"{self._base_url}/api/generate", json=body)
            if (
                resp.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
                and ("CUDA" in resp.text or "llama-server" in resp.text)
                and not self._cpu_only
            ):
                self._cpu_only = True
                body["options"]["num_gpu"] = 0
                resp = await client.post(f"{self._base_url}/api/generate", json=body)
        return resp

    async def cancel(self, call_id: str) -> None:
        pass  # chưa nối ctx.cancel_token vào việc abort request httpx — nợ ghi ở backlog
