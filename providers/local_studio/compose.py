"""Ghép cả video: timeline theo giọng đọc -> dựng từng cảnh song song (có cache) -> nối ->
trộn âm thanh -> phụ đề .srt -> kiểm lỗi (docs/22 §7). Chạy đồng bộ, gọi qua `to_thread`."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from providers import media_common as mc
from providers.local_studio import audio, qc
from providers.local_studio.gfx import caption_chunks, word_timings
from providers.local_studio.style import style_of

_ROOT = Path(__file__).resolve().parents[2]
_SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
_VOICE_LEAD = 0.15
_WORKERS = 3
_ENGINE_VERSION = "5"  # đổi khi mã vẽ đổi để cache cũ không bị dùng lại


def size_of(aspect: str, preview: bool) -> tuple[int, int, int]:
    w, h = _SIZES.get(aspect, _SIZES["9:16"])
    return (w // 2, h // 2, 15) if preview else (w, h, 30)


def build_timeline(
    storyboard: dict[str, Any], voices: dict[str, dict[str, Any]], files: dict[str, str]
) -> tuple[list[dict[str, Any]], float]:
    """Độ dài mỗi cảnh = đủ cho giọng đọc (không câu nào bị cắt), không ngắn hơn mẫu."""
    style = style_of(storyboard.get("template", "product"))
    scenes, start = [], 0.0
    motions = style.motions
    for i, raw in enumerate(storyboard["scenes"]):
        scene = dict(raw)
        voice = voices.get(scene["id"], {})
        voice_sec = float(voice.get("duration_sec") or 0)
        wanted = float(scene.get("duration") or 0)
        need = voice_sec + _VOICE_LEAD + 0.45 if voice_sec else 0.0
        duration = max(need, wanted or style.min_scene)
        fps_step = 1 / 30
        scene["duration"] = round(round(duration / fps_step) * fps_step, 4)
        scene["voice_duration"] = voice_sec
        scene["voice_path"] = voice.get("path")
        scene["start"] = round(start, 4)
        scene["path"] = files.get(str(scene.get("media") or ""))
        scene["box"] = (storyboard.get("boxes") or {}).get(str(scene.get("media") or ""))
        scene.setdefault("motion", motions[i % len(motions)])
        start += scene["duration"]
        scenes.append(scene)
    return scenes, round(start, 4)


def _scene_key(job: dict[str, Any]) -> str:
    scene = dict(job["scene"])
    scene.pop("voice_path", None)  # đường dẫn tạm đổi mỗi lần, nội dung nằm ở voice/duration
    stamp = ""
    if scene.get("path") and Path(scene["path"]).is_file():
        stat = Path(scene["path"]).stat()
        stamp = f"{stat.st_size}:{stat.st_mtime_ns}"
    raw = json.dumps({**job, "scene": scene, "media": stamp, "v": _ENGINE_VERSION}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _cache_dir() -> Path:
    base = os.environ.get("PAOS_DATA_DIR")
    path = Path(base) / "cache" / "studio" if base else Path(tempfile.gettempdir()) / "paos-studio"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _render(job: dict[str, Any], out: Path, work: Path) -> list[str]:
    """Mỗi cảnh một tiến trình riêng: ngữ cảnh GPU không dính vào paosd, sập cũng không kéo theo."""
    spec = work / f"{out.stem}.json"
    spec.write_text(json.dumps({"job": job, "out": str(out)}), encoding="utf-8")
    code, err = mc.run(
        [sys.executable, "-m", "providers.local_studio.render_cli", str(spec)],
        cwd=_ROOT,
        timeout=900,
    )
    result = spec.with_suffix(".result.json")
    if code != 0 or not out.is_file() or not result.is_file():
        raise RuntimeError(f"Dựng cảnh {job['scene']['id']} lỗi (mã {code}): {err}")
    return list(json.loads(result.read_text(encoding="utf-8"))["warnings"])


def _srt(scenes: list[dict[str, Any]]) -> str:
    def stamp(sec: float) -> str:
        ms = round(sec * 1000)
        h, ms = divmod(ms, 3_600_000)
        m, ms = divmod(ms, 60_000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    cues: list[str] = []
    for scene in scenes:
        words = word_timings(str(scene.get("voice") or ""), scene["voice_duration"], _VOICE_LEAD)
        for chunk in caption_chunks(words):
            a = scene["start"] + chunk[0]["start"]
            b = scene["start"] + chunk[-1]["end"]
            text = " ".join(w["w"] for w in chunk)
            cues.append(f"{len(cues) + 1}\n{stamp(a)} --> {stamp(b)}\n{text}\n")
    return "\n".join(cues)


def _soundtrack(
    ffmpeg: str,
    storyboard: dict[str, Any],
    scenes: list[dict[str, Any]],
    files: dict[str, str],
    total: float,
    work: Path,
) -> tuple[Path, Path]:
    style = style_of(storyboard.get("template", "product"))
    seed = int(storyboard.get("seed") or 1)
    voices, effects = [], []
    for i, scene in enumerate(scenes):
        if scene.get("voice_path") and Path(scene["voice_path"]).is_file():
            sound = audio.load_audio(ffmpeg, Path(scene["voice_path"]))
            voices.append((scene["start"] + _VOICE_LEAD, sound))
        if storyboard.get("sfx", True):
            if i:
                effects.append((max(0.0, scene["start"] - 0.2), "whoosh"))
            if scene.get("price") or scene.get("cta"):
                effects.append((scene["start"] + 0.65, "pop"))
            if scene.get("role") == "hook":
                effects.append((scene["start"] + 0.1, "hit"))
            if scene.get("role") == "cta":
                effects.append((scene["start"] + 0.2, "shimmer"))
    choice = str(storyboard.get("music") or "auto")
    bed = None
    if choice == "auto":
        bed = audio.music(total, style.bpm, style.mood, style.drums, seed)
    elif choice != "none" and choice in files:
        bed = audio.load_audio(ffmpeg, Path(files[choice]))
    mixed, voice = audio.mix(total, voices, effects, bed, seed)
    mix_path, voice_path = work / "mix.wav", work / "voiceover.wav"
    audio.write_wav(mix_path, mixed)
    audio.write_wav(voice_path, voice)
    return mix_path, voice_path


def compose(payload: dict[str, Any]) -> dict[str, Any]:  # noqa: PLR0915
    ffmpeg = mc.find_tool("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("Chưa có ffmpeg")
    storyboard = payload["storyboard"]
    files: dict[str, str] = payload.get("files") or {}
    voices: dict[str, dict[str, Any]] = payload.get("voices") or {}
    preview = bool(payload.get("preview"))
    for voice in voices.values():  # giọng tự thu chưa biết độ dài
        if voice.get("path") and not voice.get("duration_sec"):
            sound = audio.load_audio(ffmpeg, Path(voice["path"]))
            voice["duration_sec"] = round(len(sound) / audio.SR, 3)
    width, height, fps = size_of(str(storyboard.get("aspect") or "9:16"), preview)
    scenes, total = build_timeline(storyboard, voices, files)
    work = mc.new_work_dir()
    cache = _cache_dir()

    jobs: list[tuple[dict[str, Any], Path]] = []
    for scene in scenes:
        job = {
            "scene": scene,
            "template": storyboard.get("template", "product"),
            "brand": storyboard.get("brand", ""),
            "ticker": storyboard.get("ticker", ""),
            "subtitles": storyboard.get("subtitles", True),
            "seed": storyboard.get("seed", 1),
            "width": width,
            "height": height,
            "fps": fps,
            "total": total,
        }
        if storyboard.get("logo") in files:
            job["logo"] = files[storyboard["logo"]]
        jobs.append((job, cache / f"{_scene_key(job)}.mp4"))

    warnings: list[str] = []
    clock = [time.monotonic()]
    missing = [(job, out) for job, out in jobs if not out.is_file()]
    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        for result in pool.map(lambda x: _render(x[0], x[1], work), missing):
            warnings.extend(result)

    clock.append(time.monotonic())
    listing = work / "scenes.txt"
    listing.write_text("".join(f"file '{out.as_posix()}'\n" for _, out in jobs), encoding="utf-8")
    mix_path, voice_path = _soundtrack(ffmpeg, storyboard, scenes, files, total, work)
    final = work / "video.mp4"
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing)]
    cmd += ["-i", str(mix_path), "-map", "0:v", "-map", "1:a", "-c:v", "copy"]
    cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-shortest", "-movflags", "+faststart", str(final)]
    subprocess.run(  # noqa: S603
        cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=600, check=True
    )
    clock.append(time.monotonic())
    srt = work / "video.srt"
    srt.write_text(_srt(scenes), encoding="utf-8")
    report = qc.check(ffmpeg, final, width=width, height=height, duration=total)
    report["warnings"] += warnings
    clock.append(time.monotonic())
    report["seconds"] = {
        k: round(b - a, 1)
        for k, a, b in zip(
            ("dung_canh", "am_thanh_va_ghep", "kiem_loi"), clock, clock[1:], strict=False
        )
    }
    report["scenes_rendered"] = len(missing)
    report["scenes_cached"] = len(jobs) - len(missing)
    if report["errors"]:
        raise RuntimeError("Video không qua kiểm tra: " + "; ".join(report["errors"]))
    return {
        "path": str(final),
        "srt_path": str(srt),
        "voice_path": str(voice_path) if voices else None,
        "duration_sec": total,
        "qc": report,
    }
