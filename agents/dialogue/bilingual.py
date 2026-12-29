# ruff: noqa: RUF001, RUF003 — dấu câu và ngoặc của tiếng Nhật, Trung
"""Bản dịch người dùng đã có sẵn: ghép từng lời gốc với lời dịch, không nhờ AI (ADR-0060).

Người dùng dán theo nhiều kiểu: hai đoạn riêng, xen kẽ từng dòng, hoặc chung một dòng cách nhau bằng
dấu gạch, ngoặc. Nhận ra bằng chữ viết của từng thứ tiếng. Ghép không chắc thì nói rõ lời nào thiếu,
không đoán."""

from __future__ import annotations

import re
from typing import Any, NamedTuple

from agents.dialogue import native, parse
from agents.dialogue.language import LANGUAGES, VIETNAMESE

_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff々\uac00-\ud7a3]")
_LATIN = re.compile(r"[A-Za-zÀ-ỹĐđ]")
# 今日（きょう）: cách đọc trong ngoặc, để nguyên thì máy đọc hai lần
_RUBY = re.compile(r"(?<=[一-鿿々])[（(][ぁ-んァ-ンー\s]+[）)]")
_BETWEEN = re.compile(r"\s*(?:\t+|\s\|\s|\s/\s|\s=>?\s|\s→\s|\s[-–—]\s|→|=>)\s*")
_BRACKET = re.compile(r"^(.*?\S)\s*[（(\[【]([^（(\[【]+)[）)\]】]\s*$")
_WRAPPED = re.compile(r"^\s*[（(\[【](.+)[）)\]】]\s*$")
_ROMAN = re.compile(r"^[a-zāīūēōâîûêôàáǎèéěìíǐòóǒùúǔüǖǘǚǜ'’\s.,!?~-]+$", re.I)


class Part(NamedTuple):
    speaker: str
    vi: str
    other: str


def _is_other(text: str, language: str) -> bool:
    """Đoạn này viết bằng ngôn ngữ của video, không phải tiếng Việt."""
    if language == "en":
        return bool(_LATIN.search(text)) and not VIETNAMESE.search(text) and not _CJK.search(text)
    marks = len(_CJK.findall(text))
    return marks > 0 and marks * 2 >= len(VIETNAMESE.findall(text))


def _is_reading(text: str, language: str) -> bool:
    """Dòng romaji hay pinyin đi kèm: bỏ qua, máy tự ghi cách đọc."""
    if language not in native.NEEDS or not _ROMAN.match(text) or VIETNAMESE.search(text):
        return False
    words = re.findall(r"[a-zāīūēō]+", text.lower())
    if language != "ja":
        return bool(re.search(r"[āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ]", text.lower()))
    plain = [w.translate(str.maketrans("āīūēō", "aiueo")) for w in words]
    return len(words) > 1 and all(native.romaji(w) for w in plain)


def _split(said: str, language: str) -> tuple[str, str]:
    """(tiếng Việt, ngôn ngữ kia) trong một dòng; bên nào không có thì rỗng."""
    pieces = [x for x in _BETWEEN.split(said) if x.strip()]
    if len(pieces) == 1 and (found := _BRACKET.match(said)):
        pieces = [found.group(1), found.group(2)]
    kinds = [_is_other(x, language) for x in pieces]
    if len(pieces) > 1 and len(set(kinds)) == 2:  # noqa: PLR2004
        vi = [
            x for x, k in zip(pieces, kinds, strict=True) if not k and not _is_reading(x, language)
        ]
        other = [x for x, k in zip(pieces, kinds, strict=True) if k]
        return " ".join(vi).strip(), " ".join(other).strip()
    if language == "en" and len(pieces) == 2:  # noqa: PLR2004 — "Xin chao | Hello": không dấu, theo thứ tự
        return pieces[0].strip(), pieces[1].strip()
    return ("", said) if _is_other(said, language) else (said, "")


def _rows(text: str, language: str) -> list[Part]:
    """Từng dòng, chưa ghép: ai nói, phần tiếng Việt, phần tiếng kia."""
    out = []
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        named = parse._NAMED.match(line)
        speaker = " ".join(named.group(1).split()) if named else ""
        said = named.group(3).strip() if named else parse._DASH.sub("", line)
        if wrapped := _WRAPPED.match(said):
            said = wrapped.group(1)
        if not any(c.isalnum() for c in said) or (not named and _is_reading(said, language)):
            continue
        vi, other = _split(said, language)
        out.append(Part(speaker, vi, tidy(other)))
    return out


def tidy(text: str) -> str:
    return " ".join(_RUBY.sub("", text).split()).strip('"“” ')


def _blocks(rows: list[Part]) -> tuple[list[Part], list[Part]] | None:
    """Hai đoạn nối nhau, hết thứ tiếng này rồi mới tới thứ tiếng kia."""
    if any(r.vi and r.other for r in rows):
        return None
    turns = [bool(r.other) for r in rows]
    switch = next((i for i in range(1, len(turns)) if turns[i] != turns[0]), 0)
    if switch < 2 or len(set(turns[switch:])) != 1:  # noqa: PLR2004
        return None
    first, second = rows[:switch], rows[switch:]
    return (second, first) if turns[0] else (first, second)


