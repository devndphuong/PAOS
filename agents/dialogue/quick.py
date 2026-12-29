"""Đề bài gọn cho mô hình viết trên máy (ADR-0057).

Mô hình nhỏ chậm theo số chữ phải viết ra và hay bỏ sót mạch truyện. Ở đây mỗi phần của mạch là một
ô bắt buộc trong khuôn trả lời nên không thể thiếu hay sai thứ tự; những gì mã suy ra được (ngoại
hình, cử chỉ, ai lên hình) thì không bắt nó viết. Kết quả đổi về dạng của `scriptwriter`."""

from __future__ import annotations

import re
from typing import Any

from agents.dialogue import actions, scriptwriter, writer
from agents.dialogue.forms import Form, line_target
from agents.dialogue.themes import theme_of

_TEXT = {"type": "string"}
_SHORT = {"type": "string", "maxLength": 60}
_FEELINGS = ("neutral", "happy", "sad", "angry", "surprised", "worried", "thinking", "loving")
_REPLY = {  # người nghe phản ứng thế nào khi người nói mang cảm xúc này
    "sad": "worried", "cry": "worried", "angry": "worried", "worried": "neutral",
    "happy": "happy", "laugh": "happy", "loving": "happy", "scared": "worried",
}  # fmt: skip
_PERSON = {
    "name": _SHORT, "role": _SHORT, "gender": writer._enum(("male", "female")),
    "age": writer._enum(writer.AGES),
}  # fmt: skip
_PLACE_HELP = (
    "scene_en: tả nơi chốn bằng 8-14 từ tiếng Anh (đồ vật, ánh sáng), không có người, "
    "không tên riêng."
)


def _list(items: dict[str, Any], low: int, high: int) -> dict[str, Any]:
    return {"type": "array", "items": items, "minItems": low, "maxItems": high}


# --- hội thoại có sẵn ----------------------------------------------------------------------------
def cast_schema(count: int, unknown: bool) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "title": _SHORT, "place": _SHORT, "scene_en": {"type": "string", "maxLength": 160},
        "characters": _list(writer._object(**_PERSON), count or 2, count or writer.MAX_CAST),
    }  # fmt: skip
    if unknown:
        fields["speakers"] = writer.CAST_SCHEMA["properties"]["speakers"]
    return writer._object(**fields)


def cast_prompt(lines: list[dict[str, Any]], theme_key: str) -> str:
    known = list(dict.fromkeys(x["speaker"] for x in lines if x["speaker"]))
    who = (
        f"Nhân vật: {', '.join(known)}. Giữ đúng tên."
        if known
        else "Chưa ai có tên: đặt tên Việt ngắn hợp vai."
    )
    ask = "" if known else " speakers: với mỗi dòng có dấu ? ghi ai nói."
    return (
        f"HỘI THOẠI ({theme_of(theme_key).tone}):\n{writer._numbered(lines)}\n\n{who} "
        "Với từng người: role là quan hệ với người kia hoặc nghề (vài từ); giới tính, tuổi suy từ "
        "cách xưng hô. "
        f"title: tên video ngắn tiếng Việt. place: tên nơi chốn. {_PLACE_HELP}{ask}"
    )


def cast_data(data: dict[str, Any]) -> dict[str, Any]:
    place = {
        "from_line": 1,
        "name": data.get("place") or "",
        "scene_en": data.get("scene_en") or "",
    }
    return {**data, "places": [place]}


def acting_schema(count: int) -> dict[str, Any]:
    row = writer._object(
        n={"type": "integer"}, feel=writer._enum(_FEELINGS),
        do=writer._enum((actions.NONE, *actions.ACTS)),
        prop=writer._enum((actions.NONE, *actions.PROPS)),
    )  # fmt: skip
    return writer._object(lines=_list(row, count, count))


def acting_prompt(lines: list[dict[str, Any]]) -> str:
    return (
        f"LỜI THOẠI:\n{writer._numbered(lines)}\n\nVới từng dòng n: feel = cảm xúc của người nói. "
        "do = việc người đó làm nếu lời nói nhắc tới (đi vào, đưa đồ, ngồi), không thì none. "
        "prop = đồ vật trong tay, không thì none."
    )


def acting_data(data: dict[str, Any], lines: list[dict[str, Any]]) -> dict[str, Any]:
    by_n = {x["n"]: x for x in lines}
    rows = []
    for row in writer._rows(data, "lines"):
        line = by_n.get(row.get("n"))
        if line is None:
            continue
        feel = str(row.get("feel") or "neutral")
        act = {"character": line["speaker"], "action": row.get("do"), "target": "",
               "prop": row.get("prop") or ""}  # fmt: skip
        rows.append(
            {"n": line["n"], "emotion": feel, "action": "talk",
             "listener": _REPLY.get(feel, "neutral"), "act": act}
        )  # fmt: skip
    return {"lines": rows}


