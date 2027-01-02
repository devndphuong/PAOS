"""Phần nặng của bộ cài máy Mac: giọng đọc, nhân vật, bộ vẽ tranh, máy dịch, AI viết (ADR-0081).

Chạy qua `paos setup`. Mỗi phần độc lập: một phần tải lỗi thì các phần khác vẫn cài, và chạy lại chỉ
làm phần còn thiếu. `--nhe` bỏ phần nặng; `--chi a,b` chỉ làm đúng các phần đó; `--xem` chỉ xem."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tarfile
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import NamedTuple

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from apps.paosd import config  # noqa: E402
from providers import media_common as mc  # noqa: E402

HOME = Path.home() / ".paos"
PINS = Path(__file__).parent
_GOOGLE = "https://raw.githubusercontent.com/google/fonts/main/ofl/bevietnampro/"
_FONTS = {
    "BeVietnamPro-Bold": "7f738fe5c43c8872807b20e2d30d42163618de8a4daf7f48a939adac32c16847",
    "BeVietnamPro-ExtraBold": "44dbfa01553d227bec76ba6446c5618870a76a4a3297f41630dde859d0650d02",
    "BeVietnamPro-Regular": "cd1ef6e9d7db28ad5cdb88a65ccbe693870e60d340b791f349d248342b4fe4c3",
}
_OLLAMA = "https://github.com/ollama/ollama/releases/latest/download/"
_PIPER = "vi_VN-vais1000-medium"
_ROOMY_GB = 15  # từ 16 GB RAM: thêm mô hình dịch lớn và mô hình viết truyện
_TRIES = 2


def say(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def ram_gb() -> float:
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30


def sh(cmd: list[str], **env: str) -> None:
    subprocess.run(cmd, check=True, env={**os.environ, **env})  # noqa: S603


def pinned(name: str, work: Callable[[], None]) -> None:
    """Các venv phụ dùng đúng bản thư viện đã chạy tốt, không lấy bản mới nhất chưa ai thử."""
    os.environ["PIP_CONSTRAINT"] = str(PINS / f"{name}.txt")
    try:
        work()
    finally:
        del os.environ["PIP_CONSTRAINT"]


# --- từng phần ----------------------------------------------------------------------------------
def _font(name: str) -> Path:
    return HOME / "fonts" / f"{name}.ttf"


def fonts() -> None:
    for name, sha in _FONTS.items():
        data = httpx.get(f"{_GOOGLE}{name}.ttf", follow_redirects=True, timeout=60).content
        if hashlib.sha256(data).hexdigest() != sha:
            raise RuntimeError(f"Font {name} tải về không đúng mã kiểm")
        _font(name).parent.mkdir(parents=True, exist_ok=True)
        _font(name).write_bytes(data)


def voice_vi() -> None:
    from providers.local_voice import install  # noqa: PLC0415

    pinned("voice", lambda: install.install(mc.ai_dir(), say))


def has_voice_vi() -> bool:
    from providers.local_voice import install  # noqa: PLC0415

    return install.installed(mc.ai_dir())


def voice_other() -> None:
    from providers.local_voice import polyglot  # noqa: PLC0415

    pinned("polyglot", lambda: polyglot.install(mc.ai_dir(), say))


def has_voice_other() -> bool:
    from providers.local_voice import polyglot  # noqa: PLC0415

    return polyglot.installed(mc.ai_dir())


def piper_voice() -> None:
    folder = HOME / "models" / "piper"
    folder.mkdir(parents=True, exist_ok=True)
    sh([sys.executable, "-m", "piper.download_voices", _PIPER, "--data-dir", str(folder)])


def has_piper() -> bool:
    found = importlib.util.find_spec("piper") is not None
    return found and any((HOME / "models" / "piper").glob("*.onnx"))


def cast() -> None:
    from providers.local_toon import artpack  # noqa: PLC0415

    home = Path.home()
    usb = [p for p in Path("/Volumes").glob("*") if not p.is_symlink()]
    source = artpack.find([home / "Downloads", home / "Desktop", home / "PAOS", *usb])
    if source is None:
        raise LookupError(
            f"Chưa thấy {artpack.NAME}.zip. Chép tệp này từ máy Windows vào thư mục Tải về, "
            "rồi gõ: paos setup"
        )
    say(f"  Nhận {artpack.add(source)} tệp từ {source}")


def has_cast() -> bool:
    from providers.local_lesson import cast as puppets  # noqa: PLC0415

    return puppets.ready()


def cast3d() -> None:
    from providers.local_toon import cast3d as people  # noqa: PLC0415

    people.install(say)


def has_cast3d() -> bool:
    from providers.local_toon import cast3d as people  # noqa: PLC0415

    return people.ready()


def cutout() -> None:
    from apps.paosctl.__main__ import _download_cutout_model  # noqa: PLC0415

    _download_cutout_model()


def has_cutout() -> bool:
    from providers.local_studio.cutout import model_path  # noqa: PLC0415

    return model_path() is not None


def translator() -> None:
    from providers.local_translate import engine, install  # noqa: PLC0415

    for weights in (engine.LIGHT, engine.BEST) if ram_gb() > _ROOMY_GB else (engine.LIGHT,):
        install.download(weights.repo, weights.name, weights.path.parent)


def has_translator() -> bool:
    from providers.local_translate import engine  # noqa: PLC0415

    wanted = (engine.LIGHT, engine.BEST) if ram_gb() > _ROOMY_GB else (engine.LIGHT,)
    return engine.folder() is not None and all(w.path.is_file() for w in wanted)


def painter() -> None:
    from providers.local_illustrate import install  # noqa: PLC0415

    pinned("painter", lambda: install.setup(mc.ai_dir(), say))


def has_painter() -> bool:
    from providers.local_illustrate import install  # noqa: PLC0415

    return install.ready(mc.ai_dir()) and (mc.ai_dir() / "weights" / install.FAST.target).is_file()


def _models() -> list[str]:
    try:
        tags = httpx.get("http://127.0.0.1:11434/api/tags", timeout=3).json()["models"]
    except (httpx.HTTPError, KeyError, ValueError):
        return []
    return [str(m["name"]) for m in tags]


def _writers() -> list[str]:
    return ["qwen2.5:3b", "qwen3.5:4b"] if ram_gb() > _ROOMY_GB else ["qwen2.5:3b"]


def writer() -> None:
    """Ollama bản dòng lệnh, đặt trong thư mục của PAOS: không cần mật khẩu, không cài vào máy."""
    from apps.paosd import killswitch  # noqa: PLC0415

    target = HOME / "ollama"
    if shutil.which("ollama") is None:
        sums = httpx.get(f"{_OLLAMA}sha256sum.txt", follow_redirects=True, timeout=60).text
        want = next(x.split()[0] for x in sums.splitlines() if x.endswith("ollama-darwin.tgz"))
        bundle = HOME / "ollama.tgz"
        sh(["/usr/bin/curl", "-fsSL", "--retry", "5", "-o", str(bundle),
            f"{_OLLAMA}ollama-darwin.tgz"])  # fmt: skip
        with bundle.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != want:
                bundle.unlink()
                raise RuntimeError("Ollama tải về không đúng mã kiểm")
        target.mkdir(exist_ok=True)
        with tarfile.open(bundle) as pack:
            pack.extractall(target, filter="data")
        bundle.unlink()
    wake_ollama(killswitch.start_ollama)
    for model in _writers():
        sh([str(shutil.which("ollama")), "pull", model])


def wake_ollama(start: Callable[[], bool]) -> None:
    for attempt in range(60):
        with suppress(httpx.HTTPError):
            httpx.get("http://127.0.0.1:11434/api/tags", timeout=2)
            return
        if attempt == 0 and not start():
            break
        time.sleep(1)
    raise RuntimeError("Ollama không khởi động được")


def has_writer() -> bool:
    from apps.paosd import killswitch  # noqa: PLC0415

    if shutil.which("ollama") is None:
        return False
    with suppress(RuntimeError):
        wake_ollama(killswitch.start_ollama)
    return set(_writers()) <= set(_models())


class Part(NamedTuple):
    key: str
    name: str
    ready: Callable[[], bool]
    work: Callable[[], None]
    heavy: bool = False


PARTS = (
    Part("font", "Font chữ tiếng Việt", lambda: all(_font(n).is_file() for n in _FONTS), fonts),
    Part("nhan-vat", "Nhân vật truyền thống của bạn", has_cast, cast),
    Part("giong-viet", "Giọng đọc tiếng Việt", has_voice_vi, voice_vi),
    Part("giong-khac", "Giọng Nhật, Anh, Hàn, Trung", has_voice_other, voice_other),
    Part("giong-phu", "Giọng Việt dự phòng", has_piper, piper_voice),
    Part("3d", "Nhân vật 3D", has_cast3d, cast3d),
    Part("tach-nen", "Tách người khỏi nền ảnh", has_cutout, cutout),
    Part("dich", "Máy dịch", has_translator, translator),
    Part("ve", "Bộ vẽ tranh nền", has_painter, painter, heavy=True),
    Part("viet", "AI viết kịch bản trên máy", has_writer, writer, heavy=True),
)


def install(part: Part) -> str:
    """Rỗng nếu xong, không thì lý do chưa được."""
    for attempt in range(_TRIES):
        try:
            part.work()
            return "" if part.ready() else "cài xong nhưng kiểm lại chưa đạt"
        except LookupError as exc:  # thiếu thứ chỉ người dùng có: thử lại cũng vậy
            return str(exc)
        except Exception as exc:
            reason = " ".join(str(exc).split())[:300] or type(exc).__name__
            say(f"  ✗ {reason}" + ("; thử lại…" if attempt + 1 < _TRIES else ""))
    return reason


def main(args: list[str]) -> int:
    config.apply_to_environment(config.resolve())
    mc.ai_dir().mkdir(parents=True, exist_ok=True)
    only = args[args.index("--chi") + 1].split(",") if "--chi" in args else []
    parts = [p for p in PARTS if (p.key in only if only else not (p.heavy and "--nhe" in args))]
    results = {}
    for n, part in enumerate(parts, 1):
        if part.ready():
            results[part.name] = ""
            continue
        if "--xem" in args:
            results[part.name] = "chưa cài"
            continue
        say(f"\n\033[1;34m▶ [{n}/{len(parts)}] {part.name}\033[0m")
        results[part.name] = install(part)
    say("\n── Kết quả ──")
    for name, reason in results.items():
        mark = "\033[33m✗\033[0m" if reason else "\033[32m✓\033[0m"
        say(f"  {mark} {name}" + (f": {reason}" if reason else ""))
    return int(any(results.values()))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
