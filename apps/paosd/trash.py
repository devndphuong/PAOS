"""Thùng rác (ADR-0012, ADR-0061): xóa = chuyển file vào `<data_dir>/trash/<ngày>/<mã>/`, giữ lại
các dòng dữ liệu để khôi phục được, và luôn ghi `audit_log`. Quá 30 ngày mới dọn hẳn.

Ứng dụng chạy với `keep=False` (ADR-0076): chủ máy muốn xóa là mất thật. Vẫn đi qua thư mục trung
gian để lỡ hỏng giữa chừng thì trả lại được, xong là xóa hẳn khỏi ổ đĩa."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
from datetime import date, timedelta
from functools import partial
from pathlib import Path
from typing import Any

import aiosqlite

from kernel import clock, ids, scope
from kernel.permission.guard import insert_audit
from kernel.state.db import StateStore

KEEP_DAYS = 30
_ID = re.compile(r"trash_[0-9A-Z]{26}")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
# Thứ tự chèn lại khi khôi phục: bảng cha trước. Xóa thì đi ngược lại.
_TABLES = (
    "jobs",
    "processes",
    "process_transitions",
    "tasks",
    "checkpoints",
    "artifacts",
    "approvals",
    "events",
    "event_deliveries",
    "decisions",
)
Rows = dict[str, list[dict[str, Any]]]


class TrashError(RuntimeError):
    """Không chuyển được vào thùng rác hoặc không khôi phục được."""


class TrashMissing(LookupError):
    pass


def _brand(manifest: dict[str, Any]) -> str:
    """Mục xóa từ trước khi có thương hiệu thì thuộc thương hiệu mặc định."""
    return str(manifest.get("brand_id") or scope.DEFAULT_BRAND)


def _move_all(pairs: list[tuple[Path, Path]]) -> None:
    """Chuyển hết hoặc không chuyển gì: lỗi giữa chừng thì trả lại những cái đã chuyển."""
    done: list[tuple[Path, Path]] = []
    try:
        for source, target in pairs:
            target.parent.mkdir(parents=True, exist_ok=True)
            source.rename(target)
            done.append((source, target))
    except OSError:
        for source, target in reversed(done):
            target.rename(source)
        raise


class Trash:
    def __init__(self, store: StateStore | None, root: Path, *, keep: bool = True) -> None:
        self._store = store
        self._keep = keep
        self._root = root.resolve()
        self._dir = self._root / "trash"

    async def put(
        self, kind: str, label: str, paths: list[Path], rows: Rows | None = None
    ) -> dict[str, Any]:
        """Chuyển file rồi mới xóa dòng dữ liệu; ghi dữ liệu lỗi thì trả file về chỗ cũ."""
        rows = rows or {}
        item_id = ids.new_id("trash")
        now = clock.now()
        folder = self._dir / now.date().isoformat() / item_id
        relative = [p.resolve().relative_to(self._root).as_posix() for p in paths if p.exists()]
        manifest = {
            "id": item_id,
            "kind": kind,
            "label": label,
            "at": now.isoformat(),
            "brand_id": scope.require("write").brand_id,
            "paths": relative,
            "rows": rows,
            "erase": not self._keep,
        }
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
        )
        pairs = [(self._root / r, folder / "files" / r) for r in relative]
        try:
            await asyncio.to_thread(_move_all, pairs)
        except OSError as exc:  # vd file đang mở trong trình phát video
            shutil.rmtree(folder, ignore_errors=True)
            raise TrashError(f"Đóng file đang mở rồi thử lại: {exc}") from exc
        try:
            await self._write(lambda conn: self._forget(conn, kind, label, item_id, rows))
        except Exception:
            await asyncio.to_thread(_move_all, [(b, a) for a, b in pairs])
            shutil.rmtree(folder, ignore_errors=True)
            raise
        if not self._keep:  # tệp còn bị giữ thì nhịp dọn hằng ngày xóa nốt
            await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)
        return self._summary(manifest)

    async def _forget(
        self, conn: aiosqlite.Connection, kind: str, label: str, item_id: str, rows: Rows
    ) -> None:
        for process in rows.get("processes", []):
            # Việc vừa xong có thể ghi thêm vài dòng nhật ký sau lúc ta đọc; xóa cả chúng.
            mine = (process["process_id"],)
            await conn.execute(
                "DELETE FROM event_deliveries WHERE event_id IN "
                "(SELECT event_id FROM events WHERE process_id = ?)",
                mine,
            )
            for table in ("process_transitions", "tasks", "checkpoints", "events"):
                await conn.execute(f"DELETE FROM {table} WHERE process_id = ?", mine)  # noqa: S608 — tên bảng cố định
        for table in reversed(_TABLES):
            keys = await self._keys(conn, table) if rows.get(table) else []
            where = " AND ".join(f"{k} = ?" for k in keys)
            for row in rows.get(table, []):
                await conn.execute(
                    f"DELETE FROM {table} WHERE {where}",  # noqa: S608 — tên bảng, cột cố định
                    [row[k] for k in keys],
                )
        # Xóa hẳn thì nhật ký cũng không giữ tên, chỉ giữ việc "đã xóa một thứ loại này".
        await insert_audit(
            conn,
            action=f"{kind}.{'trash' if self._keep else 'erase'}",
            target=label if self._keep else item_id,
            detail={"trash_id": item_id},
        )

    @staticmethod
    async def _keys(conn: aiosqlite.Connection, table: str) -> list[str]:
        cursor = await conn.execute(f"PRAGMA table_info({table})")
        return [r[1] for r in await cursor.fetchall() if r[5]]

    def list(self) -> list[dict[str, Any]]:
        found = [self._read(p) for p in self._dir.glob("*/*/manifest.json")]
        mine = [
            self._summary(m)
            for m in found
            if _brand(m) == scope.require("read").brand_id and not m.get("erase")
        ]
        return sorted(mine, key=lambda m: str(m["at"]), reverse=True)

    async def restore(self, item_id: str) -> dict[str, Any]:
        folder = self._folder(item_id)
        manifest = self._read(folder / "manifest.json")
        if _brand(manifest) != scope.require("write").brand_id:
            raise TrashMissing("Không có mục này trong thùng rác")
        pairs = [(folder / "files" / r, self._root / r) for r in manifest["paths"]]
        taken = [str(t) for _s, t in pairs if t.exists()]
        if taken:
            raise TrashError(f"Chỗ cũ đã có file khác: {taken[0]}")
        try:
            await asyncio.to_thread(_move_all, pairs)
        except OSError as exc:
            raise TrashError(f"Không chuyển lại được: {exc}") from exc
        try:
            await self._write(lambda conn: self._bring_back(conn, manifest))
        except aiosqlite.Error as exc:
            await asyncio.to_thread(_move_all, [(b, a) for a, b in pairs])
            raise TrashError(f"Không khôi phục được dữ liệu: {exc}") from exc
        shutil.rmtree(folder, ignore_errors=True)
        return self._summary(manifest)

    async def _bring_back(self, conn: aiosqlite.Connection, manifest: dict[str, Any]) -> None:
        for table in _TABLES:
            cursor = await conn.execute(f"PRAGMA table_info({table})")
            known = {r[1] for r in await cursor.fetchall()}
            for raw in manifest["rows"].get(table, []):
                row = {k: v for k, v in raw.items() if k in known}
                if "brand_id" in known:
                    row.setdefault("brand_id", _brand(manifest))
                marks = ", ".join("?" for _ in row)
                await conn.execute(
                    f"INSERT INTO {table}({', '.join(row)}) VALUES ({marks})",  # noqa: S608 — cột đã lọc theo schema thật
                    list(row.values()),
                )
        await insert_audit(
            conn,
            action=f"{manifest['kind']}.restore",
            target=manifest["label"],
            detail={"trash_id": manifest["id"]},
        )

    async def empty(self) -> int:
        """Xóa hẳn mọi thứ đang nằm trong thùng rác của kênh hiện tại."""
        mine = [m["id"] for m in self.list()]
        for item_id in mine:
            await asyncio.to_thread(shutil.rmtree, self._folder(item_id))
        await self._write(partial(insert_audit, action="trash.empty", target=str(len(mine))))
        return len(mine)

    async def purge_expired(self, keep_days: int = KEEP_DAYS) -> int:
        """Dọn hẳn các ngày quá hạn (ADR-0012). Chỉ đụng thư mục đúng dạng ngày do ta tạo."""
        for path in list(self._dir.glob("*/*/manifest.json")):
            if self._read(path).get("erase"):
                await asyncio.to_thread(shutil.rmtree, path.parent, ignore_errors=True)
        limit = clock.now().date() - timedelta(days=keep_days)
        old = [
            d
            for d in (self._dir.iterdir() if self._dir.is_dir() else [])
            if _DAY.fullmatch(d.name) and date.fromisoformat(d.name) < limit
        ]
        for day in old:
            await asyncio.to_thread(shutil.rmtree, day)
            await self._write(partial(insert_audit, action="trash.purge", target=day.name))
        return len(old)

    async def _write(self, work: Any) -> None:
        if self._store is not None:
            await self._store.write(work)

    def _folder(self, item_id: str) -> Path:
        found = list(self._dir.glob(f"*/{item_id}")) if _ID.fullmatch(item_id) else []
        if not found:
            raise TrashMissing("Không có mục này trong thùng rác")
        return found[0]

    @staticmethod
    def _read(path: Path) -> dict[str, Any]:
        return dict(json.loads(path.read_text(encoding="utf-8")))

    @staticmethod
    def _summary(manifest: dict[str, Any]) -> dict[str, Any]:
        return {k: manifest[k] for k in ("id", "kind", "label", "at", "paths")}
