"""Hội thoại thành hoạt hình (ADR-0051): giữ đúng lời, người nói, giọng riêng, cảnh quay kín."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
from typing import Any

import pytest

from agents.dialogue import casting, director, parse, writer
from agents.dialogue.agent import DialogueAgent
from sdk.agent import AgentError

_TEXT = (
    "Lan: Minh ơi, tớ đậu rồi!\nMinh (ngạc nhiên): Thật á? Giỏi quá!\n"
    "Lan: Nhưng mà... tớ phải đi xa.\nMinh: Tớ sẽ nhớ cậu lắm.\nLan: Haha, cuối tuần tớ gọi mà!"
)


def test_the_words_are_kept_and_stage_directions_are_not_spoken() -> None:
    lines = parse.dialogue(_TEXT + "\nLan: [cười] Đi nhé lúc 8:30!")
    assert [x["speaker"] for x in lines] == ["Lan", "Minh", "Lan", "Minh", "Lan", "Lan"]
    assert lines[1]["original"] == "Thật á? Giỏi quá!"
    assert lines[1]["note"] == "ngạc nhiên"
    assert lines[5]["original"] == "Đi nhé lúc 8:30!"


def test_dialogue_without_names_gets_two_speakers() -> None:
    lines = parse.dialogue("- Em ăn cơm chưa?\n- Em ăn rồi.\n- Vậy đi dạo nhé!")
    script = writer.build_cast(lines, {}, "love")
    assert [x["speaker"] for x in lines] == ["An", "Bình", "An"]
    assert len(script["characters"]) == 2


def _raw(name: str, **more: Any) -> dict[str, Any]:
    return {"name": name, "gender": "female", "age": "adult", "outfit_color": "blue", **more}


def test_everyone_looks_and_sounds_different() -> None:
    lines = parse.dialogue("Lan: Chào!\nHoa: Chào!\nMai: Chào cả nhà!")
    data = {"characters": [_raw("lan"), _raw("Hoa"), _raw("Mai"), _raw("Người thừa")]}
    cast = writer.build_cast(lines, data, "daily")["characters"]
    casting.cast_voices(cast)
    assert [c["name"] for c in cast] == ["Lan", "Hoa", "Mai"]
    assert len({c["voice"]["id"] for c in cast}) == 3
    assert len({c["look"]["outfit_color"] for c in cast}) == 3
    assert len({c["look"]["hair_color"] for c in cast}) == 3


def test_vietnamese_left_in_a_translation_is_rejected() -> None:
    assert writer.translated_ok("Minh, I got the job!", "en", ["Minh"])
    assert writer.translated_ok("Thảo, wait!", "en", ["Thảo"])
    assert not writer.translated_ok("Tớ đậu rồi", "en", ["Minh"])


class _Ctx:
    def __init__(self, *, outside_down: bool = False, art_down: bool = False) -> None:
        self.calls: list[str] = []
        self.voices: list[str] = []
        self.toon: dict[str, Any] = {}
        self.saved: list[str] = []
        self.outside_down, self.art_down = outside_down, art_down

    async def progress(self, *_args: Any) -> None:
        return None

    async def call(self, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(capability)
        if capability == "text.assist@1" and self.outside_down:
            raise RuntimeError("hết lượt")
        if capability.startswith("text."):
            wanted = payload["json_schema"]["properties"]
            if "characters" in wanted:
                return {
                    "text": json.dumps({"characters": [_raw("Lan"), _raw("Minh", gender="male")]})
                }
            if "fixes" in wanted:
                return {"text": json.dumps({"fixes": [{"n": 1, "spoken": "Minh, I passed!"}]})}
            rows = [{"n": n, "translated": f"Line {n}", "spoken": f"Say {n}"} for n in range(1, 6)]
            return {"text": json.dumps({"lines": rows})}
        if capability == "image.illustrate@1":
            if self.art_down:
                raise RuntimeError("không vẽ được")
            return {"images": [{"id": s["id"], "path": "nen.png"} for s in payload["shots"]]}
        if capability == "audio.narrate@1":
            self.voices.append(payload["voice"])
            return {
                "scenes": [
                    {
                        "id": s["id"], "path": f"{s['id']}.wav",
                        "duration_sec": 2.0 * len(s["lines"]),
                        "cues": [{"duration_sec": 2.0}] * len(s["lines"]),
                    }
                    for s in payload["scenes"]
                ]
            }  # fmt: skip
        self.toon = payload
        return {"video": {"path": "v.mp4", "srt_path": "v.srt", "duration_sec": payload["seconds"]}}

    async def write_artifact(self, _kind: str, name: str, _content: str, **_kw: Any) -> str:
        self.saved.append(name)
        return name

    async def write_artifact_file(self, _kind: str, name: str, _path: Path, **_kw: Any) -> str:
        self.saved.append(name)
        return name


async def _run(ctx: _Ctx, mode: str = "make", text: str = _TEXT, **settings: Any) -> dict[str, Any]:
    agent = DialogueAgent()
    await agent.initialize(ctx)  # type: ignore[arg-type]
    project = {"text": text, "settings": settings}
    return (
        await agent.execute(await agent.think({"toon": {"mode": mode, "project": project}}))
    ).data


async def test_vietnamese_video_says_exactly_what_was_typed() -> None:
    ctx = _Ctx()
    await _run(ctx, language="vi")
    said = [x["spoken"] for x in ctx.toon["lines"]]
    assert said == [x["original"] for x in parse.dialogue(_TEXT)]
    assert [x["subtitle"] for x in ctx.toon["lines"]] == said
    assert len(set(ctx.voices)) == 2
    assert "text.assist@1" not in ctx.calls  # không chọn ChatGPT thì chữ không rời máy
    assert ctx.saved == ["kich-ban.json", "hoat-hinh.srt", "hoat-hinh.mp4"]


async def test_translation_keeps_every_version_of_a_line() -> None:
    script = await _run(_Ctx(), "write", language="en", engine="chatgpt")
    first = script["lines"][0]
    assert first["original"] == "Minh ơi, tớ đậu rồi!"
    assert first["translated"] == "Line 1"
    assert first["spoken"] == first["subtitle"] == "Minh, I passed!"  # lượt soát đã sửa câu này
    assert script["engine"] == "chatgpt"


async def test_a_dead_chatgpt_falls_back_and_says_so() -> None:
    ctx = _Ctx(outside_down=True)
    script = await _run(ctx, "write", engine="chatgpt")
    assert ctx.calls.count("text.assist@1") == 1
    assert "hết lượt" in script["notes"][0]
    assert script["engine"] == "local"


async def test_a_missing_background_does_not_stop_the_video() -> None:
    ctx = _Ctx(art_down=True)
    done = await _run(ctx)
    assert ctx.toon["places"][0]["image"] == ""
    assert "nền dựng sẵn" in done["notes"][0]


async def test_empty_and_overcrowded_dialogues_are_refused() -> None:
    with pytest.raises(AgentError, match="Chưa có hội thoại"):
        await _run(_Ctx(), text="  \n ")
    with pytest.raises(AgentError, match="Tối đa 5 nhân vật"):
        await _run(_Ctx(), text="\n".join(f"Người {c}: Chào nhé" for c in "abcdef"))


async def test_shots_cover_the_whole_video_without_cutting_on_every_line() -> None:
    ctx = _Ctx()
    await _run(ctx, text=_TEXT + "\nMinh: Ừ.\nLan: Ừ.\nMinh: Đi nhé.\nLan: Đi đây.")
    shots, lines = ctx.toon["shots"], ctx.toon["lines"]
    assert shots[0]["start"] == 0
    assert shots[-1]["end"] == ctx.toon["seconds"]
    assert all(a["end"] == b["start"] for a, b in itertools.pairwise(shots))
    assert all(s["end"] - s["start"] >= 1.0 for s in shots)
    assert shots[0]["kind"] == "wide"
    assert "close" in {s["kind"] for s in shots}
    assert all(a["end"] <= b["start"] for a, b in itertools.pairwise(lines))


def test_a_new_place_starts_a_new_scene() -> None:
    lines = [
        {"n": n, "speaker": "AB"[n % 2], "original": "x", "emotion": "neutral", "seconds": 2.0,
         "listener": "neutral", "to": "BA"[n % 2]}
        for n in range(1, 7)
    ]  # fmt: skip
    places = [{"id": "p1", "from_line": 1}, {"id": "p2", "from_line": 4}]
    scenes, total = director.timeline(lines, places, 1.0)
    shots = director.plan_shots(lines, scenes, 2)
    assert [s["place"] for s in scenes] == ["p1", "p2"]
    assert scenes[0]["end"] == scenes[1]["start"] <= lines[3]["start"]
    assert scenes[1]["end"] == total
    assert [s["transition"] for s in shots if "transition" in s] == ["open", "fade"]
