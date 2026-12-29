"""Khuôn gọn cho mô hình viết trên máy: không thể thiếu phần, và lời kể không lẫn với lời nói."""

from __future__ import annotations

from typing import Any

from agents.dialogue import interpreter, quick, scriptwriter
from agents.dialogue.forms import FORMS

_STORY = FORMS["story"]


def _part(tell: str, *said: tuple[str, str]) -> dict[str, Any]:
    return {"tell": tell, "say": [{"speaker": w, "text": t, "feel": "sad"} for w, t in said]}


def _data() -> dict[str, Any]:
    people = [
        {"name": "Tí", "role": "cậu bé", "gender": "male", "age": "child"},
        {"name": "Bà", "role": "bà cụ bán hoa", "gender": "female", "age": "elder"},
    ]
    parts = {
        f"p{i}_{b}": _part(f"Trời đổ mưa lần {i}.", ("Tí", f"Bà ơi, cháu đây {i} ạ!"))
        for i, (b, _d) in enumerate(_STORY.beats, 1)
    }
    return {
        "title": "Bông cúc",
        "place": "Góc phố",
        "scene_en": "a rainy street corner",
        "characters": people,
        **parts,
    }


def test_every_part_of_the_story_is_a_required_field() -> None:
    shape = quick.story_schema(_STORY, 60, ["Tí", "Bà"])
    keys = [f"p{i}_{b}" for i, (b, _d) in enumerate(_STORY.beats, 1)]
    assert set(keys) <= set(shape["required"])
    assert shape["properties"][keys[0]]["properties"]["say"]["minItems"] == 1
    said = shape["properties"][keys[0]]["properties"]["say"]["items"]["properties"]
    assert said["speaker"]["enum"] == ["Tí", "Bà"]  # không thể bịa ra người khác


def test_the_answer_becomes_a_complete_script() -> None:
    source = "Tí tìm bà bán hoa trong mưa."
    script = scriptwriter.build(_STORY, quick.story_data(_STORY, _data()), source, "fairy")
    assert scriptwriter.problems(_STORY, script, source) == []
    assert {x["speaker"] for x in script["lines"]} == {"Người kể", "Tí"}
    told = next(x for x in script["lines"] if x["offscreen"])
    assert told["shows"]  # lúc người kể nói vẫn thấy nhân vật


def test_a_character_narrating_itself_is_given_to_the_narrator() -> None:
    data = _data()
    data["p1_hook"] = _part(
        "", ("Tí", "Tí nhanh chóng chạy tới gần bà cụ."), ("Tí", "Tí ơi, vào đây!")
    )
    lines = quick.story_data(_STORY, data)["lines"]
    assert [x["speaker"] for x in lines[:2]] == ["Người kể", "Tí"]


def test_long_and_cut_off_lines_are_cleaned() -> None:
    long = " ".join(f"Trời tối dần và gió thổi qua con phố nhỏ thứ {i}." for i in range(4))
    data = _data()
    data["p1_hook"] = _part(long + " Cậu bé đứng ở", ("Tí", "Bà đâu rồi?"))
    first = [x["text"] for x in quick.story_data(_STORY, data)["lines"] if x["beat"] == "hook"]
    assert len(first) == 3
    assert not any("đứng ở" in x for x in first)


def test_a_numbered_translation_is_split_only_when_it_lines_up() -> None:
    text = "1. [Lan] 네.\n2. [Minh] 봤어."
    assert interpreter.unpack(text, ["Lan", "Minh"], 2) == ["네.", "봤어."]
    assert interpreter.unpack("Lan：はい\nMinh：見た", ["Lan", "Minh"], 2) == ["はい", "見た"]  # noqa: RUF001
    assert interpreter.unpack(text, ["Lan", "Minh"], 3) == []


async def test_a_whole_block_is_translated_in_one_call_and_doubts_are_returned() -> None:
    asked: list[dict[str, Any]] = []

    async def machine(ask: dict[str, Any]) -> str:
        asked.append(ask)
        if ask["target"] == "vi":
            return "1. Tôi nộp thứ Sáu nhé\n2. Đi ăn cơm ở nhà hàng nào"
        return "1. [Lan] 금요일에 낼게요\n2. [Minh] 밥 먹으러 가자"

    cast = [{"name": n, "gender": "female", "role": "", "age_text": ""} for n in ("Lan", "Minh")]
    lines = [
        {"n": 1, "speaker": "Lan", "original": "Em nộp thứ Sáu nhé"},
        {"n": 2, "speaker": "Minh", "original": "Quàng khăn kẻo lạnh cóng"},
    ]
    worker = interpreter.Interpreter(machine, "vi", "ko", ["Lan", "Minh"], careful=False)
    left = await worker.block(lines, {"characters": cast}, [])
    assert len(asked) == 2  # một lượt dịch, một lượt dịch ngược
    assert all(x["quick"] for x in asked)
    assert [x["n"] for x in left] == [2]
    assert lines[0]["spoken"] == "금요일에 낼게요"
