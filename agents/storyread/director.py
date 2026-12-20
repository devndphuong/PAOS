"""Hiểu truyện rồi mới vẽ: hồ sơ nhân vật, bối cảnh, lời tả tranh và phân cảnh (ADR-0050)."""

from __future__ import annotations

import re
from typing import Any

from agents.storyread import split

CHUNK_CHARS = 3500
PROMPTS_PER_CALL = 6
_MAX_LOOKS = 2  # quá hai người thì CLIP cắt mất phần sau của lời tả
_LOOK_WORDS = 9
_ACTION_WORDS = 24
STYLES = {
    "donghua3d": "3d chinese fantasy donghua render, cinematic light",
    "painting": "chinese fantasy ink painting, ethereal, detailed",
    "anime": "anime illustration, cel shading, vibrant",
}
SYSTEM = (
    "Bạn đọc truyện huyền huyễn tiếng Việt để chuẩn bị minh họa. Chỉ dùng điều có trong đoạn "
    "truyện. Tên riêng giữ nguyên. Phần tiếng Anh phải viết bằng tiếng Anh."
)
_TEXT = {"type": "string"}
BIBLE_SCHEMA = {
    "type": "object",
    "properties": {
        "characters": {
            "type": "array",
            "maxItems": 6,
            "items": {
                "type": "object",
                "properties": {"name": _TEXT, "role": _TEXT, "appearance_en": _TEXT},
                "required": ["name", "role", "appearance_en"],
            },
        },
        "places": {
            "type": "array",
            "maxItems": 4,
            "items": {
                "type": "object",
                "properties": {"name": _TEXT, "look_en": _TEXT},
                "required": ["name", "look_en"],
            },
        },
    },
    "required": ["characters", "places"],
}


def bible_prompt(story: dict[str, Any], piece: str) -> str:
    return (
        f"Truyện: {story.get('series')} (thể loại {story.get('genre') or 'huyền huyễn'}).\n"
        f"ĐOẠN TRUYỆN:\n{piece}\n\nLiệt kê nhân vật xuất hiện (name, role bằng tiếng Việt; "
        "appearance_en: giới tính, tuổi, tóc, trang phục bằng tiếng Anh, người trưởng thành trừ "
        "khi truyện nói khác) và địa điểm (look_en bằng tiếng Anh). Trả JSON."
    )


def chunks(text: str) -> list[str]:
    """Cả truyện, cắt theo câu thành từng đoạn vừa sức mô hình: không bỏ đoạn nào."""
    pieces, current = [], ""
    for sentence in split.sentences(text):
        if current and len(current) + len(sentence) > CHUNK_CHARS:
            pieces.append(current)
            current = ""
        current += sentence
    return [*pieces, current] if current.strip() else pieces


def _english(value: Any) -> str:
    text = " ".join(str(value or "").split())
    return text if text.isascii() else ""


def merge_bible(old: dict[str, Any], found: list[dict[str, Any]]) -> dict[str, Any]:
    """Giữ ngoại hình đã có (để các tập sau vẽ giống), chỉ thêm người và nơi mới."""
    merged: dict[str, Any] = {"notes": str(old.get("notes") or "")}
    for key, look in (("characters", "appearance_en"), ("places", "look_en")):
        items = {str(x.get("name")).lower(): dict(x) for x in old.get(key) or [] if x.get("name")}
        for batch in found:
            for new in batch.get(key) or []:
                name = " ".join(str(new.get("name") or "").split())
                if not name:
                    continue
                item = items.setdefault(name.lower(), {"name": name, "role": "", look: ""})
                item["role"] = item.get("role") or str(new.get("role") or "")
                item[look] = item.get(look) or _english(new.get(look))
        merged[key] = list(items.values())[:30]
    return merged


def shots_schema(count: int) -> dict[str, Any]:
    item = {"type": "object", "properties": {"visual_en": _TEXT}, "required": ["visual_en"]}
    return {
        "type": "object",
        "properties": {
            "shots": {"type": "array", "items": item, "minItems": count, "maxItems": count}
        },
        "required": ["shots"],
    }


SHOTS_SYSTEM = (
    "You are a storyboard artist for a Chinese fantasy animation. You read Vietnamese story "
    "passages and describe one picture for each. ALWAYS answer in English; keep only character "
    "names as written."
)


