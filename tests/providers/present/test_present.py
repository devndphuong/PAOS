"""Cảnh độc lập, chỉ dựng lại cảnh đã đổi hoặc hỏng, và mọi cách bày đều vẽ được (ADR-0071)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from providers import clips
from providers import media_common as mc
from providers.local_present import produce
from providers.local_present.palettes import PALETTES
from providers.local_studio import audio

_KINDS = ["hook", "versus", "false", "true", "count", "reveal", "step", "story", "cta"]


def _payload(root: Path, kinds: list[str]) -> dict[str, Any]:
    ids = ["hook", *(f"p{n}" for n in range(1, len(kinds) - 1)), "cta"]
    voices = {}
    for n, key in enumerate(ids):
        path = root / f"{key}.wav"
        tone = 0.3 * np.sin(np.arange(int((1.2 + 0.1 * n) * audio.SR)) / 30)
        audio.write_wav(path, tone)
        voices[key] = {"path": str(path), "text": f"Câu số {n} đây", "cues": []}
    return {
        "scenes": [
            {"id": i, "kind": k, "tag": "MẸO", "key": f"Chữ {i}"}
            for i, k in zip(ids, kinds, strict=True)
        ],
        "voices": voices, "pictures": {}, "aspects": ["9:16"],
        "look": {"palette": "sky", "host": "", "music": "cute", "seed": 1},
    }  # fmt: skip


def _ffmpeg() -> str:
    found = mc.find_tool("ffmpeg")
    if found is None:
        pytest.skip("chưa có ffmpeg")
    return found


def _keys(payload: dict[str, Any]) -> list[str]:
    scenes, _ = produce.timeline(_ffmpeg(), payload)
    return [
        clips.Clip("m:C", {"scene": produce._own(s), "look": {}}, (1, 1), 0, 1).key for s in scenes
    ]


def test_changing_one_scene_leaves_the_others_untouched(tmp_path: Path) -> None:
    payload = _payload(tmp_path, ["hook", "false", "true", "step", "cta"])
    before = _keys(payload)
    changed = copy.deepcopy(payload)
    changed["scenes"][2]["key"] = "Chữ khác"
    changed["voices"]["p2"] = {**changed["voices"]["p2"], "path": str(tmp_path / "cta.wav")}
    after = _keys(changed)  # cảnh p2 dài hơn nhưng các cảnh sau không phải dựng lại
    assert [a == b for a, b in zip(before, after, strict=True)] == [True, True, False, True, True]


def test_summary_only_lists_things_worth_remembering(tmp_path: Path) -> None:
    good, _ = produce.timeline(_ffmpeg(), _payload(tmp_path, ["hook", "step", "true", "cta"]))
    assert good[-1]["keys"] == ["Chữ p1", "Chữ p2"]
    mixed, _ = produce.timeline(_ffmpeg(), _payload(tmp_path, ["hook", "false", "true", "cta"]))
    assert mixed[-1]["keys"] == []  # không đánh dấu đúng cho điều sai


def test_bad_orders_are_named() -> None:
    look = {"palette": "sky"}
    with pytest.raises(ValueError, match="cách bày cảnh bay"):
        produce.check({"scenes": [{"id": "hook", "kind": "bay"}], "look": look})
    with pytest.raises(ValueError, match="bảng màu"):
        produce.check({"scenes": [{"id": "hook", "kind": "hook"}], "look": {"palette": "x"}})
    with pytest.raises(ValueError, match="hook"):
        produce.check({"scenes": [{"id": "p1", "kind": "step"}], "look": look})


@pytest.mark.parametrize("size", [(540, 960), (960, 540)])
def test_every_kind_fills_the_frame_and_moves(tmp_path: Path, size: tuple[int, int]) -> None:
    skia = pytest.importorskip("skia")
    from types import SimpleNamespace  # noqa: PLC0415

    from providers.local_present.stage import Stage  # noqa: PLC0415

    scenes, _ = produce.timeline(_ffmpeg(), _payload(tmp_path, _KINDS))
    full = (size[0] * 2, size[1] * 2)
    fake = SimpleNamespace(out=np.zeros((full[1], full[0], 4), np.uint8), gpu=False)
    for scene, palette in zip(scenes, [*PALETTES, *PALETTES], strict=False):
        stage = Stage({"scene": produce._own(scene), "look": {"palette": palette}}, fake)
        shots = []
        for t in (0.0, 0.1, scene["seconds"] / 2, scene["seconds"] - 0.05):
            surface = skia.Surface(*size)
            canvas = surface.getCanvas()
            canvas.scale(0.5, 0.5)
            stage.draw(canvas, t)
            shots.append(surface.toarray()[..., :3].astype(np.float32).mean(2))
        for shot in shots:
            rough = np.abs(np.diff(shot, axis=0)).mean() + np.abs(np.diff(shot, axis=1)).mean()
            assert rough > 2, scene["kind"]  # không khung nào gần trống, kể cả khung đầu
        assert np.abs(shots[0] - shots[1]).mean() > 0.3, scene["kind"]


def test_only_missing_or_faulty_clips_are_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path))
    made: list[str] = []

    def _fake(batch: list[clips.Clip], _work: Path, _index: int) -> None:
        for clip in batch:
            clip.path.write_bytes(b"x")
            made.append(clip.job["name"])

    monkeypatch.setattr(clips, "_spawn", _fake)
    parts = [clips.Clip("m:C", {"name": n}, (2, 2), 0, 30) for n in "abcd"]

    def _render() -> int:
        return clips.render(parts, tmp_path, lambda *_a: None)

    assert _render() == 4
    assert _render() == 0
    [bad] = clips.at(parts, [2.5])
    assert bad.job["name"] == "c"
    bad.forget()
    made.clear()
    assert _render() == 1
    assert made == ["c"]


def test_a_fault_is_repaired_once_then_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from providers.local_lesson import look  # noqa: PLC0415
    from providers.local_studio import qc  # noqa: PLC0415

    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path))
    faults = [[1.5], []]
    monkeypatch.setattr(clips, "join", lambda *_a: None)
    monkeypatch.setattr(qc, "check", lambda *_a, **_k: {"errors": []})
    monkeypatch.setattr(
        look,
        "judge",
        lambda *_a: {"errors": ["trống"] if faults[0] else [], "moments": faults.pop(0)},
    )
    rendered: list[int] = []

    def _spawn(batch: list[clips.Clip], *_a: Any) -> None:
        rendered.append(len(batch))
        for clip in batch:
            clip.path.write_bytes(b"x")

    monkeypatch.setattr(clips, "_spawn", _spawn)
    parts = [clips.Clip("m:C", {"n": n}, (2, 2), 0, 30) for n in range(3)]
    args = ("f", parts, tmp_path / "a.wav", tmp_path / "o.mp4", tmp_path, lambda *_a: None)
    assert clips.finish(*args)["made"] == 4  # ba đoạn đầu, rồi đúng một đoạn hỏng
    assert sum(rendered) == 4
    faults[:] = [[0.5], [0.5]]
    with pytest.raises(RuntimeError, match="trống"):
        clips.finish(*args)
