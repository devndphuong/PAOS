"""Bộ bài soạn sẵn và luật kiểm một bài (ADR-0069)."""

from __future__ import annotations

import copy
import functools
import re
from pathlib import Path
from typing import Any

import yaml

_PATH = Path(__file__).parent / "bank.yaml"
SPOKEN = ("ask", "wrong", "huh", "right", "reply", "swap", "turn")
_JAPANESE = re.compile(r"[぀-ヿ一-鿿]")
_STOPS = re.compile(r"(?<=[.!?])\s+")


@functools.lru_cache(maxsize=1)
def _bank() -> tuple[dict[str, Any], ...]:
    return tuple(yaml.safe_load(_PATH.read_text(encoding="utf-8")))


def lessons() -> list[dict[str, Any]]:
    return copy.deepcopy(list(_bank()))


def unused(titles: list[str]) -> list[dict[str, Any]]:
    """Bài chưa làm cho thương hiệu này, giữ thứ tự: cuối mỗi bài hứa đúng bài kế tiếp."""
    done = {t.strip().lower() for t in titles}
    return [x for x in lessons() if x["title"].lower() not in done]


def sentences(text: str) -> list[str]:
    return [s for s in _STOPS.split(text.strip()) if s]


def problems(lesson: dict[str, Any]) -> list[str]:
    """Vì sao bài này chưa dựng được. Rỗng nghĩa là đủ và đúng khuôn."""
    out = [f"thiếu {k}" for k in (*SPOKEN, "verdict", "why", "fix", "next") if not lesson.get(k)]
    if out:
        return out
    for key in SPOKEN:
        if not _JAPANESE.search(lesson[key].get("ja") or ""):
            out.append(f"{key}: thiếu câu tiếng Nhật")
        if not str(lesson[key].get("vi") or "").strip():
            out.append(f"{key}: thiếu nghĩa tiếng Việt")
    if len(sentences(lesson["why"])) != 2:  # noqa: PLR2004 — một câu tình huống, một câu chỗ sai
        out.append("why: phải đúng hai câu")
    if len(lesson.get("things") or []) != 3:  # noqa: PLR2004
        out.append("things: cần đúng ba món đồ")
    return out


def outline(lesson: dict[str, Any]) -> dict[str, Any]:
    """Tóm tắt cho người duyệt và chú thích khi đăng. `also` chỉ người duyệt thấy, để mọi câu tiếng
    Nhật được nói trong video đều đã được xem."""

    def pair(key: str) -> str:
        return f"{lesson[key]['ja']} ({lesson[key]['vi']})"

    return {
        "title": lesson["title"],
        "hook": " ".join(lesson["hook"]).capitalize(),
        "points": [
            f"❌ {pair('wrong')}",
            f"✅ {pair('right')}",
            f"🔁 {pair('swap')}",
            f"🎤 {pair('turn')}",
        ],
        "also": [f"Người Nhật nói: {pair('ask')}, {pair('huh')}, {pair('reply')}"],
        "cta": "Theo dõi để học mỗi ngày một câu.",
        "tags": list(lesson["tags"]),
        "lesson": lesson,
    }
