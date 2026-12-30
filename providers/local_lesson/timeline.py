"""Kịch bản một bài -> mốc thời gian, đo từ chính tiếng nói (ADR-0069).

Tính MỘT lần ở tiến trình chính; các tiến trình dựng chỉ nhận kết quả, nên không thể lệch nhau."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

FPS = 30
VOICES = ("wrong", "huh", "why", "fix", "right", "reply", "swap_say", "swap", "turn_say", "turn",
          "next")  # fmt: skip
SLOW, EASY = 0.72, 0.85  # người mới cần nghe chậm trước, rồi mới tới tốc độ thật
ANSWER_SECONDS = 3.0

Say = Callable[[str, float, str, float], dict[str, Any]]


def build(say: Say) -> dict[str, Any]:
    """`say(khóa, giây bắt đầu, ai nói, tốc độ)` trả câu đã có mốc từng từ và `end`."""
    at: dict[str, float] = {"hook": 0.0}
    lines: dict[str, dict[str, Any]] = {}

    def talk(name: str, key: str, start: float, who: str, speed: float = 1.0) -> float:
        lines[name] = say(key, start, who, speed)
        return float(lines[name]["end"])

    end = talk("wrong", "wrong", 0.06, "you")
    at["freeze"] = end + 0.06
    end = talk("huh", "huh", at["freeze"] + 0.5, "other")
    at["shock"] = end + 0.22
    at["why"] = at["shock"] + 0.72
    end = talk("why", "why", at["why"] + 0.02, "")
    cues = lines["why"].get("cues") or []
    half = cues[0] if len(cues) > 1 else (end - lines["why"]["start"]) * 0.45
    at["blame"] = lines["why"]["start"] + half
    at["fix"] = max(end + 0.12, at["blame"] + 1.7)
    end = talk("fix", "fix", at["fix"] + 0.05, "")
    at["answer"] = max(end + 0.1, at["fix"] + 1.9)
    end = talk("slow", "right", at["answer"] + 0.2, "you", SLOW)
    end = talk("right", "right", end + 0.25, "you")
    at["reply"] = end + 0.15
    end = talk("reply", "reply", at["reply"] + 0.2, "other")
    at["swap"] = max(end + 0.4, at["reply"] + 1.6)
    end = talk("swap_say", "swap_say", at["swap"] + 0.05, "")
    at["change"] = max(at["swap"] + 0.8, end - 0.55)
    end = talk("swap", "swap", end + 0.12, "you", EASY)
    at["turn"] = end + 0.3
    end = talk("turn_say", "turn_say", at["turn"] + 0.05, "")
    at["count"] = end + 0.05
    at["reveal"] = at["count"] + ANSWER_SECONDS
    end = talk("turn", "turn", at["reveal"] + 0.12, "you", EASY)
    at["next"] = end + 0.4
    end = talk("next", "next", at["next"] + 0.1, "")
    seconds = round(max(end + 0.45, at["next"] + 2.6) * FPS) / FPS
    return {"at": at, "lines": lines, "seconds": seconds}


def beats(plan: dict[str, Any]) -> dict[str, list[tuple[float, dict[str, Any]]]]:
    """Mốc cảm xúc của hai người: `you` là người học, `other` là người Nhật đối diện."""
    at, lines = plan["at"], plan["lines"]
    calm = {"lid": "", "mouth": "", "eye": 1, "blush": 0, "gx": 0, "gy": 0, "shrug": 0, "pitch": 0}
    you = [
        (0.0, {"tilt": -7, "yaw": 0.5, "brow": 0.6}),
        (0.75, {"tilt": -3, "yaw": 0.2, "brow": 1, "hy": -10}),
        (at["shock"] - 0.05,
         {"eye": 1.25, "mouth": "o", "brow": 1.3, "shrug": 1, "tilt": 5, "yaw": -0.3, "hy": 0}),
        (at["why"], {"eye": 1, "mouth": "wave", "tilt": 8, "pitch": 0.7, "gx": -1, "brow": 0.3}),
        (at["blame"], {**calm, "tilt": -6, "yaw": 0.6}),
        (at["fix"] - 0.6, {"mouth": "wave", "tilt": 9, "pitch": 0.8, "blush": 0.8}),
        (at["answer"] - 0.1, {**calm, "tilt": -4, "yaw": 0.3, "brow": 0.5}),
        (lines["right"]["start"] - 0.1, {"tilt": 5, "yaw": -0.4, "brow": 0.9}),
        (lines["right"]["end"] + 0.02, {"lid": "happy", "blush": 0.7, "tilt": -6}),
        (at["swap"], {**calm, "tilt": 4, "yaw": 0.7, "gx": 0.9, "brow": 0.5}),
        (at["change"], {"brow": 1.2, "eye": 1.12, "tilt": -5}),
        (lines["swap"]["start"], {"eye": 1, "brow": 0.5, "tilt": 3, "gx": 0}),
        (lines["swap"]["end"], {"lid": "happy", "tilt": -7, "blush": 0.6}),
        (at["reveal"] - 0.1, {**calm, "tilt": -5, "yaw": -0.5, "brow": 0.8}),
        (lines["turn"]["end"] - 0.05, {"lid": "happy", "blush": 0.8, "tilt": 7}),
        (at["next"], {**calm, "mouth": "o", "eye": 1.18, "brow": 1, "shrug": 0.7, "tilt": -5}),
        (at["next"] + 1.0,
         {"eye": 1, "mouth": "", "smile": 0.2, "tilt": 8, "gx": -1, "gy": -0.8, "shrug": 0.2}),
    ]  # fmt: skip
    other = [
        (0.0, {"flat": 1, "mouth": "line"}),
        (lines["huh"]["start"] - 0.03,
         {"mouth": "", "smile": -0.1, "tilt": 11, "flat": 0.8, "yaw": 0.4}),
        (at["why"] - 0.1, {"flat": 0, "tilt": -4, "brow": 0.4, "smile": 1}),
        (at["reply"] - 0.2, {"tilt": 6, "brow": 0.7, "yaw": 0.4}),
        (lines["reply"]["end"], {"lid": "happy", "blush": 0.8, "tilt": -6}),
        (at["turn"] - 0.1, {"lid": "", "blush": 0, "tilt": 5, "yaw": -0.5, "brow": 0.8}),
        (at["count"] + 0.2, {"tilt": -7, "yaw": -0.2, "gx": -0.6}),
    ]  # fmt: skip
    return {"you": you, "other": other}


def segments(plan: dict[str, Any]) -> list[tuple[str, float]]:
    """Các cảnh theo thứ tự. `blame`, `change`, `count`, `reveal` là mốc bên trong cảnh."""
    inner = {"blame", "change", "count", "reveal"}
    return sorted(((k, v) for k, v in plan["at"].items() if k not in inner), key=lambda x: x[1])
