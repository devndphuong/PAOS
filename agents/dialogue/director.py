"""Đạo diễn: mốc thời gian và cách quay, suy từ mạch hội thoại (ADR-0051).

Không cắt máy theo từng câu: đối đáp ngắn giữ chung một khung hai người, cảm xúc mạnh mới vào cận,
câu dài thì cắt sang người nghe để thấy phản ứng."""

from __future__ import annotations

from typing import Any

from agents.dialogue.themes import DEFAULT_STYLE, STYLES, theme_of

STRONG = {"cry", "angry", "surprised", "scared", "sad", "loving", "laugh"}
LEAD_IN, TAIL = 1.3, 0.9
_MIN_SHOT = 1.5
_LONG_LINE = 4.2
_MAX_TWO_SHOT = 7.0
IMAGE_SIZES = {"16:9": (896, 512), "9:16": (512, 896), "1:1": (704, 704)}


def place_prompt(place: dict[str, Any], theme_key: str, style: str) -> str:
    theme = theme_of(theme_key)
    look = " ".join(place["scene_en"].split()[:22])
    return (
        f"{look}, {theme.light_en}, {STYLES.get(style, STYLES[DEFAULT_STYLE])}, "
        "eye level view, wide shot, horizon, spacious empty scene, no humans"
    )


def _gap(line: dict[str, Any], following: dict[str, Any] | None, pace: float) -> float:
    gap = 0.3
    if line["emotion"] in ("sad", "cry", "thinking", "shy", "loving"):
        gap = 0.6
    if line["original"].rstrip().endswith(("...", "…")):
        gap += 0.25
    if following and following["emotion"] in ("angry", "surprised", "laugh"):
        gap = min(gap, 0.18)  # bật lại ngay
    if following and following["speaker"] == line["speaker"]:
        gap = min(gap, 0.35)
    return gap / pace


def pace_for(spoken_seconds: float, count: int, wanted: float) -> float:
    """Hệ số nhịp để gần thời lượng mong muốn mà giọng vẫn tự nhiên. Không bao giờ cắt lời."""
    if wanted <= 0 or spoken_seconds <= 0:
        return 1.0
    natural = spoken_seconds + 0.4 * count + LEAD_IN + TAIL
    return max(0.93, min(1.1, natural / wanted))


def timeline(
    lines: list[dict[str, Any]], places: list[dict[str, Any]], pace: float
) -> tuple[list[dict[str, Any]], float]:
    """Gắn `start`/`end` cho từng lời, trả (các cảnh theo bối cảnh, tổng giây)."""
    starts = {p["from_line"]: p for p in places}
    scenes: list[dict[str, Any]] = []
    at = 0.0
    for i, line in enumerate(lines):
        if line["n"] in starts:
            if scenes:
                at += TAIL
                scenes[-1]["end"] = round(at, 3)
            scenes.append({"place": starts[line["n"]]["id"], "start": round(at, 3)})
            at += LEAD_IN if len(scenes) == 1 else 1.0
        line["start"] = round(at, 3)
        at += line["seconds"]
        line["end"] = round(at, 3)
        at += _gap(line, lines[i + 1] if i + 1 < len(lines) else None, pace)
    at += TAIL
    scenes[-1]["end"] = round(at, 3)
    return scenes, round(at, 3)


def addressee(lines: list[dict[str, Any]], i: int) -> str:
    """Người đang được nói tới: ai trả lời kế tiếp, không thì ai vừa nói trước."""
    me = lines[i]["speaker"]
    for j in (*range(i + 1, min(i + 3, len(lines))), *range(i - 1, max(-1, i - 4), -1)):
        if lines[j]["speaker"] != me:
            return str(lines[j]["speaker"])
    return ""


def _line_shots(line: dict[str, Any], start: float, crowd: bool, last: str) -> list[dict[str, Any]]:
    """Cách quay một lời."""
    me, other = line["speaker"], line["to"]
    length = line["end"] - start
    strong = line["emotion"] in STRONG
    if not other:
        kind = "close" if strong or last == "medium" else "medium"
        return [{"kind": kind, "focus": [me], "start": start, "move": "push"}]
    if strong and length >= _MIN_SHOT:
        shots = [{"kind": "close", "focus": [me], "start": start, "move": "push"}]
    elif length < _LONG_LINE * 0.62 and last != "two":
        shots = [{"kind": "two", "focus": [me, other], "start": start, "move": "drift"}]
    else:
        kind = "over" if last in ("medium", "two") and not crowd else "medium"
        shots = [{"kind": kind, "focus": [me, other], "start": start, "move": "push"}]
    react = line["listener"] in STRONG
    if length > _LONG_LINE or (react and length > 2 * _MIN_SHOT):
        cut = start + length * (0.62 if length > _LONG_LINE else 0.55)
        shots.append({"kind": "react", "focus": [other], "start": cut, "move": "hold"})
    return shots


def plan_shots(
    lines: list[dict[str, Any]], scenes: list[dict[str, Any]], cast_size: int
) -> list[dict[str, Any]]:
    """Danh sách cảnh quay nối liền nhau, phủ kín cả video."""
    shots: list[dict[str, Any]] = []
    for index, scene in enumerate(scenes):
        inside = [x for x in lines if scene["start"] <= x["start"] < scene["end"]]
        people = list(dict.fromkeys(x["speaker"] for x in inside))
        opening = {
            "kind": "wide", "focus": people, "start": scene["start"], "move": "pan",
            "transition": "fade" if index else "open",
        }  # fmt: skip
        local: list[dict[str, Any]] = [opening]
        for i, line in enumerate(inside):
            begin = line["start"] - 0.12
            held = begin - local[-1]["start"]
            pair = {line["speaker"], line["to"]}
            two = local[-1]["kind"] in ("two", "wide") and pair <= {*local[-1]["focus"], ""}
            strong = line["emotion"] in STRONG and line["end"] - line["start"] >= _MIN_SHOT
            room = held + line["end"] - line["start"] < _MAX_TWO_SHOT
            if (two and room and not strong) or (i == 0 and held < _MIN_SHOT * 0.8):
                continue  # giữ khung chung, không cắt theo từng câu
            local += _line_shots(line, begin, cast_size > 2, local[-1]["kind"])  # noqa: PLR2004
        if len(inside) > 3 and scene["end"] - local[-1]["start"] > 2 * _MIN_SHOT + 1:  # noqa: PLR2004
            local.append(  # kết cảnh lùi ra toàn cảnh
                {"kind": "wide", "focus": people, "start": scene["end"] - 1.6, "move": "pull"}
            )
        shots += _merge_short(local, scene["end"], index)
    return shots


def _merge_short(local: list[dict[str, Any]], end: float, scene_index: int) -> list[dict[str, Any]]:
    """Bỏ những cú cắt quá ngắn rồi đóng mốc kết thúc cho từng cảnh quay."""
    kept: list[dict[str, Any]] = []
    for shot in local:
        if kept and shot["start"] - kept[-1]["start"] < _MIN_SHOT * 0.8:
            if kept[-1]["kind"] != "wide":
                kept[-1] = {**shot, "start": kept[-1]["start"]}
            continue
        kept.append(shot)
    if len(kept) > 1 and end - kept[-1]["start"] < _MIN_SHOT * 0.8:
        kept.pop()
    stops = [s["start"] for s in kept[1:]] + [end]
    return [
        {**s, "start": round(s["start"], 3), "end": round(stop, 3), "scene": scene_index}
        for s, stop in zip(kept, stops, strict=True)
    ]
