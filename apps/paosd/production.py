"""Một nội dung đã duyệt -> phân cảnh video và chú thích từng nền tảng (hàm thuần, ADR-0068).

Viết một lần, dùng cho nhiều nền tảng: chỉ đổi khung hình, độ dài chú thích và hashtag."""

from __future__ import annotations

from typing import Any

# Giới hạn độ dài thận trọng; Phase 6 kiểm lại với tài liệu chính thức trước khi đăng.
_CAPTION = {"tiktok": 2000, "facebook": 5000, "youtube": 4500}
_TITLE = {"tiktok": 90, "facebook": 120, "youtube": 100}
TALL, WIDE = "9:16", "16:9"
_YOUTUBE = {"both": [TALL, WIDE], "shorts": [TALL], "video": [WIDE]}


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def shapes_of(platform: str, youtube: str, aspects: list[str]) -> list[str]:
    """Các khung của một nền tảng, trong số khung đã hoặc sẽ dựng. Chỉ YouTube nhận cả hai."""
    wanted = _YOUTUBE[youtube or "both"] if platform == "youtube" else [TALL]
    return [x for x in wanted if x in aspects] or aspects[:1]


def aspects_for(platforms: list[str], shapes: list[str], youtube: str = "both") -> list[str]:
    """Các khung hình cần dựng: một nội dung, mỗi nền tảng đúng khung của nó."""
    wanted = {x for p in platforms or ["tiktok"] for x in shapes_of(p, youtube, shapes)}
    return [x for x in (TALL, WIDE) if x in wanted]


def variant(
    platform: str, item: dict[str, Any], aspects: list[str], youtube: str = "both"
) -> dict[str, Any]:
    tags = [f"#{t}" for t in item["tags"]]
    body = "\n".join([item["hook"], "", *(f"• {p}" for p in item["points"]), "", item["cta"]])
    room = _CAPTION[platform] - len(" ".join(tags)) - 2
    return {
        "platform": platform,
        "title": _short(item["title"], _TITLE[platform]),
        "caption": f"{_short(body, room)}\n\n{' '.join(tags)}".strip(),
        "hashtags": tags,
        "aspect": shapes_of(platform, youtube, aspects)[-1],
    }
