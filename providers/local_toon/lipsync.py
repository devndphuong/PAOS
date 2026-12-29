# ruff: noqa: PLR2004, RUF001
"""Khẩu hình từ chính âm thanh: độ mở theo năng lượng, dáng miệng theo nguyên âm (ADR-0051)."""

from __future__ import annotations

import unicodedata
from typing import Any

import numpy as np

RATE = 60  # mẫu khẩu hình mỗi giây
_WIDE = {"a": 0.15, "e": 0.7, "i": 1.0, "y": 1.0, "o": -0.7, "u": -1.0}
_LIPS = ("m", "b", "p", "v", "ph")
_LIP_JAMO = {"MIEUM": "m", "PIEUP": "b", "SSANGPIEUP": "b", "PHIEUPH": "p"}
_JAMO = {
    "A": "a", "AE": "e", "YA": "a", "YAE": "e", "EO": "a", "E": "e", "YEO": "a", "YE": "e",
    "O": "o", "WA": "a", "WAE": "e", "OE": "e", "YO": "o", "U": "u", "WEO": "a", "WE": "e",
    "WI": "i", "YU": "u", "EU": "i", "YI": "i", "I": "i",
}  # fmt: skip


def plain(text: str) -> str:
    text = text.lower().replace("đ", "d").replace("ư", "u").replace("ơ", "o")
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


def _latin(char: str) -> str:
    """Âm gần đúng của một chữ kana hay Hangul, đủ để biết miệng tròn, bè hay khép môi."""
    name = unicodedata.name(char, "")
    if name.startswith(("HIRAGANA", "KATAKANA")) and "LETTER" in name:
        return name.split()[-1].lower()
    if name.startswith("HANGUL SYLLABLE"):
        parts = [unicodedata.name(c, "").split()[-1] for c in unicodedata.normalize("NFD", char)]
        return _LIP_JAMO.get(parts[0], "") + _JAMO.get(parts[1], "a")
    return ""


def sound_of(word: str) -> str:
    """Chữ Latin giữ nguyên; kana và Hangul đổi sang âm; chữ Hán chưa rõ cách đọc thì rỗng."""
    if word.isascii() or plain(word).isascii():
        return word
    return " ".join(x for x in (_latin(c) or (c if c.isascii() else "") for c in word) if x)


def vowels(sound: str) -> list[float]:
    """Mỗi âm tiết một dáng miệng: -1 (chu môi: o, u) .. 1 (bè môi: i, e)."""
    groups, group = [], ""
    for char in plain(sound) + " ":
        if char in _WIDE:
            group += char
        elif group:
            groups.append(group)
            group = ""
    # âm chính là nguyên âm cuối của cụm: "uo", "ia"
    return [_WIDE[g[1] if len(g) > 1 and g[0] in "uoi" else g[0]] for g in groups] or [0.0]


def vowel(word: str) -> float:
    return vowels(word)[0]


# chữ không được đứng đầu dòng (dính vào chữ trước) và chữ không được đứng cuối dòng
_CLOSERS = set("、。，．！？：；）」』】》〉”’…ーぁぃぅぇぉっゃゅょァィゥェォッャュョ%")
_OPENERS = set("（「『【《〈“‘")


def tokens(
    text: str, language: str = "vi", sounds: list[str] | None = None
) -> list[dict[str, Any]]:
    """Đơn vị chữ sáng theo tiếng: từ (Việt, Anh, Hàn) hoặc chữ (Nhật, Trung, viết liền)."""
    if language not in ("ja", "zh"):
        return [{"w": w, "s": sound_of(w)} for w in text.split()]
    out: list[dict[str, Any]] = []
    spaced = False
    for i, char in enumerate(text):
        if char.isspace():
            spaced = True
            continue
        latin = char.isascii() and char.isalnum()
        last = out[-1]["w"][-1] if out else ""
        joins = char in _CLOSERS or last in _OPENERS or (char.isascii() and not latin)
        joins = joins or (latin and last.isascii() and last.isalnum() and not spaced)
        voice = sounds[i] if sounds and i < len(sounds) and sounds[i].isascii() else sound_of(char)
        if out and joins:
            out[-1]["w"] += char
            out[-1]["s"] += voice if any(c.isalnum() for c in voice) else ""
        else:
            out.append({"w": char, "s": voice, "glue": bool(out) and not spaced})
        spaced = False
    return out


