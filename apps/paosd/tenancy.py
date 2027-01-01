"""Tổ chức và thương hiệu; đổi mã thương hiệu thành phạm vi dữ liệu (ADR-0063, ADR-0067)."""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from typing import Any

import aiosqlite
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Send
from starlette.types import Scope as HttpScope

from apps.paosd.channels import clean_profile
from kernel import clock, ids, scope
from kernel.events.bus import EventEnvelope
from kernel.permission.guard import insert_audit
from kernel.scope import Scope
from kernel.state.db import StateStore

COOKIE = "paos_brand"
HEADER = "x-paos-brand"
_UNNAMED = {scope.DEFAULT_BRAND}  # tên "Mặc định" là từ thường gặp, không coi là gọi tên kênh


class BrandMissing(LookupError):
    pass


class DirectoryError(ValueError):
    pass


def brand_dir(data_dir: Path) -> Path:
    """Thư mục riêng của thương hiệu hiện tại. Thương hiệu mặc định giữ nguyên chỗ cũ nên dữ liệu có
    từ trước không phải di chuyển."""
    current = scope.brand_id()
    return data_dir if current == scope.DEFAULT_BRAND else data_dir / "brands" / current


def all_brand_dirs(data_dir: Path) -> list[Path]:
    """Cho việc của cả hệ thống (sao lưu, xuất dữ liệu)."""
    return [data_dir, *sorted(p for p in (data_dir / "brands").glob("*") if p.is_dir())]


