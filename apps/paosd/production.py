"""Một nội dung đã duyệt -> phân cảnh video và chú thích từng nền tảng (hàm thuần, ADR-0068).

Viết một lần, dùng cho nhiều nền tảng: chỉ đổi khung hình, độ dài chú thích và hashtag."""

from __future__ import annotations

from typing import Any

from apps.paosd import post_words

TALL, WIDE = "9:16", "16:9"
_YOUTUBE = {"both": [TALL, WIDE], "shorts": [TALL], "video": [WIDE]}


def shapes_of(platform: str, youtube: str, aspects: list[str]) -> list[str]:
    """Các khung của một nền tảng, trong số khung đã hoặc sẽ dựng. Chỉ YouTube nhận cả hai."""
    wanted = _YOUTUBE[youtube or "both"] if platform == "youtube" else [TALL]
    return [x for x in wanted if x in aspects] or aspects[:1]


def aspects_for(platforms: list[str], shapes: list[str], youtube: str = "both") -> list[str]:
    """Các khung hình cần dựng: một nội dung, mỗi nền tảng đúng khung của nó."""
    wanted = {x for p in platforms or ["tiktok"] for x in shapes_of(p, youtube, shapes)}
    return [x for x in (TALL, WIDE) if x in wanted]


def variant(
    platform: str,
    item: dict[str, Any],
    aspects: list[str],
    youtube: str = "both",
    channel: dict[str, Any] | None = None,
) -> dict[str, Any]:
    made = post_words.compose(platform, item, channel or {})
    return {
        "platform": platform,
        "title": made["title"],
        "caption": post_words.caption(platform, made),
        "hashtags": [f"#{t}" for t in made["tags"]],
        "aspect": shapes_of(platform, youtube, aspects)[-1],
    }


def old_caption(item: dict[str, Any]) -> str:
    """Chú thích máy viết trước ADR-0078. Còn y nguyên nghĩa là bạn chưa sửa, viết lại được."""
    tags = [f"#{t}" for t in item.get("tags") or []]
    points = [f"• {p}" for p in item.get("points") or []]
    body = "\n".join([item.get("hook") or "", "", *points, "", item.get("cta") or ""])
    return f"{body}\n\n{' '.join(tags)}".strip()
