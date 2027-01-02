"""Kịch bản của màn Hoạt hình kể chuyện -> bài hội thoại dựng bằng nhân vật tranh gốc (ADR-0080)."""

from __future__ import annotations

import re
import zlib
from typing import Any

from agents.dialogue.language import VIETNAMESE
from agents.lesson import phrases, talk, troupe

ASPECTS = ("9:16", "16:9")
_PEOPLE_IN = re.compile(r"\b(?:người|hai|ba|bạn|anh|chị|cô|bé|ông|bà|gặp|nói chuyện)\b", re.I)
_MOODS = {
    "happy": "happy", "laugh": "happy", "loving": "happy", "sad": "sad", "cry": "sad",
    "surprised": "surprised", "scared": "surprised", "worried": "sad", "thinking": "think",
    "shy": "think",
}  # fmt: skip


def dress(script: dict[str, Any], asked: dict[str, str], seed: str) -> None:
    """Chọn nhân vật và giọng cho từng người. Mỗi dự án một dàn khác nhau; người dùng đổi được."""
    people = [c for c in script["characters"] if not c.get("offscreen")]
    hints = [
        (c["name"], asked.get(c["name"]) or str(c.get("gender") or "")) for c in people
    ]  # fmt: skip
    number = zlib.crc32(seed.encode())
    models, voices = troupe.cast(hints, str(script.get("language") or "vi"), [], number % 997)
    for person, model, voice in zip(people, models, voices, strict=True):
        gender, age = troupe.PEOPLE[model][:2]
        person |= {"gender": gender, "age": age}
        person["look"] = {**(person.get("look") or {}), "model": model}
        person["voice"] = {**(person.get("voice") or {}), "id": voice, "pitch": 1.0}


def set_scene(script: dict[str, Any], scene: str, described: str = "") -> None:
    """Nơi diễn ra người dùng ghi trong đề bài thắng nơi máy đoán. `described` là lời tả đó bằng
    tiếng Anh; lời tả nhắc tới người thì lấy nơi có sẵn trong kho, kẻo tranh nền vẽ ra người."""
    if not scene or not script.get("places"):
        return
    bank, known = phrases._bank()["places"], phrases.spot(scene)
    if not described or (known and _PEOPLE_IN.search(scene)):
        described = bank[phrases.place_for(scene)]
    elif known:  # lời tả soạn sẵn đứng trước: "Japanese language class" một mình thì vẽ ra con phố
        described = f"{bank[known]}, {described[:1].lower()}{described[1:]}"
    script["places"][0] |= {"name": scene[:60], "scene_en": described}


def views(places: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any], str]]:
    """(mã góc máy, bối cảnh, lời tả cho máy vẽ). Một nơi thì ba góc;
    nhiều nơi thì mỗi nơi một tranh để không phải chờ vẽ lâu."""
    look = "anime background art, {}, no people, vibrant colors, clean lines"
    angles = {"wide": "", "left": ", different angle, window side", "right": ", reverse angle"}
    out = []
    for place in places:
        for angle, more in angles.items() if len(places) == 1 else [("wide", "")]:
            words = " ".join(str(place["scene_en"]).split()[:24])
            out.append((f"{place['id']}-{angle}", place, look.format(words + more)))
    return out


def lesson(
    script: dict[str, Any], title: str, english: bool
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """(bài hội thoại, tiếng nói theo khóa lời). Giọng đã thu sẵn ở từng lời."""
    language = str(script.get("language") or "vi")
    shown = [c for c in script["characters"] if not c.get("offscreen")]
    speaking = {x["speaker"] for x in script["lines"]}
    shown = [c for c in shown if c["name"] in speaking] or shown[:2]
    key = {c["name"]: f"c{n}" for n, c in enumerate(shown)}
    places = sorted(script["places"], key=lambda p: p["from_line"])
    turns, voices = [], {}
    for n, line in enumerate(script["lines"]):
        place = next((p for p in reversed(places) if p["from_line"] <= line["n"]), places[0])
        original = str(line["original"])
        mean = original if VIETNAMESE.search(original) else str(line.get("meaning") or "")
        emotion = str(line.get("emotion") or "")
        # cảm xúc người dùng tự chọn thắng phần suy từ lời nói
        guess = "" if line.get("felt") else talk.mood_of(line["spoken"])
        turns.append({
            "who": key.get(line["speaker"], ""), "text": line["spoken"],
            "vi": "" if language == "vi" else mean, "en": str(line.get("english") or ""),
            "mood": guess or _MOODS.get(emotion, ""),
            "rate": line.get("rate") or 1.0, "place": f"{place['id']}-",
        })  # fmt: skip
        words, cues = line.get("words") or [], line.get("cues") or []
        voices[f"t{n}"] = {
            "path": line["audio"], "text": line["spoken"], "language": language,
            "cues": [
                {"text": s, "duration_sec": d, **({"words": words[i]} if i < len(words) else {})}
                for i, (s, d) in enumerate(zip(line["sentences"], cues, strict=False))
            ],
        }  # fmt: skip
    return {
        "kind": talk.KIND, "title": title, "language": language, "english": english,
        "names": {v: k for k, v in key.items()},
        "cast": {key[c["name"]]: _model(c) for c in shown},
        "hook": phrases._lines(title) if title else [], "turns": turns, "recap": [], "ask": "",
        "told": sorted(voices), "seed": zlib.crc32(title.encode()) % 97,
    }, voices  # fmt: skip


def _model(person: dict[str, Any]) -> str:
    """Dự án cũ hoặc trẻ em chưa có giọng riêng trong đoàn: chọn người gần nhất."""
    chosen = str((person.get("look") or {}).get("model") or "")
    if chosen in troupe.PEOPLE:
        return chosen
    gender = str(person.get("gender") or "female")
    return troupe.cast([(person["name"], gender)], "vi", [])[0][0]
