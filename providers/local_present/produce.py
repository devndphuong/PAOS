# ruff: noqa: PLR2004
"""Kịch bản một nội dung -> các cảnh độc lập -> video, ảnh bìa, bộ ảnh (ADR-0071)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from providers import clips, keepwarm
from providers import media_common as mc
from providers.local_lesson import sound
from providers.local_present.stage import ANSWER_SECONDS, PALETTES, Stage
from providers.local_studio import audio
from providers.local_studio.music import compose_track
from providers.local_toon.produce import _note, _srt, score_line

FPS, SIZES = clips.FPS, {"9:16": (1080, 1920), "16:9": (1920, 1080)}
_PAINTER = "providers.local_present.stage:Stage"
KINDS = frozenset(Stage._KINDS)
_LEAD, _TAIL, _SHORTEST = 0.1, 0.22, 2.2


def check(payload: dict[str, Any]) -> None:
    scenes, look = payload["scenes"], payload["look"]
    wrong = [s["kind"] for s in scenes if s["kind"] not in KINDS]
    if wrong:
        raise ValueError(f"không có cách bày cảnh {', '.join(wrong)}")
    if look["palette"] not in PALETTES:
        raise ValueError(f"không có bảng màu {look['palette']}")
    if scenes[0]["id"] != "hook" or len({s["id"] for s in scenes}) != len(scenes):
        raise ValueError("cảnh đầu phải là hook và không trùng mã cảnh")


def timeline(ffmpeg: str, payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[Any]]:
    """Độ dài từng cảnh đo từ chính tiếng đọc; mốc trong cảnh tính từ 0 để cảnh độc lập nhau."""
    out, spoken, at = [], [], 0.0
    scenes = payload["scenes"]
    keys = [s["key"] for s in scenes if s["id"].startswith("p")]
    # Chỉ tóm tắt khi mọi ý đều nên nhớ: câu đố, hiểu lầm, so sánh có ý sai hoặc ý trung gian.
    useful = all(s["kind"] in ("step", "true") for s in scenes[1:-1])
    shown = ("versus", "cta") if useful else ("versus",)
    for n, scene in enumerate(scenes):
        voice = payload["voices"][scene["id"]]
        samples = audio.load_audio(ffmpeg, Path(voice["path"]))
        cues = voice.get("cues") or []
        line: dict[str, Any] = {
            "who": "host", "start": _LEAD, "end": _LEAD + len(samples) / audio.SR,
            "subtitle": voice["text"], "original": voice["text"],
            "sentences": [c["text"] for c in cues], "cues": [c["duration_sec"] for c in cues],
        }  # fmt: skip
        score_line(line, samples, audio.SR, "vi")
        length = max(_SHORTEST, line["end"] + _TAIL)
        if scene["kind"] == "count":
            length += ANSWER_SECONDS
        if scene["kind"] == "cta":
            length += 0.7
        length = round(length * FPS) / FPS
        known = payload.get("pictures") or {}
        wanted = ("p1", "p2") if scene["kind"] == "versus" else ("hook", scene["id"])
        out.append({
            **scene, "n": n if n < len(scenes) - 1 else 0, "total": len(scenes) - 2, "line": line,
            "seconds": length, "at": round(at, 3),
            "keys": keys if scene["kind"] in shown else [],
            "cut": round(min(1.5, length * 0.45), 2),
            "pictures": {k: known[k] for k in wanted if k in known},
        })  # fmt: skip
        spoken.append((at + _LEAD, samples))
        at += length
    for scene in out:
        scene["whole"] = round(at, 3)
    return out, spoken


def _own(scene: dict[str, Any]) -> dict[str, Any]:
    """Chỉ dữ liệu của riêng cảnh: sửa một cảnh thì khóa của các cảnh khác không đổi."""
    return {k: v for k, v in scene.items() if k not in ("at", "whole")}


def _sound(scenes: list[dict[str, Any]], spoken: list[Any], look: dict[str, Any]) -> Any:
    seconds, rng = scenes[0]["whole"], np.random.default_rng(1)
    starts = [(s["at"], s["kind"]) for s in scenes]
    effects = [(at - 0.12, "whoosh") for at, _ in starts[1:]]
    effects += [(at + 0.3, "pop") for at, kind in starts if kind in ("step", "versus", "true")]
    effects += [(at, "shimmer") for at, kind in starts if kind in ("reveal", "cta")]
    effects.append((scenes[0]["cut"], "pop"))
    bed = np.array(compose_track(look.get("music") or "cute", seconds, int(look["seed"]))[0]) * 0.8
    out = np.array(audio.mix(seconds, spoken, effects, bed, 3)[0])

    def add(when: float, made: Any, gain: float = 1.0) -> None:
        i = max(0, int(when * audio.SR))
        piece = made[: max(0, len(out) - i)]
        out[i : i + len(piece)] += piece * gain

    add(0, sound._boom(rng, 0.55), 0.7)
    for scene in scenes:
        if scene["kind"] == "false":
            add(scene["at"] + 0.3, sound._buzz())
        if scene["kind"] == "count":
            end = scene["at"] + scene["seconds"]
            for i in range(3):
                add(end - ANSWER_SECONDS + i, sound._tick(1250 if i < 2 else 1600))
    return np.clip(out, -1, 1)


def produce(payload: dict[str, Any], process: str = "") -> dict[str, Any]:
    ffmpeg = mc.find_tool("ffmpeg")
    if ffmpeg is None:
        raise RuntimeError("Chưa có ffmpeg")
    check(payload)
    work, look = mc.new_work_dir(), payload["look"]
    scenes, spoken = timeline(ffmpeg, payload)
    keepwarm.ARTIST.stop()  # trả bộ nhớ cho các tiến trình dựng
    mix = work / "mix.wav"
    audio.write_wav(mix, _sound(scenes, spoken, look))
    drawn = {k: look.get(k) or "" for k in ("palette", "host")}
    videos = []

    def note(done: int, total: int, new: int, seconds: float) -> None:
        _note(process, done=done, total=total, new=new, seconds=seconds)

    for aspect in payload["aspects"]:
        shots = [
            clips.Clip(
                _PAINTER, {"scene": _own(s), "look": drawn}, SIZES[aspect], 0,
                round(s["seconds"] * FPS),
                still=round(0.6 if s["id"] == "hook" else s["seconds"] * 0.62, 2),
            )
            for s in scenes
        ]  # fmt: skip
        out = work / f"video-{aspect.replace(':', 'x')}.mp4"
        report = clips.finish(ffmpeg, shots, mix, out, work, note)
        videos.append({
            "aspect": aspect, "path": str(out), "cover_path": str(shots[0].image),
            "stills": [str(c.image) for c in shots], "qc": report,
        })  # fmt: skip
    srt = work / "phu-de.srt"
    lines = [
        {**s["line"], "start": s["at"] + _LEAD, "end": s["at"] + s["line"]["end"]} for s in scenes
    ]
    srt.write_text(_srt(lines), encoding="utf-8")
    return {
        "path": videos[0]["path"], "srt_path": str(srt), "duration_sec": scenes[0]["whole"],
        "videos": videos,
    }  # fmt: skip
