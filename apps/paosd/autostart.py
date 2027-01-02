"""Tự bật PAOS khi đăng nhập Windows hoặc macOS (REL-07, ADR-0066, ADR-0081).

Windows: khóa `Run` của RIÊNG người dùng này, thấy và tắt được ở Task Manager → Startup. macOS: một
LaunchAgent trong thư mục người dùng, thấy ở Cài đặt → Mục đăng nhập. Không cần quyền quản trị, chỉ
bật khi người dùng tự bấm."""

from __future__ import annotations

import plistlib
import sys
from pathlib import Path
from typing import Any

_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_NAME = "PAOS"
_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "paos_start.pyw"
_LABEL = "local.paos.start"


def agent_file() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{_LABEL}.plist"


def agent() -> dict[str, Any]:
    """Gọi lệnh `paos` do bộ cài tạo: lệnh đó đặt sẵn đường tới ffmpeg và nơi để mô hình."""
    starter = Path.home() / ".paos" / "bin" / "paos"
    run = [str(starter), "start"] if starter.is_file() else [sys.executable, str(_SCRIPT)]
    return {"Label": _LABEL, "ProgramArguments": run, "RunAtLoad": True,
            "AbandonProcessGroup": True}  # fmt: skip


def _mac_status() -> dict[str, Any]:
    try:
        saved = plistlib.loads(agent_file().read_bytes())
    except (OSError, plistlib.InvalidFileException):
        return {"supported": True, "on": False, "stale": False}
    return {"supported": True, "on": True, "stale": saved != agent()}


def _mac_turn(on: bool) -> dict[str, Any]:
    target = agent_file()
    if on:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(plistlib.dumps(agent()))
    else:
        target.unlink(missing_ok=True)
    return _mac_status()


def _winreg() -> Any:
    if sys.platform != "win32":
        return None
    import winreg  # noqa: PLC0415

    return winreg


def command() -> str:
    quiet = Path(sys.executable).with_name("pythonw.exe")
    return f'"{quiet if quiet.is_file() else sys.executable}" "{_SCRIPT}"'


def status() -> dict[str, Any]:
    """`stale`: đang bật nhưng trỏ tới bản PAOS ở thư mục khác hoặc Python đã gỡ."""
    if sys.platform == "darwin":
        return _mac_status()
    reg = _winreg()
    if reg is None:
        return {"supported": False, "on": False, "stale": False}
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, _KEY) as key:
            saved = str(reg.QueryValueEx(key, _NAME)[0])
    except OSError:
        return {"supported": True, "on": False, "stale": False}
    return {"supported": True, "on": True, "stale": saved != command()}


def turn(on: bool) -> dict[str, Any]:
    if sys.platform == "darwin":
        return _mac_turn(on)
    reg = _winreg()
    if reg is None:
        raise OSError("Chỉ hỗ trợ Windows và macOS")
    with reg.CreateKey(reg.HKEY_CURRENT_USER, _KEY) as key:
        if on:
            reg.SetValueEx(key, _NAME, 0, reg.REG_SZ, command())
        elif status()["on"]:
            reg.DeleteValue(key, _NAME)
    return status()
