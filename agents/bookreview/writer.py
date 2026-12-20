"""Lời nhắc và khuôn JSON cho hai việc cần mô hình chữ: phân tích tư liệu và viết lời (ADR-0049)."""

from __future__ import annotations

import json
from typing import Any

from agents.bookreview.director import SECTIONS
from agents.bookreview.source import STORY_CATEGORIES

SYSTEM = (
    "Bạn là nhà phê bình sách và truyện người Việt. Viết tiếng Việt tự nhiên như người nói, "
    "không sáo rỗng, không mở đầu kiểu 'Xin chào các bạn'. CHỈ dùng điều có trong TƯ LIỆU; "
    "không bịa tên, số, lời trích hay chi tiết. Thiếu thông tin thì để trống."
)
_TEXT = {"type": "string"}
_LIST = {"type": "array", "items": _TEXT, "maxItems": 4}
_RATINGS = {
    "type": "array",
    "maxItems": 4,
    "items": {
        "type": "object",
        "properties": {
            "criterion": _TEXT,
            "score": {"type": "integer", "minimum": 1, "maximum": 5},
            "why": _TEXT,
        },
        "required": ["criterion", "score", "why"],
    },
}
_CHARACTERS = {
    "type": "array",
    "maxItems": 4,
    "items": {
        "type": "object",
        "properties": {
            "name": _TEXT,
            "role": _TEXT,
            "motivation": _TEXT,
            "appearance_en": _TEXT,
        },
        "required": ["name", "role", "appearance_en"],
    },
}
_COMMON = {
    "genre": _TEXT,
    "audience": _TEXT,
    "themes": _LIST,
    "strengths": _LIST,
    "weaknesses": _LIST,
    "verdict": _TEXT,
    "not_for": _TEXT,
    "ratings": _RATINGS,
    "missing": _LIST,
}
_STORY = {"premise": _TEXT, "events": _LIST, "conflicts": _LIST, "characters": _CHARACTERS}
_FACT = {"premise": _TEXT, "key_ideas": _LIST, "practical_value": _TEXT}


def analysis_schema(category: str) -> dict[str, Any]:
    props = {**(_STORY if category in STORY_CATEGORIES else _FACT), **_COMMON}
    return {"type": "object", "properties": props, "required": list(props)}


def analysis_prompt(project: dict[str, Any], notes: str, spoiler: bool) -> str:
    story = str(project.get("category")) in STORY_CATEGORIES
    ask = (
        "cốt truyện, sự kiện chính, mâu thuẫn, nhân vật (appearance_en là ngoại hình gợi ý "
        "bằng tiếng Anh, người trưởng thành trừ khi tư liệu nói khác)"
        if story
        else "luận điểm chính (key_ideas), giá trị thực tế, phản biện"
    )
    hide = "Không tiết lộ diễn biến cuối hay cái kết. " if story and not spoiler else ""
    return (
        f"Tác phẩm: {project.get('title')} — tác giả: {project.get('author') or 'chưa rõ'} "
        f"(loại: {project.get('category')}).\nTƯ LIỆU:\n{notes}\n\n"
        f"Phân tích: {ask}; điểm mạnh, điểm yếu, ai không hợp, chấm 1-5 theo tiêu chí kèm lý do; "
        f"'missing' ghi những gì tư liệu chưa cho biết. {hide}Trả đúng JSON."
    )


def script_schema(scenes: int) -> dict[str, Any]:
    item = {
        "type": "object",
        "properties": {"narration": _TEXT, "visual_en": _TEXT},
        "required": ["narration", "visual_en"],
    }
    return {
        "type": "object",
        "properties": {
            "scenes": {"type": "array", "items": item, "minItems": scenes, "maxItems": scenes}
        },
        "required": ["scenes"],
    }


def script_prompt(
    project: dict[str, Any],
    analysis: dict[str, Any],
    notes: str,
    sections: list[str],
    words: int,
) -> str:
    plan = "\n".join(f"{i + 1}. {SECTIONS[s]}" for i, s in enumerate(sections))
    brief = {k: v for k, v in analysis.items() if k not in ("missing", "ratings") and v}
    return (
        f"Tác phẩm: {project.get('title')} (loại: {project.get('category')}).\n"
        f"TƯ LIỆU:\n{notes}\n\nPHÂN TÍCH:\n{json.dumps(brief, ensure_ascii=False)}\n\n"
        f"Viết lời đọc cho video review gồm đúng {len(sections)} cảnh, theo thứ tự:\n{plan}\n\n"
        f"Mỗi cảnh: narration khoảng {words} tiếng (chữ) tiếng Việt, nối mạch với cảnh trước; "
        "visual_en tả MỘT hình minh họa bằng tiếng Anh (ai, đang làm gì, ở đâu, ánh sáng), "
        "không có chữ trong hình. Trả đúng JSON."
    )
