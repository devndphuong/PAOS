"""Chọn giọng riêng cho từng nhân vật (ADR-0051).

Cao độ (Hz) đo từ câu đọc thử của từng giọng. Giọng trẻ em và người già được tạo bằng cách đổi cao
độ và tốc độ, vì bộ giọng chỉ có người lớn."""

from __future__ import annotations

from statistics import median
from typing import Any

from agents.dialogue.forms import Form

VOICES: dict[str, dict[str, list[tuple[str, int]]]] = {
    "vi": {
        "male": [
            ("Minh Quân", 166), ("Phạm Tuyên", 106), ("Mạnh Dũng", 158), ("Xuân Vĩnh", 111),
            ("Quang Sơn", 154), ("Anh Khôi", 107), ("Thanh Bình", 172), ("Thái Sơn", 134),
            ("Đức Trí", 102), ("Adam", 99),
        ],
        "female": [
            ("Trúc Ly", 262), ("Ngọc Huyền", 212), ("Đoan Trang", 236), ("Ngọc Linh", 214),
            ("Thục Đoan", 254), ("Ngọc Trân", 191), ("Quỳnh Anh", 230), ("Kim Thanh", 250),
            ("Mỹ Duyên", 265),
        ],
    },
    "en": {
        "male": [("st:M1", 140), ("st:M2", 85), ("st:M3", 98), ("st:M4", 117), ("st:M5", 90)],
        "female": [("st:F1", 191), ("st:F2", 190), ("st:F3", 171), ("st:F4", 200), ("st:F5", 156)],
    },
    "ja": {
        "male": [("st:M1", 134), ("st:M2", 103), ("st:M3", 108), ("st:M4", 124), ("st:M5", 92)],
        "female": [("st:F1", 214), ("st:F2", 237), ("st:F3", 183), ("st:F4", 196), ("st:F5", 167)],
    },
    "ko": {
        "male": [("st:M1", 154), ("st:M2", 104), ("st:M3", 108), ("st:M4", 153), ("st:M5", 88)],
        "female": [("st:F1", 188), ("st:F2", 242), ("st:F3", 182), ("st:F4", 203), ("st:F5", 161)],
    },
    "zh": {
        "male": [
            ("kk:zm_009", 124), ("kk:zm_010", 144), ("kk:zm_025", 131), ("kk:zm_031", 119),
        ],
        "female": [
            ("kk:zf_001", 264), ("kk:zf_003", 231), ("kk:zf_017", 316), ("kk:zf_022", 207),
            ("kk:zf_028", 245), ("kk:zf_044", 235),
        ],
    },
}  # fmt: skip
# tuổi -> (cao độ mong muốn nam, nữ; hệ số đổi cao độ nam, nữ; tốc độ)
_AGE = {
    "child": (175, 265, 1.38, 1.2, 1.02),
    "teen": (170, 258, 1.07, 1.04, 1.04),
    "adult": (135, 222, 1.0, 1.0, 1.0),
    "elder": (104, 195, 0.95, 0.93, 0.9),
}
_MANNER = {  # (tốc độ, độ biểu cảm của giọng)
    "calm": (0.96, 0.7), "lively": (1.07, 0.92), "shy": (0.94, 0.8), "stern": (0.98, 0.72),
    "warm": (1.0, 0.8), "playful": (1.06, 0.95),
}  # fmt: skip
# cảm xúc -> (tốc độ, cao độ, độ lớn): cùng một người nhưng câu buồn không đọc như câu vui
_MOOD = {
    "happy": (1.03, 1.03, 1.0), "laugh": (1.04, 1.05, 1.0), "sad": (0.92, 0.97, 0.85),
    "cry": (0.9, 1.02, 0.85), "angry": (1.07, 1.03, 1.15), "surprised": (1.04, 1.07, 1.08),
    "worried": (0.98, 1.01, 0.92), "shy": (0.94, 1.02, 0.82), "thinking": (0.92, 0.99, 0.9),
    "loving": (0.94, 1.0, 0.9), "scared": (1.05, 1.06, 0.9),
}  # fmt: skip
_CUE = {"laugh": "[cười] ", "sad": "[thở dài] "}


def _middle(pool: list[tuple[str, int]]) -> float:
    return float(median(x[1] for x in pool))


def cast_voices(characters: list[dict[str, Any]], language: str, form: Form) -> None:
    """Gắn `voice` cho từng người. Không hai người chung một giọng khi còn giọng trống."""
    used: set[str] = set()
    for person in characters:
        male, female, male_shift, female_shift, age_rate = _AGE[person["age"]]
        is_male = person["gender"] == "male"
        # bé trai nói gần giọng nữ hơn giọng đàn ông
        side = "female" if person["age"] == "child" else person["gender"]
        pool = VOICES[language][side]
        want = male if side == "male" else female
        want *= _middle(pool) / _middle(VOICES["vi"][side])  # mỗi bộ giọng một quãng khác nhau
        free = [v for v in pool if v[0] not in used] or pool
        name, _pitch = min(free, key=lambda v: abs(v[1] - want))
        used.add(name)
        shift = male_shift if is_male else female_shift
        if person["age"] == "child":
            shift = 1.14 if is_male else female_shift
        rate, warmth = _MANNER[person["manner"]]
        person["voice"] = {
            "id": name,
            "pitch": round(shift, 3),
            "rate": round(rate * age_rate * form.rate, 3),
            "expression": round(max(0.55, min(1.0, warmth * form.warmth)), 2),
            "feeling": form.warmth,
        }


def delivery(person: dict[str, Any], emotion: str) -> dict[str, float]:
    """Tốc độ, cao độ, độ lớn cho một câu cụ thể. Bản tin nén cảm xúc, tranh luận đẩy lên."""
    voice = person["voice"]
    k = float(voice.get("feeling") or 1.0)
    rate, pitch, gain = (1 + (x - 1) * k for x in _MOOD.get(emotion, (1.0, 1.0, 1.0)))
    return {
        "rate": round(float(voice["rate"]) * rate, 3),
        "pitch": round(float(voice["pitch"]) * pitch, 3),
        "gain": round(gain, 3),
    }


def voiced_text(text: str, emotion: str, first: bool, language: str = "vi") -> str:
    """Thêm tiếng cười/thở dài thật vào đầu câu đầu tiên; chỉ bộ giọng Việt hiểu ký hiệu này."""
    laughing = emotion == "laugh" and any(x in text.lower() for x in ("haha", "hihi", "hehe"))
    cue = _CUE.get(emotion, "") if first and not laughing and language == "vi" else ""
    return cue + text
