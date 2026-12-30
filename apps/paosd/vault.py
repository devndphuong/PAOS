"""Kho bí mật (doc 09 §6, ADR-0066): token nằm trong kho mật khẩu của hệ điều hành.

Trên Windows đó là Credential Manager, mã hóa theo tài khoản Windows của bạn. Cơ sở dữ liệu chỉ giữ
TÊN, nên bản sao lưu và bản xuất không bao giờ chứa token. Đọc theo `secret://<phạm vi>/<tên>`."""

from __future__ import annotations

import asyncio
import re

import aiosqlite
import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from kernel import clock
from kernel.permission.guard import insert_audit
from kernel.state.db import StateStore

_SERVICE = "PAOS"
_REF = re.compile(r"secret://[a-z0-9][a-z0-9_./-]{2,180}")
# Windows giới hạn 2560 byte mỗi mục (UTF-16), token OAuth có thể dài hơn nên phải cắt.
_PART = 1000
_MAX = 16_000


class VaultError(RuntimeError):
    pass


def _entry(ref: str, part: int) -> str:
    return f"{ref}#{part}"


class Vault:
    def __init__(self, store: StateStore) -> None:
        self._store = store

    async def put(self, ref: str, value: str) -> None:
        if not _REF.fullmatch(ref):
            raise VaultError(f"Tên bí mật không hợp lệ: {ref}")
        if not value or len(value) > _MAX:
            raise VaultError("Bí mật rỗng hoặc quá dài")
        before = await self._parts(ref)
        chunks = [value[i : i + _PART] for i in range(0, len(value), _PART)]
        try:
            for n, chunk in enumerate(chunks):
                await asyncio.to_thread(keyring.set_password, _SERVICE, _entry(ref, n), chunk)
        except KeyringError as exc:
            raise VaultError("Kho mật khẩu của máy không nhận bí mật này") from exc
        await self._drop(ref, range(len(chunks), before))
        now = clock.now().isoformat()

        async def _save(conn: aiosqlite.Connection) -> None:
            await conn.execute(
                "INSERT INTO secret_refs(ref, parts, created_at, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(ref) DO UPDATE SET parts = excluded.parts, "
                "updated_at = excluded.updated_at",
                (ref, len(chunks), now, now),
            )
            await insert_audit(conn, action="secret.put", target=ref)

        await self._store.write(_save)

    async def get(self, ref: str) -> str:
        parts = await self._parts(ref)
        if parts == 0:
            raise VaultError(f"Chưa lưu bí mật {ref}")
        try:
            found = [
                await asyncio.to_thread(keyring.get_password, _SERVICE, _entry(ref, n))
                for n in range(parts)
            ]
        except KeyringError as exc:
            raise VaultError("Không mở được kho mật khẩu của máy") from exc
        if None in found:
            raise VaultError(f"Bí mật {ref} đã bị xóa khỏi kho mật khẩu của máy, cần kết nối lại")
        return "".join(str(x) for x in found)

    async def delete(self, ref: str) -> None:
        await self._drop(ref, range(await self._parts(ref)))

        async def _forget(conn: aiosqlite.Connection) -> None:
            await conn.execute("DELETE FROM secret_refs WHERE ref = ?", (ref,))
            await insert_audit(conn, action="secret.delete", target=ref)

        await self._store.write(_forget)

    async def refs(self, prefix: str = "secret://") -> list[str]:
        async def _select(conn: aiosqlite.Connection) -> list[str]:
            cursor = await conn.execute("SELECT ref FROM secret_refs ORDER BY ref")
            return [r[0] for r in await cursor.fetchall() if r[0].startswith(prefix)]

        return await self._store.read(_select)

    async def _parts(self, ref: str) -> int:
        async def _select(conn: aiosqlite.Connection) -> int:
            cursor = await conn.execute("SELECT parts FROM secret_refs WHERE ref = ?", (ref,))
            row = await cursor.fetchone()
            return 0 if row is None else int(row[0])

        return await self._store.read(_select)

    @staticmethod
    async def _drop(ref: str, parts: range) -> None:
        for n in parts:
            try:
                await asyncio.to_thread(keyring.delete_password, _SERVICE, _entry(ref, n))
            except PasswordDeleteError:
                pass  # đã bị xóa tay ở Credential Manager
            except KeyringError as exc:
                raise VaultError("Không xóa được khỏi kho mật khẩu của máy") from exc
