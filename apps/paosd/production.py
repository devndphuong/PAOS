"""Một nội dung đã duyệt -> phân cảnh video và chú thích từng nền tảng (hàm thuần, ADR-0068).

Viết một lần, dùng cho nhiều nền tảng: chỉ đổi khung hình, độ dài chú thích và hashtag."""

from __future__ import annotations

from typing import Any

# Giới hạn độ dài thận trọng; Phase 6 kiểm lại với tài liệu chính thức trước khi đăng.
_CAPTION = {"tiktok": 2000, "facebook": 5000, "youtube": 4500}
_TITLE = {"tiktok": 90, "facebook": 120, "youtube": 100}
_VERTICAL = {"tiktok", "facebook"}


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def aspect_for(platforms: list[str]) -> str:
    return "9:16" if not platforms or _VERTICAL & set(platforms) else "16:9"


def aspects_for(platforms: list[str], shapes: list[str]) -> list[str]:
    """Các khung hình cần dựng: một nội dung, mỗi nền tảng đúng khung của nó."""
    wanted = dict.fromkeys(aspect_for([p]) for p in platforms or ["tiktok"])
    return [x for x in sorted(wanted, reverse=True) if x in shapes] or shapes[:1]


def variant(platform: str, item: dict[str, Any], aspects: list[str]) -> dict[str, Any]:
    tags = [f"#{t}" for t in item["tags"]]
    body = "\n".join([item["hook"], "", *(f"• {p}" for p in item["points"]), "", item["cta"]])
    room = _CAPTION[platform] - len(" ".join(tags)) - 2
    return {
        "platform": platform,
        "title": _short(item["title"], _TITLE[platform]),
        "caption": f"{_short(body, room)}\n\n{' '.join(tags)}".strip(),
        "hashtags": tags,
        "aspect": aspect_for([platform]) if aspect_for([platform]) in aspects else aspects[0],
    }
