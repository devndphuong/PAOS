"""Đạo diễn bằng luật: dạng video, phong cách, chia cảnh, máy quay, hiệu ứng (ADR-0049).

Mô hình chữ chỉ viết lời và tả hình; mọi quyết định dàn dựng nằm ở đây nên ổn định và sửa được."""

from __future__ import annotations

import re
from typing import Any

# phần -> việc người viết phải làm trong cảnh đó
SECTIONS = {
    "hook": "câu mở gây tò mò, ngắn, không chào hỏi",
    "intro": "giới thiệu tác phẩm: tên, thể loại, bối cảnh",
    "main": "kể một ý chính tiếp theo của nội dung",
    "story": "kể tiếp câu chuyện như đang tâm sự",
    "character": "phân tích một nhân vật và động cơ của họ",
    "analysis": "bàn sâu một chủ đề hoặc ý nghĩa",
    "support": "đưa dẫn chứng cụ thể cho nhận xét",
    "reason": "một lý do nên đọc",
    "for_whom": "ai sẽ thích và ai có thể không thích",
    "evaluation": "đánh giá thẳng thắn: một điểm hay và một điểm chưa hay",
    "conclusion": "kết luận của người review",
}
# dạng video -> (khung cố định, phần được lặp thêm khi video dài)
FORMATS: dict[str, tuple[list[str], str]] = {
    "quick": (["hook", "intro", "main", "evaluation", "conclusion"], "main"),
    "complete": (["hook", "intro", "main", "support", "evaluation", "conclusion"], "main"),
    "summary": (["hook", "intro", "main", "main", "conclusion"], "main"),
    "characters": (["hook", "intro", "character", "character", "conclusion"], "character"),
    "recommendation": (["hook", "intro", "reason", "reason", "for_whom", "conclusion"], "reason"),
    "analysis": (["hook", "intro", "analysis", "analysis", "evaluation", "conclusion"], "analysis"),
    "storytelling": (["hook", "story", "story", "story", "conclusion"], "story"),
}
DURATIONS = (30, 60, 90, 180)
_SECONDS_PER_SCENE = 9
_SYLLABLES_PER_SECOND = 3.4  # giọng Piper tiếng Việt
CTA = "Bạn đã đọc cuốn này chưa? Bình luận cho mình biết nhé."
_APPEARANCE = "a young adult"

# phong cách -> (đuôi lời tả tranh, máy quay, hiệu ứng nền, chuyển cảnh)
STYLES: dict[str, dict[str, Any]] = {
    "cinematic": {
        "art": "cinematic digital painting, dramatic lighting, film still, highly detailed",
        "motions": ("zoom_in", "pan_left", "zoom_out", "pan_right"),
        "effects": "dust",
        "transition": "fade",
    },
    "anime": {
        "art": "anime style illustration, cel shading, clean line art, vibrant colors",
        "motions": ("zoom_in", "pan_right", "punch", "pan_left"),
        "effects": "sparkle",
        "transition": "slide",
    },
    "documentary": {
        "art": "realistic documentary photograph, natural light, 35mm, muted colors",
        "motions": ("pan_left", "zoom_in", "pan_right"),
        "effects": "none",
        "transition": "fade",
    },
    "editorial": {
        "art": "editorial magazine illustration, textured paper, limited color palette",
        "motions": ("zoom_in", "zoom_out"),
        "effects": "none",
        "transition": "wipe",
    },
    "fantasy": {
        "art": "epic fantasy concept art, volumetric light, painterly, grand scale",
        "motions": ("tilt_up", "zoom_in", "pan_left", "zoom_out"),
        "effects": "embers",
        "transition": "fade",
    },
    "professional": {
        "art": "clean modern illustration, soft studio light, minimal composition",
        "motions": ("zoom_in", "pan_right"),
        "effects": "none",
        "transition": "slide",
    },
    "viral": {
        "art": "bold colorful poster illustration, high contrast, dynamic composition",
        "motions": ("punch", "zoom_in", "punch", "pan_left"),
        "effects": "confetti",
        "transition": "flash",
    },
}
_WEATHER = (  # từ trong lời tả tranh -> hiệu ứng khí trời
    (("rain", "storm", "downpour"), "rain"),
    (("fog", "mist", "haze"), "fog"),
    (("snow", "winter"), "snow"),
    (("fire", "flame", "lantern", "candle", "ember"), "embers"),
)


