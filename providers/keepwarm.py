"""Giữ tiến trình mô hình chạy sẵn giữa các lần gọi (ADR-0052).

Nạp PyTorch và trọng số tốn từ vài giây tới một phút mỗi lần, có khi lâu hơn chính việc cần làm.
`Warm` giữ tiến trình con sống, gửi mỗi việc là một dòng (đường dẫn job.json) và chờ một dòng trả
lời `@@ok` hoặc `@@err ...`. Để không quá `idle` giây thì tự tắt, trả lại RAM và VRAM; paosd tắt thì
ống dẫn đóng và tiến trình con tự thoát."""

from __future__ import annotations

import atexit
import queue
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

from providers import jobs

_MARK = "@@"


class Warm:
    def __init__(self, idle: float = 180.0) -> None:
        self._idle = idle
        self._lock = threading.Lock()  # một mô hình làm một việc một lúc
        self._proc: subprocess.Popen[str] | None = None
        self._cmd: list[str] = []
        self._replies: queue.Queue[str | None] = queue.Queue()
        self._tail: deque[str] = deque(maxlen=30)
        self._timer: threading.Timer | None = None
        atexit.register(self.stop)

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def run(
        self, cmd: list[str], job: Path, *, timeout: float, env: dict[str, str] | None = None
    ) -> tuple[int, str]:
        """Giao một việc. Trả (mã, lỗi) giống `media_common.run`."""
        with self._lock:
            jobs.check()  # có thể đã bị hủy trong lúc xếp hàng
            if self._timer:
                self._timer.cancel()
            if not self.running or cmd != self._cmd:
                self._close()
                self._open(cmd, env)
            assert self._proc is not None  # noqa: S101
            with jobs.owns(self._proc.pid):
                code, message = self._ask(job, timeout)
            if code != 0:  # tiến trình lỗi có thể đang giữ bộ nhớ hỏng: lần sau mở mới
                self._close()
            else:
                self._timer = threading.Timer(self._idle, self._rest)
                self._timer.daemon = True
                self._timer.start()
            jobs.check()
            return code, message

    def stop(self) -> None:
        """Nhường GPU và RAM; đợi việc đang chạy xong."""
        with self._lock:
            self._close()

    def _rest(self) -> None:
        if self._lock.acquire(blocking=False):  # đang bận nghĩa là chưa hề rảnh
            try:
                self._close()
            finally:
                self._lock.release()

    def _open(self, cmd: list[str], env: dict[str, str] | None) -> None:
        flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
        self._cmd = list(cmd)
        self._replies, self._tail = queue.Queue(), deque(maxlen=30)
        self._proc = subprocess.Popen(  # noqa: S603 — lệnh do provider tự dựng
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=flags,
        )
        for work in (self._read_replies, self._read_errors):
            threading.Thread(
                target=work, args=(self._proc, self._replies, self._tail), daemon=True
            ).start()

    @staticmethod
    def _read_replies(
        proc: subprocess.Popen[str], replies: queue.Queue[str | None], _tail: deque[str]
    ) -> None:
        assert proc.stdout is not None  # noqa: S101
        for line in proc.stdout:
            if line.startswith(_MARK):
                replies.put(line[len(_MARK) :].strip())
        replies.put(None)

    @staticmethod
    def _read_errors(
        proc: subprocess.Popen[str], _replies: queue.Queue[str | None], tail: deque[str]
    ) -> None:
        assert proc.stderr is not None  # noqa: S101
        for line in proc.stderr:
            tail.append(line)

    def _ask(self, job: Path, timeout: float) -> tuple[int, str]:
        assert self._proc is not None  # noqa: S101
        assert self._proc.stdin is not None  # noqa: S101
        try:
            self._proc.stdin.write(f"{job}\n")
            self._proc.stdin.flush()
            reply = self._replies.get(timeout=timeout)
        except queue.Empty:
            return 124, f"quá {timeout:.0f}s"
        except OSError:
            reply = None
        if reply == "ok":
            return 0, ""
        if reply is None:
            return 1, "".join(self._tail)[-1500:] or "tiến trình mô hình đã dừng"
        return 1, reply.removeprefix("err").strip()

    def _close(self) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None
        proc, self._proc = self._proc, None
        if proc is None or proc.poll() is not None:
            return
        proc.kill()  # mọi kết quả được ghi file xong mới đổi tên, dừng ngang không để lại file hỏng
        proc.wait(timeout=20)


ARTIST = Warm(idle=180)  # Stable Diffusion, giữ khoảng 2 GB VRAM
SPEAKER = Warm(idle=300)  # giọng đọc, chỉ dùng CPU
POLYGLOT = Warm(idle=300)  # giọng Anh, Nhật, Hàn, Trung
