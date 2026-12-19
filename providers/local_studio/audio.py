# ruff: noqa: PLR2004
"""Âm thanh: nhạc nền và tiếng động SINH BẰNG THUẬT TOÁN (không vướng bản quyền), đặt giọng đọc
đúng cảnh, tự hạ nhạc khi đọc (ducking), fade, chống vỡ tiếng (docs/22 §6)."""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

SR = 44100
_CHORDS = {  # nốt MIDI gốc của vòng hợp âm
    "major": [(60, 64, 67), (55, 59, 62), (57, 60, 64), (53, 57, 60)],  # I V vi IV
    "minor": [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)],  # i VI III VII
}


def _hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _t(seconds: float) -> Any:
    return np.arange(int(seconds * SR)) / SR


def _place(track: Any, sound: Any, at: float, gain: float = 1.0) -> None:
    start = max(0, int(at * SR))
    end = min(len(track), start + len(sound))
    if end > start:
        track[start:end] += sound[: end - start] * gain


def sfx(kind: str, rng: Any) -> Any:
    if kind == "whoosh":
        t = _t(0.45)
        noise = rng.standard_normal(len(t))
        smooth = np.convolve(noise, np.ones(24) / 24, mode="same")
        return smooth * np.sin(np.pi * t / 0.45) ** 2 * 2.2
    if kind == "pop":
        t = _t(0.12)
        return np.sin(2 * np.pi * (520 + 900 * t / 0.12) * t) * np.exp(-t * 32)
    if kind == "riser":
        t = _t(0.9)
        return np.sin(2 * np.pi * (180 + 500 * t**2) * t) * (t / 0.9) ** 2 * 0.6
    if kind == "hit":
        t = _t(0.55)
        body = np.sin(2 * np.pi * 95 * np.exp(-t * 6) * t * 2) * np.exp(-t * 7)
        return body + rng.standard_normal(len(t)) * np.exp(-t * 45) * 0.4
    t = _t(0.7)  # shimmer
    tones = sum(np.sin(2 * np.pi * f * t) for f in (1568, 2093, 2637))
    return tones / 3 * np.exp(-t * 6)


def music(seconds: float, bpm: int, mood: str, drums: bool, seed: int = 1) -> Any:
    rng = np.random.default_rng(seed)
    track = np.zeros(int(seconds * SR) + SR)
    beat = 60.0 / bpm
    chords = _CHORDS.get(mood, _CHORDS["major"])
    shift = int(rng.integers(-3, 4))
    bar = beat * 4
    for i in range(int(seconds / bar) + 1):
        chord = [n + shift for n in chords[i % len(chords)]]
        t = _t(bar * 1.05)
        env = np.minimum(1, t / 0.25) * np.minimum(1, (bar * 1.05 - t) / 0.3)
        pad = sum(
            np.sin(2 * np.pi * _hz(n) * t) + 0.25 * np.sin(4 * np.pi * _hz(n) * t + 0.3)
            for n in chord
        )
        _place(track, pad * env, i * bar, 0.11)
        for b in range(4):  # bass + giai điệu rải
            bt = _t(beat * 0.9)
            bass = np.sin(2 * np.pi * _hz(chord[0] - 24) * bt) * np.exp(-bt * 3.5)
            _place(track, bass, i * bar + b * beat, 0.42)
            for half in range(2):
                note = chord[int(rng.integers(0, 3))] + 12
                pt = _t(beat * 0.45)
                pluck = np.sin(2 * np.pi * _hz(note) * pt) * np.exp(-pt * 9)
                _place(track, pluck, i * bar + (b + half * 0.5) * beat, 0.13)
            if drums:
                if b in (0, 2):
                    _place(track, sfx("hit", rng), i * bar + b * beat, 0.3)
                else:
                    ct = _t(0.14)
                    clap = rng.standard_normal(len(ct)) * np.exp(-ct * 28)
                    _place(track, clap, i * bar + b * beat, 0.12)
                ht = _t(0.05)
                hat = np.diff(rng.standard_normal(len(ht) + 1)) * np.exp(-ht * 90)
                _place(track, hat, i * bar + (b + 0.5) * beat, 0.07)
    track = track[: int(seconds * SR)]
    peak = float(np.max(np.abs(track))) or 1.0
    return track / peak * 0.8


def load_audio(ffmpeg: str, path: Path) -> Any:
    """Bất kỳ định dạng nào ffmpeg đọc được -> mảng mono float 44,1 kHz."""
    cmd = [ffmpeg, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR)]
    cmd += ["-f", "f32le", "-"]
    out = subprocess.run(  # noqa: S603
        cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=120, check=True
    ).stdout
    return np.frombuffer(out, np.float32).astype(np.float64)


def _moving_average(x: Any, window: int) -> Any:
    """Trung bình trượt bằng cộng dồn (np.convolve cửa sổ 0,3s trên cả video mất hàng chục giây)."""
    half = window // 2
    total = np.concatenate(([0.0], np.cumsum(x)))
    idx = np.arange(len(x))
    lo, hi = np.maximum(idx - half, 0), np.minimum(idx + half, len(x))
    return (total[hi] - total[lo]) / window


def mix(
    total: float,
    voices: list[tuple[float, Any]],
    effects: list[tuple[float, str]],
    bed: Any | None,
    seed: int = 1,
) -> tuple[Any, Any]:
    """(bản trộn, riêng phần giọng). Nhạc tự hạ xuống khi có giọng đọc."""
    n = int(total * SR)
    voice = np.zeros(n)
    for at, sound in voices:
        peak = float(np.max(np.abs(sound))) if len(sound) else 0.0
        _place(voice, sound, at, 0.92 / peak if peak > 0 else 1.0)
    out = voice.copy()
    rng = np.random.default_rng(seed)
    for at, kind in effects:
        _place(out, sfx(kind, rng), at, 0.3)
    if bed is not None and len(bed):
        looped = np.resize(bed, n)
        window = int(0.3 * SR)
        loud = _moving_average((np.abs(voice) > 0.02).astype(np.float64), window)
        gain = 0.34 - 0.25 * np.clip(loud * 4, 0, 1)
        fade = np.minimum(1, np.arange(n) / (0.8 * SR)) * np.minimum(
            1, np.arange(n)[::-1] / (1.4 * SR)
        )
        out += looped * gain * fade
    peak = float(np.max(np.abs(out))) or 1.0
    if peak > 0.97:
        out = out * (0.97 / peak)
    return out, voice


def write_wav(path: Path, samples: Any) -> None:
    data = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(data.tobytes())
