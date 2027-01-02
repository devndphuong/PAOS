# ruff: noqa: RUF001
"""Hội thoại: từng người nói lời của mình; nhân vật và giọng đổi theo video (ADR-0080)."""

from __future__ import annotations

from typing import Any

import pytest

from agents.lesson import bank, phrases, reader, talk, troupe

# Nguyên văn đề bài ngày 2027-01-02 từng bị dựng thành bài "đọc lại từng câu".
REAL = """Tạo video hội thoại giữa Minh và Lan.
Bối cảnh: Hai người Việt Nam gặp nhau tại lớp học tiếng Nhật.

Hội thoại:

Minh: おはようございます。
Lan: おはようございます。

Minh: はじめまして。ミンです。
Lan: はじめまして。ランです。

Minh: ベトナム人ですか。
Lan: はい、そうです。

Minh: 私もベトナム人です。
Lan: そうですか。

Minh: よろしくお願いします。
Lan: こちらこそ、よろしくお願いします。

Hai nhân vật phải nói đúng lời thoại.
Mỗi lượt thoại hiển thị chữ Nhật và bản dịch tiếng Việt.
Có biểu cảm và cử chỉ tự nhiên.

Cuối video nhắc lại 2 cách làm quen:
はじめまして。
よろしくお願いします。"""


def test_every_turn_is_kept_with_its_speaker() -> None:
    paper = reader.read(REAL)
    assert paper.talk
    assert [p["speaker"] for p in paper.phrases] == ["Minh", "Lan"] * 5
    assert (
        paper.phrases[0]["ja"] == paper.phrases[1]["ja"]
    )  # hai người cùng nói một câu: giữ cả hai
    assert [p["ja"] for p in paper.recap] == ["はじめまして。", "よろしくお願いします。"]
    assert "lớp học" in paper.scene
    assert not any(p.get("vi") for p in paper.phrases)  # lời dặn không bị tưởng là nghĩa
    assert paper.unclear == []


def test_a_list_of_phrases_is_still_not_a_talk() -> None:
    paper = reader.read("Từ vựng:\n- 雨: mưa\n1. 雨です。\nTrời mưa.\nNghĩa: Trời đang mưa")
    assert not paper.talk
    assert "speaker" not in paper.phrases[0]


def test_common_lines_and_names_need_no_machine() -> None:
    both = talk.meaning("はじめまして。ミンです。", ["Minh", "Lan"], [])
    assert both == ("Rất vui được gặp bạn. Tôi là Minh.", "Nice to meet you. I'm Minh.")
    own = talk.meaning("はじめまして。", [], [{"ja": "はじめまして", "vi": "Chào lần đầu"}])
    assert own[0] == "Chào lần đầu."  # nghĩa người dùng cho thắng
    assert talk.meaning("火山です。", ["Minh"], []) == ("", "")
    assert talk.katakana_names(["ミンです", "ランです", "コーヒー"], ["Minh", "Lan"]) == {
        "ミン": "Minh", "ラン": "Lan",
    }  # fmt: skip


@pytest.mark.parametrize(
    ("name", "gender"),
    [("Minh", "male"), ("Lan", "female"), ("Chị Hoa", "female"), ("Nguyễn Văn Hùng", "male"),
     ("Anna", "female"), ("Tom", "male"), ("Xyz", "")],
)  # fmt: skip
def test_gender_from_name(name: str, gender: str) -> None:
    assert troupe.gender_of(name) == gender


def test_each_video_gets_other_people_and_other_voices() -> None:
    recent: list[dict[str, Any]] = []
    for _ in range(6):
        people, voices = troupe.cast([("Minh", ""), ("Lan", "")], "ja", recent)
        assert [troupe.PEOPLE[p][0] for p in people] == ["male", "female"]
        assert [v[3] for v in voices] == ["M", "F"]  # giọng đúng giới của hình
        if recent:
            assert not set(people) & set(recent[0]["people"])
            assert not set(voices) & set(recent[0]["voices"])
        said = troupe.narrator(recent)
        recent.insert(0, {"people": people, "voices": voices, "narrator": said})
    assert len({tuple(r["people"]) for r in recent}) == 3
    assert len({r["narrator"] for r in recent}) == 6


def test_people_you_ask_for_are_used() -> None:
    assert troupe.wanted("Nhân vật: ông và cô gái tóc vàng") == ["grandfather", "bright_woman"]
    people, voices = troupe.cast([("A", "grandfather"), ("B", "bright_woman")], "ja", [])
    assert people == ["grandfather", "bright_woman"]
    assert voices[0] == "st:M4"  # người già nói giọng già


def test_a_lesson_is_complete_and_shown_before_approval() -> None:
    turns = [
        {"speaker": "Minh", "text": "元気？", "vi": "Khỏe không?", "en": "How are you?"},
        {"speaker": "Lan", "text": "うん。", "vi": "Ừ.", "en": "Yeah."},
    ]
    lesson = talk.build("Hỏi thăm", turns, scene="lớp học", english=True)
    assert bank.problems(lesson) == []
    assert set(lesson["places"]) == {"wide", "left", "right"}
    assert "classroom" in lesson["places"]["left"]
    item = bank.outline(lesson)
    assert item["points"][0] == "Minh: 元気？ (Khỏe không?) [How are you?]"
    assert lesson["turns"][0]["mood"] == "ask"
    missing = talk.build("x", [{**turns[0], "vi": ""}])
    assert "thiếu nghĩa" in bank.problems(missing)[0]


@pytest.mark.parametrize(
    ("scene", "place"),
    [("quán cà phê buổi sáng", "cafe"), ("văn phòng", "office"), ("buổi sáng", "morning"),
     ("gian bếp buổi chiều", "kitchen"), ("nhà hàng", "restaurant"), ("trên mặt trăng", "")],
)  # fmt: skip
def test_places_win_over_the_time_of_day(scene: str, place: str) -> None:
    assert phrases.place_named(scene) == place
