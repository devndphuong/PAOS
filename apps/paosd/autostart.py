"""Tự bật PAOS khi đăng nhập Windows (REL-07, ADR-0066).

Dùng khóa `Run` của RIÊNG người dùng này: không cần quyền quản trị, thấy và tắt được ở Task Manager
→ Startup. Chỉ bật khi người dùng tự bấm."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_NAME = "PAOS"
_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "paos_start.pyw"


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
    reg = _winreg()
    if reg is None:
        raise OSError("Chỉ hỗ trợ Windows")
    with reg.CreateKey(reg.HKEY_CURRENT_USER, _KEY) as key:
        if on:
            reg.SetValueEx(key, _NAME, 0, reg.REG_SZ, command())
        elif status()["on"]:
            reg.DeleteValue(key, _NAME)
    return status()
