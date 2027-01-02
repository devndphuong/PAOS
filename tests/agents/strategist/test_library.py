"""Kênh, định dạng, khuôn hình, bộ dựng là bốn thứ tách rời (ADR-0070)."""

from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime

import pytest

from agents.strategist import library
from agents.strategist.understand import understand
from apps.paosd.ai_manager import AiManager
from providers.local_present.produce import KINDS
from tests.agents.lesson.test_talk import REAL

_KEYS = {
    "id", "name", "words", "purpose", "audience", "categories", "suits", "structure", "visual",
    "audio", "subtitles", "seconds", "assets", "platforms", "production", "general", "checks",
}  # fmt: skip


@pytest.mark.parametrize("key", sorted(library.formats()))
def test_every_format_is_fully_described(key: str) -> None:
    item = library.formats()[key]
    assert set(item) >= _KEYS
    assert item["id"] == key
    assert item["checks"]
    assert set(item["suits"]) <= set(library.OBJECTIVES)
    re.compile(item["words"])
    for made in item["production"]:
        engine = library.engines()[made["engine"]]
        assert engine["name"]
        assert set(made.get("scenes", [])) <= KINDS
        assert len(made.get("scenes", [])) == len(made.get("tags", [])) <= 3
    if item["state"] == "auto" and key not in (library.LESSON, library.PHRASES, library.TALK):
        assert len(item["write"]["points"]) == 3
        assert item["write"]["angles"]


def test_every_automatic_engine_can_take_an_order() -> None:
    able = {k for k, e in library.engines().items() if e["auto"]}
    assert able == set(AiManager._SPECS)


def test_no_channel_name_lives_in_the_library() -> None:
    text = repr([library.formats(), library.engines(), library.channel_kinds()]).lower()
    assert not re.search(r"revall|revewall|jpn conversation", text)


def test_formats_rotate_and_continue_from_history() -> None:
    channel = {"formats": ["tips", "quiz", "myth"]}
    assert Counter(library.choose(6, channel, [], [])) == {"tips": 2, "quiz": 2, "myth": 2}
    assert library.choose(2, channel, [], ["tips", "tips", "quiz"]) == ["myth", "quiz"]


def test_goal_narrows_the_choice_but_never_empties_it() -> None:
    assert set(library.choose(9, {"objective": "sell"}, [], [])) == {"comparison"}
    assert library.choose(1, {"objective": "sell", "formats": ["quiz"]}, [], []) == ["quiz"]
    # lỗi thấy khi chạy thử thật: câu đố đã bật mà không bao giờ được chọn
    own = {"objective": "educate", "formats": ["quiz", "tips"]}
    assert library.choose(2, own, [], []) == ["tips", "quiz"]


def test_experimental_and_narrow_formats_never_spread_by_themselves() -> None:
    found = library.candidates({})
    assert library.LESSON not in found
    assert "language-memory" not in found
    assert library.candidates({"formats": ["interview"]}) == []


def test_look_belongs_to_the_channel_and_characters_are_never_borrowed() -> None:
    assert library.look({})["host"] == ""
    assert library.look({"host": "boy"})["voice"] == "Minh Quân"
    assert library.look({"host": "boy", "voice": "Adam"})["voice"] == "Adam"
    assert library.look({"palette": "night"})["palette"] == "night"


def test_formats_that_need_facts_are_never_picked_without_them() -> None:
    channel = {"formats": ["review", "tips"]}
    assert library.candidates(channel) == ["tips"]
    assert library.candidates(channel, sourced=True) == ["review", "tips"]
    assert library.lacks_sources(["tips", "review"]) == "Đánh giá"


def test_checks_come_from_channel_kind_format_and_the_channel_itself() -> None:
    found = library.checks("comparison", {"kind": "review", "quality": "- Có giá mua\n\n"})
    assert found[-1] == "Có giá mua"
    assert "Nói rõ hạn chế" in found
    assert found != library.checks("comparison", {"kind": "education"})


def test_a_talk_is_announced_as_a_talk() -> None:
    now = datetime(2027, 1, 2, tzinfo=UTC)
    assert understand(REAL, now, {}).formats == [library.TALK]
    assert understand("Làm video: 1. 雨です。\nTrời mưa.", now, {}).formats == [library.PHRASES]
