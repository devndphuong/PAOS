"""LocalFfmpegAdapter — DỰNG VIDEO THẬT (.mp4, H.264 + AAC, 1280x720) bằng ffmpeg trên máy.

Ghép: các cảnh (chia đều thời lượng giọng đọc) + file giọng đọc + phụ đề ĐỐT VÀO hình. Cảnh là
ảnh của người dùng (phóng/thu nhẹ), clip của người dùng (lặp nếu ngắn) hoặc thẻ chữ.
Phụ đề do provider phụ đề ước lượng theo tốc độ đọc trung bình nên khi dựng được CO GIÃN lại cho
khớp thời lượng THẬT của giọng đọc. Không có ảnh (chế độ degraded, LOC-05) → nền trơn có chữ."""

from __future__ import annotations

import asyncio
import re
import shutil
from pathlib import Path
from typing import Any

from providers import media_common as mc
from providers.fonts import family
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
    f"FontName={family('Segoe UI')},FontSize=20,PrimaryColour=&H00FFFFFF&,"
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


def _input_args(scene: tuple[Path, str], per: float) -> list[str]:
    path, kind = scene
    if kind == "clip":  # lặp lại nếu clip ngắn hơn thời lượng cảnh
        return ["-stream_loop", "-1", "-t", f"{per:.3f}", "-i", path.name]
    if kind == "photo":  # 1 khung hình, zoompan sinh ra chuyển động
        return ["-i", path.name]
    return ["-loop", "1", "-t", f"{per:.3f}", "-i", path.name]


def _fit_blurred(i: int, width: int, height: int) -> str:
    """Đặt trọn khung hình gốc lên nền chính nó được làm mờ: ảnh dọc/vuông không bị cắt mất
    sản phẩm, cũng không có viền đen."""
    return (
        f"[{i}:v]split[a{i}][b{i}];"
        f"[a{i}]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},boxblur=24:2,eq=brightness=-0.12[bg{i}];"
        f"[b{i}]scale={width}:{height}:force_original_aspect_ratio=decrease[fg{i}];"
        f"[bg{i}][fg{i}]overlay=(W-w)/2:(H-h)/2"
    )


def _scene_filter(i: int, kind: str, per: float) -> str:
    tail = f"setsar=1,format=yuv420p,trim=duration={per:.3f},setpts=PTS-STARTPTS[v{i}]"
    if kind == "clip":
        return f"{_fit_blurred(i, _W, _H)},fps={_FPS},{tail}"
    if kind == "photo":
        # Dựng khung ở độ phân giải gấp đôi rồi mới zoom: zoompan không bị rung hình.
        frames = max(2, round(per * _FPS) + 1)
        step = 0.12 / frames  # phóng tối đa ~12% trong suốt cảnh
        zoom = f"1+{step:.6f}*on" if i % 2 == 0 else f"1.12-{step:.6f}*on"  # xen kẽ vào/ra
        return (
            f"{_fit_blurred(i, _W * 2, _H * 2)},"
            f"zoompan=z='{zoom}':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":s={_W}x{_H}:fps={_FPS},{tail}"
        )
    return (
        f"[{i}:v]scale={_W}:{_H}:force_original_aspect_ratio=decrease,"
        f"pad={_W}:{_H}:(ow-iw)/2:(oh-ih)/2,fps={_FPS},{tail}"
    )


def _build(
    ffmpeg: str, work: Path, scenes: list[tuple[Path, str]], audio: Path, dur: float
) -> list[str]:
    cmd = [ffmpeg, "-y", "-v", "error"]
    n = max(len(scenes), 1)
    per = dur / n
    if scenes:
        for scene in scenes:
            cmd += _input_args(scene, per)
    else:
        cmd += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", f"color=c=0x16213e:s={_W}x{_H}"]
    cmd += ["-i", audio.name]
    kinds = [kind for _, kind in scenes] or ["card"]
    parts = [_scene_filter(i, kind, per) for i, kind in enumerate(kinds)]
    chain = "".join(f"[v{i}]" for i in range(n))
    parts.append(f"{chain}concat=n={n}:v=1:a=0[vc]")
    parts.append(f"[vc]subtitles=sub.srt:force_style='{_STYLE}'[v]")
    cmd += ["-filter_complex", ";".join(parts), "-map", "[v]", "-map", f"{n}:a"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p"]
    # Khóa khung mỗi 2 giây: tua/xem trên trình duyệt mượt, không phải chờ.
    cmd += ["-g", str(_FPS * 2)]
    cmd += ["-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", "video.mp4"]
    return cmd


def _collect_scenes(items: list[dict[str, Any]], work: Path) -> list[tuple[Path, str]]:
    scenes: list[tuple[Path, str]] = []
    for i, item in enumerate(items):
        src = Path(item["path"]) if item.get("path") else None
        if src is not None and src.is_file():
            dst = work / f"img{i}{src.suffix.lower()}"
            shutil.copyfile(src, dst)
            scenes.append((dst, str(item.get("kind") or "card")))
    return scenes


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
        scenes = await asyncio.to_thread(_collect_scenes, payload.get("images") or [], work)
        (work / "sub.srt").write_text(
            rescale_srt(payload["subtitle"]["text"], dur), encoding="utf-8"
        )
        code, err = await asyncio.to_thread(
            mc.run, _build(ffmpeg, work, scenes, audio, dur), cwd=work, timeout=900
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
                "image_count": len(scenes),
                "bytes": out.stat().st_size,
            },
            "meta": {"engine": "ffmpeg", "deterministic": False},
        }

    async def cancel(self, call_id: str) -> None:
        pass
