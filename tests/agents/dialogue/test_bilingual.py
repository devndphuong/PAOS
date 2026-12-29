# ruff: noqa: RUF001 — câu tiếng Nhật
"""Người dùng đã có bản dịch: ghép đúng lời, giữ nguyên chữ, không gọi AI (ADR-0060)."""

from __future__ import annotations

from typing import Any

import pytest

from agents.dialogue import native
from agents.dialogue.bilingual import pair, place_of
from agents.dialogue.scribe import Scribe
from sdk.agent import AgentError

_VI = "Yuki: An, đây là cái gì?\nAn: Đây là sách."
_JA = ["アン、これは何ですか？", "これは本です。"]


@pytest.mark.parametrize(
    ("text", "translation"),
    [
        (_VI, "アン、これは何ですか？\nこれは本です。"),
        (_VI, "ユキ：アン、これは何ですか？\n\nアン：これは本です。"),
        (f"{_VI}\n\nユキ：アン、これは何ですか？\nアン：これは本です。", ""),
        ("ユキ：アン、これは何（なに）ですか？\nYuki: An, đây là cái gì?\n"
         "An: これは本（ほん）です。\nKore wa hon desu.\n(Đây là sách.)", ""),
        ("Yuki: An, đây là cái gì? (アン、これは何ですか？)\n"
         "An: Đây là sách. | これは本です。", ""),
    ],
)  # fmt: skip
def test_every_way_of_pasting_gives_the_same_pairs(text: str, translation: str) -> None:
    found = pair(text, "ja", translation)
    assert found["ready"], found["reason"]
    assert [x["spoken"] for x in found["lines"]] == _JA
    assert [x["original"] for x in found["lines"]] == ["An, đây là cái gì?", "Đây là sách."]
    assert [x["speaker"] for x in found["lines"]] == ["Yuki", "An"]


def test_other_languages() -> None:
    en = pair("Lan: Xin chào | Hello\nMinh: Khỏe không? | How are you?", "en")
    assert [x["spoken"] for x in en["lines"]] == ["Hello", "How are you?"]
    ko = pair("민: 안녕하세요\nMinh: Xin chào", "ko")
    assert ko["lines"] == [{"speaker": "Minh", "original": "Xin chào", "spoken": "안녕하세요"}]


def test_missing_or_extra_lines_are_named_not_guessed() -> None:
    short = pair(_VI, "ja", _JA[0])
    assert (short["missing"], short["ready"]) == ([2], False)
    long = pair(_VI, "ja", "\n".join([*_JA, "そうですか。"]))
    assert (long["extra"], long["ready"]) == (1, False)
    assert pair(_VI, "ja")["done"] == 0


async def _never(*_a: Any, **_k: Any) -> Any:
    raise AssertionError("không được gọi AI")


async def _quiet(*_a: Any) -> None:
    return None


def _scribe(translation: str) -> Scribe:
    settings = {"given": True, "language": "ja", "form": "conversation", "theme": "daily",
                "translation": translation}  # fmt: skip
    return Scribe(_never, _quiet, lambda: False, settings, _never)


async def test_the_script_uses_the_given_words_without_any_model() -> None:
    script = await _scribe("\n".join(_JA)).write(_VI)
    assert [x["spoken"] for x in script["lines"]] == _JA
    assert not any(x.get("stale") or x["check"] for x in script["lines"])
    assert script["translated"]
    assert script["given"]
    assert script["lines"][0]["thing"]["key"] == "book"
    assert all(c["voice"]["id"] for c in script["characters"])


async def test_a_line_without_translation_waits_for_the_user() -> None:
    writer = _scribe(_JA[0])
    script = await writer.write(_VI)
    assert [bool(x.get("stale")) for x in script["lines"]] == [False, True]
    assert writer.notes
    with pytest.raises(AgentError):
        await _scribe("").write(_VI)


def test_gender_and_place_are_read_from_the_words() -> None:
    assert [native.gender(x) for x in ("Yuki", "Minh", "Tanaka", "")] == ["female", "male", "", ""]
    assert native.genders(["Yuki", "An", "Tanaka"])["Tanaka"] == "male"
    assert place_of("Đây là từ điển của thầy")[0]["name"] == "Lớp học"
    assert place_of("Ừ, được") == []
