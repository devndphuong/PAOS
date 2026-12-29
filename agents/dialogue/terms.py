"""Những chỗ không được phép dịch sai thì không giao cho máy dịch đoán (ADR-0055).

Số tiền lớn, thứ trong tuần có đúng một cách viết ở mỗi thứ tiếng: mã tính sẵn rồi đưa cho máy dịch
như thuật ngữ bắt buộc, và đối chiếu lại trong câu dịch. Thành ngữ được đổi thành câu nói thẳng
trước khi dịch, vì dịch từng chữ là sai nghĩa."""

from __future__ import annotations

import re
import unicodedata

from agents.dialogue import audit

# thành ngữ, cách nói bóng gặp nhiều trong hội thoại -> nói thẳng
_PLAIN = {
    "nước đến chân mới nhảy": "để đến phút chót mới làm",
    "cha bố anh": "cháu thật là",
    "cha bố cô": "cháu thật là",
    "bánh bao chiều": "người ỉu xìu, buồn thiu",
    "mặt trời mọc đằng tây": "có chuyện lạ hiếm thấy",
    "mặt trời mọc hướng tây": "có chuyện lạ hiếm thấy",
    "ăn cháo đá bát": "vô ơn",
    "ăn cây táo rào cây sung": "nhận ơn người này lại đi giúp người khác",
    "có công mài sắt có ngày nên kim": "kiên trì thì sẽ thành công",
    "đứng núi này trông núi nọ": "không bao giờ hài lòng với cái mình có",
    "ếch ngồi đáy giếng": "hiểu biết hạn hẹp mà tưởng mình biết hết",
    "nước mắt cá sấu": "nước mắt giả vờ",
    "nói có sách mách có chứng": "nói có bằng chứng rõ ràng",
    "trăm nghe không bằng một thấy": "tận mắt thấy mới chắc",
    "của ít lòng nhiều": "món quà nhỏ nhưng đầy tình cảm",
    "một công đôi việc": "làm một lần được hai việc",
    "một mũi tên trúng hai đích": "làm một lần được hai việc",
    "chuyện nhỏ như con thỏ": "chuyện rất dễ",
    "dễ như ăn cháo": "rất dễ",
    "dễ như trở bàn tay": "rất dễ",
    "khỏe như trâu": "rất khỏe",
    "chậm như rùa": "rất chậm",
    "ngủ như chết": "ngủ rất say",
    "đói meo": "rất đói",
    "vui như tết": "rất vui",
    "giận cá chém thớt": "trút giận lên người không liên quan",
    "chín bỏ làm mười": "bỏ qua cho nhau",
    "đầu xuôi đuôi lọt": "khởi đầu tốt thì mọi việc sẽ trôi chảy",
    "thuận buồm xuôi gió": "mọi việc suôn sẻ",
    "xôi hỏng bỏng không": "mất hết, không được gì",
    "tiền mất tật mang": "mất tiền mà còn chịu hại",
    "đánh trống lảng": "lảng sang chuyện khác",
    "nói dối như cuội": "nói dối rất nhiều",
    "nói một đằng làm một nẻo": "nói và làm không giống nhau",
    "chân ướt chân ráo": "vừa mới đến, còn lạ lẫm",
    "nằm mơ giữa ban ngày": "mong điều không thể xảy ra",
    "đâm lao phải theo lao": "đã làm thì phải làm đến cùng",
    "thả con săn sắt bắt con cá rô": "chịu thiệt nhỏ để được lợi lớn",
    "gừng càng già càng cay": "người lớn tuổi càng nhiều kinh nghiệm",
    "con nhà người ta": "đứa trẻ giỏi hay được đem ra so sánh",
    "bó tay": "chịu thua",
    "toang rồi": "hỏng hết rồi",
    "hết nước chấm": "tuyệt vời",
    "đỉnh của chóp": "tuyệt vời nhất",
}
_DAYS = {
    "hai": ("月曜日", "월요일", "星期一", "Monday"),
    "ba": ("火曜日", "화요일", "星期二", "Tuesday"),
    "tư": ("水曜日", "수요일", "星期三", "Wednesday"),
    "năm": ("木曜日", "목요일", "星期四", "Thursday"),
    "sáu": ("金曜日", "금요일", "星期五", "Friday"),
    "bảy": ("土曜日", "토요일", "星期六", "Saturday"),
}
_SUNDAY = ("日曜日", "일요일", "星期日", "Sunday")
# thứ riêng của Việt Nam: máy hay đổi thành món na ná (phở thành mì)
_LOCAL = {
    "phở": ("フォー", "쌀국수", "越南河粉", "pho"),
    "bánh mì": ("バインミー", "반미", "越式法包", "banh mi"),
    "bún chả": ("ブンチャー", "분짜", "烤肉米粉", "bun cha"),
    "bánh chưng": ("バインチュン", "바인쯩", "粽子", "banh chung"),
    "nem rán": ("揚げ春巻き", "스프링롤", "炸春卷", "fried spring rolls"),
    "áo dài": ("アオザイ", "아오자이", "奥黛", "ao dai"),
    "nón lá": ("ノンラー", "논라", "斗笠", "conical hat"),
    "lì xì": ("お年玉", "세뱃돈", "压岁钱", "lucky money"),
    "tết": ("テト", "설날", "春节", "Tet"),
    "nước mắm": ("ヌクマム", "느억맘", "鱼露", "fish sauce"),
}
_COLUMN = {"ja": 0, "ko": 1, "zh": 2, "en": 3}
_DAY = re.compile(r"\b(thứ (hai|ba|tư|năm|sáu|bảy|bẩy|[2-7])|chủ nhật)\b", re.I)
_ORDER = ("hai", "ba", "tư", "năm", "sáu", "bảy")
# "người thứ hai", "lần thứ ba" là số thứ tự, không phải ngày
_RANK = re.compile(
    r"(người|lần|cái|đứa|câu|bước|phần|tập|chương|con|bài|điều|hạng|vợ|chồng)\s+$", re.I
)
_BIG = re.compile(r"(\d+(?:[.,]\d+)*)\s*(nghìn tỷ|nghìn tỉ|triệu|tỷ|tỉ)\b", re.I)
_SCALE = {"triệu": 10**6, "tỷ": 10**9, "tỉ": 10**9, "nghìn tỷ": 10**12, "nghìn tỉ": 10**12}


