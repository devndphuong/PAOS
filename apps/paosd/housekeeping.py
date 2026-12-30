"""Vòng nền của daemon thật: tới giờ thì tạo việc theo lịch, mỗi ngày sao lưu và dọn thùng rác."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta

from apps.paosd.ai_manager import AiManager
from apps.paosd.awake import Awake
from apps.paosd.backup import BackupStore
from apps.paosd.runner import Runner
from apps.paosd.scheduler import Scheduler
from apps.paosd.trash import Trash

_TICK_SEC = 15
_CARE_SEC = 3600
_WAKE_AHEAD = timedelta(minutes=30)
_log = logging.getLogger("paosd.housekeeping")


async def care(backups: BackupStore, trash: Trash) -> None:
    if await asyncio.to_thread(backups.due):
        await asyncio.to_thread(backups.create)
    await trash.purge_expired()


async def run_forever(
    scheduler: Scheduler, backups: BackupStore, trash: Trash, runner: Runner, manager: AiManager
) -> None:
    """Không bao giờ tự chết: lỗi thì ghi log rồi thử lại ở nhịp sau."""
    recovered, next_care = False, 0.0
    awake = Awake()
    try:
        while True:
            recovered, next_care = await _beat(
                (scheduler, backups, trash, runner, manager), awake, recovered, next_care
            )
            await asyncio.sleep(_TICK_SEC)
    finally:
        awake.set(False)


async def _beat(
    parts: tuple[Scheduler, BackupStore, Trash, Runner, AiManager],
    awake: Awake,
    recovered: bool,
    next_care: float,
) -> tuple[bool, float]:
    scheduler, backups, trash, runner, manager = parts
    try:
        if not recovered:
            await scheduler.recover()
            recovered = True
        await scheduler.tick()
        await runner.approvals.expire()
        await runner.resume_decided()
        await manager.beat()
        awake.set(runner.busy or await scheduler.due_within(_WAKE_AHEAD))
    except Exception:
        _log.exception("Nhịp nền lỗi, thử lại sau %s giây", _TICK_SEC)
    if time.monotonic() >= next_care:
        next_care = time.monotonic() + _CARE_SEC
        try:
            await care(backups, trash)
        except Exception:
            _log.exception("Sao lưu hoặc dọn thùng rác lỗi, thử lại sau một giờ")
    return recovered, next_care
