"""Thư mục kết quả đặt theo TÊN VIỆC (ADR-0041): `artifacts/<pid>-<ten-khong-dau>/`."""

from __future__ import annotations

import re
import unicodedata

import aiosqlite

from kernel.state.db import StateStore

_MAX_SLUG = 50


def slug(name: str) -> str:
    text = unicodedata.normalize("NFKD", name.replace("đ", "d").replace("Đ", "D"))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:_MAX_SLUG].strip("-") or "viec"


def folder_name(pid: int, name: str) -> str:
    return f"{pid:04d}-{slug(name)}"  # pid ở đầu nên trùng tên vẫn không trùng thư mục


async def folder_for(store: StateStore, process_id: str) -> str:
    async def _select(conn: aiosqlite.Connection) -> str:
        cursor = await conn.execute(
            "SELECT pid, name FROM processes WHERE process_id = ?", (process_id,)
        )
        row = await cursor.fetchone()
        return process_id if row is None else folder_name(int(row[0]), str(row[1] or ""))

    return await store.read(_select)
