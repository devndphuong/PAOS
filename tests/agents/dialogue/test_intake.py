# ruff: noqa: E501
"""Màn Hoạt hình kể chuyện tự hiểu đề bài; nhân vật tranh gốc (ADR-0080)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from agents.dialogue import intake, puppets
from tests.agents.lesson.test_talk import REAL


@pytest.mark.parametrize(
    ("text", "form", "language", "english", "frames"),
    [
        (REAL, "conversation", "ja", False, ["9:16", "16:9"]),
        ("Lan: Chào cậu!\nMinh: Chào Lan!", "conversation", "vi", False, ["9:16", "16:9"]),
        ("Kể chuyện cổ tích Tấm Cám cho TikTok, nói bằng tiếng Nhật, có phụ đề tiếng Anh", "story",
         "ja", True, ["9:16"]),
        ("Tom: Hi, how are you?\nAnna: I'm fine, and you?", "conversation", "en", False,
         ["9:16", "16:9"]),
        ("Bối cảnh: quán cà phê\nMinji: 안녕하세요.\nJun: 커피 주세요.\nThêm nghĩa tiếng Anh",
         "conversation", "ko", True, ["9:16", "16:9"]),
        ("So sánh Android và iPhone cho YouTube", "comparison", "vi", False, ["16:9"]),
    ],
)  # fmt: skip
def test_a_brief_fills_in_every_choice(
    text: str, form: str, language: str, english: bool, frames: list[str]
) -> None:
    got = intake.understand(text)["settings"]
    assert (got["form"], got["language"], got["english"], got["frames"]) == (
        form, language, english, frames,
    )  # fmt: skip
    assert got["style"] == "puppet"


def test_lines_are_kept_and_orders_are_left_out() -> None:
    got = intake.understand(REAL)
    assert got["text"].count("\n") == 9
    assert "phải nói đúng" not in got["text"]
    assert got["people"] == {"Minh": "male", "Lan": "female"}
    given = intake.understand("Lan: こんにちは。\nXin chào.\nMinh: どうも。\nChào cậu.")
    assert given["text"] == "Lan: Xin chào\nMinh: Chào cậu"
    assert given["translation"] == "Lan: こんにちは。\nMinh: どうも。"


def test_meanings_follow_the_words_and_keep_your_edits() -> None:
    asked: list[dict[str, Any]] = []

    async def translate(ask: dict[str, Any]) -> str:
        asked.append(ask)
        return f"{ask['target']}:{ask['text']}"

    line = {"speaker": "Lan", "original": "火山だ。", "spoken": "火山だ。"}
    script = {"language": "ja", "lines": [line]}
    asyncio.run(intake.gloss(script, True, translate, []))
    assert (line["meaning"], line["english"]) == ("vi:火山だ。", "en:火山だ。")
    line["english"] = "A volcano!"
    asyncio.run(intake.gloss(script, True, translate, []))
    assert line["english"] == "A volcano!"
    assert len(asked) == 2
    line["spoken"] = "はい。"  # lời đổi thì nghĩa cũ bị thay
    asyncio.run(intake.gloss(script, True, translate, []))
    assert (line["meaning"], line["english"]) == ("Vâng.", "Yes.")


def _script() -> dict[str, Any]:
    def line(n: int, who: str, text: str, **more: Any) -> dict[str, Any]:
        return {"n": n, "speaker": who, "original": "Chào", "spoken": text, "emotion": "happy",
                "audio": f"{n}.wav", "sentences": [text], "cues": [1.0], "rate": 1.1, **more}  # fmt: skip

    return {
        "language": "ja", "title": "t",
        "characters": [
            {"name": "Lan", "gender": "female"}, {"name": "Minh", "gender": "male"},
            {"name": "Kể", "gender": "female", "offscreen": True},
        ],
        "places": [
            {"id": "a", "scene_en": "a cafe", "from_line": 1},
            {"id": "b", "scene_en": "a park", "from_line": 3},
        ],
        "lines": [line(1, "Lan", "やあ"), line(2, "Kể", "その時"), line(3, "Minh", "どうも", english="Hi")],
    }  # fmt: skip


def test_a_script_becomes_a_film_with_the_traditional_cast() -> None:
    script = _script()
    puppets.dress(script, {"Minh": "glasses_man"}, "du-an-1")
    assert script["characters"][1]["look"]["model"] == "glasses_man"
    lesson, voices = puppets.lesson(script, "Gặp nhau", english=True)
    assert [t["who"] for t in lesson["turns"]] == ["c0", "", "c1"]  # lời kể không có người nói
    assert [t["place"] for t in lesson["turns"]] == ["a-", "a-", "b-"]
    assert lesson["turns"][2]["en"] == "Hi"
    assert voices["t2"]["path"] == "3.wav"
    one = puppets.views(script["places"][:1])
    assert [k for k, _p, _w in one] == ["a-wide", "a-left", "a-right"]
    assert len(puppets.views(script["places"])) == 2  # nhiều nơi: mỗi nơi một tranh


def test_the_place_you_describe_is_the_place_drawn() -> None:
    got = intake.understand(
        "Làm hội thoại vui giữa bà và Mai, có phụ đề tiếng Anh\nBối cảnh: gian bếp ấm cúng buổi chiều\nBà: Cháu ăn gì nào?\nMai: Canh chua ạ!"
    )
    assert got["title"] == "Hội thoại vui giữa bà và Mai"
    script = _script()
    puppets.set_scene(script, got["scene"])
    assert "kitchen" in script["places"][0]["scene_en"]
    puppets.set_scene(script, got["scene"], "a cozy kitchen in the afternoon")
    assert script["places"][0]["scene_en"].endswith("a cozy kitchen in the afternoon")
    puppets.set_scene(script, "lớp học tiếng Nhật", "Japanese language class")
    assert script["places"][0]["scene_en"].startswith("japanese classroom, wooden desks")
    puppets.set_scene(script, "buổi tối trên sân thượng", "A rooftop in the evening")
    assert script["places"][0]["scene_en"] == "A rooftop in the evening"  # không lấy nhầm con phố
    puppets.set_scene(script, "Hai người gặp nhau tại lớp học", "two people meet in a class")
    assert "people" not in script["places"][0]["scene_en"]  # nền không được vẽ ra người


def test_projects_differ_from_each_other() -> None:
    looks = set()
    for n in range(8):
        script = _script()
        puppets.dress(script, {}, f"du-an-{n}")
        looks.add(tuple(c["look"]["model"] for c in script["characters"][:2]))
    assert len(looks) > 2
