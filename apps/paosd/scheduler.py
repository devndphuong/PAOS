"""Lịch chạy bền (ADR-0062): "làm việc X lúc Y giờ", một lần hoặc lặp theo cron.

Nằm trong `state.db` nên sống qua khởi động lại, và chỉ TẠO việc: thực thi vẫn do hàng đợi sẵn có
của Runner lo. Mỗi mốc giờ được giành đúng một lần (`schedule_runs`), nên tắt máy giữa chừng không
làm một mốc chạy hai lần. Máy tắt qua mốc: bật lại trong `grace_sec` thì chạy bù MỘT lần, quá hạn
thì ghi MISSED để người dùng thấy."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import aiosqlite
from cronsim import CronSim, CronSimError

from apps.paosd import config
from apps.paosd.launcher import JobLauncher
from apps.paosd.tenancy import Directory
from kernel import clock, ids, scope
from kernel.permission.guard import insert_audit
from kernel.state.db import StateStore

MARKER = "_schedule_run"
DEFAULT_GRACE_SEC = 12 * 3600
_MAX_ACTIVE = 500
_log = logging.getLogger("paosd.scheduler")
_COLUMNS = (
    "schedule_id, name, intent, spec_json, workflow_ref, priority, cron, timezone, next_run_at, "
    "grace_sec, state, created_at, updated_at, brand_id"
)


class ScheduleError(ValueError):
    pass


class ScheduleMissing(LookupError):
    pass


@dataclass(frozen=True)
class Schedule:
    schedule_id: str
    name: str
    intent: str
    spec: dict[str, Any]
    workflow_ref: str | None
    priority: int
    cron: str | None
    timezone: str
    next_run_at: str | None
    grace_sec: int
    state: str
    created_at: str
    updated_at: str
    brand_id: str


def _schedule(row: Any) -> Schedule:
    return Schedule(*row[:3], json.loads(row[3]), *row[4:])


def _stamp(moment: datetime) -> str:
    """Luôn cùng một dạng (UTC, giây) để so sánh chuỗi trong SQL đúng thứ tự thời gian."""
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _next(cron: str, zone_name: str, after: datetime) -> datetime:
    try:
        return next(CronSim(cron, after.astimezone(config.zone(zone_name))))
    except (CronSimError, StopIteration) as exc:
        raise ScheduleError(f"Biểu thức lịch không hợp lệ: {cron}") from exc


class Scheduler:
    def __init__(self, store: StateStore, launcher: JobLauncher, directory: Directory) -> None:
        self._store = store
        self._directory = directory
        self._launcher = launcher

    async def add(
        self,
        *,
        name: str,
        intent: str,
        spec: dict[str, Any],
        workflow_ref: str | None = None,
        priority: int = 5,
        run_at: datetime | None = None,
        cron: str | None = None,
        timezone: str = "",
        grace_sec: int = DEFAULT_GRACE_SEC,
    ) -> Schedule:
        if (run_at is None) == (cron is None):
            raise ScheduleError("Cần đúng một trong hai: giờ chạy, hoặc lịch lặp")
        now = clock.now()
        try:
            zone = config.zone(timezone)
        except ValueError as exc:
            raise ScheduleError(str(exc)) from exc
        if cron is not None:
            due = _next(cron, timezone, now)
        else:
            wanted = run_at or now
            due = wanted if wanted.tzinfo else wanted.replace(tzinfo=zone)
            if due <= now:
                raise ScheduleError("Giờ chạy đã qua")
        # Kiểm ngay bây giờ thay vì để tới giờ chạy mới báo thiếu file hay sai loại việc.
        await self._launcher.check(intent=intent, spec=spec, workflow_ref=workflow_ref)
        row = (
            ids.new_id("sched"),
            name,
            intent,
            json.dumps(spec, ensure_ascii=False),
            workflow_ref,
            priority,
            cron,
            timezone,
            _stamp(due),
            grace_sec,
            "ACTIVE",
            _stamp(now),
            _stamp(now),
            scope.require("run").brand_id,
        )

        async def _insert(conn: aiosqlite.Connection) -> None:
            cursor = await conn.execute("SELECT COUNT(*) FROM schedules WHERE state = 'ACTIVE'")
            active = await cursor.fetchone()
            if active is not None and active[0] >= _MAX_ACTIVE:
                raise ScheduleError(f"Đã có {_MAX_ACTIVE} lịch đang chờ")
            marks = ", ".join("?" for _ in row)
            await conn.execute(f"INSERT INTO schedules({_COLUMNS}) VALUES ({marks})", row)  # noqa: S608 — cột cố định
            await insert_audit(conn, action="schedule.create", target=row[0])

        await self._store.write(_insert)
        return _schedule(row)

    async def list(self) -> list[dict[str, Any]]:
        brand = scope.require("read").brand_id

        async def _select(conn: aiosqlite.Connection) -> list[dict[str, Any]]:
            cursor = await conn.execute(
                f"SELECT {_COLUMNS} FROM schedules WHERE brand_id = ? "  # noqa: S608 — cột cố định
                "ORDER BY state, next_run_at",
                (brand,),
            )
            out = [vars(_schedule(r)) for r in await cursor.fetchall()]
            for item in out:
                cursor = await conn.execute(
                    "SELECT due_at, state, process_id, detail FROM schedule_runs "
                    "WHERE schedule_id = ? ORDER BY due_at DESC LIMIT 5",
                    (item["schedule_id"],),
                )
                keys = ("due_at", "state", "process_id", "detail")
                item["runs"] = [dict(zip(keys, r, strict=True)) for r in await cursor.fetchall()]
            return out

        return await self._store.read(_select)

    async def set_active(self, schedule_id: str, active: bool) -> Schedule:
        current = await self._mine(schedule_id)
        if current.state == "DONE":
            raise ScheduleError("Lịch này đã chạy xong")
        due = current.next_run_at
        if active and current.cron:  # bật lại thì tính từ bây giờ, không chạy bù lúc đang tạm dừng
            due = _stamp(_next(current.cron, current.timezone, clock.now()))
        state = "ACTIVE" if active else "PAUSED"

        async def _update(conn: aiosqlite.Connection) -> None:
            await conn.execute(
                "UPDATE schedules SET state = ?, next_run_at = ?, updated_at = ? "
                "WHERE schedule_id = ?",
                (state, due, _stamp(clock.now()), schedule_id),
            )
            await insert_audit(conn, action=f"schedule.{state.lower()}", target=schedule_id)

        await self._store.write(_update)
        return await self._get(schedule_id)

    async def cancel(self, schedule_id: str) -> None:
        """Kết thúc lịch nhưng giữ dòng dữ liệu và lịch sử các lần chạy."""
        await self._mine(schedule_id)

        async def _update(conn: aiosqlite.Connection) -> None:
            await conn.execute(
                "UPDATE schedules SET state = 'DONE', next_run_at = NULL, updated_at = ? "
                "WHERE schedule_id = ?",
                (_stamp(clock.now()), schedule_id),
            )
            await insert_audit(conn, action="schedule.cancel", target=schedule_id)

        await self._store.write(_update)

    async def remove(self, schedule_id: str) -> None:
        """Xóa hẳn lịch cùng lịch sử của nó. Việc mà lịch đã tạo ra thì vẫn còn."""
        await self._mine(schedule_id)

        async def _drop(conn: aiosqlite.Connection) -> None:
            for table in ("schedule_runs", "schedules"):
                await conn.execute(f"DELETE FROM {table} WHERE schedule_id = ?", (schedule_id,))  # noqa: S608 — tên bảng cố định
            await insert_audit(conn, action="schedule.erase", target=schedule_id)

        await self._store.write(_drop)

    async def recover(self) -> None:
        """Gọi một lần lúc khởi động: mốc đã giành nhưng chưa rõ đã tạo việc hay chưa."""

        async def _claimed(conn: aiosqlite.Connection) -> Any:
            cursor = await conn.execute(
                "SELECT schedule_id, due_at FROM schedule_runs WHERE state = 'CLAIMED'"
            )
            return await cursor.fetchall()

        for schedule_id, due_at in await self._store.read(_claimed):
            made = await self._process_of(f"{schedule_id}|{due_at}")
            if made is not None:
                await self._finish(schedule_id, due_at, "STARTED", process_id=made)
            else:
                await self._start(await self._get(schedule_id), due_at)

    async def due_within(self, ahead: timedelta) -> bool:
        limit = _stamp(clock.now() + ahead)

        async def _any(conn: aiosqlite.Connection) -> bool:
            cursor = await conn.execute(
                "SELECT 1 FROM schedules WHERE state = 'ACTIVE' AND next_run_at <= ? LIMIT 1",
                (limit,),
            )
            return await cursor.fetchone() is not None

        return await self._store.read(_any)

    async def tick(self) -> int:
        """Tạo việc cho mọi mốc đã tới. Trả số việc đã tạo."""
        now = clock.now()

        async def _due(conn: aiosqlite.Connection) -> Any:
            cursor = await conn.execute(
                f"SELECT {_COLUMNS} FROM schedules "  # noqa: S608 — cột cố định
                "WHERE state = 'ACTIVE' AND next_run_at <= ? ORDER BY next_run_at",
                (_stamp(now),),
            )
            return await cursor.fetchall()

        started = 0
        for row in await self._store.read(_due):
            schedule = _schedule(row)
            if await self._store.write(self._claim(schedule, now)):
                started += await self._start(schedule, str(schedule.next_run_at))
        return started

    def _claim(
        self, schedule: Schedule, now: datetime
    ) -> Callable[[aiosqlite.Connection], Awaitable[bool]]:
        due_at = str(schedule.next_run_at)
        late = now - datetime.fromisoformat(due_at) > timedelta(seconds=schedule.grace_sec)
        # Nhiều mốc lỡ liền nhau chỉ chạy bù một lần: mốc kế tính từ BÂY GIỜ.
        following = _stamp(_next(schedule.cron, schedule.timezone, now)) if schedule.cron else None

        async def _work(conn: aiosqlite.Connection) -> bool:
            cursor = await conn.execute(
                "UPDATE schedules SET next_run_at = ?, state = ?, updated_at = ? "
                "WHERE schedule_id = ? AND state = 'ACTIVE' AND next_run_at = ?",
                (
                    following,
                    "ACTIVE" if following else "DONE",
                    _stamp(now),
                    schedule.schedule_id,
                    due_at,
                ),
            )
            if cursor.rowcount != 1:
                return False  # vừa bị tạm dừng hoặc hủy
            await conn.execute(
                "INSERT INTO schedule_runs(schedule_id, due_at, state, detail, at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    schedule.schedule_id,
                    due_at,
                    "MISSED" if late else "CLAIMED",
                    "Máy tắt quá lâu so với giờ hẹn" if late else None,
                    _stamp(now),
                ),
            )
            return not late

        return _work

    async def _start(self, schedule: Schedule, due_at: str) -> int:
        try:
            with scope.use(await self._directory.scope_of(schedule.brand_id)):
                process = await self._launcher.launch(
                    intent=schedule.intent,
                    spec=schedule.spec,
                    name=schedule.name,
                    workflow_ref=schedule.workflow_ref,
                    priority=schedule.priority,
                    marker={MARKER: f"{schedule.schedule_id}|{due_at}"},
                )
        except Exception as exc:  # một lịch hỏng không được chặn các lịch khác
            _log.exception("Không tạo được việc cho lịch %s", schedule.schedule_id)
            await self._finish(schedule.schedule_id, due_at, "FAILED", detail=str(exc)[:500])
            return 0
        await self._finish(schedule.schedule_id, due_at, "STARTED", process_id=process.process_id)
        return 1

    async def _finish(
        self,
        schedule_id: str,
        due_at: str,
        state: str,
        *,
        process_id: str | None = None,
        detail: str | None = None,
    ) -> None:
        async def _update(conn: aiosqlite.Connection) -> None:
            await conn.execute(
                "UPDATE schedule_runs SET state = ?, process_id = ?, detail = ? "
                "WHERE schedule_id = ? AND due_at = ?",
                (state, process_id, detail, schedule_id, due_at),
            )

        await self._store.write(_update)

    async def _process_of(self, run: str) -> str | None:
        async def _select(conn: aiosqlite.Connection) -> str | None:
            cursor = await conn.execute(
                "SELECT p.process_id FROM processes p JOIN jobs j USING (job_id) "
                "WHERE json_extract(j.spec_json, ?) = ?",
                (f"$.{MARKER}", run),
            )
            row = await cursor.fetchone()
            return None if row is None else str(row[0])

        return await self._store.read(_select)

    async def _mine(self, schedule_id: str) -> Schedule:
        """Như `_get`, nhưng chỉ thấy lịch của thương hiệu hiện tại."""
        found = await self._get(schedule_id)
        if found.brand_id != scope.require("run").brand_id:
            raise ScheduleMissing("Không có lịch này")
        return found

    async def _get(self, schedule_id: str) -> Schedule:
        async def _select(conn: aiosqlite.Connection) -> Any:
            cursor = await conn.execute(
                f"SELECT {_COLUMNS} FROM schedules WHERE schedule_id = ?",  # noqa: S608 — cột cố định
                (schedule_id,),
            )
            return await cursor.fetchone()

        row = await self._store.read(_select)
        if row is None:
            raise ScheduleMissing("Không có lịch này")
        return _schedule(row)
