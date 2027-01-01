"""Mốc thời gian, diễn xuất, vẽ và tự chấm của video bài học (ADR-0069)."""

from __future__ import annotations

import subprocess
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents.lesson import bank
from agents.lesson import phrases as sayings
from providers import media_common as mc
from providers.local_lesson import cast, look, phrases, props, sound, timeline
from providers.local_lesson.acting import RATE, REST, perform
from providers.local_lesson.film import Film, differing
from providers.local_lesson.produce import check_lesson
from providers.local_lesson.wide import Wide

_LONG = {"why": 3.8, "next": 3.3}


def _plan() -> dict[str, Any]:
    def say(key: str, start: float, who: str, speed: float) -> dict[str, Any]:
        length = _LONG.get(key, 1.4) / speed
        word = {"start": 0.0, "end": length, "parts": [("お茶", "")], "low": "ocha", "w": "お茶"}
        track = [0.5] * int(length * 60)
        return {
            "who": who, "start": start, "end": start + length, "cues": [length / 2] * 2,
            "open": track, "wide": track, "stress": track, "chunks": [[word]],
        }  # fmt: skip

    return timeline.build(say)


def test_scenes_follow_each_other_and_the_hook_lands_in_three_seconds() -> None:
    plan = _plan()
    order = timeline.segments(plan)
    assert [k for k, _ in order] == ["hook", "freeze", "shock", "why", "fix", "answer", "reply",
                                     "swap", "turn", "next"]  # fmt: skip
    gaps = np.diff([t for _, t in order])
    assert (gaps > 0.5).all()
    assert plan["at"]["shock"] < 4
    lines = sorted(plan["lines"].values(), key=lambda x: x["start"])
    assert all(a["end"] <= b["start"] for a, b in pairwise(lines))
    assert plan["seconds"] > lines[-1]["end"]
    assert plan["at"]["reveal"] - plan["at"]["count"] == timeline.ANSWER_SECONDS


def test_people_never_freeze_unless_told_to() -> None:
    plan = _plan()
    beats = timeline.beats(plan)["other"]
    stare = (plan["at"]["freeze"], plan["lines"]["huh"]["start"])
    act = perform(beats, [], plan["seconds"], seed=8, waving=[], frozen=[stare])
    assert set(act[0]) == set(REST)
    tilt = np.array([p["tilt"] for p in act])
    assert np.abs(np.diff(tilt)).max() < 1.5  # không giật
    late = tilt[int((plan["at"]["fix"]) * RATE) :]
    assert min(np.ptp(late[i : i + RATE * 2]) for i in range(0, len(late) - RATE * 2, 30)) > 0.3
    assert min(p["eye"] for p in act) < 0.2  # có chớp mắt


def test_only_the_changed_word_is_hidden() -> None:
    assert differing("お茶を一つください。", "コーヒーを一つください。") == "お茶"


def test_every_lesson_in_the_bank_can_be_drawn() -> None:
    for lesson in bank.lessons():
        check_lesson(lesson)
    lesson = bank.lessons()[0]
    with pytest.raises(ValueError, match="phi thuyền"):
        check_lesson({**lesson, "things": ["phi thuyền", "tea", "cake"]})
    with pytest.raises(ValueError, match="không có nhân vật"):
        check_lesson({**lesson, "cast": {"you": "x", "other": "girl"}})


def test_music_stops_when_the_other_person_freezes() -> None:
    plan = _plan()
    bed = sound._bed(plan["at"], plan["seconds"], 4)
    a, b = (int(plan["at"][k] * sound.SR) for k in ("freeze", "why"))
    assert np.abs(bed[a + 2000 : b - 2000]).max() == 0
    mixed = sound.track(plan, [], 4)
    assert abs(len(mixed) / sound.SR - plan["seconds"]) < 0.01
    assert np.abs(mixed).max() <= 1


def test_props_draw_something() -> None:
    skia = pytest.importorskip("skia")
    for name in sorted({x for lesson in bank.lessons() for x in lesson["things"]}):
        surface = skia.Surface(300, 300)
        props.thing(surface.getCanvas(), name, (150, 150), 200)
        assert np.count_nonzero(surface.toarray()[..., 3]) > 2000, name


