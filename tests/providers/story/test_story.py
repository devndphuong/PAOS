"""Đọc truyện (ADR-0050): không mất chữ, hồ sơ nhân vật giữ qua tập, giọng và phụ đề khớp."""

from __future__ import annotations

import json
import wave
from pathlib import Path
from typing import Any

import pytest

from agents.storyread import director, split
from agents.storyread.agent import StoryReadAgent
from providers.local_voice import adapter as voice
from sdk.agent import AgentError

_TEXT = (
    "Lâm Phong chậm rãi ngẩng đầu. “Ngươi là ai?” - Nàng hỏi…\n\n"
    "Kiếm quang lóe sáng giữa làn sương!\nHắn không đáp.\n"
) * 40


def _words(text: str) -> list[str]:
    return text.split()


@pytest.mark.parametrize("density", list(split.DENSITY_SECONDS))
def test_splitting_never_loses_or_changes_a_word(density: str) -> None:
    assert "".join(split.sentences(_TEXT)) == _TEXT
    assert "".join("".join(g) for g in split.passages(_TEXT, density)) == _TEXT
    assert "".join(director.chunks(_TEXT)) == _TEXT


def test_known_looks_are_kept_for_later_episodes() -> None:
    old = {"characters": [{"name": "Lâm Phong", "role": "kiếm tu", "appearance_en": "white robe"}]}
    new = {
        "characters": [
            {"name": "Lâm Phong", "role": "", "appearance_en": "black armor"},
            {"name": "Tô Nhi", "role": "y sư", "appearance_en": "áo đỏ"},
        ],
        "places": [{"name": "Thanh Vân Tông", "look_en": "mountain sect above clouds"}],
    }
    bible = director.merge_bible(old, [new])
    looks = {c["name"]: c["appearance_en"] for c in bible["characters"]}
    assert looks == {"Lâm Phong": "white robe", "Tô Nhi": ""}  # tiếng Việt không đưa cho máy vẽ
    assert bible["places"][0]["look_en"] == "mountain sect above clouds"


def test_prompt_puts_the_action_first_then_the_looks_of_people_drawn() -> None:
    bible = {
        "characters": [
            {"name": "Lâm Phong", "appearance_en": "young man, white robe, no red cloak"},
            {"name": "Tô Nhi", "appearance_en": "female, red cloak"},
        ]
    }
    scene = {"text": "Lâm Phong rút kiếm. Tô Nhi nhìn.", "visual": "Lâm Phong draws a sword"}
    prompt = director.prompt_for(scene, bible, "donghua3d")
    assert prompt.startswith("a man draws a sword, 3d chinese fantasy")
    assert "young man, white robe" in prompt
    assert "red cloak" not in prompt  # Tô Nhi không có trong hình; cụm phủ định bị bỏ
    vietnamese = {"text": "x", "visual": "Một người đứng trên núi"}
    assert director.prompt_for(vietnamese, bible, "anime").startswith("a quiet moment")


class _Ctx:
    def __init__(self) -> None:
        self.narrated: list[str] = []
        self.board: dict[str, Any] = {}

    async def progress(self, *_args: Any) -> None:
        return None

    async def call(self, capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability == "text.generate@1":
            wanted = payload["json_schema"]["properties"]
            if "shots" in wanted:
                count = wanted["shots"]["minItems"]
                return {"text": json.dumps({"shots": [{"visual_en": "a peak"}] * count})}
            return {"text": json.dumps({"characters": [], "places": []})}
        if capability == "audio.narrate@1":
            out = []
            for scene in payload["scenes"]:
                self.narrated += [line["text"] for line in scene["lines"]]
                cues = [{"text": x["text"], "duration_sec": 1.0} for x in scene["lines"]]
                out.append(
                    {"id": scene["id"], "path": "a.wav", "duration_sec": len(cues), "cues": cues}
                )
            return {"scenes": out}
        self.board = payload["storyboard"]
        return {"video": {"path": "v.mp4", "duration_sec": 10.0}}

    async def write_artifact(self, _kind: str, name: str, _content: str, **_kw: Any) -> str:
        return name

    async def write_artifact_file(self, _kind: str, name: str, _path: Path, **_kw: Any) -> str:
        return name


async def _run(ctx: _Ctx, mode: str, project: dict[str, Any]) -> dict[str, Any]:
    agent = StoryReadAgent()
    await agent.initialize(ctx)  # type: ignore[arg-type]
    plan = await agent.think({"story": {"mode": mode, "project": project}})
    return (await agent.execute(plan)).data


async def test_the_video_reads_every_word_of_the_story() -> None:
    project = {"series": "Kiếm Đạo", "volume": 3, "volume_title": "Xuống núi", "text": _TEXT}
    ctx = _Ctx()
    studied = await _run(ctx, "study", project)
    assert _words(" ".join(s["text"] for s in studied["scenes"])) == _words(_TEXT)
    await _run(ctx, "render", {**project, "scenes": studied["scenes"]})
    assert ctx.narrated[0] == "Kiếm Đạo. Tập 3. Xuống núi."
    assert _words(" ".join(ctx.narrated[1:])) == _words(_TEXT)
    assert ctx.board["scenes"][0]["label"] == "Tập 3: Xuống núi"


async def test_an_empty_story_is_refused() -> None:
    with pytest.raises(AgentError, match="Chưa có nội dung"):
        await _run(_Ctx(), "study", {"series": "x", "text": "ngắn"})


def test_sentences_are_joined_with_pauses_and_timed(tmp_path: Path) -> None:
    def tone(name: str, seconds: float) -> Path:
        path = tmp_path / name
        with wave.open(str(path), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(8000)
            f.writeframes(b"\x01\x00" * int(8000 * seconds))
        return path

    parts = [(tone("a.wav", 1.0), "Một.", 0.5), (tone("b.wav", 2.0), "Hai.", 0.25)]
    total, cues = voice.join(parts, tmp_path / "out.wav")
    assert total == 3.75
    assert [(c["speech_sec"], c["duration_sec"]) for c in cues] == [(1.0, 1.5), (2.0, 2.25)]
