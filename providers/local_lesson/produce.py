# ruff: noqa: PLR2004
"""Từ kịch bản bài học và tiếng nói ra video: khớp môi -> mốc thời gian -> dựng song song -> trộn
tiếng -> tự chấm (ADR-0069)."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from itertools import pairwise
from pathlib import Path
from typing import Any

from providers import jobs, keepwarm
from providers import media_common as mc
from providers.jobs import Pool
from providers.local_lesson import cast, look, props, sound, timeline
from providers.local_studio import audio, qc
from providers.local_toon.produce import _note, _srt, score_line

FPS, SIZE = timeline.FPS, (1080, 1920)
_ROOT = Path(__file__).resolve().parents[2]
_WORKERS = 3
_SHOTS = 9


def check_lesson(lesson: dict[str, Any]) -> None:
    for who in ("you", "other"):
        if lesson["cast"].get(who) not in cast.SPEC:
            raise ValueError(f"không có nhân vật {lesson['cast'].get(who)!r}")
    unknown = [x for x in lesson["things"] if x not in props.names()]
    if unknown or len(lesson["things"]) != 3:
        raise ValueError(f"cần đúng 3 món đồ có trong kho, không vẽ được: {unknown}")


def _voice(ffmpeg: str, source: Path, speed: float, out: Path) -> Any:
    if speed == 1.0:
        return audio.load_audio(ffmpeg, source)
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(source), "-af", f"atempo={speed}", str(out)]
    code, err = mc.run(cmd)
    if code != 0:
        raise RuntimeError(f"đổi tốc độ đọc lỗi: {err}")
    return audio.load_audio(ffmpeg, out)


def plan_for(
    ffmpeg: str, voices: dict[str, dict[str, Any]], work: Path
) -> tuple[dict[str, Any], list[tuple[float, Any]]]:
    spoken: list[tuple[float, Any]] = []

    def say(key: str, start: float, who: str, speed: float) -> dict[str, Any]:
        voice = voices[key]
        samples = _voice(ffmpeg, Path(voice["path"]), speed, work / f"{key}-{speed}.wav")
        cues = voice.get("cues") or []
        line: dict[str, Any] = {
            "who": who, "start": start, "end": start + len(samples) / audio.SR,
            "subtitle": voice["text"], "original": voice["text"],
            "sentences": [c["text"] for c in cues], "cues": [c["duration_sec"] for c in cues],
        }  # fmt: skip
        if voice["language"] == "ja":
            line["words"] = [c.get("words") for c in cues]
        score_line(line, samples, audio.SR, voice["language"])
        spoken.append((start, samples))
        return line

    return timeline.build(say), spoken


def render_part(spec: dict[str, Any], ffmpeg: str) -> None:
    """Chạy trong tiến trình riêng: dựng các đoạn khung hình được giao."""
    from providers.local_lesson.film import Film  # noqa: PLC0415
    from providers.local_studio.gfx import Canvas  # noqa: PLC0415

    surface = Canvas(*SIZE)
    film = Film(spec["job"], surface)
    for first, last, out in spec["parts"]:
        cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba"]
        cmd += ["-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "-", "-c:v", "libx264"]
        cmd += ["-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
        partial = Path(out).with_suffix(".part.mp4")
        encoder = subprocess.Popen(  # noqa: S603
            [*cmd, "-video_track_timescale", "15360", str(partial)], stdin=subprocess.PIPE
        )
        try:
            assert encoder.stdin is not None  # noqa: S101
            for i in range(first, last):
                with surface.surface as canvas:
                    film.draw(canvas, i / FPS)
                encoder.stdin.write(surface.frame().tobytes())
            encoder.stdin.close()
            if encoder.wait(timeout=600) != 0:
                raise RuntimeError("ffmpeg không mã hóa được đoạn hình")
        finally:
            if encoder.poll() is None:
                encoder.kill()
        partial.replace(out)


def _spawn(job: dict[str, Any], parts: list[Any], work: Path, index: int) -> None:
    spec = work / f"part{index}.json"
    spec.write_text(json.dumps({"job": job, "parts": parts}), encoding="utf-8")
    cmd = [sys.executable, "-m", "providers.local_lesson.render_cli", str(spec)]
    code, err = mc.run(cmd, cwd=_ROOT, timeout=3600)
    if code != 0 or not all(Path(p[2]).is_file() for p in parts):
        raise RuntimeError(f"dựng hình lỗi (mã {code}): {err}")


def _render(job: dict[str, Any], work: Path, process: str) -> list[Path]:
    total = round(job["plan"]["seconds"] * FPS)
    marks = [round(total * i / _SHOTS) for i in range(_SHOTS + 1)]
    parts = [(a, b, str(work / f"doan{i:02d}.mp4")) for i, (a, b) in enumerate(pairwise(marks))]
    started = time.time()
    with Pool(max_workers=_WORKERS) as pool:
        running = [pool.submit(_spawn, job, parts[i::_WORKERS], work, i) for i in range(_WORKERS)]
        while not all(r.done() for r in running):
            done = sum(Path(p[2]).is_file() for p in parts)
            _note(process, done=done, total=_SHOTS, new=_SHOTS, seconds=time.time() - started)
            time.sleep(0.7)
    jobs.check()
    for r in running:
        r.result()
    return [Path(p[2]) for p in parts]


def _cover(ffmpeg: str, video: Path, out: Path) -> str:
    cmd = [ffmpeg, "-y", "-v", "error", "-ss", "0.3", "-i", str(video), "-frames:v", "1", str(out)]
    code, _err = mc.run(cmd)
    return str(out) if code == 0 and out.is_file() else ""


def produce(payload: dict[str, Any], process: str = "") -> dict[str, Any]:
    ffmpeg = mc.find_tool("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("Chưa có ffmpeg")
    lesson = payload["lesson"]
    check_lesson(lesson)
    work = mc.new_work_dir()
    plan, spoken = plan_for(ffmpeg, payload["voices"], work)
    keepwarm.ARTIST.stop()  # trả bộ nhớ cho ba tiến trình dựng
    files = _render({"lesson": lesson, "plan": plan}, work, process)
    mix = work / "mix.wav"
    audio.write_wav(mix, sound.track(plan, spoken, int(lesson.get("seed") or 4)))
    listing = work / "doan.txt"
    listing.write_text("".join(f"file '{f.as_posix()}'\n" for f in files), encoding="utf-8")
    final = work / "bai-hoc.mp4"
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing)]
    cmd += ["-i", str(mix), "-map", "0:v", "-map", "1:a", "-c:v", "copy"]
    cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-movflags", "+faststart", "-t", f"{plan['seconds']:.3f}", str(final)]
    code, err = mc.run(cmd, timeout=900)
    if code != 0:
        raise RuntimeError(f"ghép hình và tiếng lỗi: {err}")
    size = {"width": SIZE[0], "height": SIZE[1]}
    report = qc.check(ffmpeg, final, **size, duration=plan["seconds"])
    seen = look.judge(ffmpeg, final)
    faults = report["errors"] + seen["errors"]
    if faults:
        raise RuntimeError("Video không qua bước tự chấm: " + "; ".join(faults))
    srt = work / "bai-hoc.srt"
    lines = sorted(plan["lines"].values(), key=lambda x: x["start"])
    srt.write_text(_srt(lines), encoding="utf-8")
    return {
        "path": str(final),
        "srt_path": str(srt),
        "cover_path": _cover(ffmpeg, final, work / "bia.jpg"),
        "duration_sec": round(plan["seconds"], 2),
        "qc": {**report, "look": seen},
    }
