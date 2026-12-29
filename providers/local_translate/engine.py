"""Chạy Hy-MT3 bằng `llama-server` đi kèm Ollama (ADR-0055).

Không đi qua API của Ollama vì cần ép ngữ pháp: bản 7B hay bỏ byte cuối của chữ Hán (売 thành ký tự
lỗi), và chỉ khi bắt mọi chữ phải trọn vẹn thì nó mới viết đúng. Server tự ngủ khi rảnh nên không
giữ RAM và card của khâu khác."""

from __future__ import annotations

import atexit
import functools
import os
import re
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from pathlib import Path
from typing import Any

import httpx

from providers import media_common as mc
from providers.ollama import gpu

_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_EXE = "llama-server.exe" if sys.platform == "win32" else "llama-server"
_VULKAN = {"win32": "ggml-vulkan.dll", "darwin": ""}.get(sys.platform, "libggml-vulkan.so")
_START_S = 180.0
_ASK = httpx.Timeout(2.0, connect=0.3)  # Windows treo 2 giây ở cổng chưa mở
_IDLE_S = 60
_TIMEOUT_S = 300.0
_ANY_TEXT = "root ::= [^\\x00]+"  # mọi chữ đều được, miễn là chữ trọn vẹn
# bản 7B chia nửa lên card nhỏ thì không nhanh hơn CPU mà card hay bị Windows ngắt giữa chừng
_ROOMY_MB = 7_500


class Weights:
    def __init__(self, repo: str, name: str, form: str, port: int) -> None:
        self.repo, self.name, self.form, self.port = repo, name, form, port

    @property
    def path(self) -> Path:
        return mc.ai_dir() / "hy-mt3" / self.name


# hai cỡ dùng hai bộ ký hiệu hội thoại khác nhau (chat_template.jinja của từng mô hình)
BEST = Weights(
    "tencent/Hy-MT3-7B-GGUF", "Hy-MT3-7B-Q4_K_M.gguf", "<|startoftext|>{}<|extra_0|>", 11441
)
LIGHT = Weights(
    "tencent/Hy-MT3-1.8B-GGUF",
    "Hy-MT3-1.8B-Q4_K_M.gguf",
    "<｜hy_begin▁of▁sentence｜><｜hy_User｜>{}<｜hy_Assistant｜>",  # noqa: RUF001
    11442,
)


def folder() -> Path | None:
    """Nơi Ollama để llama-server."""
    exe = gpu.binary()
    if exe is None:
        return None
    root = Path(exe).resolve().parent
    for place in (root / "lib" / "ollama", root.parent / "lib" / "ollama"):
        if (place / _EXE).is_file():
            return place
    return None


def installed(quick: bool = False) -> Weights | None:
    """Mô hình sẽ dùng; `quick` ưu tiên bản nhẹ (dịch ngược để kiểm)."""
    if folder() is None:
        return None
    order = (LIGHT, BEST) if quick else (BEST, LIGHT)
    return next((w for w in order if w.path.is_file()), None)


def _environment(home: Path) -> dict[str, str]:
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "-1"}  # CUDA sập trên card đời cũ
    vulkan = home / "vulkan" / _VULKAN
    if _VULKAN and vulkan.is_file():
        env["GGML_BACKEND_PATH"] = str(vulkan)
        env["PATH"] = os.pathsep.join([str(vulkan.parent), str(home), env.get("PATH", "")])
    return env


@functools.cache
def _device(home: Path) -> tuple[str, int]:
    """(tên, MB) của card rời lớn nhất, rỗng nếu chỉ có CPU hay đồ họa tích hợp."""
    done = subprocess.run(  # noqa: S603 — chương trình đi kèm Ollama đã cài
        [str(home / _EXE), "--list-devices"],
        env=_environment(home), capture_output=True, text=True, check=False, timeout=60,
        creationflags=_WINDOW,
    )  # fmt: skip
    rows = re.findall(r"^\s*(\w+): (.+) \((\d+) MiB", done.stdout + done.stderr, re.M)
    cards = [(name, int(size)) for name, label, size in rows if "Intel" not in label]
    return max(cards, key=lambda c: c[1], default=("", 0))


class Server:
    def __init__(self, weights: Weights) -> None:
        self._weights = weights
        self._url = f"http://127.0.0.1:{weights.port}"
        self._proc: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()
        atexit.register(self.stop)

    def say(self, prompt: str, variant: int, tokens: int = 400) -> str:
        """Một câu trả lời. Ném httpx.HTTPError hoặc RuntimeError nếu máy dịch không chạy."""
        with self._lock:  # mỗi mô hình một việc một lúc
            gpu.SERVER.free()  # hai mô hình cùng lúc không vừa card 4 GB
            self._ensure()
            reply = httpx.post(
                f"{self._url}/completion",
                json={
                    "prompt": self._weights.form.format(prompt),
                    "temperature": 0.7 if variant else 0.0,
                    "seed": variant,
                    "top_p": 0.6,
                    "top_k": 20,
                    "repeat_penalty": 1.05,
                    "n_predict": tokens,
                    **({"grammar": _ANY_TEXT} if self._weights is BEST else {}),
                    "cache_prompt": True,
                },
                timeout=_TIMEOUT_S,
            )
        if reply.status_code != HTTPStatus.OK:
            raise RuntimeError(reply.text[:200])
        return str(reply.json().get("content") or "").strip()

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc and proc.poll() is None:
            proc.terminate()

    def _answers(self) -> bool:
        """Đúng mô hình này đang phục vụ ở cổng này, kể cả bản còn lại từ lần chạy trước."""
        try:
            props = httpx.get(f"{self._url}/props", timeout=_ASK)
            return Path(str(props.json().get("model_path"))).name == self._weights.name
        except (httpx.HTTPError, ValueError, AttributeError):
            return False

    def _ensure(self) -> None:
        if self._answers():
            return
        home = folder()
        if home is None:
            raise RuntimeError("Chưa cài Ollama")
        device, room = _device(home)
        on_card = bool(device) and (self._weights is LIGHT or room >= _ROOMY_MB)
        self._proc = subprocess.Popen(  # noqa: S603 — chương trình đi kèm Ollama đã cài
            [
                str(home / _EXE), "--model", str(self._weights.path), "--host", "127.0.0.1",
                "--port", str(self._weights.port), "-c", "2048", "-np", "1", "--no-webui",
                "--offline", "--no-jinja", "--chat-template", "chatml",
                "--sleep-idle-seconds", str(_IDLE_S),
                *(("--device", device) if on_card else ("--device", "none")),
            ],
            env=_environment(home), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=_WINDOW,
        )  # fmt: skip
        until = time.monotonic() + _START_S
        while time.monotonic() < until and self._proc.poll() is None:
            if self._answers():
                return
            time.sleep(0.4)
        self.stop()
        raise RuntimeError("Máy dịch không khởi động được")


SERVERS = {id(w): Server(w) for w in (BEST, LIGHT)}


def say(weights: Weights, prompt: str, variant: int = 0, **more: Any) -> str:
    return SERVERS[id(weights)].say(prompt, variant, **more)
