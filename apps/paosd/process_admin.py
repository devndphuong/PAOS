"""Xem chi tiết, đổi tên, xóa một việc — thư mục trên đĩa thay đổi TƯƠNG ỨNG (ADR-0041).

Xóa là xóa hẳn cả tệp, sự kiện và quyết định của việc đó, vì chúng chứa nội dung người dùng đã viết
(ADR-0076). Sổ chi phí được giữ: chỉ có số tiền, không có nội dung."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiosqlite

from apps.paosd.job_folder import folder_name
from apps.paosd.trash import Rows, Trash, TrashError
from kernel import scope
from kernel.state.db import StateStore

_DONE = {"SUCCEEDED", "FAILED", "FAILED_FINAL", "CANCELLED", "COMPENSATED"}
_OWNED = ("processes", "process_transitions", "tasks", "checkpoints", "artifacts", "approvals",
          "events", "decisions")  # fmt: skip


async def _dicts(
    conn: aiosqlite.Connection, table: str, column: str, value: str
) -> list[dict[str, Any]]:
    cursor = await conn.execute(
        f"SELECT * FROM {table} WHERE {column} = ?",  # noqa: S608 — tên bảng, cột cố định
        (value,),
    )
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, r, strict=True)) for r in await cursor.fetchall()]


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
    def __init__(self, store: StateStore, workspace_root: Path, trash: Trash) -> None:
        self._store = store
        self._trash = trash
        self._root = workspace_root.resolve()

    async def _row(self, pid: int) -> _Row:
        brand = scope.require("read").brand_id

        async def _select(conn: aiosqlite.Connection) -> _Row | None:
            cursor = await conn.execute(
                "SELECT process_id, pid, job_id, name, state FROM processes "
                "WHERE pid = ? AND brand_id = ?",
                (pid, brand),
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

    async def _rows(self, row: _Row) -> Rows:
        """Mọi dòng dữ liệu của một việc, để thùng rác khôi phục lại được nguyên vẹn."""

        async def _select(conn: aiosqlite.Connection) -> Rows:
            out: Rows = {}
            for table in _OWNED:
                out[table] = await _dicts(conn, table, "process_id", row.process_id)
            out["event_deliveries"] = [
                x
                for e in out["events"]
                for x in await _dicts(conn, "event_deliveries", "event_id", e["event_id"])
            ]
            cursor = await conn.execute(
                "SELECT COUNT(*) FROM processes WHERE job_id = ?", (row.job_id,)
            )
            shared = await cursor.fetchone()
            if shared is not None and shared[0] == 1:
                out["jobs"] = await _dicts(conn, "jobs", "job_id", row.job_id)
            return out

        return await self._store.read(_select)

    async def delete(self, pid: int) -> dict[str, Any]:
        row = await self._row(pid)
        self._require_done(row)
        dirs = self._job_dirs(row, await self._files(row.process_id))
        paths = [*dirs, self._root / "projects" / row.process_id]
        item = await self._discard("process", f"{row.pid} {row.name}", paths, await self._rows(row))
        return {"deleted": row.pid, "folders": [str(d) for d in dirs], "trash_id": item["id"]}

    async def delete_artifact(self, artifact_id: str) -> dict[str, Any]:
        rows = await self._store.read(
            lambda conn: _dicts(conn, "artifacts", "artifact_id", artifact_id)
        )
        if not rows or rows[0]["brand_id"] != scope.require("write").brand_id:
            raise ProcessMissing("Không có sản phẩm này")
        target = (self._root / rows[0]["path"]).resolve()
        inside = [target] if self._root in target.parents else []
        item = await self._discard("artifact", str(rows[0]["path"]), inside, {"artifacts": rows})
        return {"deleted": artifact_id, "trash_id": item["id"]}

    async def id_of(self, pid: int) -> str:
        return (await self._row(pid)).process_id

    async def videos_of(self, pid: int) -> list[Path]:
        files = await self._files((await self._row(pid)).process_id)
        return [self._root / f["path"] for f in files if str(f["mime"]).startswith("video/")]

    async def artifact_of(self, artifact_id: str) -> tuple[str, Path, str]:
        """(mã việc, đường dẫn, loại tệp) của một sản phẩm thuộc kênh hiện tại."""
        rows = await self._store.read(
            lambda conn: _dicts(conn, "artifacts", "artifact_id", artifact_id)
        )
        if not rows or rows[0]["brand_id"] != scope.require("read").brand_id:
            raise ProcessMissing("Không có sản phẩm này")
        return rows[0]["process_id"], self._root / rows[0]["path"], str(rows[0]["mime"] or "")

    async def _discard(
        self, kind: str, label: str, paths: list[Path], rows: Rows
    ) -> dict[str, Any]:
        try:
            return await self._trash.put(kind, label, paths, rows)
        except TrashError as exc:
            raise ProcessBusy(str(exc)) from exc

    def _require_done(self, row: _Row) -> None:
        if row.state not in _DONE:
            raise ProcessBusy(f"Việc PID {row.pid} đang {row.state} — hủy hoặc chờ xong đã")
