"""Chỉ phục vụ giao diện chạy trên chính máy này (ADR-0061).

paosd nghe ở 127.0.0.1 nhưng trình duyệt thì mở cả trang lạ: trang đó có thể gửi POST tới đây
(CSRF) hoặc trỏ tên miền của nó về 127.0.0.1 để đọc dữ liệu (DNS rebinding). Vì vậy: `Host` phải
là tên của máy này, và thao tác ghi không được đến từ trang ở nơi khác."""

from __future__ import annotations

import os
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_SAFE = frozenset({"GET", "HEAD", "OPTIONS"})


def _allowed_hosts() -> frozenset[str]:
    extra = os.environ.get("PAOS_ALLOWED_HOSTS", "")
    return _HOSTS | {h.strip().lower() for h in extra.split(",") if h.strip()}


def refusal(method: str, headers: Headers, hosts: frozenset[str]) -> str | None:
    """Lý do từ chối, hoặc None nếu yêu cầu hợp lệ."""
    host = headers.get("host", "")
    try:
        name = urlsplit(f"//{host}").hostname
    except ValueError:
        name = None
    if name not in hosts:
        return "Địa chỉ truy cập không phải của máy này"
    if method in _SAFE:
        return None
    origin = headers.get("origin")
    if origin is not None and urlsplit(origin).netloc.lower() != host.lower():
        return "Trang web khác không được ra lệnh cho PAOS"
    if headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        return "Trang web khác không được ra lệnh cho PAOS"
    return None


class LocalOnly:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app
        self._hosts = _allowed_hosts()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            reason = refusal(scope["method"], Headers(scope=scope), self._hosts)
            if reason is not None:
                await JSONResponse({"detail": reason}, status_code=403)(scope, receive, send)
                return
        await self._app(scope, receive, send)
