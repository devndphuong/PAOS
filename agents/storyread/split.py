"""Chia truyện thành đoạn để đọc, KHÔNG thêm bớt một chữ (ADR-0050).

Video đọc truyện phải đọc đúng nguyên văn: mọi hàm ở đây chỉ cắt chuỗi, ghép lại phải ra y
nguyên đầu vào."""

from __future__ import annotations

import re

CHARS_PER_SECOND = 14  # tốc độ đọc truyện tiếng Việt, đủ để ước lượng số tranh
DENSITY_SECONDS = {"thua": 45, "vua": 28, "day": 16}
# một câu: tới dấu kết câu (kèm ngoặc đóng) hoặc hết dòng; khoảng trắng đi theo câu trước
_SENTENCE = re.compile(r'[^.!?…\n]*(?:[.!?…]+["\'\u201d\u2019\u00bb)\]]*|\n|$)\s*')


def sentences(text: str) -> list[str]:
    """Các câu nối tiếp nhau; `"".join(sentences(t)) == t`."""
    return [m.group(0) for m in _SENTENCE.finditer(text) if m.group(0)]


def passages(text: str, density: str = "vua") -> list[list[str]]:
    """Gom câu thành đoạn (mỗi đoạn một tranh). Ưu tiên ngắt ở cuối đoạn văn."""
    target = DENSITY_SECONDS.get(density, DENSITY_SECONDS["vua"]) * CHARS_PER_SECOND
    groups: list[list[str]] = []
    current: list[str] = []
    size = 0
    for sentence in sentences(text):
        current.append(sentence)
        size += len(sentence)
        paragraph_end = "\n" in sentence
        if size >= target or (paragraph_end and size >= target * 0.6):
            groups.append(current)
            current, size = [], 0
    if current:
        # đoạn cuối quá ngắn thì nhập vào đoạn trước
        if groups and size < target * 0.3:
            groups[-1].extend(current)
        else:
            groups.append(current)
    return [g for g in groups if "".join(g).strip()]


def spoken_lines(group: list[str]) -> list[str]:
    """Những câu đưa cho giọng đọc: bỏ khoảng trắng thừa ở hai đầu, giữ nguyên chữ bên trong."""
    return [" ".join(s.split()) for s in group if s.strip()]


def seconds(text: str) -> int:
    return round(len(" ".join(text.split())) / CHARS_PER_SECOND)
