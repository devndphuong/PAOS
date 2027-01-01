"""Kho bản ghi nghiệp vụ: dự án → chiến dịch → nội dung → biến thể, tài khoản (ADR-0067).

Một lớp cho mọi bảng vì chúng chỉ khác nhau ở cột. MỌI câu lệnh đều kèm `org_id` và `brand_id` của
phạm vi hiện tại; bản ghi của thương hiệu khác coi như không tồn tại. Khóa ngoại ghép ở cơ sở dữ
liệu chặn lần nữa việc trỏ sang thương hiệu khác."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

import aiosqlite

from kernel import clock, ids, scope
from kernel.state.db import StateStore


class RecordMissing(LookupError):
    pass


class RecordRefused(ValueError):
    pass


@dataclass(frozen=True)
class Table:
    name: str
    key: str
    prefix: str
    columns: frozenset[str]
    order: str = "created_at"


def _table(name: str, key: str, prefix: str, columns: str, order: str = "created_at") -> Table:
    return Table(name, key, prefix, frozenset(columns.split()), order)


PROJECTS = _table("projects", "project_id", "proj", "name goal state")
CAMPAIGNS = _table(
    "campaigns",
    "campaign_id",
    "camp",
    "project_id name goal platforms starts_on ends_on state",
)
CONTENTS = _table(
    "contents",
    "content_id",
    "cont",
    "campaign_id title brief body kind planned_at process_id attempts error state",
    "planned_at, created_at",
)
VARIANTS = _table(
    "content_variants", "variant_id", "var", "content_id platform title caption hashtags aspect"
)
ACCOUNTS = _table(
    "social_accounts",
    "account_id",
    "acct",
    "platform handle external_id secret_ref capabilities state",
)
MESSAGES = _table(
    "manager_messages", "message_id", "msg", "request kind reply process_id", "created_at DESC"
)
PUBLICATIONS = _table(
    "publications",
    "publication_id",
    "pub",
    "content_id variant_id account_id platform aspect path sha256 options publish_at next_at state "
    "stage ticket url evidence attempts error",
    "publish_at, created_at",
)
METRICS = _table(
    "metrics",
    "metric_id",
    "met",
    "publication_id seen_at age_hours views likes comments shares watched",
    "seen_at",
)
_JSON = frozenset(
    {"platforms", "body", "hashtags", "capabilities", "options", "ticket", "evidence"}
)


def _pack(table: Table, values: dict[str, Any]) -> dict[str, Any]:
    unknown = set(values) - table.columns
    if unknown:
        raise RecordRefused(f"Cột không hợp lệ: {', '.join(sorted(unknown))}")
    return {
        (f"{k}_json" if k in _JSON else k): json.dumps(v, ensure_ascii=False) if k in _JSON else v
        for k, v in values.items()
    }


def _unpack(names: list[str], row: Any) -> dict[str, Any]:
    out = {}
    for name, value in zip(names, row, strict=True):
        plain = name.removesuffix("_json")
        out[plain] = json.loads(value) if plain != name else value
    return out


class Records:
    def __init__(self, store: StateStore) -> None:
        self._store = store

    async def ensure(self, table: Table, key: str, **values: Any) -> dict[str, Any]:
        """Tạo với mã định sẵn; đã có rồi thì trả bản đang có, không ghi đè."""
        found = await self.find(table, **{table.key: key})
        return found[0] if found else await self._insert(table, key, values)

    async def add(self, table: Table, **values: Any) -> dict[str, Any]:
        return await self._insert(table, ids.new_id(table.prefix), values)

    async def _insert(self, table: Table, key: str, values: dict[str, Any]) -> dict[str, Any]:
        owner = scope.require("write")
        now = clock.now().isoformat()
        row = {
            table.key: key,
            "org_id": owner.org_id,
            "brand_id": owner.brand_id,
            **_pack(table, values),
            "created_at": now,
            "updated_at": now,
        }
        marks = ", ".join("?" for _ in row)
        sql = f"INSERT INTO {table.name}({', '.join(row)}) VALUES ({marks})"  # noqa: S608 — tên cột đã đối chiếu
        await self._write(sql, tuple(row.values()))
        return await self.get(table, key)

    async def get(self, table: Table, key: str) -> dict[str, Any]:
        found = await self.find(table, **{table.key: key})
        if not found:
            raise RecordMissing("Không có mục này")
        return found[0]

    async def find(self, table: Table, limit: int = 500, **where: Any) -> list[dict[str, Any]]:
        """Lọc bằng nhau theo cột; giá trị là danh sách thì khớp một trong các giá trị."""
        owner = scope.require("read")
        if set(where) - table.columns - {table.key}:
            raise RecordRefused("Cột lọc không hợp lệ")
        sql = f"SELECT * FROM {table.name} WHERE org_id = ? AND brand_id = ?"  # noqa: S608 — tên bảng cố định
        params: list[Any] = [owner.org_id, owner.brand_id]
        for column, value in where.items():
            options = list(value) if isinstance(value, list | tuple) else [value]
            sql += f" AND {column} IN ({', '.join('?' for _ in options)})"
            params += options
        sql += f" ORDER BY {table.order} LIMIT ?"

        async def _select(conn: aiosqlite.Connection) -> list[dict[str, Any]]:
            cursor = await conn.execute(sql, (*params, limit))
            names = [d[0] for d in cursor.description]
            return [_unpack(names, r) for r in await cursor.fetchall()]

        return await self._store.read(_select)

    async def change(self, table: Table, key: str, **values: Any) -> dict[str, Any]:
        owner = scope.require("write")
        row = {**_pack(table, values), "updated_at": clock.now().isoformat()}
        sets = ", ".join(f"{c} = ?" for c in row)
        sql = (
            f"UPDATE {table.name} SET {sets} "  # noqa: S608 — tên cột đã đối chiếu
            f"WHERE {table.key} = ? AND org_id = ? AND brand_id = ?"
        )
        changed = await self._write(sql, (*row.values(), key, owner.org_id, owner.brand_id))
        if changed != 1:
            raise RecordMissing("Không có mục này")
        return await self.get(table, key)

    async def _write(self, sql: str, params: tuple[Any, ...]) -> int:
        async def _run(conn: aiosqlite.Connection) -> int:
            return (await conn.execute(sql, params)).rowcount

        try:
            return await self._store.write(_run)
        except sqlite3.IntegrityError as exc:
            raise RecordRefused("Dữ liệu trỏ tới mục không có trong thương hiệu này") from exc
