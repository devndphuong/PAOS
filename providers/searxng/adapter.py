"""SearxngAdapter — `web.search@1` qua SearxNG tự host trên máy (ADR-0007: provider local
bắt buộc, provider cloud tùy chọn). URL lấy từ biến môi trường `PAOS_SEARXNG_URL`
(mặc định http://127.0.0.1:8888). Cần bật định dạng `json` trong settings.yml của SearxNG.
Không chạy được khi chưa cài SearxNG -> `PROVIDER_DOWN` (retryable) để Router rơi sang
provider dự phòng `local.docsearch` (tìm trong tài liệu cục bộ, P2: rút mạng vẫn có kết quả)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_URL_ENV = "PAOS_SEARXNG_URL"
_DEFAULT_URL = "http://127.0.0.1:8888"
_TIMEOUT_S = 10.0
_MAX_SNIPPET_CHARS = 500


class SearxngAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport  # chỉ test tiêm vào (httpx.MockTransport)

    @property
    def _base_url(self) -> str:
        return os.environ.get(_URL_ENV, _DEFAULT_URL).rstrip("/")

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=_TIMEOUT_S, transport=self._transport)

    async def health(self) -> Health:
        try:
            async with self._client() as client:
                resp = await client.get(f"{self._base_url}/healthz")
            return Health(healthy=resp.status_code == httpx.codes.OK)
        except httpx.HTTPError as exc:
            return Health(healthy=False, detail=f"{type(exc).__name__}: {exc}")

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=800, confidence=0.5)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        query = str(payload["query"])
        limit = int(payload.get("max_results", 5))
        try:
            async with self._client() as client:
                resp = await client.get(
                    f"{self._base_url}/search", params={"q": query, "format": "json"}
                )
        except httpx.TimeoutException as exc:
            raise ProviderError(
                ErrorCode.PROVIDER_TIMEOUT,
                "SearxNG không trả lời kịp",
                retryable=True,
                hint="Kiểm SearxNG đang chạy và mạng ổn",
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                ErrorCode.PROVIDER_DOWN,
                f"Không kết nối được SearxNG tại {self._base_url}",
                retryable=True,
                hint=f"Cài/chạy SearxNG hoặc đặt {_URL_ENV}; tạm thời dùng tài liệu cục bộ",
            ) from exc
        if resp.status_code != httpx.codes.OK:
            raise ProviderError(
                ErrorCode.PROVIDER_DOWN,
                f"SearxNG trả HTTP {resp.status_code}",
                retryable=True,
                hint="Bật format json trong settings.yml của SearxNG",
            )
        try:
            raw = resp.json().get("results", [])
        except ValueError as exc:
            raise ProviderError(
                ErrorCode.PROVIDER_DOWN,
                "SearxNG trả dữ liệu không phải JSON",
                retryable=True,
                hint="Bật format json trong settings.yml của SearxNG",
            ) from exc
        results = [
            {
                "title": str(r.get("title", ""))[:200],
                "url": str(r.get("url", "")),
                "snippet": str(r.get("content", ""))[:_MAX_SNIPPET_CHARS],
            }
            for r in raw[:limit]
            if r.get("url")
        ]
        return {"results": results, "source": "web"}

    async def cancel(self, call_id: str) -> None:
        return None
