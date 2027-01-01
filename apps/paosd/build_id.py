"""Dấu vân tay của mã nguồn PAOS trên đĩa — để phát hiện paosd đang chạy là BẢN CŨ.

paosd nạp mã một lần lúc khởi động nhưng giao diện tĩnh lại đọc từ đĩa mỗi lần, nên sau khi cập
nhật mã, tiến trình cũ vẫn trả lời "ok" mà chạy logic cũ (ra `video.txt` thay vì `video.mp4`).
"""

from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_PACKAGES = ("agents", "apps", "kernel", "plugins", "providers", "sdk")
_SUFFIXES = {".py", ".yaml"}


def current() -> str:
    """Thời điểm sửa mới nhất của mã nguồn (ns), dạng chuỗi để so sánh bằng/khác."""
    newest = 0
    for package in _PACKAGES:
        for path in (_ROOT / package).rglob("*"):
            if path.suffix in _SUFFIXES and path.is_file():
                newest = max(newest, path.stat().st_mtime_ns)
    return str(newest)


def screens() -> str:
    """Dấu của giao diện đang nằm trên đĩa: trang đang mở so với nó để biết mình đã cũ."""
    folder = _ROOT / "apps" / "paosd" / "ui"
    return str(max(f.stat().st_mtime_ns for f in folder.iterdir() if f.is_file()))
