# ruff: noqa: PLR2004
"""Diễn xuất: từ vài mốc cảm xúc ra chuyển động liên tục (ADR-0069).

Mỗi thông số bám mục tiêu như một lò xo nên người không bao giờ giật hay đứng im; tóc trễ theo đầu;
miệng, gật đầu, nhướng mày đo từ chính tiếng nói."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from providers.local_toon import lipsync

RATE = 60
SPRUNG = {
    "tilt": 0.0, "yaw": 0.0, "pitch": 0.0, "brow": 0.0, "shrug": 0.0, "hx": 0.0, "hy": 0.0,
    "wave": 0.0, "eye": 1.0, "flat": 0.0, "blush": 0.0, "gx": 0.0, "gy": 0.0,
}  # fmt: skip
STEPPED = {"lid": "", "mouth": "", "smile": 1.0}
REST: dict[str, Any] = {
    **SPRUNG, **STEPPED, "open": 0.0, "wide": 0.5, "sway": 0.0, "breath": 0.0,
}  # fmt: skip
_FAST = ("eye", "flat", "gx", "gy")
Beat = tuple[float, dict[str, Any]]


def _within(spans: list[tuple[float, float]], t: float) -> bool:
    return any(a <= t < b for a, b in spans)


def _spring(name: str) -> tuple[float, float]:
    """(độ cứng, độ hãm): mắt gọn và nhanh, đầu và vai nảy nhẹ."""
    if name in _FAST:
        return 11.0, 0.95
    return (14.0, 0.95) if name == "wave" else (8.5, 0.55)


def perform(  # noqa: PLR0915 — một vòng tính theo thời gian
    beats: list[Beat],
    lines: list[dict[str, Any]],
    seconds: float,
    *,
    seed: int,
    waving: list[tuple[float, float]],
    frozen: list[tuple[float, float]],
) -> list[dict[str, Any]]:
    """Tư thế ở mỗi 1/RATE giây. `lines` là các câu CHÍNH người này nói."""
    beats = sorted(beats, key=lambda b: b[0])
    rng = np.random.default_rng(seed)
    pace = 1 + 0.09 * (seed % 4)
    now = dict(SPRUNG)
    now.update({k: float(v) for k, v in beats[0][1].items() if k in SPRUNG})
    goal, speed, step = dict(now), dict.fromkeys(now, 0.0), dict(STEPPED)
    sway = push = 0.0
    blink = 1.3 + float(rng.random())
    before, out, j = now["tilt"], [], 0
    for i in range(int((seconds + 1) * RATE)):
        t = i / RATE
        while j < len(beats) and beats[j][0] <= t:
            for k, v in beats[j][1].items():
                if k in SPRUNG:
                    goal[k] = float(v)
                else:
                    step[k] = v
            j += 1
        line = next((x for x in lines if x["start"] <= t < x["end"]), None)
        opened, wide, stress = (
            (lipsync.at(line[k], t - line["start"]) for k in ("open", "wide", "stress"))
            if line
            else (0.0, 0.5, 0.0)
        )
        aim, still = dict(goal), _within(frozen, t)
        if not still:
            aim["tilt"] += 1.5 * math.sin(t * 1.1 * pace) + 1.1 * math.sin(t * 2.3 * pace + 1)
            aim["yaw"] += 0.16 * math.sin(t * 0.9 * pace + 2)
            aim["hy"] += 3 * math.sin(t * 1.7 * pace)
        if line:
            aim["pitch"] += 0.75 * stress * opened + 0.15 * math.sin(t * 7)
            aim["hy"] += 7 * opened
            aim["brow"] += 0.5 * stress
            aim["tilt"] += 2.6 * math.sin(t * 4.4) * min(1.0, opened * 2)
        aim["wave"] = 12 * math.sin(t * 9.5) if _within(waving, t) else 0.0 if still else -6.0
        for k in SPRUNG:
            stiff, damp = _spring(k)
            speed[k] += ((aim[k] - now[k]) * stiff**2 - 2 * damp * stiff * speed[k]) / RATE
            now[k] += speed[k] / RATE
        turning, before = (now["tilt"] - before) * RATE, now["tilt"]
        push += ((-turning * 0.16 - sway) * 52 - 4.2 * push) / RATE
        sway += push / RATE
        if t > blink + 0.17:
            blink = t + 1.5 + 2.6 * float(rng.random())
        eye = now["eye"]
        if blink <= t and not step["lid"] and now["flat"] < 0.3:
            eye *= abs((t - blink) / 0.085 - 1)
        out.append({
            **now, **step, "eye": eye, "open": opened, "wide": wide,
            "sway": sway + 1.6 * math.sin(t * 1.5 * pace), "breath": math.sin(t * 2.2 * pace),
        })  # fmt: skip
    return out
