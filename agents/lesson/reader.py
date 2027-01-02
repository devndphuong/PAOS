# ruff: noqa: RUF001, RUF002, E501 — đọc cả dấu câu kiểu Nhật
"""Đọc một đề bài tiếng Nhật viết tự do (ADR-0079): câu nào cần dạy, nghĩa nằm ở đâu, tên bài là gì,
người dùng muốn bài có những phần nào.

Hàm thuần, từng dòng một. Chữ của người dùng được giữ nguyên; furigana viết trong ngoặc được tách
khỏi câu. Dòng nào không hiểu thì trả lại trong `unclear` để nói thẳng với người dùng."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

JAPANESE = re.compile(r"[぀-ヿ一-鿿々]")
VIETNAMESE = re.compile(
    r"[ăâđêôơưàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ]", re.I
)
_KANJI = re.compile(r"[一-鿿々]")
_RUBY = re.compile(r"[（(]\s*([ぁ-ゖァ-ヶー・]+)\s*[）)]")
_BULLET = re.compile(r"^\s*(?:[-•*+▪●◦]\s+|\*\*\s*)?(?:(?:câu|mẫu|no\.?)\s*)?\d{1,2}\s*[.)/:：、]\s*"
                     r"|^\s*[-•*+▪●◦]\s*|^\s*[①-⑳]\s*", re.I)  # fmt: skip
_FIELD = re.compile(
    r"^\s*[-•*]*\s*\**(?:(?P<read>cách đọc|phiên âm|romaji|đọc là|đọc)|"
    r"(?P<vi>nghĩa(?: tiếng việt)?|ý nghĩa|dịch(?: nghĩa)?|tiếng việt|vn|việt)|"
    r"(?P<label>ngữ cảnh|tình huống|bối cảnh|khi nào dùng|dùng khi)|"
    r"(?P<note>giải thích|cách dùng|cách sử dụng|ghi chú)|"
    r"(?P<reply>đáp lại|câu đáp|trả lời)|"
    r"(?P<ja>tiếng nhật|câu nhật|câu(?: \d+)?|nhật|jp))\**\s*[:：]\s*\**",
    re.I,
)
_WORDS = re.compile(r"^\W*(?:các )?(?:từ vựng|từ mới|từ cần nhớ)\b[^:：]*[:：]?\s*(.*)$", re.I)
_PATTERNS = re.compile(
    r"^\W*(?:(?:các )?mẫu câu|cấu trúc|ngữ pháp)(?: (?:chính|cần nhớ|n\d))?\s*(?:[:：]\s*(.*)|$)",
    re.I,
)
_TEACH = re.compile(r"\b(?:câu|cụm từ|cách nói)\b[^:：]*[:：]\s*$", re.I)  # "hướng dẫn 4 mẫu câu:"
_BLANKS = re.compile(r"(?<![A-Za-z])[A-ZＡ-Ｚ](?![a-z])|[～〜]")  # chỗ trống trong "A は B です"
_END = re.compile(
    r"^\W*(?:phần )?(?:kết thúc|kết bài|cuối (?:video|bài|cùng)|nhắc lại|ôn lại|bài tập(?: về nhà)?|thử thách|câu hỏi cuối)"
    r"\b(?P<how>[^:：]*)(?:[:：]\s*(?P<rest>.*))?$",
    re.I,
)
_SPEAKER = re.compile(
    r"^\W*([^\W\d_][^:：()（）]{0,24}?)\s*(?:[（(]([^)）]*)[)）])?\s*[:：]\s*(.+)$"
)
_RECAP = re.compile(r"nhắc lại|ôn lại|tổng kết|ghi nhớ|nhớ (?:lại )?\d|tóm tắt", re.I)
_SCENE = re.compile(
    r"^\W*(?:bối cảnh|địa điểm|nơi chốn|khung cảnh|tình huống)\s*[:：]\s*(.+)$", re.I
)
_DRILL = re.compile(r"bài tập|thử thách|hãy (?:thử|tự|giới thiệu|nói|viết|đặt)|luyện", re.I)
# Lời dặn người làm video, không phải nghĩa của câu Nhật đứng ngay trên.
_ORDER = re.compile(
    r"^\W*(?:giải thích|hướng dẫn|cho (?:nhân vật|người|học viên|các)|(?:video )?có (?:giọng|phụ đề|"
    r"hình|nhạc|nhân vật|chữ|thêm)|phụ đề|giọng đọc|yêu cầu|lưu ý|thêm|sử dụng|dùng (?:nhân|hình|nhạc|"
    r"giọng)|minh họa|mở đầu|mở màn|không (?:dùng|thêm|sử dụng|cần)|mỗi câu|sau mỗi|hiển thị|nhân vật|"
    r"giáo viên|bối cảnh|thời lượng|đối tượng|video|nền tảng|đăng|phong cách|nhạc|hình ảnh|tạo|làm|"
    r"dựng|sản xuất|viết)\b",
    re.I,
)
# Lời dặn hay gặp mà không mở đầu bằng động từ: "Hai nhân vật phải nói đúng lời thoại".
_TELLING = re.compile(
    r"\b(?:nhân vật|lời thoại|lượt (?:thoại|lời)|video|hiển thị|phụ đề|phát âm|biểu cảm|cử chỉ)\b"
    r"|^(?:hai|cả hai|các|mỗi|từng) (?:người|câu|lượt|bạn)\b.*\b(?:phải|cần|nên)\b",
    re.I,
)
_LATIN = re.compile(r"^[a-zāīūēōâîûêô' \-.,?!]+$", re.I)
_MAKE = re.compile(
    r"^\W*(?:hãy |giúp tôi |tôi (?:muốn|cần) )*(?:tạo|làm|dựng|viết|sản xuất|soạn)\b(?: cho (?:tôi|mình))?"
    r"(?: (?:một|1))?(?: (?:video|clip|bài|nội dung|short|reels?))*(?: (?:bài )?(?:học|dạy|giảng))?"
    r"(?: tiếng nhật)?(?: (?:trình độ |cấp )?n[1-5])?(?: (?:về|chủ đề|với chủ đề|nói về))*\s*[:：]?\s*",
    re.I,
)
_TAIL = re.compile(r"[,;]?\s*(?:từ (?:ngày )?mai|(?:có |thêm |kèm )?(?:phụ đề|nghĩa tiếng)|nói bằng tiếng|"
    r"(?:dài |khoảng |tầm )+\d+ ?(?:phút|giây)|từ hôm nay|lúc \d+|đăng (?:lên|ở)|cho (?:tiktok|youtube|"
                   r"facebook)|vào \d+).*$", re.I)  # fmt: skip
_TITLE_MOST = 70
# Điều người dùng hay dặn mà mạch bài vốn đã có.
_ALREADY = re.compile(
    r"giọng|phụ đề|nghĩa|phát âm|hiển thị|cách đọc|nhân vật|hoạt hình|giáo viên|bối cảnh|sinh động|"
    r"dễ hiểu|chậm|biểu cảm|cử chỉ|lời thoại|tự nhiên|rõ ràng|n[1-5]\b|không thêm|người (?:việt|mới)|giải thích|thực hành|cách dùng",
    re.I,
)
_EXPLAIN = re.compile(r"giải thích|cách (?:sử )?dùng|khi nào dùng|phân tích", re.I)
_PRACTICE = re.compile(
    r"thực hành|hoàn chỉnh|ghép (?:lại|các)|nói liền|áp dụng|đóng vai|luyện (?:nói|tập)", re.I
)
_NEVER = re.compile(r"không (?:cần )?(?:giải thích|thực hành|luyện)", re.I)


@dataclass
class Paper:
    """Một đề bài đã hiểu."""

    title: str = ""
    phrases: list[dict[str, Any]] = field(default_factory=list)
    vocab: list[dict[str, str]] = field(default_factory=list)  # ja, kana, vi
    patterns: list[str] = field(default_factory=list)
    ask: str = ""
    drill: bool = False  # câu cuối là bài tập, không phải câu hỏi
    explain: bool = False
    practice: bool = False
    unclear: list[str] = field(default_factory=list)
    talk: bool = False  # hội thoại: mỗi câu trong `phrases` có `speaker`, giữ cả câu lặp lại
    recap: list[dict[str, Any]] = field(default_factory=list)  # câu nhắc lại ở cuối video
    recap_title: str = ""
    scene: str = ""  # nơi diễn ra


def ruby(text: str) -> tuple[str, str, list[tuple[str, str]]]:
    """(câu không còn ngoặc chú âm, cả câu viết bằng kana, các cặp chữ và cách đọc)."""
    plain, kana, pairs, at = "", "", [], 0
    for mark in _RUBY.finditer(text):
        before = text[at : mark.start()]
        plain, kana, at = plain + before, kana + before, mark.end()
        base = _base(plain, mark[1])
        if base and kana.endswith(base):
            kana = kana[: len(kana) - len(base)] + mark[1]
            pairs.append((base, mark[1]))
        elif not base:  # ngoặc không phải chú âm của chữ đứng trước: trả lại nguyên chữ
            plain, kana = plain + mark[0], kana + mark[0]
    return plain + text[at:], kana + text[at:], pairs


def _base(before: str, said: str) -> str:
    """Phần cuối câu được chú âm: お願いします（おねがいします） là cả từ, ベトナム人（じん） chỉ là 人."""
    best = ""
    for start in range(len(before) - 1, max(-1, len(before) - 16), -1):
        part = before[start:]
        if not _KANJI.search(part):
            continue
        if _KANJI.match(part) and start and _KANJI.match(before[start - 1]):
            continue  # không cắt ngang một cụm chữ Hán
        runs = re.findall(r"[一-鿿々]+|[^一-鿿々]+", part)
        rule = "".join("(.+?)" if _KANJI.match(r) else re.escape(r) for r in runs)
        if re.fullmatch(rule, said):
            best = part
    return best


def inline(line: str) -> dict[str, Any]:
    """ "こんにちは (Konnichiwa) – Xin chào": tách một dòng viết gọn."""
    line = re.sub(r"\([^()]*\)|（[^（）]*）", lambda m: f"|{m[0][1:-1]}|", line)
    bits = [b.strip(' *_"“”「」') for b in re.split(r"\s*[|=→–—:：\t]\s*|\s+[-/]\s+", line)]
    found: dict[str, Any] = {}
    for bit in (b for b in bits if b):
        if JAPANESE.search(bit):
            if "ja" not in found:
                mixed = re.match(
                    r"^(.*[぀-ヿ一-鿿々。！？、]+)\s*([^぀-ヿ一-鿿々。！？、\s][^぀-ヿ一-鿿々]+)$", bit
                )
                found["ja"] = mixed[1].strip() if mixed else bit
                if mixed:
                    _say(found, mixed[2].strip())
        elif "ja" in found:
            _say(found, bit)
    return found


def _say(found: dict[str, Any], bit: str) -> None:
    if (
        "read" not in found
        and "vi" not in found
        and not VIETNAMESE.search(bit)
        and _LATIN.match(bit)
    ):
        found["read"] = bit
    else:
        found["vi"] = f"{found['vi']} ({bit})" if "vi" in found else bit


def _mostly(text: str) -> bool:
    """Dòng này LÀ câu Nhật, không phải lời tiếng Việt có nhắc một chữ Nhật."""
    first = JAPANESE.search(text)
    return first is not None and not VIETNAMESE.search(text[: first.start()])


class _Reader:
    def __init__(self) -> None:
        self.paper = Paper()
        self.mode = ""  # "" | words | patterns | end
        self.above = ""  # dòng tiếng Việt ngay trên, phòng khi nghĩa viết trước câu Nhật
        self.led = False  # nghĩa viết trước, có dấu hai chấm: "Cảm ơn:" rồi tới câu Nhật
        self.fresh = False  # câu Nhật vừa đọc ở ngay dòng trên

    def line(self, raw: str) -> None:
        text = raw.strip()
        if not text:
            self.above = ""
            if self.mode == "patterns":
                self.mode = ""
            return
        if self._heading(text) or self._spoken(text):
            return
        scene = _SCENE.match(text)
        if scene and not self.paper.phrases:
            self.paper.scene = self.paper.scene or scene[1].strip(" .")
            return
        mark = _FIELD.match(text)
        name = (mark.lastgroup or "") if mark else ""
        rest = text[mark.end() :] if mark else _BULLET.sub("", text)
        rest = rest.strip(' *_"“”')
        if name == "ja" or (not name and JAPANESE.search(rest) and _mostly(rest)):
            self._japanese(rest)
        elif name:
            self._detail(name, rest)
        elif self.mode == "end" and not self.paper.ask:
            self._ending(rest)
        else:
            self._vietnamese(rest)

    def _spoken(self, text: str) -> bool:
        """ "Minh: おはよう。": lời của một người. Nhãn như "Nghĩa:", "Mẫu câu:" thì không phải tên."""
        found = _SPEAKER.match(text)
        if not found or _FIELD.match(text) or self.mode == "words":
            return False
        name, note, said = found[1].strip(" *_"), found[2] or "", found[3].strip(' *_"“”')
        if not JAPANESE.search(ruby(said)[0][:6]) or len(name.split()) > 4:  # noqa: PLR2004
            return False
        self.mode = ""
        before = len(self.paper.phrases)
        self._japanese(said)
        if len(self.paper.phrases) > before:
            self.paper.phrases[-1] |= {"speaker": name, "note": note}
        return True

    def _heading(self, text: str) -> bool:
        found = _END.match(text)
        if (
            found
            and not JAPANESE.search(text)
            and (found["rest"] is not None or self.paper.phrases)
        ):
            self.mode = "end"
            if _RECAP.search(text):
                self.mode = "recap"
                self.paper.recap_title = text.strip(" :：.")
                return True
            self.paper.drill = bool(_DRILL.search(text))
            if found["rest"]:
                self._ending(found["rest"])
            return True
        found = _WORDS.match(text)
        if found:
            self.mode = "words"
            if found[1] and JAPANESE.search(found[1]):
                self._japanese(found[1])
            return True
        found = _PATTERNS.match(text)
        if found:
            self.mode = "patterns"
            if found[1] and JAPANESE.search(found[1]):
                self._japanese(found[1])
            return True
        if _TEACH.search(text) and not JAPANESE.search(text):
            self.mode = ""
            self._vietnamese(text)
            return True
        return False

    def _japanese(self, text: str) -> None:
        plain, _, pairs = ruby(text)
        found = inline(plain)
        speaker = re.match(r"^([A-Za-zÀ-ỹ .]{1,20}|[AB])\s*[:：]\s*(?=\S)", plain)
        if speaker and "ja" not in found:
            found = inline(plain[speaker.end() :])
        if not found.get("ja"):
            return
        found["ruby"] = [p for p in pairs if p[0] in found["ja"]]
        if _BLANKS.search(found["ja"]):
            self.paper.patterns.append(re.sub(r"\s+", " ", found["ja"]).strip("。. "))
        elif self.mode == "words":
            word = {
                "ja": found["ja"],
                "kana": kana(found),
                "vi": str(found.get("vi") or "").rstrip("."),
            }
            self.paper.vocab.append(word)
        elif self.mode == "recap":
            self.paper.recap.append(found)
        else:
            self.mode = ""
            if self.above and "vi" not in found and not _ORDER.match(self.above):
                found["before"] = self.above
                if self.led:
                    found["vi"] = self.above.rstrip(" :：")
                    if self.paper.title == found["vi"]:
                        self.paper.title = ""
            self.paper.phrases.append(found)
            self.fresh = True
            self.above = ""
            return
        self.above = ""

    def _detail(self, name: str, rest: str) -> None:
        if not self.paper.phrases or not rest:
            return
        last = self.paper.phrases[-1]
        if name == "reply":
            if JAPANESE.search(rest):
                plain, _, pairs = ruby(rest)
                last["reply"] = {**inline(plain), "ruby": pairs}
        else:
            last.setdefault(name, rest.rstrip(".") if name != "note" else rest)

    def _vietnamese(self, text: str) -> None:
        last = self.paper.phrases[-1] if self.paper.phrases else None
        self.led = text[-1:] in ":："
        if (
            last is not None
            and self.fresh
            and not self.led
            and not _ORDER.match(text)
            and not _TELLING.search(text)
            and self.mode == ""
        ):
            if not VIETNAMESE.search(text) and _LATIN.match(text) and "read" not in last:
                last["read"] = text.rstrip(".")
                return  # dòng kế tiếp vẫn có thể là nghĩa
            if "vi" not in last:
                last["vi"] = text.rstrip(".")
                self.fresh = False
                return
        self.fresh = False
        self.above = text
        for part in re.split(r"(?<=[.!;])\s+", text):
            self._order(part)

    def _order(self, text: str) -> None:
        paper = self.paper
        if not _NEVER.search(text):
            paper.explain |= bool(_EXPLAIN.search(text))
            paper.practice |= bool(_PRACTICE.search(text))
        if not paper.title and not paper.phrases:
            title = re.sub(r"^\W*(?:chủ đề|tên bài|tiêu đề)[^:：]*[:：]\s*", "", text, flags=re.I)
            title = _TAIL.sub("", _MAKE.sub("", title)).strip(' .:：“”"')
            known = re.fullmatch(
                r"(?:bài (?:học|giảng)|n[1-5]|tiếng nhật|video|\W|\d+ (?:mẫu )?câu)*", title, re.I
            )
            if (
                title
                and not known
                and "|" not in title
                and len(title) <= _TITLE_MOST
                and not _TEACH.search(text)
                and not JAPANESE.search(title)
            ):
                paper.title = title[:1].upper() + title[1:]
                return
        if _ORDER.match(text) and not _ALREADY.search(text) and not _MAKE.match(text):
            paper.unclear.append(text.rstrip("."))

    def _ending(self, text: str) -> None:
        if not self.paper.ask:
            clean = re.sub(r"^\s*(?:đặt câu hỏi|câu hỏi|bài tập)\s*[:：]\s*", "", text, flags=re.I)
            self.paper.ask = clean.strip(' *_"“”')
            self.paper.drill |= bool(_DRILL.search(text))


def kana(found: dict[str, Any]) -> str:
    """Cả câu viết bằng kana, khi người dùng đã chú âm đủ mọi chữ Hán. Thiếu thì rỗng."""
    text = str(found["ja"])
    for base, said in found.get("ruby") or []:
        text = text.replace(base, said)
    return "" if _KANJI.search(text) else text


def read(text: str, sources: str = "") -> Paper:
    """`sources` chỉ bổ sung từ vựng và mẫu câu; câu cần dạy luôn lấy ở đề bài."""
    reader = _Reader()
    for raw in text.splitlines():
        reader.line(raw)
    paper = reader.paper
    if paper.phrases and not any(p.get("vi") for p in paper.phrases):
        for phrase in paper.phrases:  # cả bài viết nghĩa trước, câu Nhật sau
            if phrase.get("before"):
                phrase["vi"] = phrase["before"].rstrip(" .:：")
    for phrase in paper.phrases:
        phrase.pop("before", None)
    meant = [p for p in paper.phrases if p.get("vi")]
    if len(meant) == 1 and len(paper.phrases) > 3 and meant[0] is paper.phrases[-1]:  # noqa: PLR2004
        meant[0].pop("vi")  # cả bài không ghi nghĩa: dòng cuối là lời dặn, không phải nghĩa
    if (
        not paper.phrases
    ):  # câu Nhật nằm lẫn trong lời: "dạy câu 日本語を勉強しています cho người mới"
        runs = re.findall(r"[぀-ヿ一-鿿々、。！？ー]{4,}", ruby(text)[0])
        paper.phrases = [{"ja": r} for r in dict.fromkeys(runs) if not r.isspace()]
    if sources.strip():
        more = _Reader()
        for raw in sources.splitlines():
            more.line(raw)
        paper.vocab += more.paper.vocab
        paper.patterns += more.paper.patterns
        if not paper.phrases:
            paper.phrases = more.paper.phrases
    paper.patterns = list(dict.fromkeys(paper.patterns))
    speakers = {p["speaker"] for p in paper.phrases if p.get("speaker")}
    spoken = sum(bool(p.get("speaker")) for p in paper.phrases)
    paper.talk = len(speakers) > 1 and spoken * 2 > len(paper.phrases)
    if not paper.talk:
        for phrase in paper.phrases:
            phrase.pop("speaker", None)
    return paper
