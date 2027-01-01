# ruff: noqa: RUF001 — đọc cả dấu câu kiểu Nhật
"""Đọc một đề bài viết sẵn theo mục (CHỦ ĐỀ, NỘI DUNG, HÌNH ẢNH…), kể cả nhiều video trong một lần
dán (ADR-0077).

Đề bài tả HÌNH ẢNH bằng chữ "nhân vật hoạt hình" thì đó là lời tả hình, không phải tên một định
dạng. Nên số lượng, ngày giờ, tên định dạng chỉ được đọc ở những mục nói về việc đó."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_LABELS = {
    "topic": r"chủ đề|đề tài|tiêu đề|tên video|tên bài|topic",
    "audience": r"đối tượng(?: người xem)?|khán giả(?: mục tiêu)?|người xem",
    "goal": r"mục tiêu|mục đích",
    "content": r"nội dung(?: chính| bài học)?|các câu|danh sách câu|mẫu câu|kiến thức|ý chính",
    "script": r"kịch bản|diễn biến|cốt truyện|phân cảnh",
    "visual": r"hình ảnh|phong cách(?: hình ảnh)?|visual",
    "ending": r"kết thúc|kết bài|câu hỏi cuối|kêu gọi(?: hành động)?|cta",
    "rules": r"yêu cầu(?: khác| chung)?|lưu ý|ghi chú",
    "kind": r"định dạng|loại video|kiểu video|format",
    "platform": r"nền tảng|đăng ở|nơi đăng|kênh đăng",
    "when": r"lịch(?: đăng)?|thời gian đăng|ngày(?: đăng)?|giờ đăng|bắt đầu",
    "count": r"số lượng|số video",
    "length": r"thời lượng|độ dài",
    "caption": r"chú thích|caption|mô tả|hashtags?",
}
_LABEL = re.compile(
    r"^[\s#>*•\-]*(?:\d{1,2}[.)]\s*)?\**\s*(?:"
    + "|".join(f"(?P<{k}>{v})" for k, v in _LABELS.items())
    + r")\s*\**\s*(?:[:：]\s*\**|(?=$))(?P<rest>.*)$",
    re.I,
)
_VIDEO = re.compile(
    r"^[\W_]*(?:(?:hãy\s+)?(?:sản xuất|làm|tạo|dựng|viết)\s+)?(?:video|tập|clip)\s*(?:số\s*|#\s*)?"
    r"\d{1,3}\b[ \t]*(?:[:.\-–—/|][ \t]*)?(?P<rest>.*)$",
    re.I | re.M,
)
_ENOUGH = 2  # từ hai mục trở lên mới coi là đề bài viết theo mục
_SHORT = 120


@dataclass(frozen=True)
class Brief:
    head: str = ""  # những dòng đứng trước mục đầu tiên
    parts: dict[str, str] = field(default_factory=dict)

    def get(self, *names: str) -> str:
        return "\n".join(self.parts[n] for n in names if self.parts.get(n)).strip()

    @property
    def orders(self) -> str:
        """Những chỗ nói về việc cần làm: bao nhiêu, khi nào, ở đâu."""
        names = ("topic", "kind", "count", "platform", "when", "rules")
        return "\n".join(x for x in (self.head, self.get(*names)) if x)

    @property
    def whole(self) -> str:
        """Mọi mục trừ tên bài, xếp lại theo thứ tự đọc: câu cần dạy, lời dặn, rồi phần kết."""
        ending = self.get("ending")
        names = ("content", "script", "visual", "rules")
        return "\n\n".join(
            [*(self.get(n) for n in names), f"Kết thúc:\n{ending}" if ending else ""]
        )

    @property
    def topic(self) -> str:
        return " ".join(self.get("topic").split()).strip(" .")


def _one(text: str) -> Brief | None:
    head: list[str] = []
    parts: dict[str, list[str]] = {}
    now = ""
    for raw in text.splitlines():
        found = _LABEL.match(raw)
        if found:
            now = next(k for k in _LABELS if found[k])
            parts.setdefault(now, [])
            if found["rest"].strip():
                parts[now].append(found["rest"].strip())
        elif now:
            parts[now].append(raw.rstrip())
        elif raw.strip():
            head.append(raw.strip())
    filled = {k: "\n".join(v).strip("\n") for k, v in parts.items() if "".join(v).strip()}
    return Brief("\n".join(head), filled) if len(filled) >= _ENOUGH else None


def read(text: str) -> list[Brief]:
    """Mỗi video một đề bài. Rỗng khi người dùng chỉ nói một câu bình thường."""
    marks = list(_VIDEO.finditer(text))
    if len(marks) < 2:  # noqa: PLR2004 — một tiêu đề "video số 1" thì vẫn là một đề bài
        one = _one(text)
        return [one] if one else []
    common = text[: marks[0].start()].strip()
    out = []
    for mark, after in zip(marks, [*marks[1:], None], strict=True):
        body = text[mark.start() : after.start() if after else len(text)].strip()
        found = _one(body)
        if found is None:  # "Video 2: 3 câu cảm ơn" rồi hết, hoặc thêm vài dòng nội dung
            title, rest = mark["rest"].strip(), body[len(mark[0].strip()) :].strip()
            if not title and rest:
                title, _, rest = rest.partition("\n")
            if not title or len(title) > _SHORT:
                continue
            found = Brief("", {"topic": title, **({"content": rest} if rest.strip() else {})})
        elif not found.topic and mark["rest"].strip():
            found = Brief(found.head, {**found.parts, "topic": mark["rest"].strip()})
        out.append(Brief("\n".join(x for x in (common, found.head) if x), found.parts))
    return out
