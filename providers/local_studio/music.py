"""Nhạc theo phong cách, SINH BẰNG THUẬT TOÁN (dùng thương mại được), kèm lưới nhịp để cắt cảnh
đúng phách; và dò nhịp cho file nhạc người dùng đưa vào (ADR-0046).

Không tải "âm thanh đang viral": phần lớn có bản quyền, tài khoản bán hàng không được tự nhúng."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from providers.local_studio.audio import SR, _hz, _place, _t, sfx


@dataclass(frozen=True)
class Groove:
    bpm: int
    chords: tuple[tuple[int, ...], ...]
    kick: tuple[float, ...]  # vị trí trong ô nhịp 4 phách
    snare: tuple[float, ...]
    hat_step: float
    pad: float
    pluck: float
    bass: float
    vinyl: float = 0.0


_MAJ = ((60, 64, 67, 71), (57, 60, 64, 67), (53, 57, 60, 64), (55, 59, 62, 65))
_MIN = ((57, 60, 64, 67), (53, 57, 60, 64), (48, 52, 55, 59), (55, 59, 62, 65))

GROOVES: dict[str, Groove] = {
    "fashion": Groove(118, _MIN, (0, 1, 2, 3), (1, 3), 0.5, 0.05, 0.16, 0.45),
    "drop": Groove(140, _MIN, (0, 1.75, 2.5), (2,), 0.25, 0.06, 0.1, 0.62),
    "cute": Groove(104, _MAJ, (0, 2), (1, 3), 0.5, 0.04, 0.22, 0.28),
    "luxury": Groove(80, _MIN, (0,), (), 1.0, 0.16, 0.07, 0.3),
    "chill": Groove(86, _MAJ, (0, 2.5), (1, 3), 0.5, 0.11, 0.1, 0.34, 0.012),
}


def beat_grid(bpm: float, seconds: float, offset: float = 0.0) -> list[float]:
    step = 60.0 / bpm
    return [round(offset + i * step, 4) for i in range(int((seconds - offset) / step) + 1)]


def compose_track(style: str, seconds: float, seed: int = 1) -> tuple[Any, list[float]]:
    """(âm thanh mono, mốc các phách). Cùng seed cho cùng bản nhạc."""
    g = GROOVES.get(style, GROOVES["fashion"])
    rng = np.random.default_rng(seed)
    beat = 60.0 / g.bpm
    bar = beat * 4
    track = np.zeros(int(seconds * SR) + SR)
    shift = int(rng.integers(-3, 3))
    hook = [int(rng.integers(0, 4)) for _ in range(8)]  # câu giai điệu lặp lại cho dễ nhớ
    for i in range(int(seconds / bar) + 1):
        start = i * bar
        chord = [n + shift for n in g.chords[i % len(g.chords)]]
        t = _t(bar)
        env = np.minimum(1, t / 0.2) * np.minimum(1, (bar - t) / 0.2)
        pad = sum(
            np.sin(2 * np.pi * _hz(n) * t) + 0.2 * np.sin(4 * np.pi * _hz(n) * t) for n in chord
        )
        _place(track, pad * env, start, g.pad * 0.5)
        for step, pick in enumerate(hook):
            pt = _t(beat * 0.48)
            f = _hz(chord[pick] + 12)
            voice = np.sin(2 * np.pi * f * pt) + 0.4 * np.sin(4 * np.pi * f * pt)
            _place(
                track,
                voice * np.exp(-pt * (6 if style == "cute" else 10)),
                start + step * beat / 2,
                g.pluck,
            )
        for k in g.kick:
            kt = _t(0.28)
            body = np.sin(2 * np.pi * (48 + 90 * np.exp(-kt * 30)) * kt) * np.exp(-kt * 11)
            _place(track, body, start + k * beat, 0.8)
            bt = _t(beat * (1.4 if style == "drop" else 0.8))
            low = np.sin(2 * np.pi * _hz(chord[0] - 24) * bt) * np.exp(-bt * 2.6)
            _place(track, low, start + k * beat, g.bass)
        for s in g.snare:
            st = _t(0.17)
            noise = rng.standard_normal(len(st)) * np.exp(-st * 24)
            _place(
                track,
                noise + np.sin(2 * np.pi * 190 * st) * np.exp(-st * 30),
                start + s * beat,
                0.2,
            )
        for h in range(int(4 / g.hat_step)):
            ht = _t(0.045)
            hat = np.diff(rng.standard_normal(len(ht) + 1)) * np.exp(-ht * 95)
            _place(track, hat, start + h * g.hat_step * beat, 0.09 if h % 2 else 0.05)
    track = track[: int(seconds * SR)]
    if g.vinyl:
        track += rng.standard_normal(len(track)) * g.vinyl
    peak = float(np.max(np.abs(track))) or 1.0
    return track / peak * 0.85, beat_grid(g.bpm, seconds)


def add_drop(track: Any, at: float, seed: int = 1) -> Any:
    """Tiếng dồn trước `at` và cú đánh mạnh đúng `at`: điểm chuyển của cảnh biến hình."""
    rng = np.random.default_rng(seed)
    out = track.copy()
    dip = slice(int(max(0.0, at - 0.35) * SR), int(at * SR))
    out[dip] *= 0.25
    _place(out, sfx("riser", rng), at - 0.9, 0.55)
    _place(out, sfx("hit", rng), at, 0.9)
    _place(out, sfx("shimmer", rng), at + 0.05, 0.3)
    return out


def detect_beats(samples: Any) -> tuple[float, list[float]]:
    """(BPM, mốc phách) của một bản nhạc: năng lượng đổi đột ngột -> chu kỳ -> pha."""
    hop, size = 512, 1024
    if len(samples) < size * 8:
        return 100.0, beat_grid(100, len(samples) / SR)
    count = (len(samples) - size) // hop
    frames = np.lib.stride_tricks.sliding_window_view(samples, size)[::hop][:count]
    spectrum = np.log1p(np.abs(np.fft.rfft(frames * np.hanning(size), axis=1)))
    onset = np.maximum(np.diff(spectrum, axis=0), 0).sum(axis=1)
    onset = onset - onset.mean()
    rate = SR / hop
    low, high = int(rate * 60 / 180), int(rate * 60 / 70)
    corr = [
        float(np.dot(onset[:-lag], onset[lag:])) / (len(onset) - lag)
        for lag in range(low, high + 1)
    ]
    best = int(np.argmax(corr))
    lag = float(low + best)
    if 0 < best < len(corr) - 1:  # nội suy đỉnh để BPM không lệch dần theo thời gian
        a, b, c = corr[best - 1], corr[best], corr[best + 1]
        lag += 0.5 * (a - c) / (a - 2 * b + c or 1.0)
    positive = np.maximum(onset, 0)

    def comb(phase: int) -> float:
        points = np.arange(phase, len(positive) - 1, lag).round().astype(int)
        return float(positive[points].sum())

    phase = max(range(int(lag)), key=comb)
    bpm = 60 * rate / lag
    offset = (phase + 1) * hop / SR  # diff lệch một khung
    return round(bpm, 2), beat_grid(bpm, len(samples) / SR, offset)
