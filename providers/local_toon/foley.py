"""Tiếng động theo hành động: bước chân, cửa, ngồi xuống, đưa đồ (ADR-0054). Tổng hợp bằng mã, không
dùng mẫu thu sẵn nên không vướng giấy phép."""

from __future__ import annotations

from typing import Any

import numpy as np

from providers.local_studio.audio import SR

_CADENCE = {"walk": 2.1, "run": 3.4}  # số bước mỗi giây


def _noise(seconds: float, smooth: int, seed: int) -> Any:
    raw = np.random.default_rng(seed).standard_normal(int(seconds * SR) + smooth)
    return np.convolve(raw, np.ones(smooth) / smooth, "valid")[: int(seconds * SR)] * smooth**0.5


def step(seed: int, heavy: float) -> Any:
    t = np.arange(int(0.13 * SR)) / SR
    heel = np.sin(2 * np.pi * (92 + 7 * (seed % 3)) * t) * np.exp(-t * 46)
    return (heel * 0.8 + _noise(0.13, 26, seed) * np.exp(-t * 60) * 0.35) * heavy


def thud() -> Any:
    t = np.arange(int(0.25 * SR)) / SR
    return (
        np.sin(2 * np.pi * 70 * t) * np.exp(-t * 20) + _noise(0.25, 40, 3) * np.exp(-t * 26) * 0.4
    )


def rustle(seed: int) -> Any:
    t = np.arange(int(0.32 * SR)) / SR
    return _noise(0.32, 5, seed) * np.sin(np.pi * t / 0.32) ** 2 * 0.28


def door(opening: bool) -> Any:
    t = np.arange(int(0.9 * SR)) / SR
    creak = np.sin(2 * np.pi * np.cumsum(180 + 60 * np.sin(2 * np.pi * 5.5 * t)) / SR)
    creak *= np.sin(np.pi * np.minimum(1, t / 0.9)) ** 2 * 0.12
    latch = np.zeros_like(t)
    hit = thud()[: int(0.2 * SR)]
    at = 0 if opening else len(t) - len(hit)
    latch[at : at + len(hit)] = hit * 0.7
    return creak + latch


def cues(lines: list[dict[str, Any]]) -> list[tuple[float, Any, float]]:
    """[(giây, tiếng, độ lớn)] cho mọi hành động có tiếng."""
    out: list[tuple[float, Any, float]] = []
    for line in lines:
        act = line.get("act")
        if not act:
            continue
        kind, start, length = act["action"], act["start"], act["duration"]
        if kind.startswith(("walk", "run")) or kind == "step_back":
            pace = _CADENCE["run" if kind.startswith("run") else "walk"]
            heavy = 1.25 if kind.startswith("run") else 0.9
            count = max(1, int(length * pace))
            out += [(start + (i + 0.4) / pace, step(i, heavy), 0.16) for i in range(count)]
        elif kind in ("open_door", "close_door"):
            out.append((start + 0.35 * length, door(kind == "open_door"), 0.3))
        elif kind in ("sit", "lie", "jump"):
            at = start + length * (0.85 if kind == "jump" else 0.6)
            out.append((at, thud(), 0.2))
        elif kind in ("give", "pick_up", "put_down", "hug", "pat", "hold"):
            out.append((start + 0.5 * length, rustle(line["n"]), 0.22))
    return out


def track(lines: list[dict[str, Any]], size: int) -> Any:
    out = np.zeros(size)
    for at, sound, gain in cues(lines):
        i = int(at * SR)
        piece = sound[: max(0, size - i)]
        out[i : i + len(piece)] += piece * gain
    return out