def plain(text: str) -> str:
    """Câu gốc với thành ngữ đã nói thẳng; giữ chữ hoa đầu câu."""
    for idiom, meaning in _PLAIN.items():
        found = re.search(rf"(?<!\w){re.escape(idiom)}(?!\w)", text, re.I)
        if found:
            said = meaning[0].upper() + meaning[1:] if found.group()[0].isupper() else meaning
            text = text[: found.start()] + said + text[found.end() :]
    return text


def _grouped(value: int, units: tuple[tuple[int, str], ...]) -> str:
    """1250000000 -> 12億5,000万"""
    out = ""
    for size, unit in units:
        if value >= size:
            out += f"{value // size:,}{unit}"
            value %= size
    return out + (f"{value:,}" if value else "")


def amount(value: int, language: str) -> str:
    """Cách viết một số lớn ở thứ tiếng đích."""
    if language == "ja":
        return _grouped(value, ((10**12, "兆"), (10**8, "億"), (10**4, "万")))
    if language == "ko":
        return _grouped(value, ((10**12, "조"), (10**8, "억"), (10**4, "만")))
    if language == "zh":
        for size, unit in ((10**12, "万亿"), (10**8, "亿"), (10**4, "万")):
            if value >= size:
                return f"{value / size:.10g}{unit}"
    for size, unit in ((10**12, "trillion"), (10**9, "billion"), (10**6, "million")):
        if value >= size:
            return f"{value / size:.10g} {unit}"
    return f"{value:,}"


def _days(text: str) -> list[tuple[str, tuple[str, ...]]]:
    out = []
    for found in _DAY.finditer(text):
        if _RANK.search(text[: found.start()]):
            continue
        name = (found.group(2) or "").lower().replace("bẩy", "bảy")
        if name.isdigit():
            name = _ORDER[int(name) - 2]
        out.append((found.group(1), _DAYS[name] if name else _SUNDAY))
    return out


def fixed(text: str, language: str) -> list[tuple[str, str]]:
    """Thuật ngữ bắt buộc của một câu: (chữ gốc, chữ đích)."""
    if language not in _COLUMN:
        return []
    out = [(raw, names[_COLUMN[language]]) for raw, names in _days(text)]
    low = text.lower()
    out += [
        (word, names[_COLUMN[language]])
        for word, names in _LOCAL.items()
        if re.search(rf"(?<!\w){word}(?!\w)", low)
    ]
    for found in _BIG.finditer(text):
        value = round(audit.figure(found.group(1)) * _SCALE[found.group(2).lower()])
        out.append((found.group(), amount(value, language)))
    return list(dict.fromkeys(out))


