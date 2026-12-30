# ruff: noqa: PLR2004
"""Từ kịch bản có mốc thời gian ra video: khẩu hình -> dựng từng cảnh quay (có cache) -> trộn tiếng
-> phụ đề -> kiểm lỗi (ADR-0051)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

from providers import jobs
from providers import media_common as mc
from providers.jobs import Pool
from providers.local_studio import audio, qc
from providers.local_studio.gfx import Canvas
from providers.local_toon import cast3d, foley, lipsync, transcript
from providers.local_toon.stage3d import make_stage

_ROOT = Path(__file__).resolve().parents[2]
_SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}
_WORKERS = 3
_ENGINE = "28"  # đổi khi mã vẽ đổi để cảnh cũ trong cache không bị dùng lại
FPS = 30


def _cache() -> Path:
    base = os.environ.get("PAOS_DATA_DIR")
    path = Path(base) / "cache" / "toon" if base else Path(tempfile.gettempdir()) / "paos-toon"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _delivered(ffmpeg: str, line: dict[str, Any], work: Path) -> Any:
    """Giọng của một câu sau khi đổi cao độ, tốc độ theo nhân vật và cảm xúc."""
    pitch, rate = float(line.get("pitch") or 1), float(line.get("rate") or 1)
    source = Path(line["audio"])
    if abs(pitch - 1) > 0.005 or abs(rate - 1) > 0.005:
        out = work / f"l{line['n']}.wav"
        chain = (
            f"aresample={audio.SR},asetrate={int(audio.SR * pitch)},aresample={audio.SR},"
            f"atempo={rate / pitch:.4f}"
        )
        code, err = mc.run([ffmpeg, "-y", "-v", "error", "-i", str(source), "-af", chain, str(out)])
        if code != 0:
            raise RuntimeError(f"đổi giọng lỗi: {err}")
        source = out
    return audio.load_audio(ffmpeg, source)


def score_line(line: dict[str, Any], samples: Any, rate: int, language: str = "vi") -> None:
    """Gắn khẩu hình, chỗ nhấn và mốc từng từ của phụ đề, tất cả đo từ chính tiếng của câu."""
    level = lipsync.envelope(samples, rate)
    length = len(samples) / rate
    parts = line.get("sentences") or [line["subtitle"]]
    cues = line.get("cues") or [length]
    if len(cues) != len(parts):
        parts, cues = [line["subtitle"]], [length]
    scale = length / (sum(cues) or 1)
    words: list[dict[str, Any]] = []
    chunks: list[list[dict[str, Any]]] = []
    at = 0.0
    sounds = line.pop("sounds", None) or []
    if len(sounds) != len(parts):
        sounds = [None] * len(parts)
    reads = line.pop("words", None) or []
    if len(reads) != len(parts):
        reads = [None] * len(parts)
    limits = lipsync.WORD_LIMITS if any(reads) else lipsync.LIMITS
    for text, seconds, spoken, read in zip(parts, cues, sounds, reads, strict=True):
        said = lipsync.words_on_voice(text, level, at, at + seconds * scale, language, spoken, read)
        words += said
        chunks += lipsync.phrases(said, limits.get(language, 9))
        at += seconds * scale
    opening, wide = lipsync.mouth(level, words)
    stress = np.convolve(level, np.ones(13) / 13, "same")
    line["open"] = [round(float(x), 3) for x in opening]
    line["wide"] = [round(float(x), 2) for x in wide]
    line["stress"] = [round(float(x), 2) for x in stress]
    line["chunks"] = chunks


def _srt(lines: list[dict[str, Any]], second: bool = False) -> str:
    def stamp(sec: float) -> str:
        ms = max(0, round(sec * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    rows = []
    for line in lines:
        for chunk in line["chunks"]:
            a, b = line["start"] + chunk[0]["start"], line["start"] + chunk[-1]["end"]
            text = lipsync.joined(chunk)
            if second and chunk is line["chunks"][0]:
                b = line["end"] if len(line["chunks"]) == 1 else b
                text += f"\n{line['original']}"
            rows.append(f"{len(rows) + 1}\n{stamp(a)} --> {stamp(b)}\n{text}\n")
    return "\n".join(rows)


def snap(shots: list[dict[str, Any]], total: float) -> list[dict[str, Any]]:
    """Mốc cắt nằm đúng khung hình: hình và tiếng không trôi lệch dù có nhiều cảnh."""
    marks = [round(s["start"] * FPS) for s in shots] + [round(total * FPS)]
    out = []
    for shot, a, b in zip(shots, marks, marks[1:], strict=False):
        if b > a:
            out.append({**shot, "start": a / FPS, "end": b / FPS, "frames": b - a})
    out[-1]["last"] = True
    return out


def _key(job: dict[str, Any], shot: dict[str, Any]) -> str:
    """Cảnh quay chỉ phải dựng lại khi thứ xuất hiện trong nó đổi."""
    scene = job["scenes"][shot["scene"]]
    # lời nói sau khi cảnh quay kết thúc không ảnh hưởng nó: sửa câu cuối thì cảnh đầu giữ nguyên
    until = min(scene["end"], shot["end"] + 0.5)
    lines = [x for x in job["lines"] if scene["start"] <= x["start"] < until]
    scene = {k: v for k, v in scene.items() if k != "end"}
    cards = [c for c in job["cards"] if c["start"] < until and c["end"] > shot["start"]]
    place = next(p for p in job["places"] if p["id"] == scene["place"])
    raw = json.dumps(
        [
            _ENGINE, {k: v for k, v in shot.items() if k != "number"}, scene, lines, place,
            job["characters"], job["style"], job["energy"],
            job["width"], job["height"], job["fps"], job["subtitles"], job["captions"],
            job["language"], cards,
        ],
        sort_keys=True,
    )  # fmt: skip
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def render_shots(spec: dict[str, Any], ffmpeg: str) -> None:
    """Chạy trong tiến trình riêng: dựng các cảnh quay được giao, mỗi cảnh một file."""
    job = spec["job"]
    surface = Canvas(job["width"], job["height"])
    stage = make_stage(job, surface)
    fps = int(job["fps"])
    for shot, out in spec["shots"]:
        target = Path(out)
        partial = target.with_name(target.stem + ".part.mp4")
        cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba"]
        cmd += ["-s", f"{job['width']}x{job['height']}", "-r", str(fps), "-i", "-"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p"]
        cmd += ["-r", str(FPS), "-g", str(FPS * 2), "-video_track_timescale", "15360", str(partial)]
        encoder = subprocess.Popen(cmd, stdin=subprocess.PIPE)  # noqa: S603
        try:
            assert encoder.stdin is not None  # noqa: S101
            for i in range(max(1, round(shot["frames"] * fps / FPS))):
                stage.draw(shot, shot["start"] + i / fps)
                encoder.stdin.write(surface.frame().tobytes())
            encoder.stdin.close()
            if encoder.wait(timeout=600) != 0:
                raise RuntimeError("ffmpeg không mã hóa được cảnh")
        finally:
            if encoder.poll() is None:
                encoder.kill()
        partial.replace(target)


def _note(process: str, **what: Any) -> None:
    """Tiến độ dựng cho màn theo dõi: một file nhỏ mỗi việc, ghi xong mới đổi tên."""
    if not process:
        return
    folder = _cache() / "progress"
    folder.mkdir(exist_ok=True)
    partial = folder / f"{process}.part"
    partial.write_text(json.dumps(what), encoding="utf-8")
    # màn hình có thể đang đọc đúng tệp này: Windows không cho ghi đè, bỏ qua một nhịp là xong
    with contextlib.suppress(OSError):
        partial.replace(folder / f"{process}.json")


def progress(process: str) -> dict[str, Any]:
    try:
        return dict(json.loads((_cache() / "progress" / f"{process}.json").read_text("utf-8")))
    except (OSError, ValueError):
        return {}


def _spawn(job: dict[str, Any], shots: list[Any], work: Path, index: int) -> None:
    spec = work / f"part{index}.json"
    spec.write_text(json.dumps({"job": job, "shots": shots}), encoding="utf-8")
    code, err = mc.run(
        [sys.executable, "-m", "providers.local_toon.render_cli", str(spec)],
        cwd=_ROOT,
        timeout=3600,
    )
    if code != 0 or not all(Path(out).is_file() for _, out in shots):
        raise RuntimeError(f"dựng cảnh quay lỗi (mã {code}): {err}")


def _rescue(job: dict[str, Any], todo: list[Any], work: Path) -> tuple[dict[str, Path], list[int]]:
    """Cảnh hỏng được dựng lại riêng từng cảnh; vẫn hỏng thì bỏ hành động, giữ lời và hình.

    Bản đã bỏ bớt không vào kho đệm, để lần sau vẫn thử dựng đầy đủ."""
    simple = {**job, "lines": [{**x, "act": None} for x in job["lines"]]}
    changed: list[int] = []
    swap: dict[str, Path] = {}
    for i, (shot, out) in enumerate(x for x in todo if not Path(x[1]).is_file()):
        try:
            _spawn(job, [(shot, out)], work, 100 + i)
        except RuntimeError:
            plain = {**shot, "kind": "two" if shot["kind"] == "action" else shot["kind"]}
            swap[out] = work / f"plain{i}.mp4"
            _spawn(simple, [(plain, str(swap[out]))], work, 200 + i)
            changed.append(int(shot.get("number", 0)))
    return swap, changed


def _render_all(
    job: dict[str, Any], shots: list[dict[str, Any]], work: Path, process: str = ""
) -> tuple[list[Path], list[int]]:
    cache = _cache()
    files = [cache / f"{_key(job, s)}.mp4" for s in shots]
    todo = [(s, str(f)) for s, f in zip(shots, files, strict=True) if not f.is_file()]
    todo.sort(key=lambda x: -x[0]["frames"])
    groups: list[list[Any]] = [[] for _ in range(min(_WORKERS, len(todo)))]
    for item in todo:  # chia đều theo số khung hình
        min(groups, key=lambda g: sum(x[0]["frames"] for x in g)).append(item)
    if not groups:
        return files, []
    total = len({str(f) for f in files})
    started = time.time()
    with Pool(max_workers=len(groups)) as pool:
        running = [pool.submit(_spawn, job, g, work, i) for i, g in enumerate(groups)]
        while not all(r.done() for r in running):
            done = sum(f.is_file() for f in set(files))
            _note(process, done=done, total=total, new=len(todo), seconds=time.time() - started)
            time.sleep(0.7)
    jobs.check()
    failed = [r for r in running if r.exception() is not None]
    swap, changed = _rescue(job, todo, work) if failed else ({}, [])
    files = [swap.get(str(f), f) for f in files]
    _note(process, done=total, total=total, new=len(todo), seconds=time.time() - started)
    return files, changed


def produce(  # noqa: PLR0915 — một dây chuyền thẳng từ kịch bản tới file
    payload: dict[str, Any], process: str = ""
) -> dict[str, Any]:
    ffmpeg = mc.find_tool("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("Chưa có ffmpeg")
    if payload.get("style") == "anime3d" and not cast3d.ready():
        raise RuntimeError("Chưa tải nhân vật 3D (python -m providers.local_toon.cast3d)")
    total = round(float(payload["seconds"]) * FPS) / FPS
    preview = bool(payload.get("preview"))
    width, height = _SIZES[payload.get("aspect") or "16:9"]
    if payload.get("quality") == 720:
        width, height = width * 2 // 3, height * 2 // 3
    if preview:
        width, height = width // 2, height // 2
    whole = (width, height)
    listed = (payload.get("captions") or {}).get("look") == "full" and payload.get(
        "subtitles", True
    )
    if listed:  # hình chỉ chiếm một phần khung, phần còn lại là bảng lời thoại
        width, height = transcript.windows(width, height)[0]
    work = mc.new_work_dir()
    lines = [dict(x) for x in payload["lines"]]
    language = str(payload.get("language") or "vi")
    captions = payload.get("captions") or {}
    voices = []
    for line in lines:
        sound = _delivered(ffmpeg, line, work)
        score_line(line, sound, audio.SR, language)
        voices.append((line["start"], sound, float(line.get("gain") or 1)))
        line.pop("audio")  # đường dẫn không ảnh hưởng hình vẽ, không để nó làm hỏng cache
    job = {
        "style": payload.get("style") or "anime",
        "energy": payload.get("energy") or 1.0,
        "subtitles": payload.get("subtitles", True) and not listed,
        "captions": captions,
        "language": language,
        "cards": payload.get("cards") or [],
        "characters": payload["characters"],
        "places": payload["places"],
        "scenes": _with_people(payload["scenes"], lines, payload["characters"]),
        "lines": lines,
        "width": width,
        "height": height,
        "fps": 15 if preview else FPS,
    }
    shots = snap(payload["shots"], total)
    shots = [{**s, "number": i + 1} for i, s in enumerate(shots)]
    files, changed = _render_all(job, shots, work, process)
    listing = work / "shots.txt"
    listing.write_text("".join(f"file '{f.as_posix()}'\n" for f in files), encoding="utf-8")
    sound_path = _soundtrack(ffmpeg, payload, voices, total, work)
    final = work / "hoat-hinh.mp4"
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing)]
    if listed:
        joined = work / "ghep.mp4"
        transcript.render(ffmpeg, job, lines, listing, joined, whole, total, int(job["fps"]))
        cmd = [ffmpeg, "-y", "-v", "error", "-i", str(joined)]
        width, height = whole
    cmd += ["-i", str(sound_path), "-map", "0:v", "-map", "1:a", "-c:v", "copy"]
    cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-movflags", "+faststart", "-t", f"{total:.3f}", str(final)]
    subprocess.run(  # noqa: S603
        cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=900, check=True
    )
    srt = work / "hoat-hinh.srt"
    srt.write_text(_srt(lines, bool(captions.get("second"))), encoding="utf-8")
    report = qc.check(ffmpeg, final, width=width, height=height, duration=total)
    if report["errors"]:
        raise RuntimeError("Video không qua kiểm tra: " + "; ".join(report["errors"]))
    return {
        "path": str(final),
        "srt_path": str(srt),
        "duration_sec": round(total, 2),
        "qc": {**report, "simplified": changed},
    }


def _with_people(
    scenes: list[dict[str, Any]], lines: list[dict[str, Any]], cast: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Ai có mặt ở cảnh nào, theo thứ tự cố định để không ai đổi chỗ giữa các cảnh."""
    order = [p["name"] for p in cast if not p.get("offscreen")]
    out = []
    for scene in scenes:
        inside = [x for x in lines if scene["start"] <= x["start"] < scene["end"]]
        here = {x["speaker"] for x in inside} | {x.get("to") for x in inside}
        here |= {n for x in inside for n in x.get("shows") or []}
        here |= {(x.get("act") or {}).get(k) for x in inside for k in ("character", "target")}
        out.append({**scene, "people": [n for n in order if n in here]})
    return out


def _soundtrack(
    ffmpeg: str,
    payload: dict[str, Any],
    voices: list[tuple[float, Any, float]],
    total: float,
    work: Path,
) -> Path:
    choice = str(payload.get("music") or "auto")
    bed = None
    if choice == "auto":
        bed = audio.music(total, 84, payload.get("mood") or "major", False, 3) * 0.7
    elif choice != "none" and Path(choice).is_file():
        bed = audio.load_audio(ffmpeg, Path(choice))
    # audio.mix san bằng đỉnh từng câu; độ lớn theo cảm xúc áp trước bằng cách trộn riêng
    track = np.zeros(int(total * audio.SR) + 1)
    for at, sound, gain in voices:
        peak = float(np.max(np.abs(sound))) if len(sound) else 0.0
        i = int(at * audio.SR)
        piece = sound[: max(0, len(track) - i)]
        track[i : i + len(piece)] += piece * (0.8 * gain / peak if peak > 0 else 1.0)
    if payload.get("sounds", True):
        track += foley.track(payload["lines"], len(track))
    mixed, _voice = audio.mix(total, [(0.0, track)], [], bed, 3)
    path = work / "mix.wav"
    audio.write_wav(path, mixed)
    return path
