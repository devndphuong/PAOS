"""Giọng Anh, Nhật, Hàn (Supertonic 3) và Trung (Kokoro v1.1-zh), chạy CPU, miễn phí (ADR-0053).

Cài: `python -m providers.local_voice.polyglot`. Venv riêng để không đụng thư viện của VieNeu. Mã
giọng có dạng `st:F1` hay `kk:zf_001`; giọng không có tiền tố là giọng Việt của VieNeu."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path

from providers import media_common as mc
from providers.local_tryon import install as base

LANGUAGES = {"st": ("en", "ja", "ko"), "kk": ("zh",)}
_PACKAGES = (
    "supertonic==1.3.1", "misaki==0.9.4", "pypinyin==0.56.0", "jieba==0.42.1", "cn2an",
    "ordered-set", "onnxruntime", "espeakng-loader", "phonemizer-fork",
    "pypinyin-dict", "janome==0.6.0",
)  # fmt: skip
ZH_VOICES = (
    "zf_001", "zf_003", "zf_017", "zf_022", "zf_028", "zf_044",
    "zm_009", "zm_010", "zm_020", "zm_025", "zm_031", "zm_041",
)  # fmt: skip
# ghim đúng bản đã kiểm giấy phép: Supertonic 3 (OpenRAIL-M), Kokoro v1.1-zh (Apache-2.0)
_SOURCES = {
    "supertonic3": (
        "Supertone/supertonic-3", "3cadd1ee6394adea1bd021217a0e650ede09a323",
        ("LICENSE", "config.json", "onnx/*", "voice_styles/*"),
    ),
    "kokoro-zh": (
        "onnx-community/Kokoro-82M-v1.1-zh-ONNX", "6cc0f0d2ebe369a68b0df87c2b65c1af8c0ac3e3",
        ("onnx/model.onnx", "tokenizer.json", *(f"voices/{v}.bin" for v in ZH_VOICES)),
    ),
}  # fmt: skip
_FETCH = """
import sys
from huggingface_hub import snapshot_download
repo, revision, target, *patterns = sys.argv[1:]
snapshot_download(repo, revision=revision, local_dir=target, allow_patterns=patterns)
"""


def venv_python(root: Path) -> Path:
    sub = ("Scripts", "python.exe") if sys.platform == "win32" else ("bin", "python")
    return root / "polyglot-venv" / Path(*sub)


def models(root: Path) -> Path:
    return root / "weights" / "voices"


def installed(root: Path) -> bool:
    return (models(root) / "ready").is_file() and venv_python(root).is_file()


def engine_of(voice: str) -> str:
    """`st`, `kk`, hoặc rỗng nếu là giọng Việt."""
    head = voice.partition(":")[0]
    return head if ":" in voice and head in LANGUAGES else ""


def install(root: Path, log: Callable[[str], None]) -> None:
    env = base.environment(root)
    py = venv_python(root)
    if not py.is_file():
        base._sh([sys.executable, "-m", "venv", str(root / "polyglot-venv")], log)
    pip = [str(py), "-m", "pip", "install", "--disable-pip-version-check", "--timeout", "120"]
    base._sh([*pip, "--retries", "10", *_PACKAGES], log, env)
    for name, (repo, revision, patterns) in _SOURCES.items():
        target = models(root) / name
        base._sh([str(py), "-c", _FETCH, repo, revision, str(target), *patterns], log, env)
        log(f"✓ {name}")
    (models(root) / "ready").write_text("1", encoding="utf-8")
    log("✓ Giọng Anh, Nhật, Hàn, Trung sẵn sàng")


if __name__ == "__main__":  # python -m providers.local_voice.polyglot
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    os.environ.setdefault("PAOS_AI_DIR", str(mc.ai_dir()))
    install(mc.ai_dir(), lambda m: print(m, flush=True))  # noqa: T201
