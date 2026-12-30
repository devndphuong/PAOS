# ruff: noqa: PLR2004
"""Nhạc và tiếng động theo nhịp kể: nổ lúc mở màn, tắt nhạc lúc đứng hình (ADR-0069)."""

from __future__ import annotations

from typing import Any

import numpy as np

from providers.local_studio import audio
from providers.local_studio.music import compose_track

SR = audio.SR


def _time(seconds: float) -> Any:
    return np.arange(int(seconds * SR)) / SR


def _boom(rng: Any, seconds: float) -> Any:
    x = _time(seconds)
    low = 0.8 * np.sin(2 * np.pi * (150 * np.exp(-x * 9) + 42) * x) * np.exp(-x * 7)
    return low + 0.3 * rng.standard_normal(len(x)) * np.exp(-x * 45)


def _buzz() -> Any:
    x = _time(0.4)
    return 0.24 * np.sign(np.sin(2 * np.pi * 118 * x)) * np.exp(-x * 3)


def _tick(pitch: float) -> Any:
    x = _time(0.09)
    return 0.33 * np.sin(2 * np.pi * pitch * x) * np.exp(-x * 55)


def _scratch(rng: Any) -> Any:
    x = _time(0.24)
    turns = np.cumsum(500 + 1900 * np.abs(np.sin(x * 22))) / SR
    noise = 0.1 * rng.standard_normal(len(x)) * np.exp(-x * 7)
    return 0.27 * np.sin(2 * np.pi * turns) * np.exp(-x * 5) + noise


def _cricket() -> Any:
    x = _time(0.85)
    return 0.1 * np.sin(2 * np.pi * 4300 * x) * (np.sin(2 * np.pi * 26 * x) > 0) * (x % 0.42 < 0.2)


def _bed(at: dict[str, float], seconds: float, seed: int) -> Any:
    bed = np.array(compose_track("cute", seconds, seed)[0]) * 0.8
    x = np.arange(len(bed)) / SR
    level = np.select(
        [x < at["freeze"], x < at["why"], x < at["fix"]], [0.55, 0.0, 0.35], default=1.0
    )
    window = int(0.04 * SR)  # vuốt chỗ chuyển để nhạc tắt không kêu "bụp"
    return bed * np.convolve(level, np.ones(window) / window, "same")


def track(plan: dict[str, Any], voices: list[tuple[float, Any]], seed: int) -> Any:
    at, seconds = plan["at"], plan["seconds"]
    rng = np.random.default_rng(1)
    effects = [(at[k] - 0.14, "whoosh") for k in ("fix", "answer", "swap", "turn")]
    pops = (at["why"] + 0.18, at["fix"] + 0.3, at["fix"] + 0.5, at["fix"] + 0.7,
            at["answer"] + 0.25, at["change"] + 0.1, at["turn"] + 0.2,
            at["next"] + 1.5)  # fmt: skip
    effects += [(a, "pop") for a in pops]
    effects += [(a, "shimmer") for a in (plan["lines"]["reply"]["start"] - 0.05, at["reveal"])]
    mixed, _voice = audio.mix(seconds, voices, effects, _bed(at, seconds, seed), 3)
    out = np.array(mixed)

    def add(when: float, sound: Any, gain: float = 1.0) -> None:
        i = max(0, int(when * SR))
        piece = sound[: max(0, len(out) - i)]
        out[i : i + len(piece)] += piece * gain

    add(0, _boom(rng, 0.55), 0.75)
    add(at["freeze"] - 0.05, _scratch(rng))
    add(at["freeze"] + 0.12, _cricket())
    add(at["shock"], _boom(rng, 0.55))
    add(at["blame"] + 1.0, _buzz())
    add(at["next"], _boom(rng, 0.4), 0.6)
    for i in range(3):
        add(at["reveal"] - 3 + i, _tick(1250 if i < 2 else 1600))
    return np.clip(out, -1, 1)
