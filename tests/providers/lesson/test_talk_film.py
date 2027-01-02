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
