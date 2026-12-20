"""Cài "người mẫu AI mặc thử đồ" chạy trên máy (ADR-0047): venv riêng + model mở, không API.

Mọi thứ nằm trong `PAOS_AI_DIR`. Chạy lại được: phần đã có thì bỏ qua, file dở thì tải tiếp, mọi
file model đối chiếu SHA-256. Chỉ cần mạng lúc cài."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

VTON_REPO = "https://github.com/fashn-AI/fashn-vton-1.5.git"
VTON_COMMIT = "194a30deb69ebf9acc445a13a8695a0d85aa16ea"
# bản CUDA 12.6 là bản cuối còn hỗ trợ GTX 10xx; tải bằng trình tải có tải tiếp (file gần 3 GB)
_TORCH_HOST = "https://download-r2.pytorch.org/whl/cu126"
_TORCH_WHEELS = (
    (
        "torch-2.8.0+cu126-cp312-cp312-win_amd64.whl",
        "f6c79eac0018f9d131479ee1b7a68edb030619a316bfbc69275043aa4f338e4c",
    ),
    (
        "torchvision-0.23.0+cu126-cp312-cp312-win_amd64.whl",
        "e59fc7405f2e0cfceefc2f867794900478871c2639d02779d55dc143657a7bbb",
    ),
)
PACKAGES = (
    "safetensors",
    "huggingface_hub",
    "pillow",
    "numpy",
    "opencv-python-headless",
    "tqdm",
    "einops",
    "onnxruntime",
    "matplotlib",
    "fashn-human-parser",
    "diffusers==0.35.*",
    "transformers==4.57.*",
    "accelerate",
)
_HF = "https://huggingface.co"
_SD_REPO = "stable-diffusion-v1-5/stable-diffusion-v1-5"
_SD_CONFIG = (  # cấu hình để nạp model một file khi offline (không có trọng số)
    "model_index.json",
    "unet/config.json",
    "vae/config.json",
    "text_encoder/config.json",
    "tokenizer/vocab.json",
    "tokenizer/merges.txt",
    "tokenizer/tokenizer_config.json",
    "tokenizer/special_tokens_map.json",
    "scheduler/scheduler_config.json",
    "feature_extractor/preprocessor_config.json",
)
_CHUNK = 4 * 1024 * 1024


@dataclass(frozen=True)
class ModelFile:
    repo: str
    path: str  # đường dẫn trong repo Hugging Face
    target: str  # đường dẫn trong `weights/`


FILES = (
    ModelFile("fashn-ai/fashn-vton-1.5", "model.safetensors", "vton/model.safetensors"),
    ModelFile("fashn-ai/DWPose", "yolox_l.onnx", "vton/dwpose/yolox_l.onnx"),
    ModelFile("fashn-ai/DWPose", "dw-ll_ucoco_384.onnx", "vton/dwpose/dw-ll_ucoco_384.onnx"),
    ModelFile(
        "SG161222/Realistic_Vision_V5.1_noVAE",
        "Realistic_Vision_V5.1_fp16-no-ema.safetensors",
        "sd/realistic-vision.safetensors",
    ),
    ModelFile(
        "stabilityai/sd-vae-ft-mse",
        "diffusion_pytorch_model.safetensors",
        "sd/vae/diffusion_pytorch_model.safetensors",
    ),
    ModelFile("stabilityai/sd-vae-ft-mse", "config.json", "sd/vae/config.json"),
    ModelFile(
        "Xenova/clip-vit-base-patch32", "onnx/vision_model_quantized.onnx", "clip/vision.onnx"
    ),
    ModelFile("Xenova/clip-vit-base-patch32", "onnx/text_model_quantized.onnx", "clip/text.onnx"),
    ModelFile("Xenova/clip-vit-base-patch32", "tokenizer.json", "clip/tokenizer.json"),
)

FILES += tuple(ModelFile(_SD_REPO, name, f"sd/config/{name}") for name in _SD_CONFIG)


def venv_python(root: Path) -> Path:
    sub = ("Scripts", "python.exe") if sys.platform == "win32" else ("bin", "python")
    return root / "tryon-venv" / Path(*sub)


def installed(root: Path) -> bool:
    return (
        venv_python(root).is_file()
        and (root / "fashn-vton" / "pyproject.toml").is_file()
        and (root / "weights" / ".ok").is_file()
    )


def _meta(client: Any, item: ModelFile) -> tuple[int, str | None]:
    folder = item.path.rpartition("/")[0]
    url = f"{_HF}/api/models/{item.repo}/tree/main" + (f"/{folder}" if folder else "")
    for entry in client.get(url).raise_for_status().json():
        if entry.get("path") == item.path:
            return int(entry["size"]), (entry.get("lfs") or {}).get("oid")
    raise RuntimeError(f"Không thấy {item.path} trong {item.repo}")


def fetch(url: str, target: Path, size: int, sha: str | None, log: Callable[[str], None]) -> Path:
    """Tải tiếp được, đối chiếu kích thước và SHA-256 trước khi nhận."""
    import httpx  # noqa: PLC0415

    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    with httpx.Client(follow_redirects=True, timeout=120) as client:
        for _attempt in range(60):
            have = partial.stat().st_size if partial.is_file() else 0
            if size and have >= size:
                break
            headers = {"Range": f"bytes={have}-"} if have else {}
            try:
                with client.stream("GET", url, headers=headers) as resp:
                    resp.raise_for_status()
                    mode = "ab" if have and resp.status_code == 206 else "wb"  # noqa: PLR2004
                    done = have if mode == "ab" else 0
                    size = size or done + int(resp.headers.get("content-length") or 0)
                    mark = done * 10 // max(size, 1)
                    with partial.open(mode) as out:
                        for chunk in resp.iter_bytes(_CHUNK):
                            out.write(chunk)
                            done += len(chunk)
                            if done * 10 // max(size, 1) > mark:
                                mark = done * 10 // max(size, 1)
                                log(f"  {target.name}: {mark * 10}%")
            except httpx.HTTPError as exc:
                log(f"  mạng gián đoạn ({type(exc).__name__}), tải tiếp…")
    if not partial.is_file() or (size and partial.stat().st_size != size):
        raise RuntimeError(f"{target.name} tải chưa đủ — chạy lại để tải tiếp")
    if sha:
        digest = hashlib.sha256()
        with partial.open("rb") as f:
            while chunk := f.read(_CHUNK):
                digest.update(chunk)
        if digest.hexdigest() != sha:
            partial.unlink()
            raise RuntimeError(f"{target.name} sai mã kiểm — đã xóa, chạy lại để tải lại")
    partial.replace(target)
    return target


def download(root: Path, item: ModelFile, log: Callable[[str], None]) -> Path:
    """Tải 1 file model vào `weights/`."""
    import httpx  # noqa: PLC0415

    target = root / "weights" / item.target
    with httpx.Client(follow_redirects=True, timeout=120) as client:
        size, sha = _meta(client, item)
    if target.is_file() and target.stat().st_size == size:
        log(f"  đã có {item.target}")
        return target
    return fetch(f"{_HF}/{item.repo}/resolve/main/{item.path}", target, size, sha, log)


def install_packages(root: Path, log: Callable[[str], None]) -> None:
    """venv riêng: PyTorch từ file wheel đã kiểm mã, rồi các thư viện còn lại."""
    env = environment(root)
    py = venv_python(root)
    if not py.is_file():
        _sh([sys.executable, "-m", "venv", str(root / "tryon-venv")], log)
    wheels = []
    for name, sha in _TORCH_WHEELS:
        wheel = root / "wheels" / name
        if not wheel.is_file():
            fetch(f"{_TORCH_HOST}/{name.replace('+', '%2B')}", wheel, 0, sha, log)
        wheels.append(str(wheel))
    pip = [str(py), "-m", "pip", "install", "--disable-pip-version-check"]
    pip += ["--timeout", "120", "--retries", "10"]
    _sh([*pip, *wheels], log, env)
    _sh([*pip, *PACKAGES], log, env)
    _sh([*pip, "--no-deps", "-e", str(root / "fashn-vton")], log, env)


def _sh(cmd: list[str], log: Callable[[str], None], env: dict[str, str] | None = None) -> None:
    log("$ " + " ".join(cmd[:8]) + (" …" if len(cmd) > 8 else ""))  # noqa: PLR2004
    code = subprocess.run(cmd, check=False, env=env).returncode  # noqa: S603
    if code != 0:
        raise RuntimeError(f"Lệnh lỗi (mã {code}): {' '.join(cmd[:4])}…")


def environment(root: Path) -> dict[str, str]:
    """pip và Hugging Face chỉ ghi trong thư mục cài, không lấp ổ hệ thống."""
    tmp = root / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    return {
        **os.environ,
        "PIP_CACHE_DIR": str(root / "pip-cache"),
        "TMP": str(tmp),
        "TEMP": str(tmp),
        "HF_HOME": str(root / "hf"),
        "PYTHONUTF8": "1",
    }


def install(root: Path, log: Callable[[str], None]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    env = environment(root)
    repo = root / "fashn-vton"
    if not (repo / "pyproject.toml").is_file():
        git = shutil.which("git")
        if git is None:
            raise RuntimeError("Thiếu git (winget install Git.Git)")
        _sh([git, "clone", VTON_REPO, str(repo)], log)
        _sh([git, "-C", str(repo), "checkout", "-q", VTON_COMMIT], log)
    for item in FILES:
        download(root, item, log)
    install_packages(root, log)
    py = venv_python(root)
    # bộ tách vùng cơ thể tự tải vào HF_HOME: lấy về một lần để sau chạy offline
    warm = "from fashn_human_parser import FashnHumanParser; FashnHumanParser(device='cpu')"
    _sh([str(py), "-c", warm], log, env)
    (root / "weights" / ".ok").write_text(
        json.dumps({"vton_commit": VTON_COMMIT}), encoding="utf-8"
    )
    log("✓ Xong")


if __name__ == "__main__":  # python -m providers.local_tryon.install
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    base = os.environ.get("PAOS_AI_DIR")
    install(Path(base) if base else Path.home() / ".paos" / "ai", lambda m: print(m, flush=True))  # noqa: T201
