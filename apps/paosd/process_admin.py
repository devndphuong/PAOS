"""Xem chi tiết, đổi tên, xóa một việc — thư mục trên đĩa thay đổi TƯƠNG ỨNG (ADR-0041).

Nhật ký sự kiện, Decision Record và sổ chi phí được GIỮ (lịch sử kiểm toán, doc 05); thứ bị xóa
là việc, sản phẩm và file của nó."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiosqlite

from apps.paosd.job_folder import folder_name
from kernel.state.db import StateStore

_DONE = {"SUCCEEDED", "FAILED", "FAILED_FINAL", "CANCELLED", "COMPENSATED"}


class ProcessBusy(RuntimeError):
    pass


class ProcessMissing(LookupError):
    pass


@dataclass(frozen=True)
class _Row:
    process_id: str
    pid: int
    job_id: str
    name: str
    state: str


class ProcessAdmin:
    def __init__(self, store: StateStore, workspace_root: Path) -> None:
        self._store = store
        self._root = workspace_root.resolve()

    async def _row(self, pid: int) -> _Row:
        async def _select(conn: aiosqlite.Connection) -> _Row | None:
            cursor = await conn.execute(
                "SELECT process_id, pid, job_id, name, state FROM processes WHERE pid = ?", (pid,)
            )
            r = await cursor.fetchone()
            return None if r is None else _Row(r[0], int(r[1]), r[2], r[3] or "", r[4])

        row = await self._store.read(_select)
        if row is None:
            raise ProcessMissing(f"Không có việc PID {pid}")
        return row

    async def _files(self, process_id: str) -> list[dict[str, Any]]:
        async def _select(conn: aiosqlite.Connection) -> list[dict[str, Any]]:
            cursor = await conn.execute(
                "SELECT artifact_id, type, path, mime, bytes FROM artifacts "
                "WHERE process_id = ? ORDER BY created_at",
                (process_id,),
            )
            keys = ("artifact_id", "type", "path", "mime", "bytes")
            return [dict(zip(keys, r, strict=True)) for r in await cursor.fetchall()]

        return await self._store.read(_select)

    def _job_dirs(self, row: _Row, files: list[dict[str, Any]]) -> list[Path]:
        """Thư mục riêng của việc này: `artifacts/<thư mục>` — không bao giờ ra ngoài artifacts/."""
        base = self._root / "artifacts"
        names = {folder_name(row.pid, row.name), row.process_id}
        for f in files:
            parts = Path(str(f["path"]).replace("\\", "/")).parts
            if len(parts) > 2 and parts[0] == "artifacts":  # noqa: PLR2004 — artifacts/<dir>/<file>
                names.add(parts[1])
        return [base / n for n in sorted(names) if n not in ("", ".", "..") and (base / n).is_dir()]

    async def detail(self, pid: int) -> dict[str, Any]:
        row = await self._row(pid)

        async def _select(conn: aiosqlite.Connection) -> tuple[Any, Any]:
            cursor = await conn.execute(
                "SELECT j.spec_json, p.error_json FROM processes p JOIN jobs j USING (job_id) "
                "WHERE p.process_id = ?",
                (row.process_id,),
            )
            r = await cursor.fetchone()
            return (None, None) if r is None else (r[0], r[1])

        spec_json, error_json = await self._store.read(_select)
        spec = json.loads(spec_json or "{}")
        project = (spec.get("toon") or {}).get("project") or {}
        files = await self._files(row.process_id)
        dirs = self._job_dirs(row, files)
        return {
            "pid": row.pid,
            "name": row.name,
            "state": row.state,
            "text": spec.get("text") or spec.get("topic") or project.get("text") or "",
            "media": [Path(str(m)).name for m in spec.get("media") or []],
            "toon": str(project.get("id") or ""),
            "folder": str(dirs[0]) if dirs else "",
            "error": json.loads(error_json) if error_json else None,
            "files": files,
        }

    async def rename(self, pid: int, new_name: str) -> dict[str, Any]:
        row = await self._row(pid)
        self._require_done(row)
        files = await self._files(row.process_id)
        target = folder_name(row.pid, new_name)
        base = self._root / "artifacts"
        moved: list[str] = []
        for source in self._job_dirs(row, files):
            if source.name == target:
                continue
            if (base / target).exists():
                raise ProcessBusy(f"Thư mục '{target}' đã tồn tại")
            try:
                source.rename(base / target)
            except OSError as exc:  # vd file đang mở trong trình phát video
                raise ProcessBusy(
                    f"Không đổi được tên thư mục (đóng file đang mở rồi thử lại): {exc}"
                ) from exc
            moved.append(source.name)

        async def _update(conn: aiosqlite.Connection) -> None:
            await conn.execute(
                "UPDATE processes SET name = ? WHERE process_id = ?", (new_name, row.process_id)
            )
            for f in files:
                parts = Path(str(f["path"]).replace("\\", "/")).parts
                if len(parts) > 2 and parts[1] in moved:  # noqa: PLR2004
                    path = str(Path(parts[0], target, *parts[2:]))
                    await conn.execute(
                        "UPDATE artifacts SET path = ? WHERE artifact_id = ?",
                        (path, f["artifact_id"]),
                    )

        await self._store.write(_update)
        return await self.detail(pid)

    async def delete(self, pid: int) -> dict[str, Any]:
        row = await self._row(pid)
        self._require_done(row)
        files = await self._files(row.process_id)
        dirs = self._job_dirs(row, files)
        for directory in dirs:
            try:
                shutil.rmtree(directory)
            except OSError as exc:
                raise ProcessBusy(
                    f"Không xóa được thư mục (đóng file đang mở rồi thử lại): {exc}"
                ) from exc

        async def _delete(conn: aiosqlite.Connection) -> None:
            for table in (
                "artifacts",
                "tasks",
                "checkpoints",
                "process_transitions",
                "processes",
            ):
                await conn.execute(
                    f"DELETE FROM {table} WHERE process_id = ?",  # noqa: S608 — tên bảng cố định
                    (row.process_id,),
                )
            await conn.execute(
                "DELETE FROM jobs WHERE job_id = ? "
                "AND NOT EXISTS (SELECT 1 FROM processes WHERE job_id = ?)",
                (row.job_id, row.job_id),
            )

        await self._store.write(_delete)
        return {"deleted": row.pid, "folders": [str(d) for d in dirs]}

    async def delete_artifact(self, artifact_id: str) -> dict[str, Any]:
        async def _select(conn: aiosqlite.Connection) -> str | None:
            cursor = await conn.execute(
                "SELECT path FROM artifacts WHERE artifact_id = ?", (artifact_id,)
            )
            r = await cursor.fetchone()
            return None if r is None else str(r[0])

        path = await self._store.read(_select)
        if path is None:
            raise ProcessMissing("Không có sản phẩm này")
        target = (self._root / path).resolve()
        if self._root in target.parents:
            try:
                target.unlink(missing_ok=True)
            except OSError as exc:
                raise ProcessBusy(f"Không xóa được file (đóng file đang mở): {exc}") from exc

        async def _delete(conn: aiosqlite.Connection) -> None:
            await conn.execute("DELETE FROM artifacts WHERE artifact_id = ?", (artifact_id,))

        await self._store.write(_delete)
        return {"deleted": artifact_id}

    def _require_done(self, row: _Row) -> None:
        if row.state not in _DONE:
            raise ProcessBusy(f"Việc PID {row.pid} đang {row.state} — hủy hoặc chờ xong đã")
