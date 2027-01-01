"""Một nội dung đã duyệt -> phân cảnh video và chú thích từng nền tảng (hàm thuần, ADR-0068).

Viết một lần, dùng cho nhiều nền tảng: chỉ đổi khung hình, độ dài chú thích và hashtag."""

from __future__ import annotations

import re
from typing import Any

# Giới hạn độ dài thận trọng; Phase 6 kiểm lại với tài liệu chính thức trước khi đăng.
_CAPTION = {"tiktok": 2000, "facebook": 5000, "youtube": 4500}
_TITLE = {"tiktok": 90, "facebook": 120, "youtube": 100}
# Từ nối đứng cuối dòng làm câu nghe dở dang.
_DANGLING = frozenset(
    "để và của cho với là khi thì mà nếu hoặc hay các những một từ trong hơn rồi mới".split()
)
_VERTICAL = {"tiktok", "facebook"}


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def headline(sentence: str, limit: int = 42) -> str:
    """Chữ lớn trên hình: vế đầu của câu, không cắt dở bằng dấu ba chấm (lời đọc vẫn đủ câu)."""
    first = re.split(r"[,.;:!?]", sentence.strip())[0].strip()
    text = first if len(first.split()) > 1 else sentence.strip(" .!?")
    if len(text) <= limit:
        return text
    words = text[: limit + 1].rsplit(" ", 1)[0].split()
    while len(words) > 2 and words[-1].lower() in _DANGLING:  # noqa: PLR2004
        words.pop()
    return " ".join(words)


def aspect_for(platforms: list[str]) -> str:
    return "9:16" if not platforms or _VERTICAL & set(platforms) else "16:9"


def variant(platform: str, item: dict[str, Any], aspect: str) -> dict[str, Any]:
    tags = [f"#{t}" for t in item["tags"]]
    body = "\n".join([item["hook"], "", *(f"• {p}" for p in item["points"]), "", item["cta"]])
    room = _CAPTION[platform] - len(" ".join(tags)) - 2
    return {
        "platform": platform,
        "title": _short(item["title"], _TITLE[platform]),
        "caption": f"{_short(body, room)}\n\n{' '.join(tags)}".strip(),
        "hashtags": tags,
        "aspect": aspect,
    }


def storyboard(item: dict[str, Any], brand: str, aspect: str, seed: int) -> dict[str, Any]:
    """`template` và `steps` do định dạng quyết định (ADR-0070); nội dung cũ thì như trước."""
    photos = item.get("photos") or []
    lines = [("hook", item["title"], item["hook"])]
    lines += [(f"point{n}", headline(p), p) for n, p in enumerate(item["points"], 1)]
    lines.append(("cta", headline(item["cta"]), item["cta"]))
    scenes = []
    for n, (role, title, voice) in enumerate(lines, 1):
        scene: dict[str, Any] = {
            "id": f"s{n:02d}",
            "role": role,
            "title": title.upper(),
            "voice": voice,
        }
        if role.startswith("point") and item.get("steps", True):
            scene["step"] = n - 1
        if role == "cta":
            scene["cta"] = "Theo dõi"
        if photos:
            scene["media"] = photos[(n - 1) % len(photos)]
        scenes.append(scene)
    return {
        "version": 1,
        "template": item.get("template") or "edu",
        "aspect": aspect,
        "seed": seed,
        "music": "auto",
        "sfx": True,
        "subtitles": True,
        "brand": brand,
        "scenes": scenes,
    }
