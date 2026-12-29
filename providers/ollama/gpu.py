"""Ollama riêng của PAOS chạy trên card đồ họa qua Vulkan (ADR-0055).

Trên card cũ (GTX 1050) bản CUDA của Ollama bị sập nên mọi thứ rơi về CPU, chậm gấp vài lần. Ở đây
bật thêm một Ollama ở cổng khác, dùng chung kho mô hình, chỉ sống khi cần. Ollama và cài đặt của
người dùng không bị đụng tới."""

from __future__ import annotations

import atexit
import contextlib
import os
import shutil
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from pathlib import Path

import httpx

if sys.platform == "win32":
    import winreg

_PORT = 11439
_START_S = 40.0
_IDLE_S = 300.0
_ASK = httpx.Timeout(2.0, connect=0.3)  # Windows treo 2 giây ở cổng chưa mở


def binary() -> str | None:
    found = shutil.which("ollama")
    if found:
        return found
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(local) if local.is_file() else None


def models_dir() -> str:
    """Kho mô hình người dùng đã đặt, kể cả khi PAOS mở trước lúc họ đặt biến đó."""
    value = os.environ.get("OLLAMA_MODELS", "")
    if not value and sys.platform == "win32":
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                value = str(winreg.QueryValueEx(key, "OLLAMA_MODELS")[0])
        except OSError:
            value = ""
    return value


def environment(url: str) -> dict[str, str]:
    env = {
        **os.environ,
        "OLLAMA_HOST": url.removeprefix("http://"),
        "OLLAMA_VULKAN": "1",
        "OLLAMA_LLM_LIBRARY": "vulkan",
        "CUDA_VISIBLE_DEVICES": "-1",
        "OLLAMA_NOPRUNE": "1",  # không dọn kho mô hình dùng chung
        "OLLAMA_MAX_LOADED_MODELS": "1",
        "OLLAMA_NUM_PARALLEL": "1",
    }
    models = models_dir()
    return {**env, "OLLAMA_MODELS": models} if models else env


class GpuServer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None
        self._timer: threading.Timer | None = None
        atexit.register(self.stop)

    def ensure(self) -> str:
        """Địa chỉ server đang sẵn sàng, bật nếu chưa có. Rỗng nếu máy không cài Ollama."""
        fixed = os.environ.get("PAOS_OLLAMA_URL")
        if fixed:
            return fixed
        url = f"http://127.0.0.1:{_PORT}"
        with self._lock:
            self._rest_later()
            if self._answers(url):
                return url
            exe = binary()
            if exe is None:
                return ""
            self._proc = subprocess.Popen(  # noqa: S603 — chương trình Ollama đã cài trên máy
                [exe, "serve"],
                env=environment(url),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=0x08000000 if sys.platform == "win32" else 0,
            )
            until = time.monotonic() + _START_S
            while time.monotonic() < until and self._proc.poll() is None:
                if self._answers(url):
                    return url
                time.sleep(0.3)
            self._close()
            return ""

    def free(self) -> None:
        """Mô hình viết nhả card ngay cho máy dịch, khâu vẽ. Không bật server chỉ để hỏi."""
        if self._proc is None or self._proc.poll() is not None:
            return
        url = f"http://127.0.0.1:{_PORT}"
        with contextlib.suppress(httpx.HTTPError, ValueError, KeyError):
            for model in httpx.get(f"{url}/api/ps", timeout=_ASK).json()["models"]:
                rest = {"model": model["name"], "keep_alive": 0}
                httpx.post(f"{url}/api/generate", json=rest, timeout=10.0)

    def stop(self) -> None:
        with self._lock:
            self._close()

    @staticmethod
    def _answers(url: str) -> bool:
        try:
            return httpx.get(f"{url}/api/version", timeout=_ASK).status_code == HTTPStatus.OK
        except httpx.HTTPError:
            return False

    def _rest_later(self) -> None:
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(_IDLE_S, self.stop)
        self._timer.daemon = True
        self._timer.start()

    def _close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None or proc.poll() is not None:
            return
        if sys.platform == "win32":  # tắt cả tiến trình con đang giữ mô hình
            subprocess.run(  # noqa: S603
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],  # noqa: S607
                capture_output=True,
                creationflags=0x08000000,
                check=False,
            )
        else:
            proc.terminate()


SERVER = GpuServer()