class Directory:
    """Sổ tổ chức, thương hiệu. Chỉ chủ hệ thống sửa; không có xóa, chỉ lưu trữ."""

    def __init__(self, store: StateStore) -> None:
        self._store = store
        self._cache: dict[str, tuple[Scope, bool]] = {}

    async def _entry(self, brand_id: str) -> tuple[Scope, bool]:
        if brand_id not in self._cache:

            async def _select(conn: aiosqlite.Connection) -> Any:
                cursor = await conn.execute(
                    "SELECT b.org_id, b.cloud_ai FROM brands b JOIN organizations o USING (org_id) "
                    "WHERE b.brand_id = ? AND b.state = 'ACTIVE' AND o.state = 'ACTIVE'",
                    (brand_id,),
                )
                return await cursor.fetchone()

            row = await self._store.read(_select)
            if row is None:
                raise BrandMissing("Thương hiệu này không có hoặc đã lưu trữ")
            self._cache[brand_id] = (Scope(row[0], brand_id), bool(row[1]))
        return self._cache[brand_id]

    async def scope_of(self, brand_id: str) -> Scope:
        return (await self._entry(brand_id))[0]

    async def cloud_allowed(self) -> bool:
        """Thương hiệu hiện tại có cho gửi nội dung tới AI bên ngoài không."""
        return (await self._entry(scope.brand_id()))[1]

    async def scope_of_process(self, process_id: str) -> Scope | None:
        """Phạm vi của việc, kể cả khi thương hiệu vừa bị lưu trữ. None nếu việc đã bị xóa."""

        async def _select(conn: aiosqlite.Connection) -> Any:
            cursor = await conn.execute(
                "SELECT b.org_id, b.brand_id FROM processes p JOIN brands b USING (brand_id) "
                "WHERE p.process_id = ?",
                (process_id,),
            )
            return await cursor.fetchone()

        row = await self._store.read(_select)
        return None if row is None else Scope(row[0], row[1])

    def scoped(
        self, handler: Callable[[EventEnvelope], Awaitable[None]]
    ) -> Callable[[EventEnvelope], Awaitable[None]]:
        """Bọc subscriber: chạy trong phạm vi của việc đã phát event, không phải của người gọi."""

        async def _handle(envelope: EventEnvelope) -> None:
            if envelope.process_id is None:
                return
            found = await self.scope_of_process(envelope.process_id)
            if found is not None:
                with scope.use(found):
                    await handler(envelope)

        return _handle

    async def tree(self) -> list[dict[str, Any]]:
        async def _select(conn: aiosqlite.Connection) -> list[dict[str, Any]]:
            async def rows(sql: str) -> list[Any]:
                return list(await (await conn.execute(sql)).fetchall())

            running = dict(
                await rows(
                    "SELECT brand_id, COUNT(*) FROM processes "
                    "WHERE state IN ('QUEUED','RUNNING') GROUP BY brand_id"
                )
            )
            waiting = dict(
                await rows(
                    "SELECT p.brand_id, COUNT(*) FROM approvals a JOIN processes p "
                    "USING (process_id) WHERE a.state = 'PENDING' AND p.state = 'WAITING' "
                    "GROUP BY p.brand_id"
                )
            )
            orgs = [
                {"org_id": r[0], "name": r[1], "kind": r[2], "note": r[3], "state": r[4]}
                for r in await rows(
                    "SELECT org_id, name, kind, note, state FROM organizations ORDER BY created_at"
                )
            ]
            brands = [
                {
                    "brand_id": r[0],
                    "org_id": r[1],
                    "name": r[2],
                    "profile": json.loads(r[3]),
                    "cloud_ai": bool(r[4]),
                    "state": r[5],
                    "running": running.get(r[0], 0),
                    "waiting": waiting.get(r[0], 0),
                }
                for r in await rows(
                    "SELECT brand_id, org_id, name, profile_json, cloud_ai, state "
                    "FROM brands ORDER BY created_at"
                )
            ]
            return [
                {**o, "brands": [b for b in brands if b["org_id"] == o["org_id"]]} for o in orgs
            ]

        return await self._store.read(_select)

    async def profile(self) -> dict[str, Any]:
        """Tên và hồ sơ của thương hiệu hiện tại."""
        current = scope.brand_id()

        async def _select(conn: aiosqlite.Connection) -> Any:
            cursor = await conn.execute(
                "SELECT name, profile_json FROM brands WHERE brand_id = ?", (current,)
            )
            return await cursor.fetchone()

        row = await self._store.read(_select)
        return {"name": row[0], **json.loads(row[1])}

    async def other_channel(self, text: str) -> str:
        """Tên một kênh KHÁC của chủ sở hữu được nhắc trong câu, khi đang ở một kênh của họ."""
        here = scope.current()
        mine = next(o for o in await self.tree() if o["org_id"] == here.org_id)
        said = f" {' '.join(re.findall(r'\w+', text.lower()))} "

        def called(name: str) -> bool:
            return f" {' '.join(re.findall(r'\w+', name.lower()))} " in said

        brands = [b for b in mine["brands"] if b["state"] == "ACTIVE"]
        if any(b["brand_id"] == here.brand_id and called(b["name"]) for b in brands):
            return ""
        others = (b["name"] for b in brands if b["brand_id"] not in _UNNAMED | {here.brand_id})
        return next((name for name in others if called(name)), "")

    async def add_org(self, name: str, kind: str, note: str = "") -> str:
        org_id, now = ids.new_id("org"), clock.now().isoformat()

        async def _insert(conn: aiosqlite.Connection) -> None:
            await conn.execute(
                "INSERT INTO organizations(org_id, name, kind, note, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (org_id, name, kind, note, now, now),
            )
            await conn.execute(
                "INSERT INTO memberships(org_id, user_id, role) VALUES (?, 'user_owner', 'owner')",
                (org_id,),
            )
            await insert_audit(conn, action="org.create", target=org_id)

        await self._write(_insert)
        return org_id

    async def add_brand(self, org_id: str, name: str, profile: dict[str, Any]) -> str:
        brand_id, now = ids.new_id("brand"), clock.now().isoformat()

        async def _insert(conn: aiosqlite.Connection) -> None:
            cursor = await conn.execute(
                "SELECT 1 FROM organizations WHERE org_id = ? AND state = 'ACTIVE'", (org_id,)
            )
            if await cursor.fetchone() is None:
                raise DirectoryError("Không có tổ chức này")
            await conn.execute(
                "INSERT INTO brands(brand_id, org_id, name, profile_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (brand_id, org_id, name, _profile(profile), now, now),
            )
            await insert_audit(conn, action="brand.create", target=brand_id)

        await self._write(_insert)
        return brand_id

    async def change(self, table: str, key: str, values: dict[str, Any]) -> None:
        """`table` là "organizations" hoặc "brands"; cột nhận vào đã được API lọc."""
        column = {"organizations": "org_id", "brands": "brand_id"}[table]
        if values.get("state") == "ARCHIVED" and key in (scope.DEFAULT_ORG, scope.DEFAULT_BRAND):
            raise DirectoryError("Không lưu trữ được mục mặc định")
        if "profile" in values:
            values = {**values, "profile_json": _profile(values["profile"])}
            del values["profile"]
        sets = ", ".join(f"{c} = ?" for c in values)

        async def _update(conn: aiosqlite.Connection) -> None:
            cursor = await conn.execute(
                f"UPDATE {table} SET {sets}, updated_at = ? WHERE {column} = ?",  # noqa: S608 — tên cột do API định sẵn
                (*values.values(), clock.now().isoformat(), key),
            )
            if cursor.rowcount != 1:
                raise BrandMissing("Không có mục này")
            await insert_audit(
                conn, action=f"{column[:-3]}.change", target=key, detail={"fields": list(values)}
            )

        await self._write(_update)

    async def remove(self, brand_id: str) -> None:
        """Xóa hẳn một kênh cùng mọi dòng dữ liệu mang mã của nó (ADR-0076). Nơi gọi đã kiểm là
        kênh không gắn với tài khoản mạng xã hội, và đã xóa các việc cùng tệp."""
        if brand_id == scope.DEFAULT_BRAND:
            raise DirectoryError("Không xóa được kênh mặc định")

        async def _drop(conn: aiosqlite.Connection) -> None:
            await conn.execute("PRAGMA defer_foreign_keys = ON")
            mine = (brand_id,)
            await conn.execute(
                "DELETE FROM memory_vectors WHERE memory_id IN "
                "(SELECT memory_id FROM memory_items WHERE brand_id = ?)", mine)  # fmt: skip
            await conn.execute(
                "DELETE FROM kg_edges WHERE src IN "
                "(SELECT node_id FROM kg_nodes WHERE brand_id = ?) OR dst IN "
                "(SELECT node_id FROM kg_nodes WHERE brand_id = ?)", mine * 2)  # fmt: skip
            await conn.execute(
                "DELETE FROM schedule_runs WHERE schedule_id IN "
                "(SELECT schedule_id FROM schedules WHERE brand_id = ?)", mine)  # fmt: skip
            cursor = await conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            for (table,) in await cursor.fetchall():
                info = await conn.execute(f"PRAGMA table_info({table})")
                if "brand_id" in {r[1] for r in await info.fetchall()}:
                    await conn.execute(f"DELETE FROM {table} WHERE brand_id = ?", mine)  # noqa: S608 — tên bảng đọc từ chính CSDL
            await insert_audit(conn, action="brand.erase", target=brand_id)

        await self._write(_drop)

    async def remove_org(self, org_id: str) -> None:
        if org_id == scope.DEFAULT_ORG:
            raise DirectoryError("Không xóa được mục “Của tôi”")

        async def _drop(conn: aiosqlite.Connection) -> None:
            await conn.execute("DELETE FROM memberships WHERE org_id = ?", (org_id,))
            await conn.execute("DELETE FROM organizations WHERE org_id = ?", (org_id,))
            await insert_audit(conn, action="org.erase", target=org_id)

        await self._write(_drop)

    async def _write(self, work: Any) -> None:
        scope.require("admin")
        await self._store.write(work)
        self._cache.clear()


