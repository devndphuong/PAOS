# ruff: noqa: RUF001 — dấu gạch, hai chấm, ngoặc kép của người dùng có nhiều dạng
"""Tách hội thoại thành từng lời, giữ NGUYÊN chữ người dùng nhập (ADR-0051)."""

from __future__ import annotations

import re
from typing import Any

_NAMED = re.compile(
    r"^\s*[-–—*•]?\s*([^\W\d_][^:：.!?…\"“”]{0,38}?)\s*(?:\(([^)]*)\))?\s*[:：]\s*(.+)$"
)
_DASH = re.compile(r"^\s*[-–—•]\s*")
_NOTE = re.compile(r"^\s*[(\[]([^)\]]{1,80})[)\]]\s*|\s*[(\[]([^)\]]{1,80})[)\]]\s*$")
# dấu chấm giữa số (1.200, 3.5) không phải hết câu
_SENTENCE = re.compile(r".+?(?:[.!?…]+[\"”’)]*(?=\s|$)|[。！？]+[」』”]*|$)", re.S)
MAX_LINES = 120


def _clean(text: str) -> tuple[str, str]:
    """(lời để nói, chỉ dẫn trong ngoặc). Lời chỉ bị bỏ chỉ dẫn và khoảng trắng thừa."""
    notes = []
    while (m := _NOTE.search(text)) and text.strip() != m.group(0).strip():
        notes.append(m.group(1) or m.group(2))
        text = text[: m.start()] + " " + text[m.end() :]
    return " ".join(text.split()).strip('"“” '), ", ".join(notes)


def dialogue(text: str) -> list[dict[str, Any]]:
    """[{n, speaker (rỗng nếu chưa biết), original, note}] theo đúng thứ tự."""
    rows = [r for r in text.replace("\r", "").split("\n") if r.strip()]
    if len(rows) == 1 and not _NAMED.match(rows[0]):
        rows = [s for s in _SENTENCE.findall(rows[0]) if s.strip()]
    out: list[dict[str, Any]] = []
    speaker = ""
    for row in rows:
        named = _NAMED.match(row)
        if named:
            speaker, note, said = " ".join(named.group(1).split()), named.group(2), named.group(3)
        else:
            dashed = bool(_DASH.match(row))
            note, said = None, _DASH.sub("", row)
            speaker = "" if dashed else speaker  # gạch đầu dòng: lời của ai đó chưa rõ
        spoken, inner = _clean(said)
        if any(c.isalnum() for c in spoken):
            hints = ", ".join(x for x in (note, inner) if x)
            out.append({"n": len(out) + 1, "speaker": speaker, "original": spoken, "note": hints})
    return out


def sentences(text: str) -> list[str]:
    """Câu để đọc từng câu một: phụ đề và khẩu hình khớp tới từng câu."""
    parts = [s.strip() for s in _SENTENCE.findall(text) if any(c.isalnum() for c in s)]
    return parts or [text.strip()]
