"""Cài máy dịch Hy-MT3: `python -m providers.local_translate.install [--light]`.

Tải từ kho chính thức của Tencent trên Hugging Face và đối chiếu SHA-256. Bản 7B (5,15 GB) để dịch,
bản 1.8B (1,35 GB) để dịch ngược kiểm lại; `--light` chỉ tải bản 1.8B."""

from __future__ import annotations

import hashlib
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from providers.local_translate import engine
from providers.ollama import program

_PART = 32 << 20
_TRIES = 6


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 22):
            digest.update(chunk)
    return digest.hexdigest()


def download(repo: str, name: str, folder: Path) -> Path:
    """Tải nhiều đoạn cùng lúc (một luồng rất chậm), sai mã thì không dùng."""
    info = httpx.get(f"https://huggingface.co/api/models/{repo}?blobs=true", timeout=30).json()
    entry = next(x["lfs"] for x in info["siblings"] if x["rfilename"] == name)
    size, want = int(entry["size"]), str(entry["sha256"])
    out = folder / name
    if out.is_file() and out.stat().st_size == size and _sha256(out) == want:
        return out
    folder.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(".part")
    url = f"https://huggingface.co/{repo}/resolve/main/{name}"
    lock, done = threading.Lock(), [0]
    with part.open("wb") as f:
        f.truncate(size)

        def fetch(start: int) -> None:
            end = min(size, start + _PART) - 1
            for _attempt in range(_TRIES):
                try:
                    got = httpx.get(
                        url, headers={"Range": f"bytes={start}-{end}"}, follow_redirects=True,
                        timeout=180,
                    ).content  # fmt: skip
                except httpx.HTTPError:
                    continue
                if len(got) == end - start + 1:
                    break
            else:
                raise RuntimeError("Mạng đứt nhiều lần, hãy chạy lại")
            with lock:
                f.seek(start)
                f.write(got)
                done[0] += len(got)
                print(f"\r{name}: {done[0] / size:.0%}", end="", flush=True)  # noqa: T201

        with ThreadPoolExecutor(8) as pool:
            list(pool.map(fetch, range(0, size, _PART)))
    print()  # noqa: T201
    if _sha256(part) != want:
        part.unlink()
        raise RuntimeError("Tệp tải về không đúng mã kiểm, đã bỏ")
    os.replace(part, out)
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    if program.binary() is None:
        raise SystemExit("Cần cài Ollama trước (https://ollama.com): máy dịch dùng bộ chạy của nó")
    for weights in (engine.LIGHT,) if "--light" in sys.argv else (engine.LIGHT, engine.BEST):
        download(weights.repo, weights.name, weights.path.parent)
        print(f"Đã có {weights.name}")  # noqa: T201


if __name__ == "__main__":
    main()
