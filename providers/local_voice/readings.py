"""Cách đọc từng từ cho phụ đề (ADR-0054): furigana và romaji cho tiếng Nhật, pinyin cho tiếng
Trung, chữ Latin cho tiếng Hàn. Tra từ điển trên máy, không gọi mạng.

Nạp được cả trong `polyglot-venv` lẫn trong paosd (phần không cần từ điển).
Mỗi từ là {"w": chữ, "low": đọc ở dưới, "parts": [[chữ, đọc ở trên], ...]}; ghép mọi "w" lại
đúng nguyên câu."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

_KANJI = re.compile(r"[\u3400-\u9fff々〆ヶ]")
_HAN_RUN = re.compile(r"[\u3400-\u9fff々〆ヶ]+|[^\u3400-\u9fff々〆ヶ]+")

# --- kana sang romaji (Hepburn, nguyên âm dài có gạch) -----------------------------------------
_ROWS = {
    "": "アイウエオ", "k": "カキクケコ", "s": "サシスセソ", "t": "タチツテト", "n": "ナニヌネノ",
    "h": "ハヒフヘホ", "m": "マミムメモ", "r": "ラリルレロ", "g": "ガギグゲゴ", "z": "ザジズゼゾ",
    "d": "ダヂヅデド", "b": "バビブベボ", "p": "パピプペポ",
}  # fmt: skip
_KANA = {c: head + v for head, row in _ROWS.items() for c, v in zip(row, "aiueo", strict=True)}
_KANA |= {"シ": "shi", "チ": "chi", "ツ": "tsu", "フ": "fu", "ジ": "ji", "ヂ": "ji", "ヅ": "zu"}
_KANA |= {
    "ヤ": "ya",
    "ユ": "yu",
    "ヨ": "yo",
    "ワ": "wa",
    "ヲ": "o",
    "ヴ": "vu",
    "ヰ": "i",
    "ヱ": "e",
}
_SMALL = {"ャ": "ya", "ュ": "yu", "ョ": "yo", "ァ": "a", "ィ": "i", "ゥ": "u", "ェ": "e", "ォ": "o"}
_LONG = {"a": "ā", "i": "ī", "u": "ū", "e": "ē", "o": "ō"}


def hiragana(text: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def katakana(text: str) -> str:
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def romaji(kana: str) -> str:
    out = ""
    double = False
    for char in katakana(kana):
        if char == "ッ":
            double = True
        elif char == "ー":
            out = out[:-1] + _LONG.get(out[-1], out[-1]) if out else out
        elif char == "ン":
            out += "n"
        elif char in _SMALL and out:
            tail = _SMALL[char]
            stem = out[:-1]
            if tail[0] == "y" and stem.endswith(("sh", "ch", "j")):
                tail = tail[1:]
            out = stem + tail
        elif char in _KANA:
            sound = _KANA[char]
            if double:
                sound = ("t" if sound.startswith("ch") else sound[0]) + sound
                double = False
            if out.endswith("n") and sound[0] in "aiueoy" and out[-1:] == "n":
                out += "'"
            out += sound
    return out


def furigana(surface: str, reading: str) -> list[list[str]]:
    """Chỉ chú âm phần chữ Hán, phần kana giữ nguyên: 歩いて -> 歩(ある) いて."""
    if not _KANJI.search(surface) or not reading:
        return [[surface, ""]]
    runs = _HAN_RUN.findall(surface)
    pattern = "".join("(.+?)" if _KANJI.match(r) else re.escape(hiragana(r)) for r in runs)
    found = re.fullmatch(pattern, hiragana(reading))
    if not found:
        return [[surface, hiragana(reading)]]
    said = iter(found.groups())
    return [[r, next(said) if _KANJI.match(r) else ""] for r in runs]


def _word(surface: str, low: str = "", parts: list[list[str]] | None = None) -> dict[str, Any]:
    return {"w": surface, "low": low, "parts": parts or [[surface, ""]]}


def _spoken(token: Any) -> tuple[str, str]:
    """(kana viết, kana phát âm) của một từ trong từ điển; từ lạ toàn kana thì tự đọc."""
    kana = token.surface if all(_is_kana(c) for c in token.surface) else ""
    read = token.reading if token.reading not in ("*", "") else kana
    said = token.phonetic if token.phonetic not in ("*", "") else read
    return read, said


def _is_kana(char: str) -> bool:
    return "\u3040" <= char <= "\u30ff"


# câu chào mà từ điển hay cắt đôi
_WHOLE = ("ただいま", "いただきます", "ごちそうさま", "おはよう", "おかえりなさい", "おめでとう")


def _joins(token: Any, before: Any) -> bool:
    """Đuôi từ dính vào từ trước cho dễ đọc: 待っ+て+い+た, りん+さん. です, は, よ đứng riêng."""
    pos, old = token.part_of_speech.split(","), before.part_of_speech.split(",")
    if old[0] == "接頭詞" or before.surface + token.surface in _WHOLE:  # お + ばあちゃん
        return True
    if pos[0] == "助動詞":
        return token.base_form not in ("です", "だ") and old[0] in ("動詞", "形容詞", "助動詞")
    if pos[0] == "助詞":
        soft = token.surface in ("て", "で", "ちゃ", "じゃ", "ば", "たり")
        return pos[1] == "接続助詞" and soft and old[0] in ("動詞", "形容詞", "助動詞")
    if pos[0] == "動詞":
        return pos[1] in ("非自立", "接尾") and (
            old[0] in ("動詞", "助動詞") or before.surface == "て"
        )
    return pos[0] == "名詞" and pos[1] == "接尾" and old[0] == "名詞"


def japanese(text: str, tokens: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    before = None
    sounds: list[str] = []
    for token in tokens:
        read, said = _spoken(token)
        month = token.surface == "月" and before is not None and before.surface[-1:].isdigit()
        if month:  # từ điển đọc là "tsuki" (mặt trăng); sau số là tháng
            read = said = "ガツ"
        parts = furigana(token.surface, read)
        if before is not None and out and (month or _joins(token, before)):
            sounds[-1] += said
            out[-1]["w"] += token.surface
            out[-1]["parts"] += parts
        else:
            out.append(_word(token.surface, "", parts))
            sounds.append(said)
        before = token
    for word, said in zip(out, sounds, strict=True):
        word["low"] = romaji(said)
        word["parts"] = [p for p in word["parts"] if p[0]]
    return out


# --- Hangul sang chữ Latin (Revised Romanization theo cách phát âm) ------------------------------
_LEAD = "g kk n d tt r m b pp s ss _ j jj ch k t p h".split()
_VOWEL = "a ae ya yae eo e yeo ye o wa wae oe yo u wo we wi yu eu ui i".split()
_TAIL = ["", *"ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"]
_CODA = {
    "": "", **dict.fromkeys("ㄱㄲㅋㄳㄺ", "k"), **dict.fromkeys("ㄴㄵㄶ", "n"),
    **dict.fromkeys("ㄷㅅㅆㅈㅊㅌㅎ", "t"), **dict.fromkeys("ㄹㄼㄽㄾㅀ", "l"),
    **dict.fromkeys("ㅁㄻ", "m"), **dict.fromkeys("ㅂㅍㅄㄿ", "p"), "ㅇ": "ng",
}  # fmt: skip
_CARRY = {  # âm cuối nối sang âm tiết bắt đầu bằng nguyên âm: (còn lại, chuyển sang)
    "ㄱ": ("", "g"), "ㄲ": ("", "kk"), "ㅋ": ("", "k"), "ㄴ": ("", "n"), "ㄷ": ("", "d"),
    "ㅌ": ("", "t"), "ㄹ": ("", "r"), "ㅁ": ("", "m"), "ㅂ": ("", "b"), "ㅍ": ("", "p"),
    "ㅅ": ("", "s"), "ㅆ": ("", "ss"), "ㅈ": ("", "j"), "ㅊ": ("", "ch"), "ㅇ": ("ng", ""),
    "ㅎ": ("", ""), "ㄳ": ("k", "s"), "ㄵ": ("n", "j"), "ㄶ": ("", "n"), "ㄺ": ("l", "g"),
    "ㄻ": ("l", "m"), "ㄼ": ("l", "b"), "ㄽ": ("l", "s"), "ㄾ": ("l", "t"), "ㄿ": ("l", "p"),
    "ㅀ": ("", "r"), "ㅄ": ("p", "s"),
}  # fmt: skip
_NASAL = {"k": "ng", "t": "n", "p": "m"}
_BREATH = {"g": "k", "d": "t", "j": "ch"}


def _meet(  # noqa: PLR0911 — mỗi luật biến âm một nhánh
    tail: str, lead: str, vowel: str
) -> tuple[str, str]:
    """Âm cuối gặp âm đầu kế tiếp: nối âm, bật hơi, mũi hóa, l hóa."""
    coda = _CODA[tail]
    if lead == "_":
        left, moved = _CARRY.get(tail, ("", ""))
        if vowel == "i" and tail in ("ㄷ", "ㅌ"):
            moved = "j" if tail == "ㄷ" else "ch"
        return left, moved
    if tail in ("ㅎ", "ㄶ", "ㅀ") and lead in (*_BREATH, "s", "n"):
        left = {"ㅎ": "", "ㄶ": "n", "ㅀ": "l"}[tail]
        if lead == "n":
            return ("n", "n") if tail != "ㅀ" else ("l", "l")
        return left, _BREATH.get(lead, "ss")
    if lead == "h" and coda in ("k", "t", "p"):
        return "", "ch" if tail in ("ㅈ", "ㄵ") else coda
    if coda in _NASAL and lead in ("n", "m", "r"):
        return _NASAL[coda], "n" if lead == "r" else lead
    if lead == "r":
        return ("l", "l") if coda in ("l", "n") else (coda, "n" if coda in ("m", "ng") else "r")
    if coda == "l" and lead == "n":
        return "l", "l"
    return coda, lead


def korean_word(word: str) -> str:
    out, tail = "", None
    for char in word:
        code = ord(char) - 0xAC00
        if not 0 <= code < 11172:  # noqa: PLR2004 — ngoài bảng Hangul: dấu câu, số
            out += _CODA[tail] if tail else ""
            tail = None
            continue
        lead, vowel, end = _LEAD[code // 588], _VOWEL[code // 28 % 21], _TAIL[code % 28]
        if tail is None:
            out += "" if lead == "_" else lead
        else:
            left, right = _meet(tail, lead, vowel)
            out += left + right
        out += vowel
        tail = end
    return out + (_CODA[tail] if tail else "")


def korean(text: str) -> list[dict[str, Any]]:
    return [_word(w, korean_word(w)) for w in text.split()]


# --- tiếng Trung ---------------------------------------------------------------------------------
def chinese(words: list[str], pinyin: Any) -> list[dict[str, Any]]:
    return [_word(w, pinyin(w) if _KANJI.search(w) else "") for w in words if w]


def tidy(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dấu câu dính vào từ đứng trước, dấu mở ngoặc dính vào từ sau: không dấu nào đứng đầu dòng."""
    out: list[dict[str, Any]] = []
    opening = ""
    for word in words:
        mark = all(unicodedata.category(c)[0] in "PSZ" for c in word["w"])
        if mark and word["w"].strip() in ("「", "『", "（", "《", "“", "【"):  # noqa: RUF001
            opening += word["w"]
        elif mark and out and not opening:
            out[-1]["w"] += word["w"]
            out[-1]["parts"].append([word["w"], ""])
        else:
            if opening:
                word = {**word, "w": opening + word["w"], "parts": [[opening, ""], *word["parts"]]}  # noqa: PLW2901
                opening = ""
            out.append(word)
    return out
