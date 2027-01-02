# ruff: noqa — chạy bằng Python của `tryon-venv` (có torch), KHÔNG chạy trong tiến trình paosd.
"""Vẽ tranh minh họa bằng Stable Diffusion, chạy trong venv riêng của bộ mặc thử (ADR-0047/0049).

Gọi: `python worker.py job.json` với {"root": <ai_dir>, "shots": [{prompt, seed, width, height,
out}]}. Mỗi tranh lưu NGAY khi vẽ xong, nên chạy lại chỉ vẽ phần còn thiếu.
`python worker.py --serve` thì đọc đường dẫn job từ stdin, giữ mô hình giữa các việc (ADR-0052)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

NEGATIVE = (
    "text, letters, words, watermark, logo, signature, frame, border, deformed, bad anatomy, "
    "extra fingers, extra limbs, duplicate, blurry, lowres, jpeg artifacts, nsfw, nude, gore"
)


_loaded: dict = {}


def device() -> str:
    import torch

    if torch.cuda.is_available():
        return "cuda"
    return "mps" if torch.backends.mps.is_available() else "cpu"  # mps: chip Apple


def tidy() -> None:
    import torch

    if device() == "mps":
        torch.mps.empty_cache()
    else:
        torch.cuda.empty_cache()


def fuse(unet, path: str) -> None:
    """Trộn trọng số Hyper-SD vào UNet: vẽ 8 bước không cần câu phủ định, thay cho 26 bước x 2."""
    import torch
    from safetensors.torch import load_file

    extra = load_file(path)
    layers = {"lora_unet_" + n.replace(".", "_"): m for n, m in unet.named_modules()}
    for key in [k[: -len(".lora_down.weight")] for k in extra if k.endswith(".lora_down.weight")]:
        layer = layers[key]
        where = layer.weight.device
        down = extra[key + ".lora_down.weight"].float().to(where)
        up = extra[key + ".lora_up.weight"].float().to(where)
        alpha = extra.get(key + ".alpha")
        scale = float(alpha) / down.shape[0] if alpha is not None else 1.0
        delta = (up.flatten(1) @ down.flatten(1)).reshape(layer.weight.shape) * scale
        layer.weight.data += delta.to(layer.weight.dtype)
    tidy()


def load(job: dict, full: bool = False):
    weights = Path(job["root"]) / "weights" / "sd"
    checkpoint = str(job.get("checkpoint") or weights / "realistic-vision.safetensors")
    fast = str(job.get("fast") or "")
    if _loaded.get("key") == (checkpoint, fast) and (_loaded["full"] or not full):
        return _loaded["pipe"]
    import torch
    from diffusers import DDIMScheduler, DPMSolverMultistepScheduler, StableDiffusionPipeline

    _loaded.clear()
    tidy()
    where = device()
    light = where == "cuda" or (where == "mps" and not full)
    pipe = StableDiffusionPipeline.from_single_file(
        checkpoint,
        config=str(weights / "config"),
        torch_dtype=torch.float16 if light else torch.float32,
        safety_checker=None,
        requires_safety_checker=False,
        local_files_only=True,
    )
    pipe.to(where)
    if fast:
        pipe.scheduler = DDIMScheduler.from_config(
            pipe.scheduler.config, timestep_spacing="trailing"
        )
        fuse(pipe.unet, fast)
    else:
        pipe.scheduler = DPMSolverMultistepScheduler.from_config(
            pipe.scheduler.config, use_karras_sigmas=True
        )
        pipe.enable_attention_slicing()
    _loaded.update(key=(checkpoint, fast), pipe=pipe, full=full)
    return pipe


def paint(job: dict, shot: dict, full: bool = False):
    import torch

    fast = bool(job.get("fast"))
    return load(job, full)(
        prompt=shot["prompt"],
        negative_prompt=None if fast else NEGATIVE,
        width=int(shot["width"]),
        height=int(shot["height"]),
        num_inference_steps=8 if fast else 26,
        guidance_scale=1.0 if fast else 7.0,
        generator=torch.Generator("cpu").manual_seed(int(shot["seed"])),
    ).images[0]


def blank(image) -> bool:
    """Chip Apple đôi khi tràn số ở độ chính xác thấp và trả về một mảng đen."""
    return all(low == high for low, high in image.getextrema())


def draw(job: dict) -> None:
    from PIL import Image, ImageFilter

    fast = bool(job.get("fast"))
    for shot in job["shots"]:
        width, height = int(shot["width"]), int(shot["height"])
        image = paint(job, shot)
        if blank(image) and device() == "mps":
            image = paint(job, shot, full=True)
        if fast:  # không có câu phủ định nên góc dưới hay có chữ ký giả: cắt mép rồi phóng lại
            cut = 0.06
            box = (width * cut / 2, 0, width * (1 - cut / 2), height * (1 - cut))
            image = image.crop([round(v) for v in box])
        # phóng 2 lần rồi làm sắc nhẹ cho đỡ mờ khi dựng ở 1080x1920
        big = image.resize((width * 2, height * 2), Image.LANCZOS)
        out = Path(shot["out"])
        partial = out.with_name(out.stem + ".part.png")
        big.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2)).save(partial)
        partial.replace(out)
        print(f"ve xong {out.name}", flush=True)


def main() -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    if sys.argv[1] != "--serve":
        draw(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
        return
    for line in iter(sys.stdin.readline, ""):
        try:
            draw(json.loads(Path(line.strip()).read_text(encoding="utf-8")))
            print("@@ok", flush=True)
        except Exception as exc:
            print("@@err " + " ".join(f"{type(exc).__name__}: {exc}".split())[:600], flush=True)


if __name__ == "__main__":
    main()
