"""Kho ảnh/clip và chọn mục tiêu tắt toàn bộ (ADR-0040)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from apps.paosd import killswitch
from apps.paosd.killswitch import Proc
from apps.paosd.media_store import MediaError, MediaStore
from apps.paosd.trash import Trash


async def _chunks(data: bytes) -> AsyncIterator[bytes]:
    yield data


async def test_save_list_resolve_delete(tmp_path: Path) -> None:
    store = MediaStore(tmp_path)
    first = await store.save("sản phẩm.jpg", _chunks(b"a"))
    second = await store.save("sản phẩm.jpg", _chunks(b"bb"))
    clip = await store.save("../../nguoi.MP4", _chunks(b"c"))
    assert second["name"] == "sản phẩm (2).jpg"  # không ghi đè
    assert clip["kind"] == "clip"
    assert Path(clip["path"]).parent == store.root  # không thoát khỏi kho
    assert {m["name"] for m in store.list()} == {first["name"], second["name"], clip["name"]}
    spec = store.resolve_spec({"text": "x", "media": [first["name"]]})
    assert spec["media"] == [first["path"]]
    await Trash(None, tmp_path).put("media", "ảnh", [store.path_of(first["name"])])
    with pytest.raises(MediaError):
        store.path_of(first["name"])


@pytest.mark.parametrize("bad", [["C:/Windows/win.ini"], ["../x.jpg"], ["khong-co.jpg"], "a.jpg"])
async def test_resolve_spec_rejects_paths_outside_library(tmp_path: Path, bad: object) -> None:
    with pytest.raises(MediaError):
        MediaStore(tmp_path).resolve_spec({"media": bad})


async def test_save_rejects_wrong_type_and_empty(tmp_path: Path) -> None:
    store = MediaStore(tmp_path)
    with pytest.raises(MediaError):
        await store.save("virus.exe", _chunks(b"x"))
    with pytest.raises(MediaError):
        await store.save("rong.png", _chunks(b""))
    assert store.list() == []
    assert not list(store.root.glob("*.part"))


def test_select_targets_picks_every_paosd_children_and_ollama() -> None:
    procs = [
        Proc(10, 1, "python.exe", "python.exe -m apps.paosd"),
        Proc(11, 1, "python.exe", r'python.exe "C:\Py\Scripts\paosd.exe"'),
        Proc(12, 10, "ffmpeg.exe", "ffmpeg -i x"),
        Proc(13, 10, "python.exe", "python -m apps.paosctl killall"),  # chính mình
        Proc(14, 1, "ollama.exe", "ollama.exe serve"),
        Proc(15, 1, "python.exe", "python -m apps.paosctl app"),
        Proc(16, 1, "powershell.exe", "powershell -c 'find -m apps.paosd'"),
        Proc(17, 1, "python.exe", "python -m apps.paosd_helper"),
    ]
    assert {p.pid for p in killswitch.select_targets(procs, 13)} == {10, 11, 12, 14}
    assert {p.pid for p in killswitch.select_targets(procs, 13, ollama=False)} == {10, 11, 12}


def test_list_processes_includes_self() -> None:
    import os  # noqa: PLC0415

    assert os.getpid() in {p.pid for p in killswitch.list_processes()}


def test_ollama_env_adds_model_folder_saved_for_the_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(killswitch, "_user_env", lambda _: r"D:\models")
    assert killswitch.ollama_env({"A": "1"}) == {"A": "1", "OLLAMA_MODELS": r"D:\models"}
    assert killswitch.ollama_env({"OLLAMA_MODELS": "x"}) == {"OLLAMA_MODELS": "x"}
    monkeypatch.setattr(killswitch, "_user_env", lambda _: None)
    assert killswitch.ollama_env({}) == {}


async def test_storyboard_names_are_resolved_and_client_paths_ignored(tmp_path: Path) -> None:
    store = MediaStore(tmp_path)
    await store.save("anh.jpg", _chunks(b"a"))
    await store.save("ghi.weba", _chunks(b"b"))
    spec = store.resolve_spec(
        {
            "text": "x",
            "files": {"anh.jpg": "C:/Windows/win.ini"},
            "storyboard": {
                "music": "auto",
                "scenes": [{"media": "anh.jpg", "voice_file": "ghi.weba"}],
            },
        }
    )
    assert spec["files"] == {n: str(store.root / n) for n in ("anh.jpg", "ghi.weba")}
    with pytest.raises(MediaError):
        store.resolve_spec({"storyboard": {"scenes": [{"media": "../../x.jpg"}]}})
    assert store.resolve_spec({"files": {"a": "C:/x"}}) == {}
