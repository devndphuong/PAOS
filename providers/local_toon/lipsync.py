# ruff: noqa: PLR2004
"""Khẩu hình từ chính âm thanh: độ mở theo năng lượng, dáng miệng theo nguyên âm (ADR-0051)."""

from __future__ import annotations

import unicodedata
from typing import Any

import numpy as np

RATE = 60  # mẫu khẩu hình mỗi giây
_WIDE = {"a": 0.15, "e": 0.7, "i": 1.0, "y": 1.0, "o": -0.7, "u": -1.0}
_LIPS = ("m", "b", "p", "v", "ph")


def plain(text: str) -> str:
    text = text.lower().replace("đ", "d").replace("ư", "u").replace("ơ", "o")
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


def vowel(word: str) -> float:
    """-1 (chu môi: o, u) .. 1 (bè môi: i, e). Âm chính là nguyên âm cuối của cụm nguyên âm đầu."""
    group = ""
    for char in plain(word):
        if char in _WIDE:
            group += char
        elif group:
            break
    if not group:
        return 0.0
    main = group[1] if len(group) > 1 and group[0] in "uoi" else group[0]
    return _WIDE[main]


def envelope(samples: Any, rate: int) -> Any:
    """Năng lượng tiếng nói 0..1 ở `RATE` mẫu/giây."""
    hop = rate / RATE
    count = max(1, int(len(samples) / hop))
    power = np.concatenate(([0.0], np.cumsum(np.square(samples, dtype=np.float64))))
    centre = (np.arange(count) + 0.5) * hop
    lo = np.clip(centre - hop * 1.1, 0, len(samples)).astype(int)
    hi = np.clip(centre + hop * 1.1, 0, len(samples)).astype(int)
    rms = np.sqrt((power[hi] - power[lo]) / np.maximum(1, hi - lo))
    loud = float(np.percentile(rms, 92)) or 1.0
    level = np.clip((rms / max(loud, 1e-6) - 0.09) / 0.91, 0, 1)
    return np.power(level, 0.75)


def words_on_voice(text: str, level: Any, start: float, end: float) -> list[dict[str, Any]]:
    """Mốc từng từ, chia theo phần CÓ TIẾNG của câu chứ không theo thời gian trôi qua."""
    words = text.split()
    if not words:
        return []
    lo, hi = int(start * RATE), max(int(start * RATE) + 2, int(end * RATE))
    piece = level[lo:hi]
    if not len(piece):
        piece = np.ones(2)
    clock = np.concatenate(([0.0], np.cumsum((piece > 0.1).astype(float) + 0.02)))
    clock /= clock[-1]
    size = np.array([1.0 + 0.06 * min(8, len(w)) for w in words])
    marks = np.concatenate(([0.0], np.cumsum(size))) / size.sum()
    times = np.interp(marks, clock, np.arange(len(clock)) / RATE) + start
    return [
        {"w": w, "start": round(float(a), 3), "end": round(float(b), 3)}
        for w, a, b in zip(words, times[:-1], times[1:], strict=True)
    ]


def phrases(words: list[dict[str, Any]], limit: int = 9) -> list[list[dict[str, Any]]]:
    """Chia câu thành cụm phụ đề đều nhau, ưu tiên ngắt ở dấu phẩy, không để lẻ một hai chữ."""
    out: list[list[dict[str, Any]]] = []
    rest = list(words)
    while len(rest) > limit:
        half = len(rest) / max(2, -(-len(rest) // limit))
        spots = range(3, min(limit, len(rest) - 3) + 1)
        cut = min(spots, key=lambda i: abs(i - half) - 2.5 * (rest[i - 1]["w"][-1] in ",;:…."))
        out.append(rest[:cut])
        rest = rest[cut:]
    return [*out, rest] if rest else out


def mouth(level: Any, words: list[dict[str, Any]]) -> tuple[Any, Any]:
    """(độ mở, độ bè) theo thời gian; môi khép ở đầu từ bắt đầu bằng m, b, p, v."""
    wide = np.zeros(len(level))
    opening = level.copy()
    for word in words:
        a, b = int(word["start"] * RATE), int(word["end"] * RATE) + 1
        shape = vowel(word["w"])
        wide[a:b] = shape
        opening[a:b] *= 1.0 - 0.3 * abs(shape)  # i, u mở miệng ít hơn a
        if plain(word["w"]).startswith(_LIPS):
            opening[a : a + 4] *= (0.1, 0.05, 0.25, 0.65)[: len(opening[a : a + 4])]
    kernel = np.array([0.15, 0.7, 0.15])
    slow = np.ones(7) / 7
    return np.convolve(opening, kernel, "same"), np.convolve(wide, slow, "same")


def at(track: Any, t: float) -> float:
    """Giá trị tại giây t (nội suy), ngoài khoảng thì 0."""
    x = t * RATE
    if x < 0 or x >= len(track) - 1:
        return 0.0
    i = int(x)
    return float(track[i] + (track[i + 1] - track[i]) * (x - i))
