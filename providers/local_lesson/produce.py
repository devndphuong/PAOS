# ruff: noqa: PLR2004
"""Từ kịch bản bài học và tiếng nói ra video: khớp môi -> mốc thời gian -> dựng song song -> trộn
tiếng -> tự chấm (ADR-0069)."""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path
from typing import Any

from providers import clips, keepwarm
from providers import media_common as mc
from providers.local_lesson import cast, phrases, props, sound, talk, timeline
from providers.local_studio import audio
from providers.local_toon.produce import _note, _srt, score_line

FPS = timeline.FPS
# Mỗi khung một bố cục riêng; giọng, nhạc và mốc thời gian dùng chung.
_SHAPES = {
    "9:16": ((1080, 1920), "providers.local_lesson.film:Film", ""),
    "16:9": ((1920, 1080), "providers.local_lesson.wide:Wide", "-ngang"),
}
# Mỗi kiểu bài: (khâu xếp thời gian và nhạc, bộ vẽ cho từng khung hình)
_KINDS: dict[str, tuple[Any, dict[str, str]]] = {
    phrases.KIND: (phrases, {"9:16": "providers.local_lesson.phrases:Phrases",
                             "16:9": "providers.local_lesson.phrases:Wide"}),
    talk.KIND: (talk, {"9:16": "providers.local_lesson.talk:Talk",
                       "16:9": "providers.local_lesson.talk:Wide"}),
}  # fmt: skip
_SHOTS = 9


def check_lesson(lesson: dict[str, Any]) -> None:
    kind = lesson.get("kind")
    for who in lesson["cast"] if kind == talk.KIND else ("you", "other"):
        if lesson["cast"].get(who) not in cast.SPEC:
            raise ValueError(f"không có nhân vật {lesson['cast'].get(who)!r}")
    if kind in _KINDS:
        if not (lesson.get("phrases") or lesson.get("turns")):
            raise ValueError("bài chưa có câu nào")
        return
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
    ffmpeg: str, voices: dict[str, dict[str, Any]], work: Path, lesson: dict[str, Any]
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
        if voice["language"] != "vi" and all(c.get("words") for c in cues):
            line["words"] = [c.get("words") for c in cues]
        score_line(line, samples, audio.SR, voice["language"])
        spoken.append((start, samples))
        return line

    if lesson.get("kind") in _KINDS:
        return _KINDS[lesson["kind"]][0].build(say, lesson), spoken
    return timeline.build(say), spoken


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
    plan, spoken = plan_for(ffmpeg, payload["voices"], work, lesson)
    keepwarm.ARTIST.stop()  # trả bộ nhớ cho ba tiến trình dựng
    total = round(plan["seconds"] * FPS)
    marks = [round(total * i / _SHOTS) for i in range(_SHOTS + 1)]
    mix = work / "mix.wav"
    how, painters = _KINDS.get(str(lesson.get("kind") or ""), (sound, {}))
    score = how.track
    audio.write_wav(mix, score(plan, spoken, int(lesson.get("seed") or 4)))

    def note(done: int, total: int, new: int, seconds: float) -> None:
        _note(process, done=done, total=total, new=new, seconds=seconds)

    aspects = payload.get("aspects") or ["9:16"]
    made = []
    for aspect in aspects:
        size, painter, tail = _SHAPES[aspect]
        painter = painters.get(aspect, painter)
        places = payload.get("wide_places") if aspect == "16:9" else None
        job = {"lesson": {**lesson, "places": places or lesson.get("places") or {}}, "plan": plan}
        shots = [clips.Clip(painter, job, size, a, b) for a, b in pairwise(marks)]
        final = work / f"bai-hoc{tail}.mp4"
        report = clips.finish(ffmpeg, shots, mix, final, work, note)
        made.append({
            "aspect": aspect, "path": str(final), "qc": report,
            "cover_path": _cover(ffmpeg, final, work / f"bia{tail}.jpg"),
        })  # fmt: skip
    srt = work / "bai-hoc.srt"
    lines = sorted(plan["lines"].values(), key=lambda x: x["start"])
    srt.write_text(_srt(lines), encoding="utf-8")
    return {
        "videos": made,
        "srt_path": str(srt),
        "duration_sec": round(plan["seconds"], 2),
    }
