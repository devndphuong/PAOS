"""Vòng nền của daemon thật: tới giờ thì tạo việc theo lịch, mỗi ngày sao lưu và dọn thùng rác."""

from __future__ import annotations

import asyncio
import logging
import time

from apps.paosd.backup import BackupStore
from apps.paosd.scheduler import Scheduler
from apps.paosd.trash import Trash

_TICK_SEC = 15
_CARE_SEC = 3600
_log = logging.getLogger("paosd.housekeeping")


async def care(backups: BackupStore, trash: Trash) -> None:
    if await asyncio.to_thread(backups.due):
        await asyncio.to_thread(backups.create)
    await trash.purge_expired()


async def run_forever(scheduler: Scheduler, backups: BackupStore, trash: Trash) -> None:
    """Không bao giờ tự chết: lỗi thì ghi log rồi thử lại ở nhịp sau."""
    recovered, next_care = False, 0.0
    while True:
        try:
            if not recovered:
                await scheduler.recover()
                recovered = True
            await scheduler.tick()
        except Exception:
            _log.exception("Bộ lập lịch lỗi, thử lại sau %s giây", _TICK_SEC)
        if time.monotonic() >= next_care:
            next_care = time.monotonic() + _CARE_SEC
            try:
                await care(backups, trash)
            except Exception:
                _log.exception("Sao lưu hoặc dọn thùng rác lỗi, thử lại sau một giờ")
        await asyncio.sleep(_TICK_SEC)
