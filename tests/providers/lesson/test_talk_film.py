"""Hội thoại dựng như phim: nhịp, cỡ cảnh, và không đoạn nào đứng hình (ADR-0080)."""

from __future__ import annotations

from itertools import pairwise
from typing import Any

import numpy as np
import pytest
import skia

from agents.lesson import talk as script
from providers.local_lesson import cast, look
from providers.local_lesson import talk as film
from providers.local_toon import transcript

_MOVING = 6  # số khung nhỏ mỗi giây khi đo chuyển động


def _lesson(turns: int = 6, recap: int = 2) -> dict[str, Any]:
    rows = [
        {"speaker": ("Minh", "Lan")[n % 2], "text": "元気です。", "vi": "Khỏe.", "en": "Fine."}
        for n in range(turns)
    ]
    lesson = script.build("Hỏi thăm", rows, recap=rows[:recap], english=True)
    lesson["told"] = [f"t{n}" for n in range(turns)] + [f"r{n}" for n in range(recap)]
    return {**lesson, "places": {}}


def _say(_key: str, start: float, who: str, _speed: float) -> dict[str, Any]:
    return {"who": who, "start": start, "end": start + 1.4, "open": [0.2] * 60, "wide": [0.5] * 60,
            "stress": [0.1] * 60, "words": [],
            "sentences": ["元気です。"], "cues": [1.4], "subtitle": "元気です。",
            "original": "元気です。"}  # fmt: skip


def test_each_turn_is_said_once_by_its_own_speaker() -> None:
    lesson = _lesson()
    plan = film.build(_say, lesson)
    lines = [plan["lines"][f"t{n}"] for n in range(6)]
    assert [x["who"] for x in lines] == ["c0", "c1"] * 3
    assert all(b["start"] > a["end"] for a, b in pairwise(lines))
    assert sum(k[0] == "t" for k in plan["lines"]) == 6
    shots = film.shots(lesson, plan)
    assert shots[0] == "wide"
    assert "close" in shots


def test_a_film_without_a_spoken_title_still_opens_and_ends() -> None:
    plan = film.build(_say, _lesson(recap=0))
    assert "say" not in plan["lines"]
    assert 1.0 < plan["at"]["t0"] < 2.5
    assert plan["seconds"] > plan["lines"]["t5"]["end"]


@pytest.mark.skipif(not cast.ready(), reason="cần bảng nhân vật trên máy")
@pytest.mark.parametrize(("shape", "rows"), [(film.Talk, 2), (film.Wide, 2), (film.Talk, 4)])
def test_the_recap_never_freezes(shape: type[film.Talk], rows: int) -> None:
    lesson = _lesson(recap=rows)
    plan = film.build(_say, lesson)

    class Surface:
        gpu = False

    movie = shape({"lesson": lesson, "plan": plan}, Surface())
    k = look._H / max(movie.W, movie.H)
    small = skia.Surface(int(movie.W * k), int(movie.H * k))
    start = plan["at"]["recap"] + 0.5
    seen = []
    for n in range(8):
        canvas = small.getCanvas()
        canvas.save()
        canvas.scale(k, k)
        movie.draw(canvas, start + n / _MOVING)
        canvas.restore()
        seen.append(small.makeImageSnapshot().toarray()[..., :3].mean(2))
    motion = [float(np.abs(b - a).mean()) for a, b in pairwise(seen)]
    assert float(np.median(motion)) > look.STILL


@pytest.mark.parametrize(
    ("panel", "whole"), [(film.Panel, (1080, 1920)), (film.SidePanel, (1920, 1080))]
)
def test_the_picture_half_fills_its_place_beside_the_script(
    panel: type[film.Panel], whole: tuple[int, int]
) -> None:
    wide, tall = transcript.windows(*whole)[0]
    assert abs(panel.W * panel.SCALE - wide) < 1
    assert abs(panel.H * panel.SCALE - tall) < 1


def test_the_script_board_shows_every_line_with_both_meanings() -> None:
    line = {"start": 0.0, "end": 1.4, "chunks": [[{"w": "元気です。", "start": 0.0, "end": 1.0}]]}
    how = {"english": True, "size": "medium"}
    ja = transcript.Transcript(
        {"captions": how, "language": "ja"},
        [{**line, "original": "Khỏe.", "english": "Fine."},
         {**line, "original": "", "english": ""}],
        1080, 1268,
    )  # fmt: skip
    assert [(b["meaning"], b["native"]) for b in ja.blocks] == [(["Khỏe.", "Fine."], 1), ([], 0)]
    vi = transcript.Transcript(
        {"captions": how, "language": "vi"},
        [{**line, "original": "x", "english": "Hi."}],
        1080,
        1268,
    )
    assert (vi.blocks[0]["meaning"], vi.blocks[0]["native"]) == (["Hi."], 0)


@pytest.mark.skipif(not cast.ready(), reason="cần bảng nhân vật trên máy")
def test_no_subtitles_means_no_words_on_the_picture() -> None:
    lesson = {**_lesson(recap=0), "bare": True}

    class Surface:
        gpu = False

    movie = film.Talk({"lesson": lesson, "plan": film.build(_say, lesson)}, Surface())
    movie.card = lambda *_a, **_k: pytest.fail("vẫn vẽ thẻ chữ")  # type: ignore[method-assign]
    movie.draw(skia.Surface(1080, 1920).getCanvas(), movie.lines["t2"]["start"] + 0.5)