def shots_prompt(bible: dict[str, Any], texts: list[str]) -> str:
    names = ", ".join(c["name"] for c in bible.get("characters") or []) or "unknown"
    listed = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(texts))
    return (
        f"Known characters: {names}.\nVIETNAMESE PASSAGES:\n{listed}\n\nFor each passage write "
        "visual_en: ONE picture in ENGLISH, at most 25 words (who, doing what, where, lighting), "
        'no text in the picture. Example: "a swordsman stands on a snowy peak at night, moonlight, '
        f'clouds below". Exactly {len(texts)} items. Return JSON.'
    )


def scenes(text: str, density: str, visuals: list[str], seed: int) -> list[dict[str, Any]]:
    out = []
    for i, group in enumerate(split.passages(text, density)):
        passage = "".join(group)
        out.append(
            {
                "id": f"s{i + 1:03d}",
                "text": passage.strip(),
                "narration": passage.strip(),
                "lines": [
                    {"text": " ".join(s.split()), "break": "\n" in s} for s in group if s.strip()
                ],
                "visual": visuals[i] if i < len(visuals) else "",
                "seed": seed + i,
                "image": "",
            }
        )
    return out


def _short_look(look: str) -> str:
    """Vài đặc điểm đầu; bỏ cụm phủ định ("no red cloak" lại làm máy vẽ thêm áo đỏ)."""
    kept = [x.strip() for x in look.split(",") if x.strip() and not x.strip().startswith("no ")]
    return " ".join(", ".join(kept).split()[:_LOOK_WORDS]).rstrip(",")


def prompt_for(scene: dict[str, Any], bible: dict[str, Any], style: str) -> str:
    """Lời tả cho máy vẽ, dựng LÚC VẼ từ hồ sơ hiện tại (sửa hồ sơ là tranh sau đổi theo).

    Máy vẽ chỉ đọc khoảng 77 token đầu nên xếp theo độ quan trọng: hành động, phong cách, rồi
    mới tới ngoại hình và bối cảnh."""
    passage = str(scene.get("text") or "").lower()
    visual = " ".join(str(scene.get("visual") or "").split())
    drawn, mentioned = [], []
    for person in bible.get("characters") or []:
        name, look = str(person.get("name") or ""), _english(person.get("appearance_en"))
        if not name:
            continue
        noun = "a woman" if "female" in look.lower() or "woman" in look.lower() else "a man"
        if name.lower() in visual.lower():
            drawn.append(_short_look(look))
            visual = re.sub(re.escape(name), noun, visual, flags=re.IGNORECASE)
        elif name.lower() in passage:
            mentioned.append(_short_look(look))
    looks = [x for x in (drawn or mentioned) if x][:_MAX_LOOKS]
    place = next(
        (
            _english(p.get("look_en"))
            for p in bible.get("places") or []
            if p.get("name") and str(p["name"]).lower() in passage
        ),
        "",
    )
    action = " ".join(_english(visual).split()[:_ACTION_WORDS]).rstrip(",. ")
    parts = [
        action or "a quiet moment in a fantasy world",
        STYLES.get(style, STYLES["donghua3d"]),
        *looks,
        " ".join(place.split()[:6]),
    ]
    return ", ".join(p for p in parts if p)


_WEATHER = (
    (("mưa", "giông", "bão"), "rain"),
    (("sương", "mây mù", "khói"), "fog"),
    (("tuyết", "băng"), "snow"),
    (("lửa", "cháy", "đan lô", "đuốc", "đèn"), "embers"),
)
MOTIONS = ("zoom_in", "pan_left", "zoom_out", "pan_right", "tilt_up")


def effects(text: str) -> list[str]:
    low = text.lower()
    for words, effect in _WEATHER:
        if any(w in low for w in words):
            return [effect]
    return ["dust"]


def intro_line(story: dict[str, Any]) -> str:
    """Câu giới thiệu đầu video: chỉ gồm tên truyện, số tập, tên tập do người dùng nhập."""
    parts = [str(story.get("series") or "").strip()]
    if story.get("volume"):
        parts.append(f"Tập {story['volume']}")
    if story.get("volume_title"):
        parts.append(str(story["volume_title"]).strip())
    return ". ".join(p for p in parts if p) + "."
