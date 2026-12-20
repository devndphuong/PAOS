"""Mặc thử đồ (ADR-0047): rào tuổi, loại hỗ trợ, cache — không nạp model thật."""

from __future__ import annotations

from pathlib import Path

import pytest

from providers.local_studio import classify
from providers.local_tryon import adapter
from sdk.provider import ProviderError


@pytest.fixture
def garment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(classify, "is_worn", lambda _p: False)
    photo = tmp_path / "ao.jpg"
    photo.write_bytes(b"ao")
    return photo


@pytest.mark.parametrize("verdict", [True, None])
def test_never_dresses_a_photo_that_may_show_a_minor(
    garment: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, verdict: bool | None
) -> None:
    monkeypatch.setattr(classify, "looks_underage", lambda _p: verdict)
    person = tmp_path / "nguoi.jpg"
    person.write_bytes(b"nguoi")
    with pytest.raises(ProviderError, match="dưới 18"):
        adapter.plan({"garment": str(garment), "person": str(person), "category": "ao"})


def test_ai_model_is_drawn_once_and_the_result_is_cached(garment: Path) -> None:
    ask = {"garment": str(garment), "model": "female", "category": "vay", "seed": 3}
    tasks, person, dressed = adapter.plan(ask)
    assert [t["kind"] for t in tasks] == ["person", "tryon"]
    assert "25 year old" in tasks[0]["prompt"]  # người mẫu vẽ sẵn luôn là người lớn
    assert tasks[1]["category"] == "one-pieces" and tasks[1]["garment_type"] == "flat-lay"
    person.write_bytes(b"p")
    dressed.write_bytes(b"d")
    assert adapter.plan(ask)[0] == []


def test_shoes_and_bags_cannot_be_worn(garment: Path) -> None:
    with pytest.raises(ProviderError, match="áo, quần và váy"):
        adapter.plan({"garment": str(garment), "category": "giay"})
