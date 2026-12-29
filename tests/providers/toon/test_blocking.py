"""Hành động toàn thân (ADR-0054): đi đúng chỗ, đồ đổi chủ, chân chạm đất, mọi món vẽ được."""

from __future__ import annotations

import itertools
from typing import Any

import pytest

np = pytest.importorskip("numpy")

from agents.dialogue.actions import ACTS, PROPS  # noqa: E402
from providers.local_toon import foley, props3d  # noqa: E402
from providers.local_toon.blocking import Blocking  # noqa: E402

_HOME = {"A": -0.4, "B": 0.4}


def _plan(*acts: tuple[str, str, float], **more: Any) -> Blocking:
    lines = [
        {"act": {"character": who, "action": kind, "target": "B" if who == "A" else "A",
                 "prop": "book", "start": start, "duration": ACTS[kind].seconds, **more}}
        for who, kind, start in acts
    ]  # fmt: skip
    return Blocking(_HOME, lines, 0.8)


def test_people_enter_and_leave_the_stage() -> None:
    plan = _plan(("A", "walk_in", 1.0), ("A", "run_away", 6.0))
    assert not plan.state("A", 0.5).present
    assert plan.state("A", 0.5).x < -1.5
    assert plan.state("A", 4.0).x == pytest.approx(-0.4)
    assert plan.state("A", 2.0).gait > 0.8
    assert plan.state("A", 4.0).gait == 0
    assert not plan.state("A", 9.0).present
    assert plan.state("B", 9.0).present


def test_nobody_jumps_between_two_frames() -> None:
    kinds = [
        ("A", k, 1.0 + 4 * i) for i, k in enumerate(ACTS) if k not in ("walk_away", "run_away")
    ]
    plan = _plan(*kinds[1:])
    for name in _HOME:
        xs = [plan.state(name, t).x for t in np.arange(0.0, 90.0, 1 / 30)]
        assert max(abs(a - b) for a, b in itertools.pairwise(xs)) < 0.16


def test_someone_already_talking_cannot_enter_again() -> None:
    act = {
        "character": "A",
        "action": "walk_in",
        "target": "",
        "prop": "",
        "start": 5.0,
        "duration": 2,
    }
    plan = Blocking(
        _HOME, [{"speaker": "A", "start": 1.0}, {"speaker": "A", "start": 7, "act": act}], 0.8
    )
    assert plan.state("A", 1.0).present
    assert plan.state("A", 5.5).x == pytest.approx(-0.4)


def test_a_gift_changes_hands_once() -> None:
    plan = _plan(("A", "give", 1.0))
    for t in np.arange(0.9, 5.0, 0.05):
        holding = [n for n in _HOME if plan.state(n, float(t)).prop]
        assert len(holding) <= 1
    assert plan.state("A", 1.4).prop == "book"
    assert plan.state("B", 4.0).prop == "book"


def test_postures_last_until_the_next_one() -> None:
    plan = _plan(("A", "sit", 1.0), ("A", "stand", 5.0))
    assert plan.state("A", 4.0).sit == 1.0
    assert plan.state("A", 8.0).sit == 0.0
    assert [x["kind"] for x in plan.sets] == ["chair"]


def test_hugging_ends_with_people_apart() -> None:
    plan = _plan(("A", "hug", 1.0))
    middle, after = plan.state("A", 2.6), plan.state("A", 6.0)
    assert abs(middle.x - 0.4) < 0.35
    assert middle.reach["kind"] == plan.state("B", 2.6).reach["kind"] == "hug"
    assert abs(after.x - 0.4) > 0.6


def test_everything_in_the_library_can_be_drawn() -> None:
    for name in (*PROPS, "chair", "bed", "door", "frame", "cane", "glasses"):
        shape = props3d.vertices(name)
        assert shape.shape[1] == 9
        assert np.isfinite(shape).all()


def test_actions_make_sounds_inside_the_track() -> None:
    lines = [
        {"n": i, "act": {"action": k, "start": 1.0 + 3 * i, "duration": a.seconds}}
        for i, (k, a) in enumerate(ACTS.items())
    ]
    assert len(foley.cues(lines)) > len(ACTS)
    sound = foley.track(lines, 44100 * 20)
    assert len(sound) == 44100 * 20
    assert 0 < np.abs(sound).max() < 1
