"""Dịch từng lời bằng máy dịch trên máy, nhiều lớp kiểm (ADR-0055).

Mỗi lời: đổi thành ngữ ra nói thẳng, kèm bối cảnh và thuật ngữ bắt buộc, dịch, đối chiếu bằng mã,
dịch ngược để so lại. Chưa đạt thì xin cách dịch khác và giữ bản ít lỗi nhất; lỗi còn lại ghi vào
`check` để người dùng nhìn đúng chỗ. Không bao giờ âm thầm nhận một câu sai số hay sai ngày."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from agents.dialogue import audit, terms
from agents.dialogue.language import fits

_TRIES = 4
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


class Interpreter:
    def __init__(self, translate: Translate, source: str, target: str, names: list[str]) -> None:
        self._translate = translate
        self._source, self._target, self._names = source, target, names

    async def line(
        self, line: dict[str, Any], script: dict[str, Any], before: list[dict[str, Any]]
    ) -> bool:
        """Dịch một lời, điền `spoken`, `back`, `check`. False nếu không có bản nào dùng được."""
        original = str(line["original"])
        plain = terms.plain(original) if self._source == "vi" else original
        fixed = terms.fixed(plain, self._target) if self._source == "vi" else []
        ask = {
            "text": plain,
            "source": self._source,
            "target": self._target,
            "background": background(line, script, before),
            "terms": [{"from": a, "to": b} for a, b in fixed],
        }
        best: tuple[tuple[int, float], str, str, list[str]] | None = None
        seen: set[str] = set()
        first = int(line.get("retry") or 0)  # người dùng bấm "dịch cách khác" bấy nhiêu lần
        for variant in range(first, first + _TRIES):
            spoken = " ".join((await self._translate({**ask, "variant": variant})).split())
            if spoken in seen or not fits(spoken, self._target, self._names):
                continue
            seen.add(spoken)
            back = await self._back(spoken)
            made = {"original": original, "spoken": spoken, "back": back}
            wrong = inspect(made, self._source, self._target, self._names)
            kept = audit.meaning(plain, back)[0] if self._source == "vi" else 1.0
            rank = (len(wrong), -kept)
            if best is None or rank < best[0]:
                best = (rank, spoken, back, wrong)
            if not wrong:
                break
        if best is None:
            return False
        _rank, line["spoken"], line["back"], line["check"] = best
        line["translated"] = line["spoken"]
        return True

    async def _back(self, spoken: str) -> str:
        if self._target == "vi":
            return spoken
        ask = {"text": spoken, "source": self._target, "target": "vi", "quick": True}
        return " ".join((await self._translate(ask)).split())
