"""Diễn hoạt hình (ADR-0051): khẩu hình theo tiếng, người nghe có phản ứng, hình không trôi lệch."""

from __future__ import annotations

import itertools
from typing import Any

import pytest

np = pytest.importorskip("numpy")

from providers.local_toon import lipsync  # noqa: E402
from providers.local_toon.acting import Actor  # noqa: E402

_RATE = 8000


def _speech() -> Any:
    """0,5 giây tiếng, 0,5 giây lặng, 0,5 giây tiếng."""
    t = np.arange(_RATE // 2) / _RATE
    tone = 0.5 * np.sin(2 * np.pi * 180 * t)
    return np.concatenate([tone, np.zeros(_RATE // 2), tone])


def test_the_mouth_opens_with_sound_and_closes_in_silence() -> None:
    level = lipsync.envelope(_speech(), _RATE)
    opening, _ = lipsync.mouth(level, lipsync.words_on_voice("a a", level, 0, 1.5))
    assert lipsync.at(opening, 0.3) > 0.6
    assert lipsync.at(opening, 0.75) < 0.05
    assert lipsync.at(opening, 1.3) > 0.6
    assert lipsync.at(opening, 9.0) == 0.0


def test_words_wait_for_the_voice_instead_of_the_clock() -> None:
    level = lipsync.envelope(_speech(), _RATE)
    first, second = lipsync.words_on_voice("xin chào", level, 0, 1.5)
    assert first["start"] == 0
    assert 0.35 < first["end"] < 1.05
    assert second["end"] == pytest.approx(1.5, abs=0.05)


def test_mouth_shape_follows_the_vowel_and_lips_close_on_m() -> None:
    assert lipsync.vowel("đi") > 0.9
    assert lipsync.vowel("cũ") < -0.9
    assert lipsync.vowel("quá") == lipsync.vowel("a")
    level = np.ones(60)
    opening, _ = lipsync.mouth(level, [{"w": "mẹ", "start": 0.5, "end": 0.9}])
    assert lipsync.at(opening, 0.52) < 0.35 < lipsync.at(opening, 0.7)


def test_subtitles_never_leave_one_or_two_words_behind() -> None:
    for count in range(1, 40):
        words = [{"w": f"t{i}", "start": i, "end": i + 1} for i in range(count)]
        parts = lipsync.phrases(words)
        assert [w for p in parts for w in p] == words
        assert all(len(p) <= 9 for p in parts)
        assert count < 3 or min(len(p) for p in parts) >= 3


def _line(n: int, who: str, to: str, start: float, **more: Any) -> dict[str, Any]:
    track = [0.8] * 240
    return {
        "n": n, "speaker": who, "to": to, "start": start, "end": start + 3, "emotion": "neutral",
        "listener": "neutral", "action": "talk", "open": track, "wide": track, "stress": track,
        **more,
    }  # fmt: skip


def test_the_listener_reacts_later_than_the_speaker_and_keeps_quiet() -> None:
    lines = [_line(1, "Lan", "Minh", 1.0, emotion="sad", listener="surprised")]
    lan = Actor("Lan", -200, 1, "warm", 1.0, {"Minh": 200})
    minh = Actor("Minh", 200, -1, "warm", 1.0, {"Lan": -200})
    lan.prepare(lines)
    minh.prepare(lines)
    assert lan.pose(1.4).emotion == "sad"
    assert minh.pose(1.4).emotion == "neutral"
    assert minh.pose(3.5).emotion == "surprised"
    assert lan.pose(2.0).mouth > 0.5
    assert minh.pose(2.0).mouth == 0
    assert minh.pose(2.0).turn < 0 < lan.pose(2.0).turn  # nhìn nhau
    assert minh.pose(2.0) == minh.pose(2.0)  # dựng lại ra y hệt


def test_nobody_freezes_while_waiting() -> None:
    minh = Actor("Minh", 200, -1, "calm", 0.7, {"Lan": -200})
    minh.prepare([_line(1, "Lan", "Minh", 0.0)])
    seen = {(round(p.sway, 2), round(p.nod, 2)) for p in (minh.pose(i / 4) for i in range(12))}
    assert len(seen) == 12


def test_cuts_land_on_frames_and_fill_the_video() -> None:
    pytest.importorskip("skia")
    from providers.local_toon.produce import FPS, snap  # noqa: PLC0415

    cuts = [0.0, 1.517, 1.52, 4.049]
    shots = [{"start": a, "end": b} for a, b in zip(cuts, [*cuts[1:], 7.0], strict=True)]
    done = snap(shots, 7.0)
    assert sum(s["frames"] for s in done) == 7 * FPS
    assert all(a["end"] == b["start"] for a, b in itertools.pairwise(done))


@pytest.mark.parametrize("style", ["vector", "anime", "chibi", "comic", "watercolor", "cinematic"])
def test_every_style_draws_the_people_in_frame(style: str) -> None:
    skia = pytest.importorskip("skia")
    from providers.local_toon.stage import Stage  # noqa: PLC0415

    look = {"hair": "long", "hair_color": "brown", "outfit": "dress", "outfit_color": "red",
            "accessory": "none"}  # fmt: skip
    cast = [
        {"name": n, "gender": g, "age": a, "manner": "warm", "look": look}
        for n, g, a in (("Lan", "female", "adult"), ("Bi", "male", "child"))
    ]
    line = _line(1, "Lan", "Bi", 0.0, emotion="cry", action="wave")
    line["chunks"] = [[{"w": "Chào", "start": 0.0, "end": 3.0}]]
    job = {
        "width": 320, "height": 180, "style": style, "energy": 1.0, "characters": cast,
        "places": [{"id": "p1"}], "lines": [line],
        "scenes": [{"place": "p1", "start": 0.0, "end": 4.0, "people": ["Lan", "Bi"]}],
    }  # fmt: skip
    surface = skia.Surface(320, 180)
    stage = Stage(job, surface.getCanvas())
    shot = {
        "kind": "wide",
        "focus": ["Lan", "Bi"],
        "move": "hold",
        "scene": 0,
        "start": 0.0,
        "end": 4.0,
    }
    stage.draw(shot, 1.0)
    one = surface.toarray().copy()
    stage.draw(shot, 1.2)
    assert one.std() > 10
    assert (one != surface.toarray()).any()
