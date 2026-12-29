"""Codex CLI chính thức của OpenAI: tìm, cài, đăng nhập bằng tài khoản ChatGPT (ADR-0051).

Chỉ dùng đăng nhập ChatGPT, KHÔNG bao giờ dùng khóa API: gói Free là 0 đồng, hết lượt thì dừng.
PAOS không đọc và không giữ mật khẩu hay mã đăng nhập; Codex tự giữ trong `CODEX_HOME`."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from providers import media_common as mc

PACKAGE = "@openai/codex@0.180.0"
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_BILLED_KEYS = ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN")
CHATGPT_ONLY = ["-c", 'forced_login_method="chatgpt"']
_login: dict[str, subprocess.Popen[bytes]] = {}


def root() -> Path:
    return mc.ai_dir() / "codex"


def binary() -> Path | None:
    override = os.environ.get("PAOS_CODEX")
    if override and Path(override).is_file():
        return Path(override)
    name = "codex.exe" if sys.platform == "win32" else "codex"
    found = sorted((root() / "node_modules" / "@openai").glob(f"codex-*/vendor/*/bin/{name}"))
    return found[0] if found else None


def environment() -> dict[str, str]:
    """Bỏ mọi khóa trả tiền khỏi môi trường: không có đường nào phát sinh chi phí."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in _BILLED_KEYS}
    home = root() / "home"
    home.mkdir(parents=True, exist_ok=True)
    env["CODEX_HOME"] = str(home)
    return env


def install(log: Callable[[str], None]) -> None:
    npm = shutil.which("npm")
    if npm is None:
        raise RuntimeError("Cần Node.js (https://nodejs.org) để cài Codex CLI")
    root().mkdir(parents=True, exist_ok=True)
    cmd = [npm, "install", "--prefix", str(root()), "--no-audit", "--no-fund", PACKAGE]
    code, err = mc.run(cmd, cwd=root(), timeout=1800)
    if code != 0 or binary() is None:
        raise RuntimeError(f"Cài Codex CLI lỗi (mã {code}): {err}")
    log("✓ Đã cài Codex CLI")


def signed_in() -> bool:
    """Hỏi chính Codex; chỉ nhận đăng nhập bằng tài khoản ChatGPT."""
    exe = binary()
    if exe is None:
        return False
    try:
        done = subprocess.run(  # noqa: S603 — chương trình đã cài, tham số cố định
            [str(exe), "login", "status"],
            env=environment(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=_NO_WINDOW,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0 and "chatgpt" in (done.stdout + done.stderr).lower()


def start_login() -> None:
    """Mở trang đăng nhập của OpenAI trong trình duyệt; người dùng tự đăng nhập ở đó."""
    exe = binary()
    if exe is None:
        raise RuntimeError("Chưa cài Codex CLI")
    running = _login.get("run")
    if running is not None and running.poll() is None:
        running.kill()  # bấm lại thì mở trang mới thay vì kẹt ở lượt cũ
    _login["run"] = subprocess.Popen(  # noqa: S603
        [str(exe), "login"],
        env=environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=_NO_WINDOW,
    )


# --- lựa chọn của người dùng và lần dùng gần nhất --------------------------------------------
def _state_file() -> Path:
    base = os.environ.get("PAOS_DATA_DIR")
    return (Path(base) if base else root()) / "chatgpt.json"


def state() -> dict[str, Any]:
    try:
        data = json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def remember(**values: Any) -> dict[str, Any]:
    data = {**state(), **values}
    path = _state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def note_result(error: str | None) -> None:
    remember(last_at=time.time(), last_error=error or "")


if __name__ == "__main__":  # python -m providers.chatgpt.codex
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    install(lambda m: print(m, flush=True))  # noqa: T201
