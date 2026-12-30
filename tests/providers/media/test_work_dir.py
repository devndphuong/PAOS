"""Thư mục tạm dùng chung giữa nhiều tiến trình."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from providers import media_common as mc


def test_old_folder_vanishing_midway_does_not_stop_new_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lỗi thật 2026-12-30: hai việc cùng dọn thư mục cũ, việc chậm hơn mất luôn phần vẽ tranh."""
    monkeypatch.setattr(mc, "_WORK_ROOT", tmp_path)
    for name in ("cu-1", "cu-2"):
        (tmp_path / name).mkdir()
        os.utime(tmp_path / name, (1, 1))
    real = Path.stat

    def stat(self: Path, **kwargs: bool) -> os.stat_result:
        if self.name == "cu-1" and os.path.isdir(self):
            os.rmdir(self)
            raise FileNotFoundError(2, "không thấy", str(self))
        return real(self, **kwargs)

    monkeypatch.setattr(Path, "stat", stat)
    made = mc.new_work_dir()
    assert made.is_dir()
    assert [x.name for x in tmp_path.iterdir()] == [made.name]
