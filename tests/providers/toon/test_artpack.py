"""Mang tranh nhân vật sang máy khác (ADR-0081)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from providers import fonts
from providers.local_toon import artpack


@pytest.fixture
def old(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Máy cũ có đủ tranh; trả về gói đã đóng, rồi chuyển sang máy mới trống trơn."""
    for name in ("puppet/sheet.png", "drawn/boy.png", "drawn/cast.json", "drawn/ghi-chu.txt"):
        path = tmp_path / "cu" / "avatars" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
    monkeypatch.setenv("PAOS_AI_DIR", str(tmp_path / "cu"))
    out = tmp_path / "Downloads" / f"{artpack.NAME}.zip"
    assert artpack.pack(out) == 3
    monkeypatch.setenv("PAOS_AI_DIR", str(tmp_path / "moi"))
    return out


def _got(tmp_path: Path) -> set[str]:
    home = tmp_path / "moi" / "avatars"
    return {p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file()}


def test_the_cast_arrives_as_a_zip_or_as_a_folder(old: Path, tmp_path: Path) -> None:
    wanted = {"puppet/sheet.png", "drawn/boy.png", "drawn/cast.json"}
    assert artpack.add(old) == 3
    assert _got(tmp_path) == wanted
    for p in (tmp_path / "moi").rglob("*.png"):
        p.unlink()
    with zipfile.ZipFile(old) as bundle:  # Safari tự giải nén tệp vừa tải
        bundle.extractall(old.parent)
    assert artpack.add(old.parent / artpack.NAME) == 3
    assert _got(tmp_path) == wanted


def test_the_newest_bundle_is_found_and_odd_files_are_ignored(old: Path, tmp_path: Path) -> None:
    assert artpack.find([tmp_path / "khong-co", old.parent]) == old
    bad = tmp_path / "xau.zip"
    with zipfile.ZipFile(bad, "w") as bundle:
        bundle.writestr("../../puppet/../evil.png", b"x")
        bundle.writestr("doc/readme.txt", b"x")
    with pytest.raises(ValueError, match="Không thấy tranh"):
        artpack.add(bad)
    assert _got(tmp_path) == set()


def test_every_windows_font_has_a_mac_twin() -> None:
    root = Path(fonts.__file__).parent
    used = {n for n in fonts._MAC if any(n in p.read_text("utf-8") for p in root.rglob("*.py"))}
    assert used == set(fonts._MAC)
    assert fonts.family("Yu Gothic UI", "darwin") == "Hiragino Sans"
    assert fonts.family("Yu Gothic UI", "win32") == "Yu Gothic UI"
