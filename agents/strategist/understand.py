"""Hiểu yêu cầu tiếng Việt bằng luật (ADR-0068).

Số lượng, ngày giờ, nền tảng phải đúng tuyệt đối nên do mã đọc, không hỏi mô hình. Hàm thuần: giờ
hiện tại truyền từ ngoài vào."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any

MAX_ITEMS = 30
_DEFAULT_TIME = time(9, 0)
_WORDS = {
    "một": 1, "hai": 2, "ba": 3, "bốn": 4, "năm": 5, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9,
    "mười": 10,
}  # fmt: skip
_NUM = r"(\d{1,3}|" + "|".join(_WORDS) + r")"
_THING = r"(?:video|clip|bài|nội dung|content|post|tập|ý tưởng)"
_WEEKDAYS = {"hai": 0, "ba": 1, "tư": 2, "bốn": 2, "năm": 3, "sáu": 4, "bảy": 5}
_PLATFORMS = {
    "tiktok": r"tik ?tok",
    "facebook": r"facebook|\bfb\b|fanpage|reels?\b",
    "youtube": r"youtube|\byt\b|shorts?\b",
}
_REPORT = re.compile(
    r"báo cáo|tình hình|tiến độ|tới đâu|đến đâu|thế nào rồi|đang làm gì|còn gì chờ|thống kê"
)
# Kiểu video. Không nhận ra kiểu thì nói thẳng, không âm thầm làm kiểu khác (ADR-0069).
_LEARN = r"học|dạy|hội thoại|giao tiếp|bài giảng|từ vựng|ngữ pháp|mẫu câu|luyện nói|phát âm"
_JAPANESE = re.compile(r"tiếng nhật|nhật ngữ|日本語|\bjlpt\b")
_ABOUT_JAPAN_ONLY = re.compile(
    r"(?:trung tâm|lớp|khóa|du học|tuyển sinh)[^.,;]*(?:tiếng nhật|nhật ngữ)"
)
_OTHER_LANGUAGE = re.compile(
    rf"(?:{_LEARN})[^.;]*tiếng (anh|hàn|trung|hoa|pháp|đức|thái)"
    rf"|tiếng (anh|hàn|trung|hoa|pháp|đức|thái)[^.;]*(?:{_LEARN})"
)
_MAKE = re.compile(rf"chiến dịch|kế hoạch|tạo|làm|viết|sản xuất|lên lịch|{_THING}")


@dataclass(frozen=True)
class Ask:
    action: str  # campaign | report | unclear
    count: int = 1
    per_day: int = 1
    platforms: list[str] = field(default_factory=list)
    starts: datetime | None = None
    notes: list[str] = field(default_factory=list)
    kind: str = "tips"  # tips: mẹo bằng chữ và lời đọc | lesson: bài học tiếng Nhật có nhân vật


def _n(word: str) -> int:
    return int(word) if word.isdigit() else _WORDS[word]


def _clock(text: str) -> time | None:
    found = re.search(
        r"\b(\d{1,2})\s*(?:h|giờ|:)\s*(\d{2})?\b(?:\s*(sáng|trưa|chiều|tối|đêm))?", text
    )
    if found is None:
        return None
    hour, minute = int(found[1]), int(found[2] or 0)
    if found[3] in ("chiều", "tối", "đêm") and hour < 12:  # noqa: PLR2004
        hour += 12
    return time(hour, minute) if hour < 24 and minute < 60 else None  # noqa: PLR2004


def _day(text: str, now: datetime) -> datetime | None:  # noqa: PLR0911 — mỗi cách nói một nhánh
    """Ngày bắt đầu nếu người dùng có nói."""
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    exact = re.search(r"\b(\d{1,2})\s*(?:/|-|tháng)\s*(\d{1,2})(?:\s*(?:/|-|năm)\s*(\d{4}))?", text)
    if exact:
        year = int(exact[3] or now.year)
        try:
            day = today.replace(year=year, month=int(exact[2]), day=int(exact[1]))
            return day.replace(year=year + 1) if day < today and not exact[3] else day
        except ValueError:
            return None
    weekday = re.search(r"thứ\s+(hai|ba|tư|bốn|năm|sáu|bảy|[2-7])\b|chủ nhật", text)
    next_week = re.search(r"tuần (?:sau|tới)", text) is not None
    if weekday:
        word = weekday[1]
        wanted = 6 if word is None else int(word) - 2 if word.isdigit() else _WEEKDAYS[word]
        if next_week:
            return today + timedelta(days=7 - now.weekday() + wanted)
        return today + timedelta(days=(wanted - now.weekday() - 1) % 7 + 1)
    if next_week:
        return today + timedelta(days=7 - now.weekday())
    if re.search(r"(?:đầu )?tháng (?:sau|tới)", text):
        return (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    if re.search(r"ngày kia|ngày mốt", text):
        return today + timedelta(days=2)
    if re.search(r"ngày mai|sáng mai|chiều mai|tối mai|từ mai", text):
        return today + timedelta(days=1)
    if re.search(r"hôm nay|ngay bây giờ|tối nay|chiều nay", text):
        return today
    return None


KINDS = ("tips", "lesson")


def kind_of(text: str) -> str:
    """tips | lesson | tên thứ tiếng chưa làm được bài học."""
    if _JAPANESE.search(text) and not _ABOUT_JAPAN_ONLY.search(text):
        return "lesson"
    other = _OTHER_LANGUAGE.search(text)
    return f"tiếng {next(g for g in other.groups() if g).capitalize()}" if other else "tips"


def understand(request: str, now: datetime) -> Ask:  # noqa: PLR0915 — đọc lần lượt từng ý
    text = unicodedata.normalize("NFC", request).lower()
    making = _MAKE.search(text) is not None
    counted = re.search(rf"\b{_NUM}\s+{_THING}", text)
    if _REPORT.search(text) and not counted and "chiến dịch mới" not in text:
        return Ask("report")
    kind = kind_of(text) if making else "tips"
    if not making or kind not in KINDS:
        return Ask("unclear", kind=kind)

    notes: list[str] = []
    days = re.search(rf"\b{_NUM}[\s-]*ngày(?!\s*(?:{_NUM}|tháng))", text)
    weeks = re.search(rf"\b{_NUM}\s*tuần(?! (?:sau|tới))", text)
    months = re.search(rf"\b{_NUM}\s*tháng(?! (?:sau|tới|\d))", text)
    span = (
        _n(days[1]) if days else _n(weeks[1]) * 7 if weeks else _n(months[1]) * 30 if months else 0
    )
    daily = re.search(
        rf"(?:mỗi|một|1) ngày\s*(?:đăng\s*)?{_NUM}\s+{_THING}"
        rf"|{_NUM}\s+{_THING}\s*(?:/|mỗi|một) ?ngày",
        text,
    )
    per_day = _n(daily[1] or daily[2]) if daily else 1
    if daily:
        count = per_day * max(span, 1)
    elif counted:
        count = _n(counted[1])
    else:
        count = span or 1
    if span and count > span * per_day:
        per_day = -(-count // span)
    if count > MAX_ITEMS:
        notes.append(f"Yêu cầu {count} nội dung, mỗi lần làm tối đa {MAX_ITEMS}")
        count = MAX_ITEMS
    count, per_day = max(1, count), max(1, min(per_day, 5))

    platforms = [name for name, words in _PLATFORMS.items() if re.search(words, text)]
    if re.search(r"(?:tất cả|mọi|các|ba|3) (?:nền tảng|kênh)", text):
        platforms = list(_PLATFORMS)
    if not platforms:
        platforms = ["tiktok"]
        notes.append("Bạn chưa nói nền tảng nên tôi chọn TikTok")

    day = _day(text, now)
    if day is None:
        day = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        notes.append("Bạn chưa nói ngày bắt đầu nên tôi bắt đầu từ ngày mai")
    starts = datetime.combine(day.date(), _clock(text) or _DEFAULT_TIME, tzinfo=now.tzinfo)
    if starts <= now:
        starts += timedelta(days=1)
        notes.append("Giờ bắt đầu đã qua nên tôi lùi sang ngày hôm sau")
    if re.search(r"đăng|publish|xuất bản", text):
        notes.append("Tự đăng lên mạng xã hội chưa có; tôi làm sẵn video và chú thích để bạn đăng")
    return Ask("campaign", count, per_day, platforms, starts, notes, kind)


def slots(ask: Ask) -> list[datetime]:
    """Giờ dự kiến cho từng nội dung: chia đều, cùng ngày thì cách nhau 3 giờ, không quá 22 giờ."""
    if ask.starts is None:
        return []
    out = []
    for n in range(ask.count):
        day, turn = divmod(n, ask.per_day)
        base = ask.starts + timedelta(days=day)
        later = base + timedelta(hours=3 * turn)
        limit = base.replace(hour=22, minute=0)
        out.append(min(later, max(limit, base)))
    return out


def as_dict(ask: Ask) -> dict[str, Any]:
    return {
        "count": ask.count,
        "per_day": ask.per_day,
        "platforms": ask.platforms,
        "starts": ask.starts.isoformat() if ask.starts else None,
        "notes": ask.notes,
        "kind": ask.kind,
    }