# --- viết từ nội dung ----------------------------------------------------------------------------
def _cards(form: Form) -> tuple[str, ...]:
    return tuple(k for k in form.cards if k in scriptwriter._CARD_HELP)


def told(form: Form) -> bool:
    """Hình thức có người dẫn ngoài hình và nhân vật trong chuyện: tách lời kể khỏi lời nói."""
    return bool(form.extra_cast) and any(r.offscreen for r in form.roles)


def plan(form: Form, source: str, theme_key: str) -> tuple[str, dict[str, Any]]:
    """Lượt đầu của hình thức kể chuyện: ai có mặt, ở đâu. Lượt sau chỉ dùng đúng những tên này."""
    ask = (
        f"CÂU CHUYỆN:\n<<<\n{source}\n>>>\n\ncharacters: từng người trong chuyện, quan trọng nhất "
        "trước. name = tên hoặc cách gọi ngắn 1-3 chữ (Tí, Bà cụ), không có người kể. "
        "role là quan hệ hoặc nghề, vài từ. title: tên video ngắn, không khí "
        f"{theme_of(theme_key).tone}. place: nơi chính của chuyện. {_PLACE_HELP}"
    )
    shape = writer._object(
        title=_SHORT, place=_SHORT, scene_en={"type": "string", "maxLength": 160},
        characters=_list(writer._object(**_PERSON), 2, min(4, 1 + form.extra_cast)),
    )  # fmt: skip
    return ask, shape


def names(form: Form, data: dict[str, Any]) -> list[str]:
    """Ai được nói: người trong chuyện, hoặc đúng dàn vai của hình thức."""
    if not told(form):
        return [r.name for r in form.roles]
    banned = {r.name.lower() for r in form.roles} | {"người kể chuyện", "người dẫn"}
    found = [str(c.get("name") or "").strip()[:40] for c in writer._rows(data, "characters")]
    return list(dict.fromkeys(n for n in found if n and n.lower() not in banned)) or ["Nhân vật"]


