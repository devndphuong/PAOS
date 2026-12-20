# ruff: noqa — chạy bằng Python của `tryon-venv` (có torch), KHÔNG chạy trong tiến trình paosd.
"""Vẽ tranh minh họa bằng Stable Diffusion, chạy trong venv riêng của bộ mặc thử (ADR-0047/0049).

Gọi: `python worker.py job.json` với {"root": <ai_dir>, "shots": [{prompt, seed, width, height,
out}]}. Mỗi tranh lưu NGAY khi vẽ xong, nên chạy lại chỉ vẽ phần còn thiếu."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

NEGATIVE = (
    "text, letters, words, watermark, logo, signature, frame, border, deformed, bad anatomy, "
    "extra fingers, extra limbs, duplicate, blurry, lowres, jpeg artifacts, nsfw, nude, gore"
)


def main() -> None:
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    weights = Path(job["root"]) / "weights" / "sd"
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch
    from diffusers import DPMSolverMultistepScheduler, StableDiffusionPipeline
    from PIL import Image, ImageFilter

    cuda = torch.cuda.is_available()
    pipe = StableDiffusionPipeline.from_single_file(
        str(job.get("checkpoint") or weights / "realistic-vision.safetensors"),
        config=str(weights / "config"),
        torch_dtype=torch.float16 if cuda else torch.float32,
        safety_checker=None,
        requires_safety_checker=False,
        local_files_only=True,
    )
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(
        pipe.scheduler.config, use_karras_sigmas=True
    )
    pipe.enable_attention_slicing()
    pipe.to("cuda" if cuda else "cpu")
    for shot in job["shots"]:
        image = pipe(
            prompt=shot["prompt"],
            negative_prompt=NEGATIVE,
            width=int(shot["width"]),
            height=int(shot["height"]),
            num_inference_steps=26,
            guidance_scale=7.0,
            generator=torch.Generator("cpu").manual_seed(int(shot["seed"])),
        ).images[0]
        # phóng 2 lần rồi làm sắc nhẹ cho đỡ mờ khi dựng ở 1080x1920
        big = image.resize((image.width * 2, image.height * 2), Image.LANCZOS)
        out = Path(shot["out"])
        partial = out.with_name(out.stem + ".part.png")
        big.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2)).save(partial)
        partial.replace(out)
        print(f"ve xong {out.name}", flush=True)


if __name__ == "__main__":
    main()
