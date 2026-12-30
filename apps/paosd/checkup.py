"""Khám sức khỏe: mỗi mục nói rõ đang ổn hay không, và phải làm gì (ADR-0066)."""

from __future__ import annotations

import asyncio
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import aiosqlite

from apps.paosd import autostart
from apps.paosd.backup import BackupStore
from apps.paosd.runner import Runner
from kernel import clock
from kernel.state.db import StateStore
from providers import media_common as mc

_GB = 1024**3
_DISK_WARN, _DISK_BAD = 10 * _GB, 2 * _GB
_BACKUP_LATE = timedelta(hours=36)
_RECENT = timedelta(days=7)


def _item(name: str, level: str, text: str, fix: str = "") -> dict[str, str]:
    return {"name": name, "level": level, "text": text, "fix": fix}


def _disks(data_dir: Path) -> list[dict[str, str]]:
    drives = {Path(p.resolve().anchor) for p in (data_dir, Path.home())}
    out = []
    for drive in sorted(drives):
        free = shutil.disk_usage(drive).free
        level = "bad" if free < _DISK_BAD else "warn" if free < _DISK_WARN else "ok"
        fix = "" if level == "ok" else "Xóa bớt tệp, hoặc dọn thư mục cache của PAOS"
        out.append(_item(f"Ổ đĩa {drive}", level, f"còn trống {free / _GB:.0f} GB", fix))
    return out


def _backups(backups: BackupStore, data_dir: Path) -> dict[str, str]:
    newest = next(iter(backups.list()), None)
    if newest is None:
        return _item("Sao lưu", "bad", "chưa có bản nào", "Bấm Sao lưu ngay ở Cài đặt")
    made = datetime.strptime(newest["name"], "%Y%m%d-%H%M%S").replace(tzinfo=clock.now().tzinfo)
    hours = (clock.now() - made).total_seconds() / 3600
    if clock.now() - made > _BACKUP_LATE:
        return _item("Sao lưu", "warn", f"bản mới nhất đã {hours:.0f} giờ", "Bấm Sao lưu ngay")
    if backups.root.resolve().anchor == data_dir.resolve().anchor:
        text = "có, nhưng nằm cùng ổ với dữ liệu nên hỏng ổ là mất cả hai"
        return _item("Sao lưu", "warn", text, "Đặt Thư mục sao lưu ở Cài đặt sang ổ khác")
    return _item("Sao lưu", "ok", f"bản mới nhất cách đây {hours:.0f} giờ")


def _tools() -> list[dict[str, str]]:
    if mc.find_tool("ffmpeg"):
        return [_item("Dựng video", "ok", "có ffmpeg")]
    return [_item("Dựng video", "bad", "chưa có ffmpeg", "Chạy: paosctl media setup")]


async def _database(store: StateStore, runner: Runner) -> list[dict[str, str]]:
    since = (clock.now() - _RECENT).isoformat()

    async def _read(conn: aiosqlite.Connection) -> tuple[list[str], int, int, int]:
        async def one(sql: str, *params: Any) -> int:
            row = await (await conn.execute(sql, params)).fetchone()
            return int(row[0]) if row else 0

        cursor = await conn.execute("SELECT process_id FROM processes WHERE state = 'RUNNING'")
        running = [r[0] for r in await cursor.fetchall()]
        lost = await one("SELECT COUNT(*) FROM event_deliveries WHERE state = 'dead_letter'")
        missed = await one(
            "SELECT COUNT(*) FROM schedule_runs WHERE state IN ('MISSED','FAILED') AND due_at > ?",
            since,
        )
        waiting = await one("SELECT COUNT(*) FROM schedules WHERE state = 'ACTIVE'")
        return running, lost, missed, waiting

    running, lost, missed, waiting = await store.read(_read)
    stuck = [p for p in running if not runner.is_active(p)]
    out = [
        _item("Việc đang chạy", "warn", f"{len(stuck)} việc đứng yên", "Khởi động lại PAOS")
        if stuck
        else _item("Việc đang chạy", "ok", f"{len(running)} việc")
    ]
    if lost:
        out.append(_item("Sự kiện", "warn", f"{lost} sự kiện không giao được", "Xem màn Sự kiện"))
    if missed:
        text = f"{missed} lần không chạy được trong 7 ngày"
        out.append(_item("Lịch chạy", "warn", text, "Xem khung Lịch chạy ở màn Công việc"))
    start = await asyncio.to_thread(autostart.status)
    if waiting and start["supported"] and (not start["on"] or start["stale"]):
        text = f"có {waiting} lịch đang chờ nhưng PAOS chưa tự bật cùng Windows"
        out.append(_item("Tự bật", "warn", text, "Bật ở Cài đặt"))
    return out


async def examine(
    store: StateStore, runner: Runner, backups: BackupStore, data_dir: Path
) -> dict[str, Any]:
    def _files() -> list[dict[str, str]]:
        return [*_disks(data_dir), _backups(backups, data_dir), *_tools()]

    items = [*await asyncio.to_thread(_files), *await _database(store, runner)]
    levels = {i["level"] for i in items}
    worst = next((x for x in ("bad", "warn") if x in levels), "ok")
    return {"level": worst, "items": items}