def _zip(vi: list[Part], other: list[Part]) -> list[Part]:
    """Ghép theo thứ tự. Tên người lấy ở bản tiếng Việt, vì đó là tên trong danh sách nhân vật."""
    out = []
    for i in range(max(len(vi), len(other))):
        a = vi[i] if i < len(vi) else Part("", "", "")
        b = other[i] if i < len(other) else Part("", "", "")
        out.append(Part(a.speaker or b.speaker, a.vi or b.vi, b.other or a.other))
    return out


def _weave(rows: list[Part]) -> list[Part]:
    """Xen kẽ: dòng sau điền vào chỗ còn trống của dòng ngay trước nếu cùng một lời."""
    out: list[Part] = []
    for row in rows:
        last = out[-1] if out else None
        fills = last and ((not last.vi and row.vi and not row.other)
                          or (not last.other and row.other and not row.vi))  # fmt: skip
        if last and fills and (not row.speaker or not last.speaker or _same(row, last)):
            speaker = row.speaker if row.vi and row.speaker else last.speaker or row.speaker
            out[-1] = Part(speaker, last.vi or row.vi, last.other or row.other)
        else:
            out.append(row)
    return out


def _same(a: Part, b: Part) -> bool:
    """Hai tên có thể là một người viết bằng hai thứ chữ (Yuki, ユキ)."""
    return a.speaker == b.speaker or bool(_CJK.search(a.speaker)) != bool(_CJK.search(b.speaker))


def pair(text: str, language: str, translation: str = "") -> dict[str, Any]:
    """{lines: [{speaker, original, spoken}], missing: [số lời chưa có bản dịch], extra, reason}."""
    rows = _rows(text, language)
    extra = 0
    if translation.strip():
        given = [r for r in _rows(translation, language) if r.other]
        base = [r for r in rows if r.vi] or rows
        extra = max(0, len(given) - len(base))
        parts = _zip([Part(r.speaker, r.vi, "") for r in base], given)
    else:
        halves = _blocks(rows)
        extra = max(0, len(halves[1]) - len(halves[0])) if halves else 0
        parts = _zip(*halves) if halves else _weave(rows)
    speaker = ""
    lines = []
    for part in parts:
        speaker = part.speaker or speaker
        lines.append({"speaker": speaker, "original": part.vi, "spoken": part.other})
    missing = [i for i, x in enumerate(lines, 1) if not x["spoken"]]
    bare = [i for i, x in enumerate(lines, 1) if not x["original"]]
    done = len(lines) - len(missing)
    name = LANGUAGES[language].name
    if not lines or not done:
        reason = f"Chưa thấy câu {name} nào."
    elif extra:
        reason = f"Bản dịch thừa {extra} dòng so với lời gốc, nên có thể ghép lệch: hãy xem lại."
    elif missing:
        reason = f"Còn {len(missing)} lời chưa có bản dịch."
    elif bare:
        reason = f"Có đủ câu {name}; {len(bare)} lời không có câu tiếng Việt đi kèm."
    else:
        reason = "Đã có đủ bản dịch."
    return {
        "lines": lines, "missing": missing, "bare": bare, "extra": extra, "done": done,
        "ready": bool(done) and not missing and not extra, "reason": reason,
    }  # fmt: skip


# nơi chốn đoán từ chữ trong hội thoại: (chữ, tên, lời tả cho máy vẽ)
_WHERE = (
    ("lớp|thầy|cô giáo|học sinh|giáo viên|bài tập|từ điển", "Lớp học",
     "bright classroom with wooden desks, green chalkboard, large windows, morning light"),
    ("công ty|văn phòng|đồng nghiệp|sếp|họp|báo cáo", "Văn phòng",
     "modern office with desks, computers, potted plants, city view through large windows"),
    ("linh kiện|nhà máy|xưởng|máy móc|ca làm", "Nhà máy",
     "clean factory workshop with assembly tables, boxes, machines, bright ceiling lights"),
    ("nhà hàng|quán|gọi món|thực đơn", "Quán ăn",
     "cozy small restaurant with wooden tables, paper lanterns, warm light"),
    ("siêu thị|cửa hàng|mua|bao nhiêu tiền", "Cửa hàng",
     "neat shop interior with shelves of goods, counter, soft daylight"),
    ("bệnh viện|bác sĩ|khám|đau", "Phòng khám",
     "clean clinic room with examination bed, white cabinets, window with curtains"),
    ("ga|tàu điện|sân bay|chuyến", "Nhà ga",
     "train station platform with benches, signs without text, clear sky"),
    ("công viên|hoa anh đào|đi dạo", "Công viên",
     "city park with green trees, path, benches, sunny day"),
)  # fmt: skip


def place_of(text: str) -> list[dict[str, Any]]:
    """Bối cảnh hợp với nội dung nhất; không rõ thì để chủ đề quyết định."""
    low = text.lower()
    score = [(len(re.findall(rf"(?<!\w)(?:{words})(?!\w)", low)), i)
             for i, (words, _n, _s) in enumerate(_WHERE)]  # fmt: skip
    best, index = max(score, key=lambda x: (x[0], -x[1]))
    if not best:
        return []
    return [{"from_line": 1, "name": _WHERE[index][1], "scene_en": _WHERE[index][2]}]
