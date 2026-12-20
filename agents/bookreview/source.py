"""Xử lý tư liệu: đủ hay thiếu, giấu đoạn kết, chia đoạn sách dài, soát lời bịa (ADR-0049)."""

from __future__ import annotations

import re

MIN_CHARS = 300  # ít hơn thì mô hình chỉ còn cách bịa
ONE_PASS_CHARS = 7000
CHUNK_CHARS = 3500
MAX_CHUNKS = 5
SPOILER_KEEP = 0.65  # chế độ không tiết lộ: máy chỉ được đọc phần đầu
STORY_CATEGORIES = ("manga", "manhwa", "manhua", "comics", "novel", "fantasy", "fiction")
_QUOTE_WORDS = 14
# mô hình nhỏ đôi khi chen tiếng Anh giữa câu; đây là những từ không thể là tiếng Việt
_ENGLISH = frozenset("the and of with is are this that his her story book life world".split())


def hide_ending(text: str) -> str:
    """Cắt bỏ phần cuối ở ranh giới đoạn hoặc câu: mô hình không thể kể điều nó không đọc."""
    limit = int(len(text) * SPOILER_KEEP)
    head = text[:limit]
    for mark in ("\n\n", "\n", ". "):
        cut = head.rfind(mark)
        if cut > limit * 0.6:
            return head[: cut + 1].strip()
    return head.strip()


def chunks(text: str) -> list[str]:
    """Tối đa `MAX_CHUNKS` đoạn trải đều từ đầu tới cuối (sách dài không đọc hết được)."""
    if len(text) <= ONE_PASS_CHARS:
        return [text]
    pieces = [text[i : i + CHUNK_CHARS] for i in range(0, len(text), CHUNK_CHARS)]
    if len(pieces) <= MAX_CHUNKS:
        return pieces
    step = (len(pieces) - 1) / (MAX_CHUNKS - 1)
    return [pieces[round(i * step)] for i in range(MAX_CHUNKS)]


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def check_narration(narration: str, known: str) -> list[str]:
    """Cảnh báo cho người duyệt: tên riêng, con số không có trong tư liệu; câu chép nguyên văn."""
    flags: list[str] = []
    haystack = " " + " ".join(_words(known)) + " "
    for sentence in re.split(r"[.!?…:\n]+", narration):
        words = re.findall(r"\w+", sentence)
        names = [w for w in words[1:] if w[0].isupper() and f" {w.lower()} " not in haystack]
        if names:
            flags.append("Tên không có trong tư liệu: " + ", ".join(dict.fromkeys(names)))
    numbers = [n for n in re.findall(r"\d+", narration) if f" {n} " not in haystack]
    if numbers:
        flags.append("Con số không có trong tư liệu: " + ", ".join(dict.fromkeys(numbers)))
    said = _words(narration)
    foreign = [w for w in said if w in _ENGLISH and f" {w} " not in haystack]
    if foreign:
        flags.append("Lẫn tiếng Anh, nên sửa: " + ", ".join(dict.fromkeys(foreign)))
    for i in range(len(said) - _QUOTE_WORDS + 1):
        if " " + " ".join(said[i : i + _QUOTE_WORDS]) + " " in haystack:
            flags.append("Có đoạn trùng nguyên văn tư liệu: nên viết lại bằng lời của bạn")
            break
    return flags
