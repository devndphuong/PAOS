"""Biết tiến trình con nào thuộc việc nào, để hủy việc thì dừng được chúng (ADR-0064).

Router mở `scope()` quanh mỗi lần gọi provider. Việc nặng chạy trong luồng (`asyncio.to_thread`), mà
luồng thì không hủy được từ ngoài: khi việc bị hủy, ta giết cả cây tiến trình con của nó và mọi lần
`execute()` sau đó trong cùng việc sẽ ném `JobCancelled`, nên luồng tự kết thúc."""

from __future__ import annotations

import contextvars
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psutil

_WINDOW = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW


class JobCancelled(Exception):
    """KHÔNG kế thừa RuntimeError: các đoạn "cảnh hỏng thì dựng lại" bắt RuntimeError."""


def kill_tree(pid: int) -> None:
    """Giết tiến trình và mọi con cháu (render_cli còn sinh ra ffmpeg)."""
    try:
        parent = psutil.Process(pid)
        family = [*parent.children(recursive=True), parent]
    except psutil.NoSuchProcess:
        return
    for proc in family:
        try:
            proc.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(family, timeout=10)


class Job:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pids: set[int] = set()
        self.cancelled = False

    def add(self, pid: int) -> None:
        with self._lock:
            self._pids.add(pid)
            late = self.cancelled
        if late:  # vừa sinh ra đúng lúc bị hủy
            kill_tree(pid)

    def remove(self, pid: int) -> None:
        with self._lock:
            self._pids.discard(pid)

    def cancel(self) -> None:
        with self._lock:
            self.cancelled = True
            pids = list(self._pids)
        for pid in pids:
            kill_tree(pid)


_current: contextvars.ContextVar[Job | None] = contextvars.ContextVar("paos_job", default=None)


@contextmanager
def scope() -> Iterator[Job]:
    job = Job()
    token = _current.set(job)
    try:
        yield job
    finally:
        _current.reset(token)


def check() -> None:
    """Gọi giữa các bước dài chạy trong luồng."""
    job = _current.get()
    if job is not None and job.cancelled:
        raise JobCancelled("Việc đã bị hủy")


@contextmanager
def owns(pid: int) -> Iterator[None]:
    """Trong khối này, tiến trình `pid` đang làm cho việc hiện tại."""
    job = _current.get()
    if job is None:
        yield
        return
    job.add(pid)
    try:
        yield
    finally:
        job.remove(pid)


def execute(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    timeout: float,
    env: dict[str, str] | None = None,
    feed: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Như `subprocess.run`, thêm hai điều: hủy việc thì dừng, quá giờ thì dừng cả con cháu.
    Ném `subprocess.TimeoutExpired` hoặc `JobCancelled`."""
    check()
    proc = subprocess.Popen(  # noqa: S603 — lệnh do provider tự dựng, không lấy chuỗi từ ngoài
        cmd,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL if feed is None else subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_WINDOW,
    )
    with owns(proc.pid):
        try:
            out, err = proc.communicate(feed, timeout=timeout)
        except BaseException:
            kill_tree(proc.pid)
            proc.communicate()
            raise
    check()
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


class Pool(ThreadPoolExecutor):
    """ThreadPoolExecutor mang theo việc hiện tại sang các luồng con."""

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future[Any]:
        return super().submit(contextvars.copy_context().run, fn, *args, **kwargs)