# --- đối chiếu câu dịch ---------------------------------------------------------------------
_DIGIT = {c: i for i, c in enumerate("〇一二三四五六七八九")} | {"零": 0, "两": 2, "兩": 2}
_STEP = {"十": 10, "百": 100, "千": 1000}
_MYRIAD = {
    "万": 10**4,
    "만": 10**4,
    "億": 10**8,
    "亿": 10**8,
    "억": 10**8,
    "兆": 10**12,
    "조": 10**12,
}
_WORDS = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9, "trillion": 10**12}
_CJK_NUMBER = re.compile(
    r"(?:\d+(?:[,.]\d+)*|[〇零一二三四五六七八九十百千两]+)(?:\s?(?:百万|千万|[万亿億兆만억조천백]))*"
    r"(?:\s?(?:\d+(?:,\d{3})*|[〇零一二三四五六七八九十百千两]+)(?:[万亿億兆만억조천백])+)*"
)


def _han(text: str) -> int:
    total = last = 0
    for c in text:
        if c in _DIGIT:
            last = last * 10 + _DIGIT[c] if last and not total else _DIGIT[c]
        else:
            total += (last or 1) * _STEP[c]
            last = 0
    return total + last


def _cjk(raw: str) -> float:
    total = group = 0.0
    for part in re.findall(
        r"\d+(?:[,.]\d+)*|[〇零一二三四五六七八九十百千两]+|[万亿億兆만억조천백]", raw
    ):
        if part[0].isdigit():
            group += float(part.replace(",", ""))
        elif part in _MYRIAD:
            total += (group or 1) * _MYRIAD[part]
            group = 0.0
        elif part in ("천", "백"):
            group = (group or 1) * (1000 if part == "천" else 100)
        elif group and part in _STEP:  # 1,250百万
            group *= _STEP[part]
        else:
            group += _han(part)
    return total + group


def numbers(text: str, language: str) -> set[float]:
    """Số viết bằng chữ số trong câu dịch, đã nhân với đơn vị đứng sau."""
    text = unicodedata.normalize("NFKC", text)
    if language == "en":
        out = set()
        for found in re.finditer(r"(\d+(?:,\d{3})*(?:\.\d+)?)((?:\s+[a-z]+)?)", text, re.I):
            scale = _WORDS.get(found.group(2).strip().lower(), 1)
            out.add(round(float(found.group(1).replace(",", "")) * scale, 6))
        return out
    return {round(_cjk(x.group()), 6) for x in _CJK_NUMBER.finditer(text)}


def faults(original: str, spoken: str, language: str) -> list[str]:
    """Chỗ câu dịch chắc chắn sai: thứ trong tuần khác, số viết bằng chữ số bị đổi."""
    if language not in _COLUMN:
        return []
    out = []
    short = {"ja": 1, "ko": 1, "zh": 3, "en": 3}[language]
    for raw, names in _days(original):
        name = names[_COLUMN[language]]
        others = {name, name[:short], name.replace("星期", "周"), name.replace("星期", "礼拜")}
        others |= {"星期天", "周日", "周天"} if names is _SUNDAY else set()
        hit = [x for x in others if x in spoken and (len(x) > 1 or f"({x})" in spoken)]
        if not hit:
            out.append(f"“{raw}” phải là {name}")
    found = numbers(spoken, language)
    wanted: dict[float, str] = {}
    left = original
    for big in _BIG.finditer(original):
        wanted[float(round(audit.figure(big.group(1)) * _SCALE[big.group(2).lower()]))] = (
            big.group()
        )
        left = left.replace(big.group(), " ")
    for raw in re.findall(r"\d+(?:[.,]\d+)*", _DAY.sub(" ", left)):
        wanted[audit.figure(raw)] = raw
    afternoon = {v - 12 for v in wanted if 12 < v <= 24}  # noqa: PLR2004 — 17 giờ là 5 giờ chiều
    for value, raw in wanted.items():
        same = value in found or (value - 12 in afternoon and value - 12 in found)
        if not same and value > 10:  # noqa: PLR2004 — số nhỏ hay được viết thành chữ
            out.append(f"Số {raw} không đúng trong câu dịch")
    return out