def read_tokens(words: list[dict[str, Any]], language: str) -> list[dict[str, Any]]:
    """Từ kèm cách đọc (đã tra ở bộ giọng) thành đơn vị phụ đề; khẩu hình theo đúng cách đọc."""
    out = []
    for i, word in enumerate(words):
        low = str(word.get("low") or "")
        glue = i > 0 and language in ("ja", "zh")
        out.append(
            {"w": word["w"], "s": low or sound_of(word["w"]), "glue": glue, "low": low,
             "parts": word.get("parts") or [[word["w"], ""]]}
        )  # fmt: skip
    return out


def joined(words: list[dict[str, Any]]) -> str:
    return "".join(("" if i == 0 or w.get("glue") else " ") + w["w"] for i, w in enumerate(words))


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


def words_on_voice(  # noqa: PLR0917 — một câu: chữ, tiếng, mốc, cách đọc
    text: str,
    level: Any,
    start: float,
    end: float,
    language: str = "vi",
    sounds: list[str] | None = None,
    read: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Mốc từng từ, chia theo phần CÓ TIẾNG của câu chứ không theo thời gian trôi qua."""
    words = read_tokens(read, language) if read else tokens(text, language, sounds)
    if not words:
        return []
    lo, hi = int(start * RATE), max(int(start * RATE) + 2, int(end * RATE))
    piece = level[lo:hi]
    if not len(piece):
        piece = np.ones(2)
    clock = np.concatenate(([0.0], np.cumsum((piece > 0.1).astype(float) + 0.02)))
    clock /= clock[-1]
    size = np.array([_weight(w, language) for w in words])
    marks = np.concatenate(([0.0], np.cumsum(size))) / size.sum()
    times = np.interp(marks, clock, np.arange(len(clock)) / RATE) + start
    return [
        {**w, "start": round(float(a), 3), "end": round(float(b), 3)}
        for w, a, b in zip(words, times[:-1], times[1:], strict=True)
    ]


def _weight(word: dict[str, Any], language: str) -> float:
    """Độ dài tương đối khi đọc. Tiếng Việt mỗi từ một âm tiết; tiếng khác đếm âm tiết."""
    if language == "vi":
        return 1.0 + 0.06 * min(8, len(word["w"]))
    pause = 0.5 if word["w"][-1] in ",.;:!?…、。，！？" else 0.0
    return 0.45 + 0.75 * len(vowels(word["s"])) + pause


def _seam(before: str, after: dict[str, Any]) -> float:
    """Chỗ ngắt đẹp tới đâu. Chữ Nhật liền nhau: ngắt trước chữ Hán hay katakana đứng sau hiragana,
    không cắt đôi một từ."""
    if before[-1] in ",;:….、，。；！？!?":
        return 9.0 if after.get("glue") else 2.5
    if not after.get("glue"):
        return 0.0
    kana = "\u3040" <= before[-1] <= "\u309f"
    fresh = not "\u3040" <= after["w"][0] <= "\u309f"
    return 5.0 if kana and fresh else 0.0


# có cách đọc thì mỗi đơn vị là cả một từ, nên một cụm ít đơn vị hơn
WORD_LIMITS = {"ja": 9, "zh": 8, "ko": 6}
LIMITS = {"vi": 9, "en": 8, "ko": 7, "ja": 20, "zh": 16}


def phrases(words: list[dict[str, Any]], limit: int = 9) -> list[list[dict[str, Any]]]:
    """Chia câu thành cụm phụ đề đều nhau, ưu tiên ngắt ở dấu phẩy, không để lẻ một hai chữ."""
    out: list[list[dict[str, Any]]] = []
    rest = list(words)
    while len(rest) > limit:
        half = len(rest) / max(2, -(-len(rest) // limit))
        spots = range(3, min(limit, len(rest) - 3) + 1)
        cut = min(spots, key=lambda i: abs(i - half) - _seam(rest[i - 1]["w"], rest[i]))
        out.append(rest[:cut])
        rest = rest[cut:]
    return [*out, rest] if rest else out


def mouth(level: Any, words: list[dict[str, Any]]) -> tuple[Any, Any]:
    """(độ mở, độ bè) theo thời gian; môi khép ở đầu từ bắt đầu bằng m, b, p, v."""
    wide = np.zeros(len(level))
    opening = level.copy()
    for word in words:
        a, b = int(word["start"] * RATE), int(word["end"] * RATE) + 1
        shapes = vowels(word.get("s", word["w"]))
        for k, shape in enumerate(shapes):
            lo, hi = a + (b - a) * k // len(shapes), a + (b - a) * (k + 1) // len(shapes)
            wide[lo:hi] = shape
            opening[lo:hi] *= 1.0 - 0.3 * abs(shape)  # i, u mở miệng ít hơn a
        if plain(word.get("s", word["w"])).startswith(_LIPS):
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
