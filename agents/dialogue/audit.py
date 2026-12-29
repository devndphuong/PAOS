"""Kiểm định bản dịch bằng mã: số liệu, tên riêng, câu thiếu ý (ADR-0054).

So bản gốc với bản dịch ngược tiếng Việt, nên cùng một cách kiểm dùng được cho mọi ngôn ngữ đích.
Kết quả chỉ là lời nhắc để người dùng nhìn đúng chỗ; không tự sửa và không chặn."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from agents.dialogue.language import mixed

_DIGITS = {
    "không": 0, "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "lăm": 5,
    "nhăm": 5, "sáu": 6, "bảy": 7, "bẩy": 7, "tám": 8, "chín": 9,
}  # fmt: skip
_SCALES = {"nghìn": 1e3, "ngàn": 1e3, "triệu": 1e6, "tỷ": 1e9, "tỉ": 1e9}
_SMALL = {"linh", "lẻ"}
_FIGURE = re.compile(r"\d+(?:[.,]\d+)*")
_SHORT, _LONG = 0.4, 2.6
_ALIKE = 0.6
DOUBTFUL = 0.4  # dưới mức này nghĩa thường đã lệch


def figure(raw: str) -> float:
    """1.200 là một nghìn hai; 3,5 là ba rưỡi."""
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
        return float(re.sub(r"[.,]", "", raw))
    return float(raw.replace(",", ".")) if len(re.findall(r"[.,]", raw)) == 1 else float(
        re.sub(r"[.,]", "", raw)
    )  # fmt: skip


def values(text: str) -> set[float]:
    """Mọi con số trong câu tiếng Việt, viết bằng chữ số hay bằng chữ đều ra cùng một giá trị."""
    words = re.findall(r"\d+(?:[.,]\d+)*|[^\W\d_]+", text.lower())
    out: set[float] = set()
    i = 0
    while i < len(words):
        value, used, plain = _read(words, i)
        if used:
            # "ba", "năm", "tư" đứng một mình thường là từ khác (ba mẹ, năm nay, thứ tư)
            if plain or used > 1:
                out.add(value)
            i += used
        else:
            i += 1
    return out


def _read(words: list[str], start: int) -> tuple[float, int, bool]:
    """(giá trị, số từ đã đọc, có chữ số) của cụm số bắt đầu ở `start`."""
    total = group = 0.0
    last = -1.0
    i, plain = start, False
    while i < len(words):
        word = words[i]
        if _FIGURE.fullmatch(word):
            if i > start:
                break
            group, plain = figure(word), True
        elif word in _DIGITS and not plain:
            if last >= 0:  # "hai ba" là hai số rời nhau
                break
            last = _DIGITS[word]
            group += last
        elif word in ("mươi", "mười") and not plain:
            group = group - last + last * 10 if word == "mươi" and last > 0 else group + 10
            last = -1.0
        elif word == "trăm" and last >= 0 and not plain:
            group = group - last + last * 100
            last = -1.0
        elif word in _SCALES and (group or total):
            total += (group or 1) * _SCALES[word]
            group, last = 0.0, -1.0
        elif word in _SMALL and (group or total) and i + 1 < len(words) and words[i + 1] in _DIGITS:
            pass
        else:
            break
        i += 1
    return total + group, i - start, plain


def _bare(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


def _show(value: float) -> str:
    return (
        f"{value:,.0f}".replace(",", ".") if value == int(value) else str(value).replace(".", ",")
    )


# từ đệm, xưng hô: đổi qua thứ tiếng khác rồi về thì khác đi là chuyện thường, không tính
_EMPTY = frozenset(
    "ạ à ơi á ấy ừ ừm vâng dạ này kia đó đấy đây thế vậy nhé nha nhỉ mà thì là và với của cho có "
    "được bị rồi đã đang sẽ cũng vẫn chỉ mới lại ra vào lên xuống đi nào gì sao ai nếu vì nên để "
    "những các một cái con chiếc quyển cuốn tập tờ bức tấm quả trái cây đôi bộ "
    "người tôi tớ tao mình ta chúng bạn cậu mày anh chị em cháu ông bà "
    "bác cô chú dì bố mẹ ba má thầy nó họ hắn rất quá lắm thật hãy đừng không chưa phải trời ôi "
    "như từ ở trong trên khi lúc nữa hơn còn xin giúp thôi ngay "
    "luôn cứ việc điều chuyện hả hở".split()
)  # fmt: skip

_COUNTING = frozenset({*_DIGITS, *_SCALES, *_SMALL, "mười", "mươi", "trăm"})  # đã có phép so số


def meaning(original: str, back: str) -> tuple[float, list[str]]:
    """(phần từ mang nghĩa còn nguyên sau khi dịch đi dịch lại, những từ không thấy lại)."""
    words = [w for w in re.findall(r"[^\W\d_]+", original.lower())]
    words = [w for w in words if w not in _EMPTY and w not in _COUNTING]
    words = list(dict.fromkeys(words))
    kept = set(re.findall(r"[^\W\d_]+", back.lower()))
    lost = [w for w in words if w not in kept]
    if len(words) < 2:  # noqa: PLR2004 — một từ thì đổi sang từ đồng nghĩa là chuyện thường
        return 1.0, []
    return 1 - len(lost) / len(words), lost


def _named(name: str, text: str) -> bool:
    """Câu gốc có gọi đúng tên này, không phải chữ na ná ("mình" không phải là Minh)."""
    return bool(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text))


def _heard(name: str, text: str) -> bool:
    """Tên qua một thứ tiếng khác rồi về có thể lệch vài chữ: Minh -> Min."""
    bare, words = _bare(name), _bare(text).split()
    size = len(bare.split())
    runs = (" ".join(words[i : i + size]).strip(".,!?…:;\"'“”") for i in range(len(words)))
    return any(SequenceMatcher(None, bare, r).ratio() >= _ALIKE for r in runs)


def check(line: dict[str, Any], names: list[str]) -> list[str]:
    """Những điều cần người dùng nhìn lại ở một lời đã dịch."""
    original, back = str(line.get("original") or ""), str(line.get("back") or "")
    if not back:
        return []
    if mixed(back, "vi"):
        return ["Bản dịch ngược lẫn chữ nước ngoài: máy dịch không chắc câu này, hãy dịch lại"]
    out = []
    lost = values(original) - values(back)
    # số có thể được đọc thành chữ trong bản dịch ngược theo cách khác; còn chữ số thì tính là đủ
    lost = {v for v in lost if _show(v) not in back and str(int(v)) not in re.sub(r"\D", " ", back)}
    if re.search(r"chiều|tối|đêm", back):  # 17 giờ và 5 giờ chiều là một
        lost = {v for v in lost if not (12 < v <= 24 and v - 12 in values(back))}  # noqa: PLR2004
    if lost:
        out.append(f"Số {', '.join(_show(v) for v in sorted(lost))} không thấy trong bản dịch")
    extra = values(back) - values(original)
    if extra and not lost and not values(original):
        out.append(
            f"Bản dịch có số {', '.join(_show(v) for v in sorted(extra))} mà câu gốc không có"
        )
    gone = [n for n in names if _named(n, original) and not _heard(n, back)]
    if gone:
        out.append(f"Không thấy tên {', '.join(gone)} trong bản dịch")
    size = len(back.split()) / max(1, len(original.split()))
    if len(original.split()) > 4 and size < _SHORT:  # noqa: PLR2004
        out.append("Bản dịch ngắn bất thường, có thể thiếu ý")
    elif len(original.split()) > 4 and size > _LONG:  # noqa: PLR2004
        out.append("Bản dịch dài bất thường, có thể thêm ý")
    kept, lost = meaning(original, back)
    if kept < DOUBTFUL and not out:
        out.append(f"Nghĩa có thể đã lệch: không thấy lại “{', '.join(lost[:4])}”")
    return out
