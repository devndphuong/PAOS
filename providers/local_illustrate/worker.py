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
    torch.cuda.empty_cache()


def load(job: dict):
    weights = Path(job["root"]) / "weights" / "sd"
    checkpoint = str(job.get("checkpoint") or weights / "realistic-vision.safetensors")
    fast = str(job.get("fast") or "")
    if _loaded.get("key") == (checkpoint, fast):
        return _loaded["pipe"]
    import torch
    from diffusers import DDIMScheduler, DPMSolverMultistepScheduler, StableDiffusionPipeline

    _loaded.clear()
    torch.cuda.empty_cache()
    cuda = torch.cuda.is_available()
    pipe = StableDiffusionPipeline.from_single_file(
        checkpoint,
        config=str(weights / "config"),
        torch_dtype=torch.float16 if cuda else torch.float32,
        safety_checker=None,
        requires_safety_checker=False,
        local_files_only=True,
    )
    pipe.to("cuda" if cuda else "cpu")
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
    _loaded.update(key=(checkpoint, fast), pipe=pipe)
    return pipe


def draw(job: dict) -> None:
    import torch
    from PIL import Image, ImageFilter

    pipe = load(job)
    fast = bool(job.get("fast"))
    for shot in job["shots"]:
        width, height = int(shot["width"]), int(shot["height"])
        image = pipe(
            prompt=shot["prompt"],
            negative_prompt=None if fast else NEGATIVE,
            width=width,
            height=height,
            num_inference_steps=8 if fast else 26,
            guidance_scale=1.0 if fast else 7.0,
            generator=torch.Generator("cpu").manual_seed(int(shot["seed"])),
        ).images[0]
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
