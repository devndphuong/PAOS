"""Chờ người duyệt (doc 09 §3, ADR-0065).

Bước `kind: approval` trong workflow tạo một yêu cầu rồi việc chuyển sang WAITING: không giữ chỗ
chạy, không giữ GPU, sống qua khởi động lại. Duyệt hay từ chối đều đưa việc trở lại hàng đợi; các
bước trước đó đã lưu kết quả nên không chạy lại (ADR-0062). Im lặng không bao giờ là đồng ý: hết
hạn là từ chối."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import aiosqlite

from kernel import clock, ids, scope
from kernel.events.bus import EventBus
from kernel.events.types import EventType
from kernel.permission.guard import PermissionTier, insert_audit
from kernel.process.manager import ProcessManager, ProcessState
from kernel.state.db import StateStore

DEFAULT_TIMEOUT_H = 24.0
_COLUMNS = (
    "approval_id, process_id, step_id, title, detail_json, state, requested_at, expires_at, "
    "decided_at, note"
)
Requeue = Callable[[str], Awaitable[None]]


class ApprovalMissing(LookupError):
    pass


class ApprovalClosed(RuntimeError):
    pass


@dataclass(frozen=True)
class Approval:
    approval_id: str
    process_id: str
    step_id: str
    title: str
    detail: dict[str, Any]
    state: str
    requested_at: str
    expires_at: str
    decided_at: str | None
    note: str | None


def _approval(row: Any) -> Approval:
    return Approval(*row[:4], json.loads(row[4]), *row[5:])


def _fingerprint(title: str, detail: dict[str, Any]) -> str:
    raw = json.dumps([title, detail], sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(raw.encode()).hexdigest()


class Approvals:
    def __init__(self, store: StateStore, events: EventBus, manager: ProcessManager) -> None:
        self._store = store
        self._events = events
        self._manager = manager

    async def ask(
        self, process_id: str, step_id: str, title: str, detail: dict[str, Any], hours: float
    ) -> Approval:
        """Yêu cầu cho ĐÚNG nội dung này; đã hỏi rồi thì trả lại yêu cầu cũ kèm quyết định."""
        content = _fingerprint(title, detail)
        now = clock.now()
        fresh = ids.new_id("appr")

        async def _ask(conn: aiosqlite.Connection) -> tuple[Approval, Any]:
            # Đã từ chối là xong. Việc chạy tiếp sau khi nâng cấp có thể viết lại nội dung hơi khác;
            # đó không phải cớ để hỏi lại điều người dùng vừa từ chối (ADR-0076).
            cursor = await conn.execute(
                f"SELECT {_COLUMNS} FROM approvals "  # noqa: S608 — cột cố định
                "WHERE process_id = ? AND step_id = ? AND state = 'DENIED' "
                "ORDER BY decided_at DESC LIMIT 1",
                (process_id, step_id),
            )
            denied = await cursor.fetchone()
            if denied is not None:
                return _approval(denied), None
            created = await conn.execute(
                "INSERT OR IGNORE INTO approvals(approval_id, process_id, step_id, title, "
                "detail_json, content_hash, state, requested_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)",
                (
                    fresh,
                    process_id,
                    step_id,
                    title,
                    json.dumps(detail, ensure_ascii=False),
                    content,
                    now.isoformat(),
                    (now + timedelta(hours=hours)).isoformat(),
                ),
            )
            cursor = await conn.execute(
                f"SELECT {_COLUMNS} FROM approvals "  # noqa: S608 — cột cố định
                "WHERE process_id = ? AND step_id = ? AND content_hash = ?",
                (process_id, step_id, content),
            )
            found = _approval(await cursor.fetchone())
            if created.rowcount != 1:
                return found, None
            envelope = await self._events.build_and_insert(
                conn,
                EventType.PERMISSION_APPROVAL_REQUESTED.value,
                source="paosd.approvals",
                payload={
                    "approval_id": fresh,
                    "action": "workflow.approval",
                    "actor": process_id,
                    "target": step_id,
                },
                process_id=process_id,
            )
            return found, envelope

        found, envelope = await self._store.write(_ask)
        if envelope is not None:
            await self._events.dispatch(envelope)
        return found

    async def pending(self) -> list[dict[str, Any]]:
        """Chỉ những yêu cầu mà việc của nó còn đang chờ (việc đã hủy thì không hỏi nữa)."""
        brand = scope.require("read").brand_id

        async def _select(conn: aiosqlite.Connection) -> list[dict[str, Any]]:
            columns = ", ".join(f"a.{c}" for c in _COLUMNS.split(", "))
            cursor = await conn.execute(
                f"SELECT {columns}, p.pid, p.name FROM approvals a "  # noqa: S608 — cột cố định
                "JOIN processes p USING (process_id) "
                "WHERE a.state = 'PENDING' AND p.state = 'WAITING' AND p.brand_id = ? "
                "ORDER BY a.requested_at",
                (brand,),
            )
            return [
                {**vars(_approval(r[:10])), "pid": r[10], "job": r[11]}
                for r in await cursor.fetchall()
            ]

        return await self._store.read(_select)

    async def decide(self, approval_id: str, approved: bool, note: str = "") -> Approval:
        """Quyết định của chủ máy, từ giao diện hoặc paosctl. Chỉ trong thương hiệu hiện tại."""
        brand = scope.require("approve").brand_id

        async def _mine(conn: aiosqlite.Connection) -> bool:
            cursor = await conn.execute(
                "SELECT 1 FROM approvals a JOIN processes p USING (process_id) "
                "WHERE a.approval_id = ? AND p.brand_id = ?",
                (approval_id, brand),
            )
            return await cursor.fetchone() is not None

        if not await self._store.read(_mine):
            raise ApprovalMissing("Không có yêu cầu duyệt này")
        return await self._close(approval_id, "APPROVED" if approved else "DENIED", "owner", note)

    async def expire(self) -> int:
        now = clock.now().isoformat()

        async def _select(conn: aiosqlite.Connection) -> list[str]:
            cursor = await conn.execute(
                "SELECT approval_id FROM approvals WHERE state = 'PENDING' AND expires_at <= ?",
                (now,),
            )
            return [r[0] for r in await cursor.fetchall()]

        late = await self._store.read(_select)
        for approval_id in late:
            await self._close(approval_id, "EXPIRED", "paosd", "Quá hạn chờ duyệt")
        return len(late)

    async def _close(self, approval_id: str, state: str, by: str, note: str) -> Approval:
        async def _work(conn: aiosqlite.Connection) -> tuple[Approval, Any]:
            cursor = await conn.execute(
                "UPDATE approvals SET state = ?, decided_at = ?, note = ? "
                "WHERE approval_id = ? AND state = 'PENDING'",
                (state, clock.now().isoformat(), note, approval_id),
            )
            changed = cursor.rowcount == 1
            cursor = await conn.execute(
                f"SELECT {_COLUMNS} FROM approvals WHERE approval_id = ?",  # noqa: S608 — cột cố định
                (approval_id,),
            )
            row = await cursor.fetchone()
            if row is None:
                raise ApprovalMissing("Không có yêu cầu duyệt này")
            found = _approval(row)
            if not changed:
                raise ApprovalClosed("Yêu cầu này đã được quyết định")
            await insert_audit(
                conn,
                action=f"approval.{state.lower()}",
                actor=by,
                target=found.process_id,  # không chép tiêu đề: nhật ký không xóa được
                tier=PermissionTier.CONFIRM,
                approved_by=by if state == "APPROVED" else None,
                detail={"approval_id": approval_id, "note": note},
            )
            granted = state == "APPROVED"
            kind = (
                EventType.PERMISSION_APPROVAL_GRANTED
                if granted
                else EventType.PERMISSION_APPROVAL_DENIED
            )
            envelope = await self._events.build_and_insert(
                conn,
                kind.value,
                source="paosd.approvals",
                payload={"approval_id": approval_id, "by": by},
                process_id=found.process_id,
            )
            return found, envelope

        found, envelope = await self._store.write(_work)
        await self._events.dispatch(envelope)
        return found

    async def wake(self, requeue: Requeue, busy: Callable[[str], bool]) -> int:
        """Đưa việc đang WAITING mà yêu cầu đã có quyết định trở lại hàng đợi. Chạy
        ngay sau mỗi quyết định, và mỗi nhịp nền — nên tắt máy giữa hai bước đó cũng không để việc
        kẹt lại. `busy`: lượt chạy trước chưa kịp kết thúc, để nhịp sau."""

        async def _select(conn: aiosqlite.Connection) -> list[str]:
            cursor = await conn.execute(
                "SELECT p.process_id FROM processes p WHERE p.state = 'WAITING' "
                "AND EXISTS (SELECT 1 FROM approvals a WHERE a.process_id = p.process_id) "
                "AND NOT EXISTS (SELECT 1 FROM approvals a WHERE a.process_id = p.process_id "
                "AND a.state = 'PENDING')"
            )
            return [r[0] for r in await cursor.fetchall()]

        ready = [p for p in await self._store.read(_select) if not busy(p)]
        for process_id in ready:
            await self._manager.transition(process_id, ProcessState.RUNNING, reason="approval")
            await requeue(process_id)
        return len(ready)
