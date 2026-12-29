"""Vật được nói tới đứng đúng chỗ, và một tệp đang bị đọc không làm hỏng video (ADR-0059)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

skia = pytest.importorskip("skia")

from providers.local_toon import produce, things2d  # noqa: E402
from providers.local_toon.showing import Showing  # noqa: E402

_SPOTS = {"Lan": -200.0, "Minh": 200.0}


def _thing(key: str, place: str, holder: str) -> dict[str, Any]:
    return {"key": key, "place": place, "holder": holder}


def _line(start: float, thing: dict[str, Any] | None) -> dict[str, Any]:
    return {"start": start, "end": start + 2, "speaker": "Lan", "thing": thing}


def test_near_is_in_the_hand_and_far_stands_beyond_everyone() -> None:
    book, desk = _thing("book", "near", "Lan"), _thing("teacher_desk", "far", "")
    show = Showing([_line(1, book), _line(4, desk), _line(7, None)])
    assert show.at(1.5) is not None
    assert show.at(8.0) is None
    assert not show.on_floor(book)
    assert show.on_floor(desk)
    assert show.spot(desk, "Lan", _SPOTS) > 400
    assert show.floor(_SPOTS, 4, 6) is not None
    assert show.floor(_SPOTS, 1, 3) is None


@pytest.mark.parametrize("size", [(1920, 1080), (1080, 1920), (1080, 1080)])
def test_the_name_stays_inside_the_frame(size: tuple[int, int]) -> None:
    surface = skia.Surface(*size)
    c = surface.getCanvas()
    c.clear(0xFF808080)
    thing = {**_thing("dictionary_ja", "near", "Lan"), "word": "日本語の辞書", "language": "ja",
             "meaning": "từ điển tiếng Nhật"}  # fmt: skip
    show = Showing([])
    shot = {"thing": thing, "start": 0.0, "end": 3.0}
    show.close_up(c, shot, 1.0, size, (0xFFFFDDC4, 0xFF4A80C4))
    edge = surface.toarray()[:, :4, :3]
    assert 60 < edge.min() <= edge.max() < 235  # mép trái chỉ có nền, nhãn không bị cắt


def test_every_picture_can_be_drawn() -> None:
    blank = things2d.picture("khong-co")
    for key in things2d.KEYS:
        assert things2d.picture(key) != blank, key


def test_a_progress_file_being_read_does_not_break_the_video(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(produce, "_cache", lambda: tmp_path)

    def busy(_self: Path, _target: Path) -> None:
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(Path, "replace", busy)
    produce._note("proc_x", done=1, total=2)


def test_the_bubble_stays_off_every_face() -> None:
    for heads in ([500.0, 960.0, 1500.0], [600.0, 1300.0], [960.0], []):
        x = Showing.clear_spot(heads, 1920, 140)
        assert all(abs(x - head) > 200 for head in heads)
        assert 160 <= x <= 1760
