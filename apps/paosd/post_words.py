"""Tự viết tiêu đề, mô tả, hashtag cho từng nơi đăng, từ nội dung đã dựng thành video (ADR-0078).

Hàm thuần: chỉ sắp xếp lại điều đã có trong kịch bản đã duyệt và hồ sơ kênh, không thêm thông tin
mới, nên không thể viết sai so với video."""

from __future__ import annotations

import re
from typing import Any

from agents.lesson import bank

NAMES = ("youtube", "facebook", "tiktok")
LIMITS = {"youtube": (100, 5000), "facebook": (255, 5000), "tiktok": (2200, 2200)}
_TAGS = {"youtube": 10, "facebook": 5, "tiktok": 5}  # nhiều hơn thì bị coi là rác hoặc bị bỏ qua
_WITH_READING = " | Có cách đọc, nghĩa tiếng Việt"
_STEP = re.compile(r"^(?:review |dựng |tạo |làm |đọc |xem )*[^·]{0,24}·\s*")
_UNNAMED = re.compile(r"chưa đặt tên|chưa tên|^video \d|^\d+ video$|^$", re.I)
_LINES, _LINE = 6, 160


def short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def _ended(text: str) -> str:
    return text if text[-1:] in "?!…" else f"{text}."


def _points(item: dict[str, Any], numbered: bool) -> str:
    rows = [str(p) for p in item.get("points") or []]
    own_marks = any(p[:1] in "❌✅🔁🎤" for p in rows if p)
    if own_marks:
        return "\n".join(rows)
    return "\n".join(f"{n}. {p}" if numbered else f"• {p}" for n, p in enumerate(rows, 1))


def compose(platform: str, item: dict[str, Any], channel: dict[str, Any]) -> dict[str, Any]:
    """`item`: title, hook, points, cta, tags và `lesson` nếu là bài tiếng Nhật.
    Trả title, text (chưa kèm hashtag), tags."""
    title, lesson = str(item["title"]).strip().rstrip("."), item.get("lesson") or {}
    saying = lesson.get("kind") == "phrases"
    hook = str(item.get("hook") or "").strip()
    hook = "" if hook.strip(" .!").lower() == title.strip(" .!").lower() else hook
    cta = str(item.get("cta") or "").strip()
    call = "Viết câu của bạn" if lesson.get("drill") else "Viết câu trả lời"
    ask = f"{_ended(cta)} {call} ở bình luận nhé." if saying else ""
    follow = str(channel.get("cta") or "").strip().rstrip(".") if lesson else cta
    follow = f"{follow}." if follow and follow[-1] not in ".!?…" else follow
    points = _points(item, saying)
    listed = f"Trong video có:\n{points}" if points and platform == "youtube" else points
    about = ""
    if channel.get("name") and channel.get("niche"):
        about = f"{channel['name']}: {str(channel['niche']).strip(' .')}."
    if platform == "youtube":
        made = "Mỗi câu có chữ Nhật, cách đọc, nghĩa tiếng Việt, nghe nhanh rồi nghe chậm."
        lead = f"{_ended(title)} {made}" if saying else hook or _ended(title)
        parts = [lead, listed, ask, follow, about]
    elif platform == "facebook":
        keep = "Lưu bài lại để ôn khi cần." if lesson else ""
        parts = [
            hook or _ended(title),
            points,
            ask,
            " ".join(x for x in (keep, follow) if x),
        ]
    else:
        parts = [hook or _ended(title), points, ask, follow]
    if lesson and platform == "youtube" and len(title + _WITH_READING) <= LIMITS["youtube"][0]:
        title += _WITH_READING
    tags = list(dict.fromkeys(_clean(t) for t in item.get("tags") or []))
    return {
        "title": short(title, min(LIMITS[platform][0], 120)),
        "text": "\n\n".join(p for p in parts if p),
        "tags": [t for t in tags if t][: _TAGS[platform]],
    }


def _clean(tag: str) -> str:
    return re.sub(r"[\s#,]+", "", str(tag))


def caption(platform: str, made: dict[str, Any]) -> str:
    """Chú thích đầy đủ. Dài quá thì cắt phần chữ, không cắt hashtag."""
    tags = " ".join(f"#{t}" for t in made["tags"])
    text = short(made["text"], LIMITS[platform][1] - len(tags) - 2)
    return f"{text}\n\n{tags}".strip()


# --- video dựng ở các màn khác: lấy lại nội dung từ đơn đặt hàng ----------------------------------


def _first(text: str) -> str:
    return re.split(r"(?<=[.!?…])\s|\n", text.strip(), maxsplit=1)[0].strip()


def _rows(value: Any) -> list[str]:
    """Các dòng chữ người dùng viết hoặc lời đọc từng cảnh."""
    if isinstance(value, str):
        rows = value.splitlines()
    else:
        rows = [
            str(x.get("text") or x.get("narration") or x.get("voice") or "")
            for x in value or []
            if isinstance(x, dict)
        ]
    return [" ".join(r.split()) for r in rows if r.strip()]


def from_order(name: str, spec: dict[str, Any], tags: list[str]) -> dict[str, Any]:
    """Một video không do AI Manager lên kế hoạch: đọc lại điều người dùng đã nhập để dựng nó."""
    if isinstance(spec.get("lesson"), dict):
        return bank.outline(spec["lesson"])
    if isinstance(spec.get("item"), dict):
        return {"tags": tags, **spec["item"]}
    holder = next(
        (spec[k] for k in ("toon", "review", "story", "film", "promo") if spec.get(k)), {}
    )
    project = holder.get("project") if isinstance(holder, dict) else None
    project = project if isinstance(project, dict) else {}
    rows = _rows(project.get("text") or spec.get("text") or "") or _rows(project.get("scenes"))
    title = str(project.get("title") or "")
    if project.get("series"):
        title = f"{project['series']}, tập {project.get('volume') or 1}"
    title = title or _STEP.sub("", name).strip()
    if _UNNAMED.search(title):
        title = short(_first(rows[0]), 90) if rows else ""
    author = str(project.get("author") or "").strip()
    talk = bool(spec.get("toon"))
    shown = [short(r, _LINE) for r in rows[:_LINES]] if talk else []
    lead = "" if talk or not rows else short(rows[0], 300)
    return {
        "title": title,
        "hook": f"{lead}\nTác giả: {author}." if author and lead else lead,
        "points": shown,
        "cta": "",
        "tags": tags,
    }
