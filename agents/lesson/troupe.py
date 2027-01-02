# ruff: noqa: E501 — bảng nhân vật, mỗi người một dòng
"""Đoàn nhân vật tranh gốc: chọn người và giọng cho từng video, không lặp lại người vừa đóng
(ADR-0080).

Hàm thuần: ai đã đóng những video gần đây thì nơi gọi đưa vào. Cùng đầu vào thì cùng kết quả, nên
dựng lại một video không đổi diễn viên."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Any

from agents.dialogue.casting import VOICES as POOLS

# mã nhân vật -> (giới, tuổi, tên gọi, từ người dùng hay dùng để gọi)
PEOPLE: dict[str, tuple[str, str, str, str]] = {
    "office_man": ("male", "adult", "anh áo vest", r"(?:anh|chàng|người) (?:áo )?vest|nhân viên nam"),
    "glasses_man": ("male", "adult", "anh đeo kính", r"(?:anh|thầy|chàng)(?: trai)? (?:đeo )?kính|thầy giáo"),
    "blond_man": ("male", "adult", "chàng trai tóc vàng", r"(?:anh|chàng)(?: trai)? tóc vàng|nam tóc vàng"),
    "grandfather": ("male", "elder", "ông", r"\bông(?: (?:già|lão|cụ|nội|ngoại))?\b(?! ta)"),
    "kind_woman": ("female", "adult", "cô gái áo hồng", r"cô(?: gái)? (?:áo hồng|hiền|tóc nâu)"),
    "office_woman": ("female", "adult", "chị công sở", r"chị (?:công sở|văn phòng)|cô giáo|nhân viên nữ"),
    "bright_woman": ("female", "adult", "cô gái tóc vàng", r"(?:cô|chị)(?: gái)? tóc vàng|nữ tóc vàng"),
    "grandmother": ("female", "elder", "bà", r"\bbà(?: (?:già|lão|cụ|nội|ngoại))?\b"),
}  # fmt: skip
# Người đã có giọng hợp tuổi; người trẻ thì giọng nào cùng giới cũng được.
_ELDER_VOICES = {"male": ("st:M4", "kk:zm_031"), "female": ("st:F4", "kk:zf_022")}
NARRATORS = ("Trúc Ly", "Ngọc Huyền", "Đoan Trang", "Minh Quân", "Quỳnh Anh", "Quang Sơn")
_FEMALE = frozenset(
    "lan hoa mai huong hong linh trang thao ngoc nga thuy thu ha phuong yen nhung van chi my hang "
    "hien loan diep dao cuc xuan oanh tham thanh-thao kim-anh quynh uyen vy thy tram tuyet nhi an-nhien "
    "sakura yuki hanako yui aoi mei ayumi haruka keiko mika emi anna emma sophia mary lisa jane amy "
    "minji jisoo mina sora li-na mei-li me ba co chi vo gai".split()
)
_MALE = frozenset(
    "minh hung nam tuan dung hai long son duc quan khoa kien bao phong hoang huy thang cuong trung "
    "tan hieu dat loi phuc khanh viet tung bach thinh quang manh tien anh-tuan lam binh "
    "taro kenji hiroshi takeshi yuto haruto ken akira tom john david mike peter james jack ben "
    "minho jun junho wei bo ong chu anh trai thay".split()
)


def plain(text: str) -> str:
    """Bỏ dấu, chữ thường: "Lan Anh" -> "lan anh"."""
    flat = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in flat if not unicodedata.combining(c))


def gender_of(name: str, said: str = "") -> str:
    """Giới của một người: lời tả trong ngoặc trước, rồi tới tên. Không chắc thì rỗng."""
    about = said.lower()
    if re.search(r"\b(?:nữ|cô|chị|bà|female|woman)\b", about):
        return "female"
    if re.search(r"\b(?:nam|anh|ông|chú|male|man)\b", about):
        return "male"
    words = plain(name).split()
    for word in [*reversed(words), "-".join(words)]:  # tiếng Việt: tên riêng đứng cuối
        if word in _FEMALE:
            return "female"
        if word in _MALE:
            return "male"
    return ""


def wanted(text: str) -> list[str]:
    """Nhân vật người dùng gọi tên trong đề bài, theo thứ tự nhắc tới."""
    hits = [(m.start(), k) for k, p in PEOPLE.items() if (m := re.search(p[3], text.lower()))]
    return [k for _, k in sorted(hits)]


def _age(name: str) -> str:
    words = set(plain(name).split())
    return "elder" if words & {"ong", "ba", "noi", "ngoai", "cu"} else "adult"


def cast(
    names: Sequence[tuple[str, str]], language: str, recent: Sequence[dict[str, Any]], seed: int = 0
) -> tuple[list[str], list[str]]:
    """(nhân vật, giọng) cho từng người. `names`: (tên, mã nhân vật đã chỉ định hoặc giới, hoặc rỗng).
    `recent`: `{"people": [...], "voices": [...]}` của các video gần đây, mới nhất trước."""
    people: list[str] = []
    voices: list[str] = []
    for n, (name, hint) in enumerate(names):
        if hint in PEOPLE and hint not in people:
            people.append(hint)
        else:
            gender = hint if hint in ("male", "female") else gender_of(name)
            if not gender:  # không biết: khác giới với người trước cho dễ phân biệt giọng
                before = PEOPLE[people[-1]][0] if people else ("female", "male")[seed % 2]
                gender = ("female" if before == "male" else "male") if people else before
            age = _age(name)
            pool = [k for k, p in PEOPLE.items() if p[:2] == (gender, age) and k not in people]
            pool = pool or [k for k, p in PEOPLE.items() if p[0] == gender and k not in people]
            pool = pool or [k for k in PEOPLE if k not in people]
            people.append(_freshest(pool, [r["people"] for r in recent], seed + n))
        voices.append(_voice(people[-1], language, voices, recent, seed + n))
    return people, voices


def _voice(
    person: str, language: str, taken: list[str], recent: Sequence[dict[str, Any]], seed: int
) -> str:
    gender, age = PEOPLE[person][:2]
    pool = [v for v, _ in POOLS[language][gender]]
    old = [v for v in _ELDER_VOICES[gender] if v in pool]
    young = [v for v in pool if v not in _ELDER_VOICES[gender]]
    pool = (old if age == "elder" and old else young) or pool
    free = [v for v in pool if v not in taken] or [v for v, _ in POOLS[language][gender]]
    return _freshest(free, [r["voices"] for r in recent], seed)


def narrator(recent: Sequence[dict[str, Any]], seed: int = 0) -> str:
    """Giọng dẫn tiếng Việt, cũng đổi theo video."""
    return _freshest(list(NARRATORS), [[r.get("narrator")] for r in recent], seed)


def _freshest(pool: list[str], used: list[list[Any]], seed: int) -> str:
    """Ai lâu chưa xuất hiện nhất; bằng nhau thì theo `seed` để video đầu tiên cũng không luôn
    là một người."""

    def idle(key: str) -> int:
        return next((n for n, row in enumerate(used) if key in row), len(used) + 1)

    best = max(idle(k) for k in pool)
    rested = [k for k in pool if idle(k) == best]
    return rested[seed % len(rested)]
