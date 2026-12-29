"""Đạo diễn: mốc thời gian và cách quay, suy từ mạch hội thoại (ADR-0051).

Không cắt máy theo từng câu: đối đáp ngắn giữ chung một khung hai người, cảm xúc mạnh mới vào cận,
câu dài thì cắt sang người nghe để thấy phản ứng."""

from __future__ import annotations

from typing import Any

from agents.dialogue.actions import ACTS
from agents.dialogue.themes import DEFAULT_STYLE, STYLES, theme_of

STRONG = {"cry", "angry", "surprised", "scared", "sad", "loving", "laugh"}
LEAD_IN, TAIL = 1.3, 0.9
_MIN_SHOT = 1.5
CAMERAS = ("wide", "two", "medium", "close", "over")
_LONG_LINE = 4.2
_MAX_TWO_SHOT = 7.0
IMAGE_SIZES = {"16:9": (896, 512), "9:16": (512, 896), "1:1": (704, 704)}


def place_prompt(place: dict[str, Any], theme_key: str, style: str) -> str:
    theme = theme_of(theme_key)
    look = " ".join(place["scene_en"].split()[:22])
    return (
        f"{look}, {theme.light_en}, {STYLES.get(style, STYLES[DEFAULT_STYLE])}, "
        "eye level view, wide shot, horizon, open empty floor in the foreground, no humans"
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
    if (line.get("thing") or {}).get("new"):  # thêm một nhịp cho người xem nhìn vật
        gap = max(gap, 0.6)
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
        act = line.get("act")
        wait = max(1.05, 0.8 * act["duration"]) if act else 0.0
        if act and not ACTS[act["action"]].after:  # làm trước rồi mới nói
            act["start"] = round(at, 3)
            at += wait
        line["start"] = round(at, 3)
        at += line["seconds"]
        line["end"] = round(at, 3)
        if act and ACTS[act["action"]].after:
            act["start"] = round(at + 0.1, 3)
            at += wait + 0.3
        at += _gap(line, lines[i + 1] if i + 1 < len(lines) else None, pace)
    at += TAIL
    scenes[-1]["end"] = round(at, 3)
    return scenes, round(at, 3)


def addressee(lines: list[dict[str, Any]], i: int) -> str:
    """Người đang được nói tới: ai trả lời kế tiếp, không thì ai vừa nói trước."""
    me = lines[i]["speaker"]
    if lines[i].get("offscreen"):  # người kể nói với khán giả; người thứ hai trên hình là bạn diễn
        shown = lines[i].get("shows") or []
        return str(shown[1]) if len(shown) > 1 else ""
    for j in (*range(i + 1, min(i + 3, len(lines))), *range(i - 1, max(-1, i - 4), -1)):
        if lines[j]["speaker"] != me and not lines[j].get("offscreen"):
            return str(lines[j]["speaker"])
    return ""


def _line_shots(line: dict[str, Any], start: float, crowd: bool, last: str) -> list[dict[str, Any]]:
    """Cách quay một lời."""
    me, other = line["speaker"], line["to"]
    length = line["end"] - start
    if line.get("camera") in CAMERAS:  # người dùng tự chọn góc máy ở storyboard
        kind = line["camera"] if other or line["camera"] not in ("two", "over") else "medium"
        return [{"kind": kind, "focus": [me, *([other] if other else [])], "start": start,
                 "move": "push"}]  # fmt: skip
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


def renumber(script: dict[str, Any]) -> None:
    """Người dùng có thể đã xóa lời: đánh số lại và kéo bối cảnh, bảng minh họa theo."""
    old = [x["n"] for x in script["lines"]]
    count = len(old)

    def moved(n: int) -> int:
        return next((i for i, x in enumerate(old, 1) if x >= n), count + 1)

    for i, line in enumerate(script["lines"], 1):
        line["n"] = i
    places: dict[int, dict[str, Any]] = {}
    for place in script["places"]:  # hai bối cảnh dồn về một lời thì giữ bối cảnh sau
        at = moved(place["from_line"])
        if at <= count:
            places[at] = {**place, "from_line": at}
    script["places"] = [places[k] for k in sorted(places)] or script["places"][:1]
    script["places"][0]["from_line"] = 1
    cards = []
    for card in script.get("cards") or []:
        inside = [i for i, x in enumerate(old, 1) if card["from_line"] <= x <= card["to_line"]]
        if inside:
            cards.append({**card, "from_line": inside[0], "to_line": inside[-1]})
    script["cards"] = cards


def with_picture(
    cards: list[dict[str, Any]], lines: list[dict[str, Any]], picture: str
) -> list[dict[str, Any]]:
    """Thêm ảnh sản phẩm ở đoạn sản phẩm xuất hiện, trừ những lời đã có bảng khác."""
    if not picture:
        return cards
    taken = {n for c in cards for n in range(c["from_line"], c["to_line"] + 1)}
    spots = [x["n"] for x in lines if x.get("beat") == "reveal"] or [1]
    run: list[int] = []
    for n in range(spots[0], len(lines) + 1):
        if n in taken or len(run) == 3:  # noqa: PLR2004
            break
        run.append(n)
    if not run:
        return cards
    shown = {
        "kind": "image", "from_line": run[0], "to_line": run[-1], "title": "", "left": "",
        "right": "", "items": [], "image": picture,
    }  # fmt: skip
    return sorted([*cards, shown], key=lambda c: c["from_line"])


def time_cards(cards: list[dict[str, Any]], lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mốc hiện của bảng và từng mục: mục nào hiện khi lời đang nói tới đoạn đó."""
    out = []
    for index, card in enumerate(cards):
        inside = [x for x in lines if card["from_line"] <= x["n"] <= card["to_line"]]
        if inside[0].get("offscreen"):  # phim kể bằng hình: bảng chỉ ghé qua rồi trả lại cảnh
            inside = inside[:2]
        start, end = inside[0]["start"], inside[-1]["end"]
        for line in inside:
            line["card"] = index
        count = max(1, len(card["items"]))
        step = min(1.6, 0.72 * (end - start) / count)
        marks = [round(start + 0.25 + step * i, 3) for i in range(len(card["items"]))]
        out.append({**card, "start": round(start, 3), "end": round(end, 3), "marks": marks})
    return out


def visible(lines: list[dict[str, Any]]) -> list[str]:
    """Ai lên hình trong các lời này, theo thứ tự xuất hiện."""
    names: list[str] = []
    for line in lines:
        names += line.get("shows") or [] if line.get("offscreen") else [line["speaker"]]
    return list(dict.fromkeys(names))


def _told(line: dict[str, Any], start: float, index: int) -> dict[str, Any]:
    """Người kể đang nói: chiếu nhân vật được nhắc tới, hoặc chính khung cảnh."""
    shows = list(line.get("shows") or [])
    if not shows:
        move = ("push", "pan", "pull", "drift")[index % 4]
        return {"kind": "scenery", "focus": [], "start": start, "move": move}
    if len(shows) == 1:
        kind = "close" if line["listener"] in STRONG else "medium"
        return {"kind": kind, "focus": shows, "start": start, "move": "push"}
    kind = "two" if len(shows) == 2 else "wide"  # noqa: PLR2004
    return {"kind": kind, "focus": shows, "start": start, "move": "drift"}


def stage_things(lines: list[dict[str, Any]]) -> None:
    """Người nói về vật ở chỗ khác thì chỉ tay vào nó thay vì khua tay chung chung."""
    for line in lines:
        thing = line.get("thing")
        if (
            thing
            and thing["place"] != "said"
            and thing["point"]
            and thing["holder"] != line["speaker"]
        ):
            line["action"] = "point"


def _thing_shots(line: dict[str, Any], start: float) -> list[dict[str, Any]]:
    """Cách quay một lời vừa đưa ra một vật mới: thấy người với vật, rồi cận cảnh vật đó."""
    thing, me, other = line["thing"], line["speaker"], line["to"]
    length = line["end"] - start
    near = thing["place"] == "near" and thing["holder"] == me
    focus = [me, *([other] if other else [])]
    kind = "medium" if near or not other else "two"
    person = {"kind": kind, "focus": focus, "start": start, "move": "hold"}
    close = {"kind": "thing", "focus": [me], "start": start, "move": "push", "thing": thing}
    if thing["ask"]:  # câu hỏi: nhìn thấy người đang chỉ là chính
        return [person, {**close, "start": start + length * 0.55}] if length > 2.7 else [person]  # noqa: PLR2004
    if length > 2.6:  # noqa: PLR2004
        return [person, {**close, "start": start + length * 0.45}]
    return [close]


def _special(line: dict[str, Any], start: float, index: int) -> dict[str, Any] | None:
    """Cảnh quay của lời có bảng minh họa hoặc lời kể ngoài hình; lời thường trả None."""
    seen = [line["speaker"]] if not line.get("offscreen") else list(line.get("shows") or [])[:1]
    if line.get("card") is not None:
        return {
            "kind": "board", "focus": seen, "start": start, "move": "hold", "card": line["card"],
        }  # fmt: skip
    return _told(line, start, index) if line.get("offscreen") else None


def _own_shots(
    line: dict[str, Any], start: float, index: int, last: dict[str, Any]
) -> list[dict[str, Any]] | None:
    """Lời có cách quay riêng (bảng minh họa, vật mới, lời kể); None thì quay như thường."""
    special = _special(line, start, index)
    fresh = (line.get("thing") or {}).get("new") and line.get("camera") not in CAMERAS
    if fresh and (special is None or special["kind"] != "board"):
        return _thing_shots(line, start)
    if special is None:
        if (line.get("thing") or {}).get("place") != "far":
            return None
        focus = [line["speaker"], *([line["to"]] if line["to"] else [])]
        still = last["kind"] == "two" and last["focus"] == focus
        return [] if still else [{"kind": "two", "focus": focus, "start": start, "move": "hold"}]
    same = all(last.get(k) == special.get(k) for k in ("kind", "focus", "card"))
    return [] if same and special["kind"] != "scenery" else [special]


def plan_shots(
    lines: list[dict[str, Any]],
    scenes: list[dict[str, Any]],
    cast_size: int,
) -> list[dict[str, Any]]:
    """Danh sách cảnh quay nối liền nhau, phủ kín cả video."""
    shots: list[dict[str, Any]] = []
    for index, scene in enumerate(scenes):
        inside = [x for x in lines if scene["start"] <= x["start"] < scene["end"]]
        people = visible(inside)
        far = "wide" if people else "scenery"
        opening = {
            "kind": far, "focus": people, "start": scene["start"], "move": "pan",
            "transition": "fade" if index else "open",
        }  # fmt: skip
        local: list[dict[str, Any]] = [opening]
        for i, line in enumerate(inside):
            begin = line["start"] - 0.12
            later: dict[str, Any] | None = None
            act = line.get("act")
            if act:
                shown = [act["character"], *([act["target"]] if act["target"] else [])]
                doing = {"kind": "action", "focus": shown, "start": act["start"] - 0.05}
                if act["start"] < line["start"]:
                    local.append({**doing, "move": "hold"})
                    begin = line["start"] + 0.2  # thấy xong hành động rồi mới cắt sang người nói
                else:
                    later = {**doing, "move": "hold"}
            own = _own_shots(line, begin, i, local[-1])
            if own is not None:
                local += [*own, *([later] if later else [])]
                continue
            held = begin - local[-1]["start"]
            pair = {line["speaker"], line["to"]}
            two = local[-1]["kind"] in ("two", "wide", "action") and pair <= {
                *local[-1]["focus"],
                "",
            }
            strong = line["emotion"] in STRONG and line["end"] - line["start"] >= _MIN_SHOT
            room = held + line["end"] - line["start"] < _MAX_TWO_SHOT
            calm = two and room and not strong and line.get("camera") not in CAMERAS
            if (calm or (i == 0 and held < _MIN_SHOT * 0.8)) and not later:
                continue  # giữ khung chung, không cắt theo từng câu
            local += _line_shots(line, begin, cast_size > 2, local[-1]["kind"])  # noqa: PLR2004
            local += [later] if later else []
        if people and len(inside) > 3 and scene["end"] - local[-1]["start"] > 2 * _MIN_SHOT + 1:  # noqa: PLR2004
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
            first = kept[-1]
            if first["kind"] == "thing":  # người xem phải kịp nhìn ra món đồ
                kept.append({**shot, "start": first["start"] + _MIN_SHOT * 0.8})
                continue
            if first["kind"] not in ("wide", "scenery") or shot["kind"] in (
                "board",
                "scenery",
                "action",
            ):
                fade = {"transition": first["transition"]} if "transition" in first else {}
                kept[-1] = {**shot, "start": first["start"], **fade}
            continue
        kept.append(shot)
    if len(kept) > 1 and end - kept[-1]["start"] < _MIN_SHOT * 0.8:
        kept.pop()
    stops = [s["start"] for s in kept[1:]] + [end]
    return [
        {**s, "start": round(s["start"], 3), "end": round(stop, 3), "scene": scene_index}
        for s, stop in zip(kept, stops, strict=True)
    ]
