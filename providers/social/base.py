"""Khuôn chung cho mọi nền tảng. Ở đây chỉ có HTTP; khi nào gọi, ghi gì là việc của `publisher`.

Bốn bước, để mất điện ở đâu cũng biết phải làm gì tiếp:
`start` xin chỗ (chưa ai thấy gì) -> `send` tải tệp -> `finish` cho lên sóng -> `look` đọc lại."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import httpx

# httpx tự ghi mọi địa chỉ đã gọi; địa chỉ tải lên có quyền ghi nên không được vào nhật ký.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)
TIMEOUT = httpx.Timeout(60.0, write=300.0, read=300.0)


def client() -> httpx.AsyncClient:
    """Mọi lượt gọi nền tảng đi qua đây; không theo chuyển hướng để token không sang nơi khác."""
    return httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False)


class SocialError(Exception):
    """`kind`: later = thử lại sau · never = thử lại vô ích · auth = phải kết nối lại."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind, self.message = kind, message


@dataclass(frozen=True)
class Post:
    path: Path
    title: str
    caption: str
    tags: list[str]
    external_id: str  # mã trang, kênh
    privacy: str = "public"
    publish_at: datetime | None = None  # None: lên ngay khi tải xong
    made_for_kids: bool = False
    synthetic: bool = False


@dataclass(frozen=True)
class Seen:
    """Điều đọc lại được từ nền tảng. state: uploading | processing | scheduled | handed | published
    | failed | missing."""

    state: str
    url: str = ""
    detail: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Stats:
    """Số liệu một bài. None: nền tảng không cho biết, khác với 0. `watched`: phần trăm xem trung
    bình của video."""

    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    watched: float | None = None
    note: str = ""


def whole(value: Any) -> int | None:
    """YouTube trả số dạng chữ; thiếu hay lạ thì coi như không biết."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class Platform(Protocol):
    async def start(self, post: Post) -> dict[str, Any]: ...

    async def send(self, ticket: dict[str, Any], post: Post) -> dict[str, Any]: ...

    async def finish(self, ticket: dict[str, Any], post: Post) -> None: ...

    async def look(self, ticket: dict[str, Any], post: Post) -> Seen: ...

    async def stats(self, ticket: dict[str, Any], evidence: dict[str, Any]) -> Stats: ...


_AUTH, _BUSY, _SERVER = 401, 429, 500


async def call(http: httpx.AsyncClient, method: str, url: str, **kwargs: Any) -> httpx.Response:
    """Gọi và đổi lỗi mạng thành `later`. Không bao giờ đưa địa chỉ vào lời lỗi: nó có thể chứa
    khóa tải lên."""
    try:
        return await http.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise SocialError("later", f"Mất kết nối tới nền tảng ({type(exc).__name__})") from exc


def body(reply: httpx.Response) -> dict[str, Any]:
    try:
        found = reply.json()
    except json.JSONDecodeError:
        found = {}
    return found if isinstance(found, dict) else {}


def kind_of(status: int) -> str:
    if status == _AUTH:
        return "auth"
    return "later" if status == _BUSY or status >= _SERVER else "never"


def part(path: Path, start: int, size: int) -> bytes:
    with path.open("rb") as file:
        file.seek(start)
        return file.read(size)
