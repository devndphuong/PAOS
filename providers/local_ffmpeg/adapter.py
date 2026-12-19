"""LocalFfmpegAdapter — DỰNG VIDEO THẬT (.mp4, H.264 + AAC, 1280x720) bằng ffmpeg trên máy.

Ghép: các ảnh cảnh (chia đều thời lượng giọng đọc) + file giọng đọc + phụ đề ĐỐT VÀO hình.
Phụ đề do provider phụ đề ước lượng theo tốc độ đọc trung bình nên khi dựng được CO GIÃN lại cho
khớp thời lượng THẬT của giọng đọc. Không có ảnh (chế độ degraded, LOC-05) → nền trơn có chữ."""

from __future__ import annotations

import asyncio
import re
import shutil
from pathlib import Path
from typing import Any

from providers import media_common as mc
from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_W, _H, _FPS = 1280, 720, 25
_TS = re.compile(r"(\d+):(\d+):(\d+),(\d+)")
_STYLE = (
    "FontName=Segoe UI,FontSize=20,PrimaryColour=&H00FFFFFF&,"
    "OutlineColour=&H00000000&,Outline=2,Shadow=0,MarginV=36"
)


def _to_sec(m: re.Match[str]) -> float:
    h, mi, s, ms = (int(g) for g in m.groups())
    return h * 3600 + mi * 60 + s + ms / 1000


def _fmt(sec: float) -> str:
    ms = round(sec * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def rescale_srt(srt: str, target_sec: float) -> str:
    """Co giãn mọi mốc thời gian của SRT để cue cuối kết thúc đúng lúc giọng đọc kết thúc."""
    stamps = [_to_sec(m) for m in _TS.finditer(srt)]
    last = max(stamps, default=0.0)
    if last <= 0 or target_sec <= 0:
        return srt
    factor = target_sec / last
    return _TS.sub(lambda m: _fmt(_to_sec(m) * factor), srt)


def _build(ffmpeg: str, work: Path, images: list[Path], audio: Path, dur: float) -> list[str]:
    cmd = [ffmpeg, "-y", "-v", "error"]
    n = max(len(images), 1)
    per = dur / n
    if images:
        for img in images:
            cmd += ["-loop", "1", "-t", f"{per:.3f}", "-i", img.name]
    else:
        cmd += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", f"color=c=0x16213e:s={_W}x{_H}"]
    cmd += ["-i", audio.name]
    scale = (
        f"scale={_W}:{_H}:force_original_aspect_ratio=decrease,"
        f"pad={_W}:{_H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={_FPS},format=yuv420p"
    )
    parts = [f"[{i}:v]{scale}[v{i}]" for i in range(n)]
    chain = "".join(f"[v{i}]" for i in range(n))
    parts.append(f"{chain}concat=n={n}:v=1:a=0[vc]")
    parts.append(f"[vc]subtitles=sub.srt:force_style='{_STYLE}'[v]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[v]", "-map", f"{n}:a"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p"]
    cmd += ["-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", "video.mp4"]
    return cmd


def _collect_images(items: list[dict[str, Any]], work: Path) -> list[Path]:
    images: list[Path] = []
    for i, img in enumerate(items):
        src = Path(img["path"]) if img.get("path") else None
        if src is not None and src.is_file():
            dst = work / f"img{i}{src.suffix}"
            shutil.copyfile(src, dst)
            images.append(dst)
    return images


class LocalFfmpegAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        if mc.stub_only() or mc.find_tool("ffmpeg") is None:
            return Health(healthy=False, detail="Chưa cài ffmpeg (winget install Gyan.FFmpeg)")
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        dur = float(payload.get("voice", {}).get("duration_sec", 10))
        return Estimate(cost=0.0, latency_ms=int(3000 + dur * 400), confidence=0.7)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        ffmpeg = mc.find_tool("ffmpeg")
        voice = payload["voice"]
        if mc.stub_only() or ffmpeg is None or not voice.get("path"):
            raise ProviderError(
                ErrorCode.PROVIDER_DOWN,
                "Thiếu ffmpeg hoặc giọng đọc chưa phải file thật",
                hint="Cài ffmpeg: winget install Gyan.FFmpeg; giọng đọc phải là file .wav thật",
            )
        work = mc.new_work_dir()
        audio = work / "audio.wav"
        shutil.copyfile(voice["path"], audio)
        dur = float(voice["duration_sec"])
        images = await asyncio.to_thread(_collect_images, payload.get("images") or [], work)
        (work / "sub.srt").write_text(
            rescale_srt(payload["subtitle"]["text"], dur), encoding="utf-8"
        )
        code, err = await asyncio.to_thread(
            mc.run, _build(ffmpeg, work, images, audio, dur), cwd=work, timeout=900
        )
        out = work / "video.mp4"
        if code != 0 or not out.is_file():
            raise ProviderError(
                ErrorCode.INTERNAL,
                f"ffmpeg dựng video lỗi (mã {code}): {err}",
                hint="Chạy lại; nếu vẫn lỗi, xem chi tiết ở nhật ký paosd",
            )
        return {
            "video": {
                "path": str(out),
                "duration_sec": dur,
                "image_count": len(images),
                "bytes": out.stat().st_size,
            },
            "meta": {"engine": "ffmpeg", "deterministic": False},
        }

    async def cancel(self, call_id: str) -> None:
        pass