def _clip(out: Path, source: str) -> tuple[str, Path]:
    ffmpeg = mc.find_tool("ffmpeg")
    if ffmpeg is None:
        pytest.skip("chưa có ffmpeg")
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", source, "-t", "2", str(out)]
    subprocess.run(cmd, check=True, timeout=60)  # noqa: S603
    return ffmpeg, out


def test_self_check_catches_blank_and_frozen_pictures(tmp_path: Path) -> None:
    good = look.judge(*_clip(tmp_path / "a.mp4", "testsrc2=s=540x960:r=30"))
    assert good["errors"] == []
    blank = look.judge(*_clip(tmp_path / "b.mp4", "color=c=green:s=540x960:r=30"))
    assert any("trống" in e for e in blank["errors"])
    assert any("đứng im" in e for e in blank["errors"])


@pytest.mark.skipif(not cast.ready(), reason="tranh nhân vật là của người dùng, không có trong kho")
def test_original_art_moves_and_every_scene_draws() -> None:
    skia = pytest.importorskip("skia")
    plan, lesson = _plan(), bank.lessons()[0]

    class _Plain:
        gpu = False

    film = Film({"lesson": lesson, "plan": plan}, _Plain())
    seen = []
    for _name, start in timeline.segments(plan):
        surface = skia.Surface(1080, 1920)
        film.draw(surface.getCanvas(), start + 0.9)
        seen.append(surface.toarray()[::8, ::8, :3].astype(int))
        assert seen[-1].std() > 20
    assert all(np.abs(a - b).mean() > 5 for a, b in pairwise(seen))


def test_wide_shape_has_its_own_layout_for_every_scene() -> None:
    """Khung ngang không được mượn cảnh của khung dọc: tọa độ sẽ rơi ra ngoài màn hình."""
    own = {k for k, _ in timeline.segments(_plan())} - {"swap", "turn"}
    assert {f"_{k}" for k in own} | {"_practice", "_your_turn"} <= set(vars(Wide))
    assert (Wide.W, Wide.H) == (1920, 1080)
    assert Wide.MIDDLE + Wide.ROOM / 2 < Wide.W


def test_phrase_lesson_times_and_seats() -> None:
    topic = sayings.topics()[0]
    lesson = sayings.build("3 câu chào hỏi", topic["phrases"][:3], "kind_woman", topic["ask"])

    def say(_key: str, start: float, who: str, speed: float) -> dict[str, Any]:
        return {"who": who, "start": start, "end": start + 1.2 / speed}

    plan = phrases.build(say, lesson)
    assert [k for k, _ in timeline.segments(plan)] == ["hook", "p0", "p1", "p2", "ask"]
    lines = sorted(plan["lines"].values(), key=lambda x: x["start"])
    assert all(a["end"] < b["start"] for a, b in pairwise(lines))  # không ai nói đè ai
    assert plan["seconds"] - lines[-1]["end"] > 3  # đủ lâu để đọc câu hỏi và nghĩ
    check_lesson(lesson)
    with pytest.raises(ValueError, match="nhân vật"):
        check_lesson({**lesson, "cast": {"you": "ai-do", "other": "kind_woman"}})


def test_explaining_and_practising_have_their_own_time() -> None:
    topic = sayings.topics()[0]
    lesson = sayings.build("2 câu", topic["phrases"][:2], "kind_woman")
    lesson["practice"] = True
    lesson["phrases"][0]["why"] = {"form": "", "note": "x"}

    def say(_key: str, start: float, who: str, speed: float) -> dict[str, Any]:
        return {"who": who, "start": start, "end": start + 1.2 / speed}

    plan = phrases.build(say, lesson)
    assert [k for k, _ in timeline.segments(plan)] == ["hook", "p0", "p1", "full", "ask"]
    lines = plan["lines"]
    assert "why1" not in lines
    assert lines["slow0"]["end"] < lines["why0"]["start"] < lines["back0"]["start"]
    assert plan["at"]["full"] < lines["full0"]["start"] < lines["full1"]["start"]
