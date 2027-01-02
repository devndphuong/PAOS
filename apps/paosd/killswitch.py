"""Tắt TOÀN BỘ PAOS (ADR-0040): mọi paosd ở mọi cổng, tiến trình con của chúng (ffmpeg, Piper)
và Ollama (cổng 11434). Chỉ dùng stdlib — PowerShell/CIM trên Windows, `ps` ở nơi khác."""

from __future__ import annotations

import csv
import io
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

_PAOSD = re.compile(r'(-m\s+apps\.paosd(\s|$))|([\\/]paosd(\.exe|-script\.py)?"?(\s|$))')
_PAOSD_HOSTS = ("python", "paosd")
_OLLAMA_HOSTS = ("ollama", "llama-server")
_EXIT_CHECKS = 10
_PS_COLUMNS = 4  # pid, ppid, tên, dòng lệnh
_UNIX_COLUMNS = 3  # pid, ppid, dòng lệnh
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_DETACHED = (0x00000008 | 0x00000200) if sys.platform == "win32" else 0  # DETACHED | NEW_GROUP


@dataclass(frozen=True)
class Proc:
    pid: int
    ppid: int
    name: str
    cmdline: str


def named(line: str) -> list[str]:
    """Một dòng của `ps`. macOS in tên kèm cả đường dẫn (có thể có dấu cách), nên tên lấy từ chương
    trình đứng đầu dòng lệnh."""
    parts = line.split(None, _UNIX_COLUMNS - 1)
    if len(parts) < _UNIX_COLUMNS:
        return []
    pid, ppid, args = parts
    return [pid, ppid, args.split()[0].rpartition("/")[2], args]


def list_processes() -> list[Proc]:
    if sys.platform == "win32":
        script = (
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,"
            "CommandLine | ConvertTo-Csv -NoTypeInformation"
        )
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]
        out = subprocess.run(  # noqa: S603
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
            check=True,
            creationflags=_NO_WINDOW,
        ).stdout.decode("utf-8", errors="replace")
        rows = list(csv.reader(io.StringIO(out)))[1:]
    else:
        out = subprocess.run(
            ["ps", "-axww", "-o", "pid=,ppid=,args="],  # noqa: S607
            capture_output=True,
            timeout=60,
            check=True,
        ).stdout.decode("utf-8", errors="replace")
        rows = [named(line) for line in out.splitlines()]
    return [Proc(int(r[0]), int(r[1]), r[2], r[3]) for r in rows if len(r) == _PS_COLUMNS]


def select_targets(procs: list[Proc], me: int, *, ollama: bool = True) -> list[Proc]:
    """paosd + mọi tiến trình con/cháu + (tùy chọn) Ollama. Không bao giờ chọn chính mình."""
    chosen: dict[int, Proc] = {}
    for p in procs:
        name = p.name.lower()
        is_paosd = name.startswith(_PAOSD_HOSTS) and _PAOSD.search(p.cmdline) is not None
        if is_paosd or (ollama and name.startswith(_OLLAMA_HOSTS)):
            chosen[p.pid] = p
    grew = True
    while grew:
        grew = False
        for p in procs:
            if p.ppid in chosen and p.pid not in chosen and p.pid != me:
                chosen[p.pid] = p
                grew = True
    chosen.pop(me, None)
    return list(chosen.values())


def kill(targets: list[Proc]) -> list[Proc]:
    """Tắt từng tiến trình; trả về những cái KHÔNG tắt được (đã tự thoát thì coi là xong)."""
    for p in targets:
        if sys.platform == "win32":
            subprocess.run(  # noqa: S603
                ["taskkill", "/F", "/PID", str(p.pid)],  # noqa: S607
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=30,
                check=False,
                creationflags=_NO_WINDOW,
            )
        else:
            try:
                os.kill(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    left = targets
    for _ in range(_EXIT_CHECKS):  # Windows cần một lúc để giải phóng tiến trình vừa bị tắt
        alive = {p.pid for p in list_processes()}
        left = [p for p in left if p.pid in alive]
        if not left:
            break
        time.sleep(1)
    return left


KILL_LOG = Path(tempfile.gettempdir()) / "paos-killall.log"


def spawn_killall() -> None:
    """Chạy `paosctl killall` tách rời — sống tiếp sau khi chính paosd này bị tắt. Đầu ra ghi
    vào `KILL_LOG` để khi tắt không được còn biết vì sao."""
    with KILL_LOG.open("wb") as log:
        subprocess.Popen(
            [sys.executable, "-X", "faulthandler", "-m", "apps.paosctl", "killall"],
            cwd=Path(__file__).resolve().parents[2],
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            creationflags=_DETACHED | _NO_WINDOW,
            close_fds=True,
            start_new_session=sys.platform != "win32",
        )


def _user_env(name: str) -> str | None:
    """Biến môi trường cấp người dùng đọc thẳng từ registry (Windows)."""
    if sys.platform != "win32":
        return None
    import winreg  # noqa: PLC0415

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            return str(winreg.QueryValueEx(key, name)[0])
    except OSError:
        return None


def ollama_env(base: dict[str, str]) -> dict[str, str]:
    """Cửa sổ lệnh mở TRƯỚC khi đặt `OLLAMA_MODELS` (chuyển mô hình sang ổ khác) không thấy
    biến đó — Ollama bật từ đó sẽ "mất" mô hình và kịch bản rơi về bản giả lập."""
    if "OLLAMA_MODELS" not in base:
        value = _user_env("OLLAMA_MODELS")
        if value:
            return {**base, "OLLAMA_MODELS": value}
    return base


def start_ollama() -> bool:
    """Bật lại Ollama sau khi đã tắt toàn bộ (nếu máy có cài). True = đã gọi lệnh bật."""
    exe = shutil.which("ollama")
    if exe is None:
        local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        exe = str(local) if local.is_file() else None
    if exe is None:
        return False
    subprocess.Popen(  # noqa: S603
        [exe, "serve"],
        env=ollama_env(dict(os.environ)),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=(0x00000200 | _NO_WINDOW) if sys.platform == "win32" else 0,
        close_fds=True,
        start_new_session=sys.platform != "win32",
    )
    return True
