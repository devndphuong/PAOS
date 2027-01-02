"""Tên font theo hệ điều hành. Mã vẽ gọi tên font Windows; máy Mac có font tương đương tên khác.

Gọi sai tên thì macOS lặng lẽ thay bằng Helvetica, chữ Nhật, Hàn, Trung thành ô vuông (ADR-0081)."""

from __future__ import annotations

import sys

_MAC = {
    "Yu Gothic UI": "Hiragino Sans",
    "Malgun Gothic": "Apple SD Gothic Neo",
    "Microsoft YaHei": "PingFang SC",
    "Segoe UI": "Helvetica Neue",
    "Segoe UI Emoji": "Apple Color Emoji",
    "Bahnschrift": "Avenir Next",
    "Cambria": "Times New Roman",
}


def family(name: str, platform: str = sys.platform) -> str:
    return _MAC.get(name, name) if platform == "darwin" else name
