# ruff: noqa: RUF001, E501 — đọc cả dấu câu kiểu Nhật
"""Bài hội thoại: mỗi người nói đúng lời của mình, mỗi lời một lần (ADR-0080).

Bài là dữ liệu thuần, không gắn với ngôn ngữ nào, nên màn Hoạt hình kể chuyện dùng chung bộ dựng."""

from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import Any

import yaml

from agents.lesson import phrases, reader, troupe

KIND = "talk"
MOST = 24
_COMMON = Path(__file__).parent / "talks.yaml"
_MARKS = re.compile(r"[\s。、．.!！?？「」…]")
_SENTENCE = re.compile(r"[^。！？!?]+[。！？!?]*")
_NAME = re.compile(r"^(?:(?:私|わたし|僕|ぼく)は)?([ァ-ヶー]{2,12})です$")
# Lời nói -> cảm xúc, xét từ trên xuống. Người diễn theo lời, kể cả khi đề bài không dặn.
_MOODS = (
    (r"はじめまして|よろしく|ございます|どういたしまして|nice to meet|rất vui", "bow"),
    (r"こんにちは|おはよう|こんばんは|hello|^hi\b|xin chào|chào", "greet"),
    (r"ありがとう|嬉し|うれし|よかった|すごい|やった|thank|great|cảm ơn|tuyệt|vui quá|giỏi", "happy"),
    (r"すみません|ごめん|申し訳|sorry|xin lỗi", "sorry"),
    (r"本当|ほんとう|まさか|えっ|[!！]|really|thật (?:á|sao|à)|trời", "surprised"),
    (r"悲し|残念|痛|さびし|sad|buồn|tiếc|nhớ (?:cậu|bạn|anh|em)", "sad"),
    (r"か[。？?]*$|[?？]", "ask"),
    (r"^(?:はい|ええ|うん|そうです|yes|vâng|ừ|đúng)", "nod"),
    (r"^(?:いいえ|いや|no\b|không)", "shake"),
    (r"えっと|うーん|たぶん|hmm|maybe|ờm|chắc là|nhưng mà", "think"),
)  # fmt: skip
_KANA = {
    **dict(zip("アイウエオ", "aiueo", strict=True)), "ン": "n", "ッ": "", "ー": "",
    **{k: c + v for c, row in {"k": "カキクケコ", "s": "サシスセソ", "t": "タチツテト", "n": "ナニヌネノ",
       "h": "ハヒフヘホ", "m": "マミムメモ", "l": "ラリルレロ", "g": "ガギグゲゴ", "z": "ザジズゼゾ",
       "d": "ダヂヅデド", "b": "バビブベボ", "p": "パピプペポ"}.items()
       for k, v in zip(row, "aiueo", strict=True)},
    "ヤ": "ya", "ユ": "yu", "ヨ": "yo", "ワ": "oa", "ャ": "ya", "ュ": "yu", "ョ": "yo",
    "ァ": "a", "ィ": "i", "ゥ": "u", "ェ": "e", "ォ": "o",
}  # fmt: skip


@functools.lru_cache(maxsize=1)
def _common() -> dict[str, list[str]]:
    return dict(yaml.safe_load(_COMMON.read_text(encoding="utf-8"))["common"])


def _flat(text: str) -> str:
    return _MARKS.sub("", text)


def names_in(speakers: list[str]) -> dict[str, str]:
    """ミン -> Minh, ラン -> Lan: tên người nói viết bằng katakana trong lời thoại."""

    def bare(text: str) -> str:
        flat = re.sub(r"[^a-z]", "", troupe.plain(text)).replace("r", "l")
        return re.sub(
            r"(?<=[aeiou])(nh|ng|n|m|c|ch|t|p)$", lambda m: "n" if m[0][0] in "nm" else "", flat
        )

    return {bare(s): s for s in speakers if bare(s)}


def katakana_names(texts: list[str], speakers: list[str]) -> dict[str, str]:
    """Tên người nói viết bằng katakana trong lời, để máy dịch không đọc ミン thành "Min"."""
    known = names_in(speakers)
    found = dict.fromkeys(w for t in texts for w in re.findall(r"[ァ-ヶー]{2,12}", t))
    return {w: known[_latin(w)] for w in found if _latin(w) in known}


def _latin(kana: str) -> str:
    return "".join(_KANA.get(c, "") for c in kana)


def meaning(ja: str, speakers: list[str], vocab: list[dict[str, str]]) -> tuple[str, str]:
    """(nghĩa Việt, nghĩa Anh) khi chắc chắn biết: câu người dùng cho, câu rất quen, "Tên です".
    Có một câu không biết thì bên đó rỗng, để dịch cả lời một lần cho liền mạch."""
    given = {_flat(w["ja"]): w["vi"].strip(" .") for w in vocab if w.get("vi")}
    known = names_in(speakers)
    vi: list[str] = []
    en: list[str] = []
    for part in _SENTENCE.findall(ja):
        flat = _flat(part)
        if not flat:
            continue
        named = _NAME.match(flat)
        who = known.get(_latin(named[1])) if named else None
        common = _common().get(flat, ["", ""])
        vi.append(given.get(flat) or (f"Tôi là {who}" if who else common[0]))
        en.append(f"I'm {who}" if who else common[1])

    def joined(rows: list[str]) -> str:
        return " ".join(r if r[-1:] in "?!" else f"{r}." for r in rows) if all(rows) else ""

    return joined(vi), joined(en)


