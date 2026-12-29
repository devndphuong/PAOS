"""Giữ mô hình chạy sẵn (ADR-0052): dùng lại tiến trình, lỗi thì mở mới, rảnh thì tự tắt."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from providers.keepwarm import Warm

_WORKER = """
import os, sys, time
for line in iter(sys.stdin.readline, ""):
    what = line.strip()
    if "chet" in what:
        sys.stderr.write("het bo nho"); sys.exit(3)
    if "cham" in what:
        time.sleep(30)
    print("noise from the library")
    print("@@err hong viec" if "loi" in what else "@@ok", flush=True)
    open("pids.txt", "a").write(f"{os.getpid()}\\n")
"""


@pytest.fixture
def warm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Warm]:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "w.py").write_text(_WORKER, encoding="utf-8")
    keeper = Warm(idle=0.4)
    yield keeper
    keeper.stop()


_CMD = [sys.executable, "w.py"]


def test_the_same_process_serves_every_job(warm: Warm) -> None:
    assert [warm.run(_CMD, Path(n), timeout=20)[0] for n in ("a", "b", "c")] == [0, 0, 0]
    warm.run(_CMD, Path("d"), timeout=20)
    assert len(set(Path("pids.txt").read_text().split())) == 1


def test_a_failed_job_says_why_and_the_next_one_still_works(warm: Warm) -> None:
    assert warm.run(_CMD, Path("loi"), timeout=20) == (1, "hong viec")
    code, message = warm.run(_CMD, Path("chet"), timeout=20)
    assert code == 1
    assert message
    assert warm.run(_CMD, Path("a"), timeout=20) == (0, "")


def test_a_stuck_job_is_given_up(warm: Warm) -> None:
    assert warm.run(_CMD, Path("cham"), timeout=0.5)[0] == 124
    assert not warm.running


def test_it_gives_the_memory_back_when_idle(warm: Warm) -> None:
    warm.run(_CMD, Path("a"), timeout=20)
    assert warm.running
    for _ in range(50):
        if not warm.running:
            break
        time.sleep(0.1)
    assert not warm.running
