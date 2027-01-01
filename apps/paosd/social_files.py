"""Tìm tệp client_secret*.json vừa tải từ Google để chủ máy chỉ phải bấm một nút (ADR-0073).

Chỉ nhìn ngay trong vài thư mục, không đào sâu. Chỉ trả tên tệp, mã dự án, giờ tải: khóa bí mật
không bao giờ rời máy chủ, và chỉ được cất khi người dùng bấm chọn.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_MAX_BYTES = 20_000
_DOWNLOADS = "{374DE290-123F-4565-9164-39C4925E467B}"


def places(workspace: Path) -> list[Path]:
    """Thư mục tải về của Windows, và các thư mục chứa dữ liệu PAOS (nhiều người tải về đó)."""
    found = [Path.home() / "Downloads"]
    if sys.platform == "win32":
        import winreg  # noqa: PLC0415 — chỉ có trên Windows

        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as opened:
                found.append(Path(os.path.expandvars(winreg.QueryValueEx(opened, _DOWNLOADS)[0])))
        except OSError:
            pass
    return list(dict.fromkeys([*found, *workspace.resolve().parents]))


def _read(path: Path) -> dict[str, str] | None:
    try:
        if path.stat().st_size > _MAX_BYTES:
            return None
        app = json.loads(path.read_text("utf-8"))["installed"]
        return {
            "app_id": str(app["client_id"]),
            "secret": str(app["client_secret"]),
            "project": str(app.get("project_id") or ""),
        }
    except (OSError, ValueError, KeyError, TypeError):
        return None  # không phải client loại Desktop app, hoặc tệp hỏng


def _files(folders: list[Path]) -> list[tuple[float, Path, dict[str, str]]]:
    out = []
    for folder in folders:
        try:
            paths = list(folder.glob("client_secret*.json"))
        except OSError:
            continue
        for path in paths:
            app = _read(path)
            if app:
                out.append((path.stat().st_mtime, path, app))
    return sorted(out, key=lambda row: row[0], reverse=True)


def found(folders: list[Path]) -> list[dict[str, Any]]:
    """Mới nhất trước, không kèm khóa."""
    return [
        {
            "file": path.name,
            "folder": str(path.parent),
            "project": app["project"],
            "at": datetime.fromtimestamp(at, UTC).isoformat(),
        }
        for at, path, app in _files(folders)
    ]


def take(folders: list[Path], name: str) -> dict[str, str] | None:
    """Chỉ nhận tên nằm trong danh sách đã tìm thấy, nên không đọc được tệp nào khác."""
    return next((app for _, path, app in _files(folders) if path.name == name), None)
