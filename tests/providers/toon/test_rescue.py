"""Cảnh quay lỗi không làm hỏng cả video (ADR-0054): dựng lại riêng, vẫn lỗi thì đơn giản đi."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("numpy")
pytest.importorskip("skia")

from providers.local_toon import produce


def _shots(count: int) -> list[dict[str, Any]]:
    return [
        {"kind": "action", "focus": [], "start": float(i), "end": i + 1.0, "scene": 0,
         "move": "hold", "frames": 30, "number": i + 1}
        for i in range(count)
    ]  # fmt: skip


def _job() -> dict[str, Any]:
    line = {"start": 0.0, "end": 3.0, "act": {"action": "hug"}}
    return {
        "scenes": [{"place": "p", "start": 0.0, "end": 9.0}], "places": [{"id": "p"}], "cards": [],
        "lines": [line], "characters": [], "style": "anime3d", "energy": 1, "width": 64,
        "height": 64, "fps": 30, "subtitles": False, "captions": {}, "language": "vi",
    }  # fmt: skip


def test_a_broken_shot_is_retried_alone_then_simplified(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path))
    asked: list[tuple[int, bool]] = []

    def spawn(job: dict[str, Any], shots: list[Any], _work: Path, _index: int) -> None:
        for shot, out in shots:
            asked.append((shot["number"], job["lines"][0]["act"] is not None))
            if shot["number"] == 2 and job["lines"][0]["act"] is not None:
                raise RuntimeError("hỏng")
            Path(out).write_bytes(b"x")

    monkeypatch.setattr(produce, "_spawn", spawn)
    files, changed = produce._render_all(_job(), _shots(4), tmp_path, "proc_1")
    assert changed == [2]
    assert all(f.is_file() for f in files)
    assert files[1].parent == tmp_path  # bản đã bỏ bớt không nằm trong kho đệm
    assert (2, False) in asked
    assert produce.progress("proc_1")["done"] == 4
    asked.clear()
    _files, changed = produce._render_all(_job(), _shots(4), tmp_path, "proc_1")
    assert {n for n, _ in asked} == {2}  # lần sau chỉ thử lại đúng cảnh hỏng
    assert changed == [2]
