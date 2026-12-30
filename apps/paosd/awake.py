"""Giữ máy không tự ngủ khi đang có việc hoặc sắp tới giờ hẹn (ADR-0066).

Chỉ chặn máy TỰ ngủ; màn hình vẫn tắt bình thường, và người dùng vẫn tự cho máy ngủ được."""

from __future__ import annotations

import logging
from typing import Any

from wakepy import keep

_log = logging.getLogger("paosd.awake")


class Awake:
    def __init__(self) -> None:
        self._mode: Any = None

    @property
    def on(self) -> bool:
        return self._mode is not None

    def set(self, needed: bool) -> None:
        if needed and self._mode is None:
            mode = keep.running(on_fail="pass")
            mode.__enter__()
            if mode.active:
                self._mode = mode
            else:
                mode.__exit__(None, None, None)
                _log.warning("Không giữ được máy thức")
        elif not needed and self._mode is not None:
            mode, self._mode = self._mode, None
            mode.__exit__(None, None, None)
