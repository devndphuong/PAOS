"""Bộ cài máy Mac (ADR-0081): phần kiểm được không cần máy Mac. Cài thật: workflow mac.yml."""

from __future__ import annotations

import importlib.util
import plistlib
import sys
from pathlib import Path
from typing import Any

import pytest

from apps.paosd import autostart, killswitch
from providers.local_illustrate import install as painter
from providers.local_translate import engine

_ROOT = Path(__file__).parents[2]


@pytest.fixture
def setup(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    monkeypatch.setenv("PAOS_AI_DIR", str(tmp_path / "ai"))
    monkeypatch.setenv("PAOS_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path / "data"))
    spec = importlib.util.spec_from_file_location("mac_setup", _ROOT / "scripts/mac/setup.py")
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "mac_setup", module)
    spec.loader.exec_module(module)
    return module


def test_one_broken_part_does_not_stop_the_others(setup: Any, capsys: Any) -> None:
    done: list[str] = []
    tried: list[str] = []

    def broken() -> None:
        tried.append("x")
        raise RuntimeError("mạng đứt")

    def missing() -> None:
        tried.append("y")
        raise LookupError("Chưa thấy gói tranh")

    setup.PARTS = (
        setup.Part("a", "Hỏng", lambda: False, broken),
        setup.Part("b", "Thiếu", lambda: False, missing),
        setup.Part("c", "Tốt", lambda: "c" in done, lambda: done.append("c")),
        setup.Part("d", "Đã có", lambda: True, broken),
        setup.Part("e", "Nặng", lambda: False, broken, heavy=True),
    )
    assert setup.main(["--nhe"]) == 1
    told = capsys.readouterr().out
    assert tried == ["x", "x", "y"]  # mạng lỗi thì thử lại, thiếu tranh thì không
    assert "Hỏng: mạng đứt" in told
    assert "Thiếu: Chưa thấy gói tranh" in told
    assert "Nặng" not in told
    assert setup.main(["--chi", "c"]) == 0


def test_every_process_is_recognised_from_a_mac_listing() -> None:
    lines = [
        "  101     1 /Users/An Nguyen/x/python3.12 -m apps.paosd",
        "  102     1 /Users/an/.paos/venv/bin/python -m apps.paosd",
        "  103   102 /Users/an/.paos/tools/bin/ffmpeg -i a.mp4",
        "  104     1 /Users/an/.paos/ollama/ollama serve",
        "  105     1 /usr/sbin/cfprefsd agent",
        "  106     1",
    ]
    procs = [
        killswitch.Proc(int(r[0]), int(r[1]), r[2], r[3]) for r in map(killswitch.named, lines) if r
    ]
    found = {p.pid for p in killswitch.select_targets(procs, me=1)}
    assert {102, 103, 104} <= found
    assert 105 not in found


def test_mac_starts_paos_at_login(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert autostart.status() == {"supported": True, "on": False, "stale": False}
    assert autostart.turn(False)["on"] is False  # tắt khi chưa bật: không lỗi
    assert autostart.turn(True) == {"supported": True, "on": True, "stale": False}
    starter = tmp_path / ".paos" / "bin" / "paos"
    starter.parent.mkdir(parents=True)
    starter.touch()
    assert autostart.status()["stale"]  # cài lại ở chỗ khác thì phải bật lại
    autostart.turn(True)
    saved = plistlib.loads(autostart.agent_file().read_bytes())
    assert saved["ProgramArguments"] == [str(starter), "start"]
    assert autostart.turn(False)["on"] is False


def test_painting_needs_no_dressing_room(tmp_path: Path) -> None:
    sd = tmp_path / "weights" / "sd"
    (sd / "config").mkdir(parents=True)
    (sd / "config" / "model_index.json").touch()
    (sd / "dreamshaper-8.safetensors").touch()
    assert not painter.ready(tmp_path)
    python = painter.base.venv_python(tmp_path)
    python.parent.mkdir(parents=True)
    python.touch()
    assert painter.ready(tmp_path)


def test_a_separate_translator_engine_is_enough(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    exe = tmp_path / engine._EXE
    monkeypatch.setattr(engine.program, "binary", lambda: None)
    monkeypatch.setattr(engine.shutil, "which", lambda _name: str(exe))
    assert engine.folder() == tmp_path


def test_the_installer_is_safe_to_pipe_into_bash() -> None:
    raw = (_ROOT / "install-mac.sh").read_bytes()
    text = raw.decode("utf-8")
    assert b"\r" not in raw  # bash trên Mac không đọc được xuống dòng kiểu Windows
    assert text.rstrip().endswith('main "$@"')  # tải dở giữa chừng thì không chạy dòng nào
    assert "sudo " not in text.replace("chạy bằng sudo", "")
