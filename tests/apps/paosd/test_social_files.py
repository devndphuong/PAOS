"""Tự thấy tệp client của Google nhưng không để lộ khóa và không đọc tệp khác (ADR-0073)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from apps.paosd import social_files


def _client(folder: Path, name: str, at: int, kind: str = "installed") -> None:
    data = {kind: {"client_id": f"id-{name}", "client_secret": "KHOA-BI-MAT", "project_id": name}}
    path = folder / f"client_secret_{name}.json"
    path.write_text(json.dumps(data), "utf-8")
    os.utime(path, (at, at))


def test_newest_first_and_the_secret_stays_inside(tmp_path: Path) -> None:
    _client(tmp_path, "cu", 1000)
    _client(tmp_path, "moi", 2000)
    _client(tmp_path, "web", 3000, kind="web")  # sai loại
    (tmp_path / "client_secret_hong.json").write_text("{", "utf-8")
    rows = social_files.found([tmp_path, tmp_path / "khong-co"])
    assert [r["project"] for r in rows] == ["moi", "cu"]
    assert "KHOA-BI-MAT" not in json.dumps(rows)
    chosen = social_files.take([tmp_path], "client_secret_moi.json")
    assert chosen is not None
    assert "KHOA-BI-MAT" in chosen.values()


def test_only_files_from_the_list_can_be_taken(tmp_path: Path) -> None:
    folder = tmp_path / "tai-ve"
    folder.mkdir()
    _client(tmp_path, "ngoai", 1000)
    assert social_files.take([folder], "../client_secret_ngoai.json") is None
    assert social_files.take([folder], str(tmp_path / "client_secret_ngoai.json")) is None


def test_looks_beside_the_data_folder(tmp_path: Path) -> None:
    assert tmp_path.resolve() in social_files.places(tmp_path / "PAOS" / "DB")
