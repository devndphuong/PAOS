# ruff: noqa — chạy bằng Python của `tryon-venv` (có torch), KHÔNG chạy trong tiến trình paosd.
"""`python worker.py job.json`: vẽ người mẫu AI (SD 1.5) và mặc thử đồ (FASHN VTON 1.5).

Lời mô tả người mẫu do mã nguồn cố định (người lớn, mặc đồ kín đáo), người dùng không gõ tự do."""

import gc
import json
import os
import sys
import time
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"

import torch
from PIL import Image

NEGATIVE = (
    "nsfw, nude, underwear, swimsuit, child, teenager, deformed, bad anatomy, extra fingers, "
    "missing limbs, cropped head, cropped feet, watermark, text, logo, blurry, cartoon, painting"
)


def log(message):
    print(message, flush=True)


def free():
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def make_people(root, tasks):
    from diffusers import AutoencoderKL, DPMSolverMultistepScheduler, StableDiffusionPipeline

    weights = root / "weights" / "sd"
    cuda = torch.cuda.is_available()
    dtype = torch.float16 if cuda else torch.float32
    vae = AutoencoderKL.from_pretrained(str(weights / "vae"), torch_dtype=dtype)
    pipe = StableDiffusionPipeline.from_single_file(
        str(weights / "realistic-vision.safetensors"),
        config=str(weights / "config"),
        vae=vae,
        torch_dtype=dtype,
        safety_checker=None,
        requires_safety_checker=False,
        local_files_only=True,
    )
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(
        pipe.scheduler.config, use_karras_sigmas=True
    )
    pipe.enable_attention_slicing()
    pipe.to("cuda" if cuda else "cpu")
    for task in tasks:
        start = time.monotonic()
        image = pipe(
            prompt=task["prompt"],
            negative_prompt=NEGATIVE,
            width=512,
            height=768,
            num_inference_steps=int(task.get("steps") or 28),
            guidance_scale=6.0,
            generator=torch.Generator("cpu").manual_seed(int(task["seed"])),
        ).images[0]
        image.save(task["out"])
        log(f"person {task['out']} {time.monotonic() - start:.0f}s")
    del pipe, vae
    free()


def build_tryon(root, device):
    from fashn_vton import TryOnPipeline
    from fashn_vton.pipeline import DWposeDetector, FashnHumanParser, TryOnModel, load_checkpoint

    class LowMemory(TryOnPipeline):
        """4 GB VRAM: model ở fp16, bộ dò dáng và tách vùng cơ thể chạy CPU."""

        def _setup_tryon_model(self):
            self.inference_dtype = torch.float16 if self.device.type == "cuda" else torch.float32
            self.tryon_model = TryOnModel()
            path = os.path.join(self.weights_dir, "model.safetensors")
            self.tryon_model.load_state_dict(load_checkpoint(path, device="cpu"))
            self.tryon_model.to(dtype=self.inference_dtype)
            free()
            self.tryon_model.to(self.device).eval()

        def _setup_pose_model(self):
            folder = os.path.join(self.weights_dir, "dwpose")
            self.pose_model = DWposeDetector(checkpoints_dir=folder, device="cpu")

        def _setup_hp_model(self):
            self.hp_model = FashnHumanParser(device="cpu")

    return LowMemory(weights_dir=str(root / "weights" / "vton"), device=device)


def try_on(root, tasks):
    device = "cuda" if torch.cuda.is_available() else "cpu"
    pipe = build_tryon(root, device)
    for task in tasks:
        start = time.monotonic()
        ask = dict(
            person_image=Image.open(task["person"]).convert("RGB"),
            garment_image=Image.open(task["garment"]).convert("RGB"),
            category=task.get("category") or "tops",
            garment_photo_type=task.get("garment_type") or "flat-lay",
            # 14 bước: đo trên GTX 1050 cho ảnh gần như y hệt 20 bước, nhanh gần gấp đôi
            num_timesteps=int(task.get("steps") or 14),
            seed=int(task.get("seed") or 42),
        )
        try:
            result = pipe(**ask)
        except torch.cuda.OutOfMemoryError:
            log("het VRAM: chuyen sang CPU (cham)")
            del pipe
            free()
            pipe = build_tryon(root, "cpu")
            result = pipe(**ask)
        result.images[0].save(task["out"])
        peak = torch.cuda.max_memory_allocated() // 2**20 if torch.cuda.is_available() else 0
        log(f"tryon {task['out']} {time.monotonic() - start:.0f}s vram {peak}MB")
    del pipe
    free()


def main():
    spec = Path(sys.argv[1])
    job = json.loads(spec.read_text(encoding="utf-8"))
    root = Path(job["root"])
    os.environ["HF_HOME"] = str(root / "hf")  # đặt trước khi nạp thư viện Hugging Face
    tasks = job["tasks"]
    people = [t for t in tasks if t["kind"] == "person"]
    dress = [t for t in tasks if t["kind"] == "tryon"]
    if people:
        make_people(root, people)
    if dress:
        try_on(root, dress)
    spec.with_suffix(".result.json").write_text(
        json.dumps({"done": [t["out"] for t in tasks if Path(t["out"]).is_file()]}),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