def _profile(values: dict[str, Any]) -> str:
    try:
        return json.dumps(clean_profile(values), ensure_ascii=False)
    except ValueError as exc:
        raise DirectoryError(str(exc)) from exc


def _wanted(headers: Headers) -> str:
    if headers.get(HEADER):
        return str(headers[HEADER])
    try:
        found = SimpleCookie(headers.get("cookie", "")).get(COOKIE)
    except CookieError:
        found = None
    return found.value if found is not None and found.value else scope.DEFAULT_BRAND


class BrandScope:
    """Mỗi yêu cầu API chạy trong đúng một thương hiệu: header, rồi cookie, rồi mặc định."""

    def __init__(self, app: ASGIApp, directory: Directory) -> None:
        self._app = app
        self._directory = directory

    async def __call__(self, http: HttpScope, receive: Receive, send: Send) -> None:
        if http["type"] != "http" or not http["path"].startswith("/v1/"):
            await self._app(http, receive, send)
            return
        try:
            found = await self._directory.scope_of(_wanted(Headers(scope=http)))
        except BrandMissing as exc:
            # Trình duyệt còn nhớ thương hiệu đã lưu trữ: bỏ cookie để lần sau về mặc định.
            reply = JSONResponse({"detail": str(exc), "code": "BRAND_MISSING"}, status_code=409)
            reply.delete_cookie(COOKIE)
            await reply(http, receive, send)
            return
        with scope.use(found):
            await self._app(http, receive, send)
