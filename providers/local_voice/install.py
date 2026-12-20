"""Cài giọng đọc truyền cảm VieNeu-TTS v3 Turbo (ADR-0050): venv riêng, chạy CPU, Apache-2.0.

Venv riêng để thư viện của nó không đụng vào môi trường chính. Chỉ cần mạng lúc cài."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path

from providers.local_tryon import install as base

VERSION = "3.7.1"  # bản mà thẻ model v3 Turbo mô tả; danh sách giọng đổi theo bản
# nạp một lần để tải model về HF_HOME, đọc thử một câu và ghi danh sách giọng có thật
_WARM = """
import json, sys
from vieneu import Vieneu
tts = Vieneu()
voices = [list(v) if isinstance(v, (tuple, list)) else [v, v] for v in tts.list_preset_voices()]
for index, (_label, code) in enumerate(voices):
    line = "Hắn chậm rãi ngẩng đầu. Giữa biển mây mênh mông, một đạo kiếm quang xé toạc trời đêm."
    tts.save(tts.infer(line, voice=code), f"{sys.argv[2]}/{index}.wav")
open(sys.argv[1], "w", encoding="utf-8").write(json.dumps(voices, ensure_ascii=False))
print(len(voices), "giọng")
"""


def venv_dir(root: Path) -> Path:
    return root / "voice-venv"


def venv_python(root: Path) -> Path:
    sub = ("Scripts", "python.exe") if sys.platform == "win32" else ("bin", "python")
    return venv_dir(root) / Path(*sub)


def voices_file(root: Path) -> Path:
    return venv_dir(root) / "voices.json"


def sample_path(root: Path, index: int) -> Path:
    return venv_dir(root) / "samples" / f"{index}.wav"


def installed(root: Path) -> bool:
    return venv_python(root).is_file() and voices_file(root).is_file()


def environment(root: Path, offline: bool = False) -> dict[str, str]:
    env = base.environment(root)
    if offline:
        env["HF_HUB_OFFLINE"] = "1"
    return env


def install(root: Path, log: Callable[[str], None]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    env = environment(root)
    py = venv_python(root)
    if not py.is_file():
        base._sh([sys.executable, "-m", "venv", str(venv_dir(root))], log)
    pip = [str(py), "-m", "pip", "install", "--disable-pip-version-check", "--timeout", "120"]
    # tokenizers 1.0 bỏ `encode` mà vieneu còn dùng
    base._sh([*pip, "--retries", "10", f"vieneu=={VERSION}", "tokenizers==0.22.*"], log, env)
    samples = venv_dir(root) / "samples"
    samples.mkdir(exist_ok=True)
    base._sh([str(py), "-c", _WARM, str(voices_file(root)), str(samples)], log, env)
    log("✓ Giọng đọc sẵn sàng")


if __name__ == "__main__":  # python -m providers.local_voice.install
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    where = os.environ.get("PAOS_AI_DIR")
    install(Path(where) if where else Path.home() / ".paos" / "ai", lambda m: print(m, flush=True))  # noqa: T201
