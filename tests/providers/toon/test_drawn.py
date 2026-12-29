"""Nhân vật vẽ sẵn: chọn đúng người theo hồ sơ, và tách được bảng nhân vật (ADR-0056)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
skia = pytest.importorskip("skia")

from providers.local_toon import drawn, sheet  # noqa: E402
from providers.local_toon.acting import _FACE, _KEYS, Pose  # noqa: E402
from providers.local_toon.looks import LOOKS  # noqa: E402
from providers.local_toon.rig import Rig  # noqa: E402


def _person(name: str, age: str, gender: str, **look: str) -> dict[str, Any]:
    base = {"hair": "short", "hair_color": "black", "outfit": "shirt", "outfit_color": "red"}
    return {"name": name, "age": age, "gender": gender,
            "look": {**base, "accessory": "none", **look}}  # fmt: skip


def test_everyone_gets_a_fitting_and_different_face() -> None:
    people = [
        _person("Bà", "elder", "female"), _person("Ông", "elder", "male"),
        _person("Tí", "child", "male"), _person("Na", "child", "female"),
        _person("Minh", "adult", "male", accessory="glasses"),
        _person("Nam", "adult", "male", outfit="suit"),
        _person("Lan", "adult", "female", outfit="suit"),
    ]  # fmt: skip
    parts = drawn.assign(people)
    assert parts == {
        "Bà": "grandmother", "Ông": "grandfather", "Tí": "boy", "Na": "girl",
        "Minh": "glasses_man", "Nam": "office_man", "Lan": "office_woman",
    }  # fmt: skip


def test_the_users_choice_wins_and_others_avoid_it() -> None:
    people = [
        _person("A", "adult", "male", outfit="suit"),
        _person("B", "adult", "male", model="office_man"),
    ]
    parts = drawn.assign(people)
    assert parts["B"] == "office_man"
    assert parts["A"] != "office_man"


@pytest.fixture
def tables(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Tách một bảng giả (hình tròn màu da trên nền trắng) để không cần ảnh của người dùng."""
    monkeypatch.setattr(sheet.mc, "ai_dir", lambda: tmp_path)
    image = np.full((1024, 1536, 3), 255, np.uint8)
    for cut in sheet.SHEET:
        x0, y0, x1, y1 = cut.box
        centre = ((x0 + x1) // 2, (y0 + y1) // 2 + 10)
        size = ((x1 - x0) // 3, (y1 - y0) // 2 - 14)
        cv2.ellipse(image, centre, size, 0, 0, 360, (190, 215, 250), -1)
    source = tmp_path / "bang.png"
    source.write_bytes(cv2.imencode(".png", image)[1].tobytes())
    sheet.build(source)
    return tmp_path


def test_a_sheet_becomes_ten_moving_people(tables: Path) -> None:
    cast = json.loads((sheet.folder() / "cast.json").read_text(encoding="utf-8"))
    assert set(cast) == set(drawn.MODELS)
    assert drawn.ready()
    rigs = drawn.company([_person("Tí", "child", "male")], LOOKS["drawn"])
    assert isinstance(rigs["Tí"], drawn.Drawn)
    shots = []
    for mood, mouth in (("happy", 0.0), ("happy", 0.9), ("angry", 0.0), ("cry", 0.4)):
        surface = skia.Surface(500, 700)
        surface.getCanvas().translate(250, 690)
        face = dict(zip(_KEYS, _FACE[mood], strict=True))
        rigs["Tí"].draw(surface.getCanvas(), Pose(face=face, mouth=mouth, emotion=mood), 0)
        shots.append(surface.toarray().tobytes())
    assert len(set(shots)) == len(shots)  # nét mặt và miệng thật sự đổi


def test_without_a_sheet_the_video_still_has_people(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sheet.mc, "ai_dir", lambda: tmp_path)
    rigs = drawn.company([_person("Tí", "child", "male")], LOOKS["drawn"])
    assert type(rigs["Tí"]) is Rig


def test_a_wrong_picture_is_refused(tmp_path: Path) -> None:
    small = tmp_path / "nho.png"
    small.write_bytes(cv2.imencode(".png", np.zeros((10, 10, 3), np.uint8))[1].tobytes())
    with pytest.raises(ValueError, match="1536"):
        sheet.build(small)
