"""Ngôn ngữ đầu ra và nhận ngôn ngữ của chữ đầu vào (ADR-0053).

Thêm ngôn ngữ: một mục trong LANGUAGES, một dòng giọng trong `casting.VOICES`."""

from __future__ import annotations

import re
from typing import NamedTuple


class Language(NamedTuple):
    name: str  # tiếng Việt, đưa cho máy dịch
    native: str
    script: str  # biểu thức cho một ký tự đặc trưng; bản dịch phải có
    note: str = ""  # dặn riêng cho máy dịch


_VI = r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]"
LANGUAGES: dict[str, Language] = {
    "vi": Language("tiếng Việt", "Tiếng Việt", r"[a-zà-ỹđ]", "Xưng hô đúng vai vế, tự nhiên."),
    "en": Language("tiếng Anh", "English", r"[a-z]", "Nói thường ngày, rút gọn (I'm, don't)."),
    "ja": Language(
        "tiếng Nhật", "日本語", r"[\u3040-\u30ff\u4e00-\u9fff]",
        "Chọn thể lịch sự hay thân mật theo quan hệ nhân vật; tên Việt viết bằng katakana.",
    ),
    "zh": Language(
        "tiếng Trung giản thể", "中文", r"[\u4e00-\u9fff]",
        "Khẩu ngữ tự nhiên, chữ giản thể; tên Việt chuyển sang chữ Hán hoặc phiên âm quen dùng.",
    ),
    "ko": Language(
        "tiếng Hàn", "한국어", r"[\uac00-\ud7a3]",
        "Chọn 존댓말 hay 반말 theo quan hệ nhân vật; tên Việt viết bằng Hangul.",
    ),
}  # fmt: skip
VIETNAMESE = re.compile(_VI, re.I)
_KANA, _HAN = re.compile(r"[\u3040-\u30ff]"), re.compile(r"[\u4e00-\u9fff]")
_HANGUL = re.compile(r"[\uac00-\ud7a3]")
_ENGLISH = re.compile(r"\b(the|is|are|you|and|to|of|what|it|that|this|i'm|don't)\b", re.I)


def detect(text: str) -> str:
    """Ngôn ngữ của nội dung gốc; không chắc thì coi là tiếng Việt (có thể gõ không dấu)."""
    letters = max(1, sum(c.isalpha() for c in text))
    if len(_HANGUL.findall(text)) / letters > 0.3:  # noqa: PLR2004
        return "ko"
    if len(_KANA.findall(text)) / letters > 0.15:  # noqa: PLR2004
        return "ja"
    if len(_HAN.findall(text)) / letters > 0.3:  # noqa: PLR2004
        return "zh"
    if len(VIETNAMESE.findall(text)) / letters > 0.02:  # noqa: PLR2004
        return "vi"
    words = max(1, len(text.split()))
    return "en" if len(_ENGLISH.findall(text)) / words > 0.12 else "vi"  # noqa: PLR2004


_LOWER = re.compile(r"\b[a-z]{3,}\b")
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7a3]")
# bảng mã chữ quốc gia: chữ Hán không có trong đó là chữ của nước khác lẫn vào
_CHARSET = {"ja": "cp932", "zh": "gb2312"}


def mixed(text: str, language: str) -> bool:
    """Lẫn chữ của thứ tiếng khác, lỗi hay gặp ở mô hình nhỏ: chữ Hán giản thể trong câu Nhật, từ
    tiếng Anh giữa câu Hàn. Tên riêng, nhãn hiệu (có chữ hoa) thì được."""
    if language in ("vi", "en"):
        return bool(_CJK.search(text))
    if _LOWER.search(text):
        return True
    if language == "ko":
        return bool(_HAN.search(text) or _KANA.search(text))
    if _HANGUL.search(text):
        return True
    for char in _HAN.findall(text):
        try:
            char.encode(_CHARSET[language])
        except UnicodeEncodeError:
            return True
    return language == "zh" and bool(_KANA.search(text))


def fits(text: str, language: str, names: list[str]) -> bool:
    """Chữ này đúng là ngôn ngữ đích: có chữ của tiếng đó, không sót tiếng Việt (trừ tên riêng)."""
    if not any(c.isalnum() for c in text):  # chữ rỗng không phải là một bản dịch
        return False
    for name in names:
        text = text.replace(name, "")
    if language != "vi" and VIETNAMESE.search(text):
        return False
    if mixed(text, language):
        return False
    if language in ("vi", "en"):
        return any(c.isalnum() for c in text)
    return bool(re.search(LANGUAGES[language].script, text)) or not any(c.isalpha() for c in text)
