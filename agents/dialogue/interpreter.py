"""Dịch từng lời bằng máy dịch trên máy, nhiều lớp kiểm (ADR-0055).

Mỗi lời: đổi thành ngữ ra nói thẳng, kèm bối cảnh và thuật ngữ bắt buộc, dịch, đối chiếu bằng mã,
dịch ngược để so lại. Chưa đạt thì xin cách dịch khác và giữ bản ít lỗi nhất; lỗi còn lại ghi vào
`check` để người dùng nhìn đúng chỗ. Không bao giờ âm thầm nhận một câu sai số hay sai ngày."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from agents.dialogue import audit, terms
from agents.dialogue.language import fits

_TRIES, _QUICK_TRIES = 4, 2
BLOCK = 8  # số lời dịch trong một lượt
_BEFORE = 4  # số lời trước đưa làm bối cảnh
Translate = Callable[[dict[str, Any]], Awaitable[str]]


def background(line: dict[str, Any], script: dict[str, Any], before: list[dict[str, Any]]) -> str:
    """Ai nói với ai, quan hệ gì, vừa nói gì: thiếu những điều này thì sai xưng hô, sai chủ ngữ."""
    people = "; ".join(
        f"{c['name']} ({', '.join(x for x in (c.get('role'), c.get('age_text')) if x)}, "
        f"{'nữ' if c['gender'] == 'female' else 'nam'})"
        for c in script["characters"]
    )
    rows = [f"Characters: {people}."]
    # cửa sổ dời từng nấc để phần đầu đề bài giống câu trước, máy dịch khỏi đọc lại
    start = max(0, len(before) // _BEFORE - 1) * _BEFORE
    said = [f"{x['speaker']}: {x['original']}" for x in before[start:]]
    if said:
        rows.append("Earlier in the conversation:\n" + "\n".join(said))
    if line.get("offscreen"):
        rows.append("This text is read by the narrator.")
    else:
        others = [c["name"] for c in script["characters"] if c["name"] != line["speaker"]]
        to = line.get("to") or next(
            (x["speaker"] for x in reversed(before) if x["speaker"] != line["speaker"]),
            others[0] if len(others) == 1 else "",
        )
        rows.append(f"This is spoken by {line['speaker']}{f' to {to}' if to else ''}.")
    return "\n".join(rows)


def inspect(line: dict[str, Any], source: str, target: str, names: list[str]) -> list[str]:
    """Mọi điều máy không chắc ở một lời đã dịch, bất kể ai dịch (máy này, ChatGPT, người dùng)."""
    if source != "vi":  # các phép so đều dựa vào câu gốc tiếng Việt
        return audit.check(line, names) if target == "vi" else []
    plain = terms.plain(str(line["original"]))
    wrong = terms.faults(plain, str(line.get("spoken") or ""), target)
    return wrong + audit.check({**line, "original": plain}, names)


_LABEL = re.compile(r"^\s*(?:\d+\s*[.)．、:]\s*)?(?:[\[【(（][^\]】)）]{1,40}[\]】)）]\s*)?")  # noqa: RUF001


def unpack(text: str, names: list[str], count: int) -> list[str]:
    """Các lời trong câu trả lời đánh số; rỗng nếu số lời không khớp."""
    rows = [_LABEL.sub("", x).strip() for x in text.splitlines() if x.strip()]
    marks = "|".join(re.escape(n) for n in names)
    if marks:
        rows = [re.sub(rf"^(?:{marks})\s*[:：]\s*", "", x) for x in rows]  # noqa: RUF001
    return rows if len(rows) == count and all(rows) else []


class Interpreter:
    """`careful`: mô hình lớn dịch từng lời (chậm). Không thì mô hình nhẹ dịch cả đoạn một lượt."""

    def __init__(
        self, translate: Translate, source: str, target: str, names: list[str],
        careful: bool = True,
    ) -> None:  # fmt: skip
        self._translate, self._careful = translate, careful
        self._source, self._target, self._names = source, target, names

    def _plain(self, line: dict[str, Any]) -> tuple[str, list[tuple[str, str]]]:
        original = str(line["original"])
        if self._source != "vi":
            return original, []
        plain = terms.plain(original)
        return plain, terms.fixed(plain, self._target)

    async def block(
        self, lines: list[dict[str, Any]], script: dict[str, Any], before: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Dịch nhiều lời trong một lượt: bối cảnh chỉ đọc một lần. Trả những lời chưa dịch được."""
        plains = [self._plain(x) for x in lines]
        fixed = list(dict.fromkeys(f for _p, found in plains for f in found))
        rows = "\n".join(
            f"{i}. [{x['speaker']}] {p}"
            for i, (x, (p, _f)) in enumerate(zip(lines, plains, strict=True), 1)
        )
        ask = {
            "text": rows, "source": self._source, "target": self._target, "lines": True,
            "quick": True, "background": background({**lines[0], "offscreen": True}, script, before)
            .rpartition("\n")[0], "terms": [{"from": a, "to": b} for a, b in fixed],
        }  # fmt: skip
        said = unpack(await self._translate(ask), self._names, len(lines))
        if not said:
            return lines
        backs = [""] * len(lines)
        if self._target != "vi":
            rows = "\n".join(f"{i}. {x}" for i, x in enumerate(said, 1))
            back = {"text": rows, "source": self._target, "target": "vi", "lines": True}
            back["quick"] = True
            backs = unpack(await self._translate(back), self._names, len(lines)) or backs
        left = []
        for line, spoken, found in zip(lines, said, backs, strict=True):
            if not fits(spoken, self._target, self._names):
                left.append(line)
                continue
            line["spoken"] = line["translated"] = spoken
            line["back"] = (spoken if self._target == "vi" else found) or await self._back(spoken)
            line["check"] = inspect(line, self._source, self._target, self._names)
            if line["check"]:  # câu đáng ngờ được dịch lại riêng, giữ bản ít lỗi hơn
                left.append(line)
        return left

    async def line(
        self, line: dict[str, Any], script: dict[str, Any], before: list[dict[str, Any]]
    ) -> bool:
        """Dịch một lời, điền `spoken`, `back`, `check`. False nếu không có bản nào dùng được."""
        plain, fixed = self._plain(line)
        first = int(line.get("retry") or 0)  # người dùng bấm "dịch kỹ câu này" bấy nhiêu lần
        ask = {
            "text": plain,
            "source": self._source,
            "target": self._target,
            "background": background(line, script, before),
            "terms": [{"from": a, "to": b} for a, b in fixed],
            "quick": not self._careful and not first,
        }
        best: tuple[tuple[int, float], str, str, list[str]] | None = None
        if line.get("check") and line.get("spoken"):  # bản dịch cả đoạn cũng là một ứng viên
            best = self._rank(plain, line["spoken"], line["back"], line["check"])
        seen: set[str] = set()
        for variant in range(first, first + (_TRIES if self._careful or first else _QUICK_TRIES)):
            spoken = " ".join((await self._translate({**ask, "variant": variant})).split())
            if spoken in seen or not fits(spoken, self._target, self._names):
                continue
            seen.add(spoken)
            back = await self._back(spoken)
            made = {"original": line["original"], "spoken": spoken, "back": back}
            now = self._rank(
                plain, spoken, back, inspect(made, self._source, self._target, self._names)
            )
            if best is None or now[0] < best[0]:
                best = now
            if not now[3]:
                break
        if best is None:
            return False
        _rank, line["spoken"], line["back"], line["check"] = best
        line["translated"] = line["spoken"]
        return True

    def _rank(
        self, plain: str, spoken: str, back: str, wrong: list[str]
    ) -> tuple[tuple[int, float], str, str, list[str]]:
        kept = audit.meaning(plain, back)[0] if self._source == "vi" else 1.0
        return (len(wrong), -kept), spoken, back, wrong

    async def _back(self, spoken: str) -> str:
        if self._target == "vi":
            return spoken
        ask = {"text": spoken, "source": self._target, "target": "vi", "quick": True}
        return " ".join((await self._translate(ask)).split())
