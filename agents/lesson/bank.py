"""Bộ bài soạn sẵn và luật kiểm một bài (ADR-0069)."""

from __future__ import annotations

import copy
import functools
import re
from pathlib import Path
from typing import Any

import yaml

from agents.lesson import phrases, talk

_PATH = Path(__file__).parent / "bank.yaml"
_OTHERS: dict[str, Any] = {phrases.KIND: phrases, talk.KIND: talk}
SPOKEN = ("ask", "wrong", "huh", "right", "reply", "swap", "turn")
_JAPANESE = re.compile(r"[぀-ヿ一-鿿]")
# Chữ có nhiều cách đọc: máy có thể hiện một đằng, đọc một nẻo. Phải viết bằng kana.
_UNSURE = {"日本": "にほん", "辛い": "からい"}
_STOPS = re.compile(r"(?<=[.!?])\s+")


# Tên riêng phải giữ chữ hoa khi dòng chữ to trên hình thành câu chú thích.
_PLACES = re.compile(
    r"(?<!chủ )(?<!sinh )(?<!cập )\bnhật\b(?: bản)?|\bviệt nam\b|\b(?:tokyo|osaka|kyoto)\b"
)


def sentence(loud: str) -> str:
    """CHỮ TO TRÊN HÌNH thành câu thường, không làm mất chữ hoa của tên riêng."""
    return _PLACES.sub(lambda m: m.group(0).title(), loud.capitalize())


@functools.lru_cache(maxsize=1)
def _bank() -> tuple[dict[str, Any], ...]:
    return tuple(yaml.safe_load(_PATH.read_text(encoding="utf-8")))


def lessons() -> list[dict[str, Any]]:
    return copy.deepcopy(list(_bank()))


def unused(titles: list[str], own: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Bài chưa làm cho kênh này: bài kênh tự soạn trước, rồi tới bài soạn sẵn. Giữ thứ tự vì cuối
    mỗi bài hứa đúng bài kế tiếp. Bài kênh sửa từ bài soạn sẵn (cùng `id`) thay bài gốc."""
    done = {t.strip().lower() for t in titles}
    mine = own or []
    taken = {x.get("id") for x in mine}
    every = [*mine, *(x for x in lessons() if x["id"] not in taken)]
    return [x for x in every if x["title"].lower() not in done and not problems(x)]


def sentences(text: str) -> list[str]:
    return [s for s in _STOPS.split(text.strip()) if s]


def problems(lesson: dict[str, Any]) -> list[str]:
    """Vì sao bài này chưa dựng được. Rỗng nghĩa là đủ và đúng khuôn."""
    if lesson.get("kind") in _OTHERS:
        return _OTHERS[lesson["kind"]].problems(lesson)
    out = [f"thiếu {k}" for k in (*SPOKEN, "verdict", "why", "fix", "next") if not lesson.get(k)]
    if out:
        return out
    for key in SPOKEN:
        if not _JAPANESE.search(lesson[key].get("ja") or ""):
            out.append(f"{key}: thiếu câu tiếng Nhật")
        for word, kana in _UNSURE.items():
            if word in (lesson[key].get("ja") or ""):
                out.append(f"{key}: {word} có nhiều cách đọc, hãy viết {kana}")
        if not str(lesson[key].get("vi") or "").strip():
            out.append(f"{key}: thiếu nghĩa tiếng Việt")
    if len(sentences(lesson["why"])) != 2:  # noqa: PLR2004 — một câu tình huống, một câu chỗ sai
        out.append("why: phải đúng hai câu")
    if len(lesson.get("things") or []) != 3:  # noqa: PLR2004
        out.append("things: cần đúng ba món đồ")
    if len([x for x in lesson.get("hook") or [] if str(x).strip()]) != 2:  # noqa: PLR2004
        out.append("hook: cần đúng hai dòng chữ mở màn")
    out += _pattern(lesson)
    return out


def _pattern(lesson: dict[str, Any]) -> list[str]:
    """Ba câu right, swap, turn phải cùng đuôi: người xem chỉ đổi đúng phần đầu câu."""
    pattern = lesson["right"].get("ja") or ""
    parts = "".join(p["ja"] for p in lesson["fix"].get("parts") or [])
    out = [] if parts == pattern.strip("。") else ["fix: các mảnh ghép lại phải đúng bằng câu đúng"]
    for key in ("swap", "turn"):
        other = lesson[key].get("ja") or ""
        same = 0
        while same < min(len(pattern), len(other)) and pattern[-1 - same] == other[-1 - same]:
            same += 1
        if same < 3 or other == pattern:  # noqa: PLR2004 — ít nhất trợ từ và đuôi câu
            out.append(f"{key}: phải giống câu đúng, chỉ khác từ đầu câu")
    return out


def blank(lesson_id: str) -> dict[str, Any]:
    """Khuôn cho một bài mới: lấy bài đầu tiên làm mẫu để không thiếu mục nào."""
    made = lessons()[0]
    made["id"], made["title"] = lesson_id, ""
    return made


def outline(lesson: dict[str, Any]) -> dict[str, Any]:
    """Tóm tắt cho người duyệt và chú thích khi đăng. `also` chỉ người duyệt thấy, để mọi câu tiếng
    Nhật được nói trong video đều đã được xem."""

    if lesson.get("kind") in _OTHERS:
        return _OTHERS[lesson["kind"]].outline(lesson)

    def pair(key: str) -> str:
        return f"{lesson[key]['ja']} ({lesson[key]['vi']})"

    return {
        "title": lesson["title"],
        "hook": sentence(" ".join(lesson["hook"])),
        "points": [
            f"❌ {pair('wrong')}",
            f"✅ {pair('right')}",
            f"🔁 {pair('swap')}",
            f"🎤 {pair('turn')}",
        ],
        "also": [f"Người Nhật nói: {pair('ask')}, {pair('huh')}, {pair('reply')}"],
        "cta": "Theo dõi để học mỗi ngày một câu.",
        "tags": list(lesson["tags"]),
        "lesson": lesson,
    }