def mood_of(text: str, note: str = "") -> str:
    said = f"{note} {text}".strip().lower()
    return next(
        (m for rule, m in _MOODS if re.search(rule, text.lower()) or re.search(rule, said)), ""
    )


def title_of(paper: reader.Paper, speakers: list[str]) -> str:
    if paper.title:
        return paper.title
    return (
        f"Hội thoại giữa {' và '.join(speakers[:2])}"
        if len(speakers) > 1
        else "Hội thoại tiếng Nhật"
    )


def build(
    title: str, turns: list[dict[str, Any]], *, language: str = "ja", scene: str = "", ask: str = "",
    recap: list[dict[str, Any]] | None = None, recap_title: str = "", people: dict[str, str] | None = None,
    recent: list[dict[str, Any]] | None = None, seed: int = 0, english: bool = False,
    tags: tuple[str, ...] = (),
) -> dict[str, Any]:  # fmt: skip
    """`turns`: {speaker, text, vi, en, kana, read, note}. Người nói rỗng là lời dẫn.
    `people`: tên -> mã nhân vật hoặc giới, khi người dùng đã chỉ định."""
    speakers = list(dict.fromkeys(t["speaker"] for t in turns if t["speaker"]))
    chosen = people or {}
    who = {name: f"c{n}" for n, name in enumerate(speakers)}
    cast, voices = troupe.cast(
        [(n, chosen.get(n, "")) for n in speakers], language, recent or [], seed
    )
    title = title.strip().rstrip(" .")
    rows = [
        {
            "who": who.get(t["speaker"], ""), "text": t["text"], "kana": t.get("kana") or "",
            "read": t.get("read") or "", "vi": t.get("vi") or "", "en": t.get("en") or "",
            "mood": t.get("mood") or mood_of(t["text"], t.get("note") or ""),
            **({"place": t["place"]} if t.get("place") else {}),
        }
        for t in turns
    ]  # fmt: skip
    return {
        "kind": KIND,
        "title": title[:1].upper() + title[1:],
        "language": language,
        "names": {key: name for name, key in who.items()},
        "cast": {f"c{n}": p for n, p in enumerate(cast)},
        "voices": {f"c{n}": v for n, v in enumerate(voices)},
        "narrator": troupe.narrator(recent or [], seed),
        "hook": phrases._lines(title),
        "say": f"{phrases._spoken(title)}.",
        "turns": rows,
        "places": views(scene),
        "recap": recap or [],
        "recap_title": recap_title,
        "ask": ask.strip(),
        "english": english,
        "tags": ["hoctiengnhat", "hoithoaitiengnhat", "tiengnhatgiaotiep", *tags]
        if language == "ja"
        else list(tags),
    }


def views(scene: str, described: str = "") -> dict[str, str]:
    """Một nơi, ba góc máy: cảnh rộng có cả hai người, và góc sau lưng mỗi người."""
    base = described or phrases._bank()["places"][phrases.place_for(scene)]
    return {
        "wide": base,
        "left": f"{base}, different angle, window side",
        "right": f"{base}, reverse angle, opposite wall",
    }


def problems(lesson: dict[str, Any]) -> list[str]:
    turns = lesson.get("turns") or []
    out = [] if 1 <= len(turns) <= MOST else [f"hội thoại cần từ 1 đến {MOST} lượt lời"]
    for n, turn in enumerate(turns, 1):
        if lesson.get("language") != "vi" and not turn.get("vi"):
            out.append(f"lời {n} ({turn['text']}) thiếu nghĩa tiếng Việt")
    return out


def outline(lesson: dict[str, Any]) -> dict[str, Any]:
    def line(t: dict[str, Any]) -> str:
        name = lesson["names"].get(t.get("who", ""), "")
        mean = f" ({t['vi']})" if t.get("vi") and t["vi"] != t["text"] else ""
        also = f" [{t['en']}]" if lesson.get("english") and t.get("en") else ""
        return f"{name}: {t['text']}{mean}{also}" if name else f"{t['text']}{mean}{also}"

    people = [
        f"{lesson['names'][k]} là {troupe.PEOPLE[p][2]}" for k, p in lesson["cast"].items()
    ]  # fmt: skip
    return {
        "title": lesson["title"],
        "hook": f"{lesson['title']}.",
        "points": [line(t) for t in lesson["turns"]],
        "also": [f"Nhân vật: {', '.join(people)}"]
        + [f"Nhắc lại cuối video: {line(r)}" for r in lesson["recap"]],
        "cta": lesson["ask"],
        "tags": list(lesson["tags"]),
        "lesson": lesson,
    }
