"""Chọn giọng riêng cho từng nhân vật (ADR-0051).

Cao độ (Hz) đo từ câu đọc thử của từng giọng. Giọng trẻ em và người già được tạo bằng cách đổi cao
độ và tốc độ, vì bộ giọng chỉ có người lớn."""

from __future__ import annotations

from typing import Any

VOICES: dict[str, list[tuple[str, int]]] = {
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


def cast_voices(characters: list[dict[str, Any]], energy: float = 1.0) -> None:
    """Gắn `voice` cho từng người. Không hai người chung một giọng khi còn giọng trống."""
    used: set[str] = set()
    for person in characters:
        male, female, male_shift, female_shift, age_rate = _AGE[person["age"]]
        is_male = person["gender"] == "male"
        # bé trai nói gần giọng nữ hơn giọng đàn ông
        pool = VOICES["female" if person["age"] == "child" else person["gender"]]
        want = female if person["age"] == "child" else (male if is_male else female)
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
            "rate": round(rate * age_rate, 3),
            "expression": round(min(1.0, warmth * (0.9 + 0.1 * energy)), 2),
        }


def delivery(person: dict[str, Any], emotion: str) -> dict[str, float]:
    """Tốc độ, cao độ, độ lớn cho một câu cụ thể."""
    rate, pitch, gain = _MOOD.get(emotion, (1.0, 1.0, 1.0))
    voice = person["voice"]
    return {
        "rate": round(voice["rate"] * rate, 3),
        "pitch": round(voice["pitch"] * pitch, 3),
        "gain": gain,
    }


def voiced_text(text: str, emotion: str, first: bool) -> str:
    """Thêm tiếng cười/thở dài thật vào đầu câu đầu tiên khi cảm xúc cần."""
    laughing = emotion == "laugh" and any(x in text.lower() for x in ("haha", "hihi", "hehe"))
    return (_CUE.get(emotion, "") if first and not laughing else "") + text
