"""Phạm vi dữ liệu của lượt chạy hiện tại (ADR-0067).

Mọi dữ liệu của khách thuộc về một phạm vi. Nơi nhận yêu cầu (HTTP, bộ chạy việc, bộ lập lịch) mở
phạm vi bằng `use()`; kho dữ liệu đọc `current()`. Quên mở phạm vi thì `current()` NÉM LỖI chứ không
đoán: thà việc dừng lại còn hơn lấy nhầm dữ liệu của khách khác. Kernel không cần biết phạm vi có ý
nghĩa gì trong nghiệp vụ. `contextvars` tự theo vào `asyncio.to_thread` và các task con."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from kernel.errors import ErrorCode, PaosError

DEFAULT_ORG = "org_default"
DEFAULT_BRAND = "brand_default"
OWNER = "owner"

# Quyền theo vai trò. "*" là mọi thứ. Khớp cột memberships.role.
ROLES: dict[str, frozenset[str]] = {
    OWNER: frozenset({"*"}),
    "manager": frozenset({"read", "write", "run", "approve"}),
    "editor": frozenset({"read", "write", "run"}),
    "viewer": frozenset({"read"}),
}


@dataclass(frozen=True)
class Scope:
    org_id: str
    brand_id: str
    role: str = OWNER

    def allows(self, action: str) -> bool:
        granted = ROLES.get(self.role, frozenset())
        return "*" in granted or action in granted


DEFAULT = Scope(DEFAULT_ORG, DEFAULT_BRAND)
_current: ContextVar[Scope | None] = ContextVar("paos_scope", default=None)
# CHỈ kiểm thử đặt giá trị này (tests/conftest.py); chạy thật luôn là None.
fallback: Scope | None = None


def current() -> Scope:
    found = _current.get() or fallback
    if found is None:
        raise PaosError(
            ErrorCode.INTERNAL,
            "Thao tác dữ liệu ngoài phạm vi",
            hint="Bọc lời gọi bằng `with scope.use(...)`",
        )
    return found


def brand_id() -> str:
    return current().brand_id


def require(action: str) -> Scope:
    found = current()
    if not found.allows(action):
        raise PaosError(
            ErrorCode.PERMISSION_DENIED,
            f"Vai trò '{found.role}' không được phép: {action}",
            hint="Nhờ chủ hệ thống cấp quyền",
        )
    return found


@contextmanager
def use(scope: Scope) -> Iterator[Scope]:
    token = _current.set(scope)
    try:
        yield scope
    finally:
        _current.reset(token)
