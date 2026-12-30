"""Hủy việc phải dừng thật sự tiến trình con và cháu (ADR-0064)."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from providers import jobs
from providers import media_common as mc

_CHILD = (
    "import subprocess,sys,time,pathlib;"
    "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
    "pathlib.Path(sys.argv[1]).write_text(str(p.pid));time.sleep(60)"
)


def _alive(pid: int) -> bool:
    return psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE


async def _pid_in(path: Path) -> int:
    for _ in range(400):
        if path.is_file() and path.read_text():
            return int(path.read_text())
        await asyncio.sleep(0.02)
    raise TimeoutError(path)


async def test_cancel_kills_child_and_grandchild_and_stops_later_steps(tmp_path: Path) -> None:
    started: list[int] = []

    def _work() -> None:
        for n in range(3):
            started.append(n)
            mc.run([sys.executable, "-c", _CHILD, str(tmp_path / "pid")])

    with jobs.scope() as job:
        task = asyncio.create_task(asyncio.to_thread(_work))
        grandchild = await _pid_in(tmp_path / "pid")
        begun = time.monotonic()
        await asyncio.to_thread(job.cancel)
        with pytest.raises(jobs.JobCancelled):
            await task
    assert time.monotonic() - begun < 15
    assert started == [0]
    assert not _alive(grandchild)


async def test_pool_threads_belong_to_the_job(tmp_path: Path) -> None:
    def _one(n: int) -> None:
        mc.run([sys.executable, "-c", _CHILD, str(tmp_path / f"pid{n}")])

    def _work() -> None:
        with jobs.Pool(max_workers=2) as pool:
            list(pool.map(_one, range(4)))

    with jobs.scope() as job:
        task = asyncio.create_task(asyncio.to_thread(_work))
        children = [await _pid_in(tmp_path / f"pid{n}") for n in range(2)]
        await asyncio.to_thread(job.cancel)
        with pytest.raises(jobs.JobCancelled):
            await task
    assert not any(_alive(p) for p in children)
    assert not (tmp_path / "pid2").exists()


def test_cancelling_one_job_leaves_the_other_running() -> None:
    other = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"])
    try:
        with jobs.scope() as job, jobs.owns(other.pid):
            pass
        job.cancel()
        assert other.poll() is None
    finally:
        other.kill()


def test_timeout_reports_and_leaves_nothing_behind(tmp_path: Path) -> None:
    code, message = mc.run([sys.executable, "-c", _CHILD, str(tmp_path / "pid")], timeout=3)
    assert (code, message) == (124, "quá 3s")
    assert not _alive(int((tmp_path / "pid").read_text()))


def test_output_and_input_pass_through() -> None:
    echo = "import sys;print(sys.stdin.read().upper());print('lỗi',file=sys.stderr);sys.exit(3)"
    done = jobs.execute([sys.executable, "-X", "utf8", "-c", echo], timeout=20, feed="chào")
    assert (done.returncode, done.stdout.strip(), done.stderr.strip()) == (3, "CHÀO", "lỗi")
