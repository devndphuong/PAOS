"""Vòng nền của daemon thật: tới giờ thì tạo việc theo lịch, mỗi ngày sao lưu và dọn thùng rác."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Coroutine
from datetime import timedelta
from typing import Any

from apps.paosd.ai_manager import AiManager
from apps.paosd.awake import Awake
from apps.paosd.backup import BackupStore
from apps.paosd.notifier import Notifier
from apps.paosd.publisher import Publisher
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
    scheduler: Scheduler,
    backups: BackupStore,
    trash: Trash,
    runner: Runner,
    manager: AiManager,
    *,
    publisher: Publisher | None = None,
    notifier: Notifier | None = None,
    posting_loop: Callable[[], Coroutine[Any, Any, None]] | None = None,
) -> None:
    """Không bao giờ tự chết: lỗi thì ghi log rồi thử lại ở nhịp sau."""
    recovered, next_care = False, 0.0
    awake = Awake()
    posting = asyncio.create_task(posting_loop()) if posting_loop else None
    try:
        while True:
            recovered, next_care = await _beat(
                (scheduler, backups, trash, runner, manager), awake, recovered, next_care, publisher
            )
            if notifier is not None:
                try:
                    await notifier.beat()
                except Exception:
                    _log.exception("Không tạo được thông báo, thử lại ở nhịp sau")
            await asyncio.sleep(_TICK_SEC)
    finally:
        awake.set(False)
        if posting is not None:
            posting.cancel()
            await asyncio.gather(posting, return_exceptions=True)


async def _beat(
    parts: tuple[Scheduler, BackupStore, Trash, Runner, AiManager],
    awake: Awake,
    recovered: bool,
    next_care: float,
    publisher: Publisher | None = None,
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
        soon = await scheduler.due_within(_WAKE_AHEAD)
        soon = soon or (publisher is not None and await publisher.due_within(_WAKE_AHEAD))
        awake.set(runner.busy or soon)
    except Exception:
        _log.exception("Nhịp nền lỗi, thử lại sau %s giây", _TICK_SEC)
    if time.monotonic() >= next_care:
        next_care = time.monotonic() + _CARE_SEC
        try:
            await care(backups, trash)
        except Exception:
            _log.exception("Sao lưu hoặc dọn thùng rác lỗi, thử lại sau một giờ")
    return recovered, next_care