def plan_sections(form: str, seconds: int) -> list[str]:
    base, filler = FORMATS.get(form, FORMATS["quick"])
    wanted = max(len(base), min(16, round(seconds / _SECONDS_PER_SCENE)))
    at = max(i for i, s in enumerate(base) if s == filler) if filler in base else len(base) - 2
    return [*base[: at + 1], *[filler] * (wanted - len(base)), *base[at + 1 :]]


def words_per_scene(seconds: int, scenes: int) -> int:
    return max(12, min(45, round(seconds * _SYLLABLES_PER_SECOND / max(1, scenes))))


def art_prompt(visual: str, characters: list[dict[str, Any]], style: str) -> str:
    """Lời tả tranh: đổi tên nhân vật thành ngoại hình (máy vẽ không biết tên), thêm phong cách."""
    looks = {}
    for c in characters:
        look = str(c.get("appearance_en") or "")
        # mô hình nhỏ hay điền tiếng Việt vào đây; máy vẽ chỉ hiểu tiếng Anh
        looks[str(c.get("name") or "")] = look if look and look.isascii() else _APPEARANCE
    text = " ".join(visual.split())
    for name in sorted((n for n in looks if n), key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(name)}\b", looks[name], text)
    text = " ".join(text.split()[:40])  # CLIP chỉ đọc khoảng 77 token
    return f"{text}, {STYLES.get(style, STYLES['cinematic'])['art']}"


def _effects(visual: str, style: str) -> list[str]:
    low = visual.lower()
    for words, effect in _WEATHER:
        if any(w in low for w in words):
            return [effect]
    return [STYLES[style]["effects"]]


def storyboard(
    project: dict[str, Any], lines: list[dict[str, str]], analysis: dict[str, Any]
) -> list[dict[str, Any]]:
    """Cảnh hoàn chỉnh từ lời (narration) và lời tả hình (visual) của người viết."""
    settings = project.get("settings") or {}
    style = settings.get("style") if settings.get("style") in STYLES else "cinematic"
    look = STYLES[style]
    seed = 1000 + sum(ord(c) for c in str(project.get("id", ""))) % 9000
    ratings = [
        float(r["score"]) for r in analysis.get("ratings") or [] if isinstance(r.get("score"), int)
    ]
    scenes = []
    for i, line in enumerate(lines):
        section = line["section"]
        narration = " ".join(line["narration"].split())
        scene: dict[str, Any] = {
            "id": f"s{i + 1:02d}",
            "section": section,
            "narration": narration,
            "visual": line["visual"],
            "prompt": art_prompt(line["visual"], analysis.get("characters") or [], style),
            "seed": seed + i,
            "image": "",
            "duration": 0,
            "motion": look["motions"][i % len(look["motions"])],
            "effects": _effects(line["visual"], style),
            "transition": look["transition"],
            "voice_file": "",
        }
        if i == 0:
            scene["title"] = str(project.get("title") or "")[:60]
        if section == "evaluation" and ratings:
            scene["rating"] = round(sum(ratings) / len(ratings))
        scenes.append(scene)
    if scenes:
        scenes[-1]["narration"] = f"{scenes[-1]['narration']} {CTA}"
        scenes[-1]["cta"] = "Theo dõi để xem thêm"
        if project.get("cover"):
            scenes[min(1, len(scenes) - 1)]["image"] = str(project["cover"])
    return scenes
