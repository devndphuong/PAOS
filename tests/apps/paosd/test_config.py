"""Cấu hình nơi lưu dữ liệu (ADR-0038): thứ tự ưu tiên, kiểm tra hợp lệ, endpoint."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from apps.paosd import config


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "cfg" / "config.json"
    monkeypatch.setenv("PAOS_CONFIG", str(path))
    for env, _d, _r in config.KEYS.values():
        monkeypatch.delenv(env, raising=False)
    return path


def test_default_then_file_then_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert config.resolve().sources["data_dir"] == "default"
    target = tmp_path / "DB"
    config.write_file({"data_dir": str(target), "port": 9001})
    cfg = config.resolve()
    assert cfg.data_dir == target
    assert cfg.db_path == target / ".paos" / "state.db"
    assert (cfg.port, cfg.sources["data_dir"]) == (9001, "file")
    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path / "ENV"))
    assert config.resolve().data_dir == tmp_path / "ENV"  # env thắng file
    assert config.resolve().sources["data_dir"] == "env"


@pytest.mark.parametrize(
    ("values", "msg"),
    [
        ({"data_dir": "tuong/doi"}, "tuyệt đối"),
        ({"port": 80}, "Cổng"),
        ({"khong_co": 1}, "Khóa không hợp lệ"),
    ],
)
def test_write_file_rejects_bad_values(values: dict[str, Any], msg: str) -> None:
    with pytest.raises(ValueError, match=msg):
        config.write_file(values)


def test_empty_value_resets_to_default(tmp_path: Path) -> None:
    config.write_file({"data_dir": str(tmp_path / "A")})
    config.write_file({"data_dir": ""})
    assert config.resolve().sources["data_dir"] == "default"
