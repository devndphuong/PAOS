"""Vật được nhắc tới phải có trong hình, tên riêng và chữ chỉ chỗ phải đúng tiếng (ADR-0059)."""

from __future__ import annotations

from typing import Any

import pytest

from agents.dialogue import director, native, parse, things
from providers.local_toon import things2d

_LESSON = """Yuki: An, đây là cái gì?
An: Đây là quyển sách.
Yuki: Vậy à? Thế kia là cái gì?
An: Kia là quyển vở.
Yuki: Quyển sách này là của An phải không?
An: Vâng, đúng vậy. Là sách của tôi.
Tanaka: Đây là từ điển tiếng Nhật.
An: Mai trời đẹp nhỉ."""


def _lines() -> list[dict[str, Any]]:
    lines = parse.dialogue(_LESSON)
    things.fill(lines)
    return lines


def test_a_question_already_shows_what_the_answer_will_name() -> None:
    found = [x["thing"] for x in _lines()]
    assert [t and t["key"] for t in found] == [
        "book", "book", "notebook", "notebook", "book", "book", "dictionary_ja", None,
    ]  # fmt: skip
    assert found[0]["ask"]
    assert not found[1]["ask"]
    assert found[0]["holder"] == found[1]["holder"] == "Yuki"  # sách không nhảy sang tay người khác
    assert found[2]["place"] == "far"
    assert not found[5]["new"]


@pytest.mark.parametrize(
    ("text", "key", "place"),
    [
        ("Con chó kia dễ thương quá", "dog", "far"), ("Tớ tặng cậu bó hoa", "flower", "near"),
        ("Mai mình đi ăn phở nhé", "noodles", "said"), ("Tớ trượt rồi", None, None),
        ("Nhớ mang ô nhé, trời mưa đó", "umbrella", "near"),
    ],
)  # fmt: skip
def test_things_in_everyday_talk(text: str, key: str | None, place: str | None) -> None:
    lines = [{"n": 1, "speaker": "A", "original": text}]
    things.fill(lines)
    thing = lines[0]["thing"]
    assert (thing and thing["key"], thing and thing["place"]) == (key, place)


def test_the_users_choice_is_kept() -> None:
    lines = parse.dialogue(_LESSON)
    lines[1] |= {"thing": None, "thing_set": True}
    things.fill(lines)
    assert lines[1]["thing"] is None


def test_every_thing_has_a_picture_and_a_name() -> None:
    assert set(things.THINGS) == set(things2d.KEYS)
    for key in things.THINGS:
        assert all(things.label(key, code) for code in ("vi", "ja", "ko", "zh", "en"))


def test_new_things_get_a_close_up() -> None:
    lines = _lines()
    at = 1.3
    for i, line in enumerate(lines):
        line |= {"start": at, "end": at + 2, "emotion": "neutral", "listener": "neutral",
                 "to": director.addressee(lines, i)}  # fmt: skip
        at += 2.6
    shots = director.plan_shots(lines, [{"place": "p", "start": 0.0, "end": at}], 3)
    shown = [s["thing"]["key"] for s in shots if s["kind"] == "thing"]
    assert shown == ["book", "notebook", "book", "dictionary_ja"]
    assert all(s["end"] - s["start"] >= 1.19 for s in shots if s["kind"] == "thing")


@pytest.mark.parametrize(
    ("original", "spoken", "want"),
    [
        ("Vậy à? Thế kia là cái gì?", "そうなの？それは何？", "そうなの？あれは何？"),  # noqa: RUF001
        ("Cái túi kia cũng là của An à?", "そのカバンもアンの？", "あのカバンもアンの？"),  # noqa: RUF001
        ("Đây là sách.", "それは本です。", "これは本です。"),
        ("Đúng vậy, kia là vở.", "その通り、あれはノートです。", "その通り、あれはノートです。"),
        ("Đây là vở, kia là sách.", "これはノート、それは本。", "これはノート、それは本。"),
        ("Kia là sách.", "그것은 책이에요.", "저것은 책이에요."),
        ("Tớ thích sách.", "それが好き。", "それが好き。"),
    ],
)
def test_this_and_that_are_never_mixed_up(original: str, spoken: str, want: str) -> None:
    code = "ko" if "책" in spoken else "ja"
    assert things.point_right(original, spoken, code) == want


def test_names_are_written_in_the_language_of_the_video() -> None:
    forms, unknown = native.table(["Yuki", "An", "Thầy Tanaka", "Bà cụ", "Kaito", "Schmidt"], "ja")
    assert forms == {"Yuki": "ユキ", "An": "アン", "Tanaka": "田中", "Kaito": "カイト"}
    assert unknown == ["Schmidt"]
    assert native.apply("Yukiのです。Anの本。Android", forms) == "ユキのです。アンの本。Android"
    assert native.apply("Hungです", {"Hùng": "フン"}) == "フンです"  # máy dịch đã bỏ dấu
    assert native.table(["Minh", "Yuki"], "ko")[0] == {"Minh": "민", "Yuki": "유키"}
    assert native.table(["Minh"], "en") == ({}, [])