def story_schema(form: Form, seconds: float, who: list[str]) -> dict[str, Any]:
    low, high = line_target(seconds, form)
    count = len(form.beats)
    said = {"type": "string", "maxLength": 200}
    line = writer._object(speaker=writer._enum(tuple(who)), text=said, feel=writer._enum(_FEELINGS))
    least, most = max(1, round(low / count)), max(2, -(-high // count))
    beat: dict[str, Any] = _list(line, least, most)
    if told(form):  # mỗi phần: một câu kể, rồi nhân vật nói
        beat = writer._object(tell=said, say=_list(line, 1, max(1, most - 1)))
    fields: dict[str, Any] = {f"p{i}_{key}": beat for i, (key, _d) in enumerate(form.beats, 1)}
    if not told(form):
        scene = {"type": "string", "maxLength": 160}
        fields = {"title": _SHORT, "place": _SHORT, "scene_en": scene, **fields}
    if _cards(form):
        item = writer._object(label=_SHORT, text=_SHORT, value=_SHORT)
        whole = {"type": "integer"}
        fields["cards"] = _list(
            writer._object(kind=writer._enum(_cards(form)), from_line=whole, to_line=whole,
                           title=_SHORT, left=_SHORT, right=_SHORT, items=_list(item, 1, 4)), 0, 2,
        )  # fmt: skip
    return writer._object(**fields)


def story_prompt(
    form: Form, source: str, seconds: float, theme_key: str, people: list[dict[str, Any]]
) -> str:
    low, high = line_target(seconds, form)
    beats = "\n".join(f"- p{i}_{key}: {duty}" for i, (key, duty) in enumerate(form.beats, 1))
    facts = (
        "CHỈ dùng dữ kiện có trong nội dung gốc."
        if form.facts_only
        else "Số liệu cụ thể chỉ lấy từ nội dung gốc."
    )
    if told(form):
        cast = "; ".join(f"{c.get('name')} ({c.get('role') or ''})" for c in people)
        voices = (
            f"NHÂN VẬT: {cast}.\nMỗi phần có hai ô. tell = MỘT câu kể ngôi thứ ba, tả nhân vật "
            "đang làm gì; mỗi phần một việc MỚI, chuyện phải tiến lên, không nhắc lại câu trước. "
            "say = câu nhân vật nói thành tiếng với nhau, xưng hô đúng vai (cháu với bà), "
            "không tả hành động. Mọi nhân vật đều phải được nói ít nhất một lần.\n"
        )
    else:
        roles = "\n".join(f"- {r.name}: {r.duty}" for r in form.roles)
        voices = f"VAI:\n{roles}\ntext chỉ là lời nói, không ghi tên ai đang nói.\n"
    helps = "; ".join(scriptwriter._CARD_HELP[k] for k in _cards(form))
    board = (
        f"cards: tối đa 2 bảng minh họa rất ngắn, gắn với lời từ from_line đến to_line. {helps}.\n"
        if helps
        else ""
    )
    craft = "" if told(form) else f"{form.craft} "
    tail = "" if told(form) else f"title: tên video ngắn. place: tên nơi chốn. {_PLACE_HELP}"
    return (
        f"NỘI DUNG GỐC:\n<<<\n{source}\n>>>\n\nViết kịch bản video {form.name.upper()} bằng "
        f"tiếng Việt, không khí {theme_of(theme_key).tone}. Khoảng {low}-{high} lời, mỗi lời một "
        f"câu trọn vẹn 6-20 từ, nói như người thật, bám sát nội dung.\n{voices}"
        f"CÁC PHẦN, đúng thứ tự:\n{beats}\n{craft}{facts}\n{board}{tail}"
    )


_SENTENCE = re.compile(r"[^.!?…]+[.!?…]+[\"'”’]?")  # noqa: RUF001
_LONG = 24  # quá chừng này từ thì chia thành nhiều lời


def _pieces(text: str) -> list[str]:
    """Bỏ câu bị cắt cụt ở cuối; lời dài chia theo câu."""
    text = " ".join(text.replace('"', "").split())
    found = [x.strip() for x in _SENTENCE.findall(text)]
    if not found:
        return [text + "."] if text else []
    if len(" ".join(found).split()) <= _LONG:
        return [" ".join(found)]
    out: list[str] = []
    for one in found:
        if out and len(f"{out[-1]} {one}".split()) <= _LONG:
            out[-1] = f"{out[-1]} {one}"
        else:
            out.append(one)
    return out


def story_data(form: Form, data: dict[str, Any]) -> dict[str, Any]:
    """Về đúng dạng `scriptwriter.build` đọc: một danh sách lời kèm phần, ai lên hình, cảm xúc."""
    teller = next((r for r in form.roles if r.offscreen), None)
    cast = writer._rows(data, "characters")
    if not told(form):
        cast = [{"name": r.name, "part": r.key, "role": r.name} for r in form.roles]
    elif teller:
        allowed = names(form, data)
        cast = [c for c in cast if str(c.get("name") or "").strip()[:40] in allowed]
        cast = [{**c, "part": "other"} for c in cast]
        cast.insert(0, {"name": teller.name, "part": teller.key, "role": teller.name})
    heard: set[str] = set()  # mô hình nhỏ hay chép lại y câu trước
    seen = [str(c.get("name") or "").strip() for c in cast if not teller or c["part"] != teller.key]
    lines: list[dict[str, Any]] = []
    shown: list[str] = seen[:1]

    def add(beat: str, speaker: str, text: str, feel: str) -> None:
        nonlocal shown
        text = re.sub(rf"^\s*{re.escape(speaker)}\s*:\s*", "", text) if speaker else text
        about = speaker and re.match(rf"{re.escape(speaker)}(?!\w)(?!\s*[,!?ơà])", text.strip())
        if teller and about:  # nhân vật tự kể mình ở ngôi thứ ba: đó là lời người dẫn
            speaker = teller.name
        named = [n for n in seen if n and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text)]
        shown = [speaker] if speaker in seen else named[:2] or shown
        for part in _pieces(text):
            if part.lower() in heard:
                continue
            heard.add(part.lower())
            lines.append(
                {"speaker": speaker, "beat": beat, "text": part, "emotion": feel, "action": "talk",
                 "listener": _REPLY.get(feel, "neutral") if speaker in seen else feel,
                 "shows": shown, "act": None}
            )  # fmt: skip

    for i, (beat, _duty) in enumerate(form.beats, 1):
        part = data.get(f"p{i}_{beat}")
        rows = part if isinstance(part, dict) else {"say": part}
        if teller and rows.get("tell"):
            add(beat, teller.name, str(rows["tell"]), "neutral")
        for row in writer._rows(rows, "say"):
            add(beat, str(row.get("speaker") or ""), str(row.get("text") or ""),
                str(row.get("feel") or "neutral"))  # fmt: skip
    return {**cast_data({**data, "characters": cast}), "lines": lines}
