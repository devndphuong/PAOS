"""Hiểu yêu cầu tiếng Việt bằng luật (ADR-0068).

Số lượng, ngày giờ, nền tảng phải đúng tuyệt đối nên do mã đọc, không hỏi mô hình. Hàm thuần: giờ
hiện tại truyền từ ngoài vào."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any

from agents.lesson import phrases, reader
from agents.strategist import brief, library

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
# Chủ đề học ngoại ngữ. Không làm được thì nói thẳng, không âm thầm làm kiểu khác (ADR-0069).
_LEARN = r"học|dạy|hội thoại|giao tiếp|bài giảng|từ vựng|ngữ pháp|mẫu câu|luyện nói|phát âm"
_SPEAKING = re.compile(r"hội thoại|giao tiếp|mẫu câu|luyện nói")
_JAPANESE = re.compile(r"tiếng nhật|nhật ngữ|日本語|\bjlpt\b")
_ABOUT_JAPAN_ONLY = re.compile(
    r"(?:trung tâm|lớp|khóa|du học|tuyển sinh)[^.,;]*(?:tiếng nhật|nhật ngữ)"
)
_OTHER_LANGUAGE = re.compile(
    rf"(?:{_LEARN})[^.;]*tiếng (anh|hàn|trung|hoa|pháp|đức|thái)"
    rf"|tiếng (anh|hàn|trung|hoa|pháp|đức|thái)[^.;]*(?:{_LEARN})"
)
_JAPAN = re.compile(
    r"\bnhật\b(?! (?:ký|ki|báo|thực|trình))|日本"
)  # "người Nhật", "câu Nhật", "ở Nhật"
_SAYINGS = re.compile(
    rf"\b{_NUM}\s+(?:mẫu |kiểu )?(?:câu|cụm từ|cách nói|cách chào|lời chào)\b"
    r"(?! (?:hỏi(?! (?:đường|giá|thăm|tên))|đố|chuyện|thơ|nói hay))"
)
_ABOUT_ME = re.compile(r"\s*bạn (?:là|có|làm|biết)\b")  # hỏi về chính AI Manager
_TO_ME = re.compile(r"\bbạn (?:là|có|làm|biết)\b|^(?:xin chào|chào|hello|hi|alo|ok|cảm ơn)\b")
_TOPIC_WORDS = 5  # chỉ đưa chủ đề, không nói "làm video": từ chừng này chữ mới dám hiểu thay
MAKE = re.compile(rf"chiến dịch|kế hoạch|tạo|làm|viết|sản xuất|lên lịch|{_THING}")


@dataclass(frozen=True)
class Ask:
    action: str  # campaign | report | unclear
    count: int = 1
    per_day: int = 1
    platforms: list[str] = field(default_factory=list)
    starts: datetime | None = None
    notes: list[str] = field(default_factory=list)
    formats: list[str] = field(default_factory=list)  # định dạng được gọi tên; rỗng: kênh quyết
    youtube: str = ""  # both | shorts | video; rỗng: theo kênh
    briefs: list[brief.Brief] = field(default_factory=list)  # đề bài viết sẵn, mỗi video một cái
    refusal: str = ""  # lý do không nhận, khi hiểu yêu cầu nhưng chưa làm được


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


_NO_LANGUAGE = (
    "Tôi chưa làm được video dạy {what}, nên không nhận việc này thay vì lẳng lặng làm kiểu khác. "
    "Bài học có nhân vật hiện chỉ có tiếng Nhật. Bạn vẫn có thể giao mẹo, hướng dẫn hay so sánh "
    "bằng tiếng Việt về việc học {what}."
)


def is_japanese(text: str, channel: dict[str, Any]) -> bool:
    """Câu này nói về tiếng Nhật, hoặc kênh vốn dạy tiếng Nhật."""
    about = f"{channel.get('niche') or ''} {channel.get('name') or ''}".lower()
    japanese = _JAPAN.search(text) or reader.JAPANESE.search(text) or _JAPANESE.search(about)
    return bool(japanese and not _ABOUT_JAPAN_ONLY.search(text))


def wants_phrases(text: str, content: str, channel: dict[str, Any]) -> bool:
    """Bài mẫu câu: đề bài viết sẵn câu Nhật, hoặc xin "3 câu chào hỏi" ở kênh tiếng Nhật."""
    if phrases.given(content):
        return True
    if not is_japanese(text, channel) or _OTHER_LANGUAGE.search(text):
        return False
    asked = _SAYINGS.search(text)
    return bool(asked or (phrases.topic_of(text) and not _SPEAKING.search(text)))


def how_many(text: str) -> int:
    """Số câu trong mỗi video; không nói thì theo cỡ thường."""
    found = _SAYINGS.search(text.lower())
    return min(phrases.MOST, max(1, _n(found[1]))) if found else phrases.USUAL


def wanted_formats(text: str) -> tuple[list[str], str]:
    """(định dạng được gọi tên, lý do từ chối). Tên gọi thắng chủ đề: "mẹo học tiếng Nhật" là mẹo,
    còn "hội thoại tiếng Nhật" là bài học có nhân vật."""
    called = library.named(text)
    japanese = _JAPANESE.search(text) and not _ABOUT_JAPAN_ONLY.search(text)
    if japanese and (not called or _SPEAKING.search(text)):
        return [library.LESSON], ""
    if called:
        able = [k for k in called if library.formats()[k]["state"] == "auto"]
        return able or called, "" if able else library.refusal(called)
    other = _OTHER_LANGUAGE.search(text)
    if other:
        what = f"tiếng {next(g for g in other.groups() if g).capitalize()}"
        return [], _NO_LANGUAGE.format(what=what)
    return [], ""


def understand(  # noqa: PLR0912, PLR0915 — đọc lần lượt từng ý
    request: str, now: datetime, channel: dict[str, Any] | None = None
) -> Ask:
    channel = channel or {}
    request = unicodedata.normalize("NFC", request)
    briefs = brief.read(request)
    content = "\n".join(b.get("content") for b in briefs) if briefs else request
    text = ("\n".join(dict.fromkeys(b.orders for b in briefs)) if briefs else request).lower()
    sayings = wants_phrases(text, content, channel)
    topical = len(text.split()) >= _TOPIC_WORDS and not _TO_ME.search(text)
    making = bool(briefs or sayings or topical or MAKE.search(text))
    counted = re.search(rf"\b{_NUM}\s+{_THING}", text)
    if _REPORT.search(text) and not counted and not briefs and "chiến dịch mới" not in text:
        return Ask("report")
    if not making or (_ABOUT_ME.match(text) and not briefs and not counted):
        return Ask("unclear")
    said = library.TALK if sayings and reader.read(content).talk else library.PHRASES
    formats, refusal = ([said], "") if sayings else wanted_formats(text)
    if refusal:
        return Ask("unclear", refusal=refusal)

    notes = [
        f"Chưa tự dựng được định dạng “{library.formats()[k]['name']}” nên không có trong kế hoạch"
        for k in library.named(text)
        if formats not in ([library.LESSON], [library.PHRASES], [library.TALK]) and k not in formats
    ]
    if not briefs and not MAKE.search(text):
        notes.append("Bạn chỉ đưa chủ đề nên tôi hiểu là làm một video")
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
    # "7 video, mỗi ngày 1 video": tổng số nằm ngoài cụm nói về nhịp đăng.
    apart = f"{text[: daily.start()]} . {text[daily.end() :]}" if daily else ""
    total = re.search(rf"\b{_NUM}\s+{_THING}", apart)
    if daily and total and not span:
        count = _n(total[1])
    elif daily:
        count = per_day * max(span, 1)
    elif counted:
        count = _n(counted[1])
    else:
        count = span or 1
    if len(briefs) > 1:
        count = len(briefs)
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
        platforms = [p for p in channel.get("platforms") or [] if p in _PLATFORMS]
    if not platforms:
        platforms = list(_PLATFORMS)  # một kênh là một cụm, mặc định lên đủ các nơi
        notes.append("Bạn chưa nói nền tảng nên tôi chọn cả YouTube, Facebook và TikTok")

    day = _day(text, now)
    if day is None:
        day = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        notes.append("Bạn chưa nói ngày bắt đầu nên tôi bắt đầu từ ngày mai")
    usual = _clock(str(channel.get("schedule") or "").lower())
    starts = datetime.combine(day.date(), _clock(text) or usual or _DEFAULT_TIME, tzinfo=now.tzinfo)
    if starts <= now:
        starts += timedelta(days=1)
        notes.append("Giờ bắt đầu đã qua nên tôi lùi sang ngày hôm sau")
    if re.search(r"đăng|publish|xuất bản", text):
        if channel.get("autopost") in (None, "", "ask"):
            notes.append("Tôi không tự đăng. Video xong, bạn duyệt rồi bấm Đăng hoặc hẹn giờ")
    shape = _youtube(text) if "youtube" in platforms else ""
    return Ask("campaign", count, per_day, platforms, starts, notes, formats, shape, briefs)


def _youtube(text: str) -> str:
    """Khung YouTube người dùng nói tới trong câu, rỗng nếu không nói."""
    short = re.search(r"\bshorts?\b|(?:video|khung|bản) dọc", text)
    wide = re.search(r"(?:video|khung|bản) (?:ngang|dài|chính|thường)|\b16:9\b", text)
    return "both" if short and wide else "shorts" if short else "video" if wide else ""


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
        "formats": ask.formats,
        "youtube": ask.youtube,
    }
