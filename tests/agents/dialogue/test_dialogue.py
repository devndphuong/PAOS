# ruff: noqa: RUF001
"""Hội thoại thành hoạt hình (ADR-0051): giữ đúng lời, người nói, giọng riêng, cảnh quay kín."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
from typing import Any

import pytest

from agents.dialogue import casting, director, forms, language, parse, scriptwriter, writer
from agents.dialogue.agent import DialogueAgent, fingerprint
from agents.dialogue.forms import FORMS
from sdk.agent import AgentError

_TEXT = (
    "Lan: Minh ơi, tớ đậu rồi!\nMinh (ngạc nhiên): Thật á? Giỏi quá!\n"
    "Lan: Nhưng mà... tớ phải đi xa.\nMinh: Tớ sẽ nhớ cậu lắm.\nLan: Haha, cuối tuần tớ gọi mà!"
)


def test_the_words_are_kept_and_stage_directions_are_not_spoken() -> None:
    lines = parse.dialogue(_TEXT + "\nLan: [cười] Đi nhé lúc 8:30!")
    assert [x["speaker"] for x in lines] == ["Lan", "Minh", "Lan", "Minh", "Lan", "Lan"]
    assert lines[1]["original"] == "Thật á? Giỏi quá!"
    assert lines[1]["note"] == "ngạc nhiên"
    assert lines[5]["original"] == "Đi nhé lúc 8:30!"


def test_dialogue_without_names_gets_two_speakers() -> None:
    lines = parse.dialogue("- Em ăn cơm chưa?\n- Em ăn rồi.\n- Vậy đi dạo nhé!")
    script = writer.build_cast(lines, {}, "love")
    assert [x["speaker"] for x in lines] == ["An", "Bình", "An"]
    assert len(script["characters"]) == 2


def _raw(name: str, **more: Any) -> dict[str, Any]:
    return {"name": name, "gender": "female", "age": "adult", "outfit_color": "blue", **more}


def test_everyone_looks_and_sounds_different() -> None:
    lines = parse.dialogue("Lan: Chào!\nHoa: Chào!\nMai: Chào cả nhà!")
    data = {"characters": [_raw("lan"), _raw("Hoa"), _raw("Mai"), _raw("Người thừa")]}
    cast = writer.build_cast(lines, data, "daily")["characters"]
    casting.cast_voices(cast, "vi", FORMS["conversation"])
    assert [c["name"] for c in cast] == ["Lan", "Hoa", "Mai"]
    assert len({c["voice"]["id"] for c in cast}) == 3
    assert len({c["look"]["outfit_color"] for c in cast}) == 3
    assert len({c["look"]["hair_color"] for c in cast}) == 3


def test_vietnamese_left_in_a_translation_is_rejected() -> None:
    assert language.fits("Minh, I got the job!", "en", ["Minh"])
    assert language.fits("Thảo, wait!", "en", ["Thảo"])
    assert not language.fits("Tớ đậu rồi", "en", ["Minh"])


class _Ctx:
    def __init__(self, *, outside_down: bool = False, art_down: bool = False) -> None:
        self.calls: list[str] = []
        self.voices: list[str] = []
        self.toon: dict[str, Any] = {}
        self.saved: list[str] = []
        self.outside_down, self.art_down = outside_down, art_down
        self.script: dict[str, Any] = {}

    async def progress(self, *_args: Any) -> None:
        return None

    async def call(  # noqa: PLR0911 — mỗi loại câu hỏi một câu trả lời giả
        self, capability: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.calls.append(capability)
        if capability == "text.assist@1" and self.outside_down:
            raise RuntimeError("hết lượt")
        if capability.startswith("text."):
            wanted = payload["json_schema"]["properties"]
            if "beat" in json.dumps(wanted):
                return {"text": json.dumps(self.script)}
            if "characters" in wanted:
                return {
                    "text": json.dumps({"characters": [_raw("Lan"), _raw("Minh", gender="male")]})
                }
            if "rows" in wanted:
                row = {
                    "n": 1,
                    "back": "Minh, tớ đậu rồi",
                    "wrong": True,
                    "spoken": "Minh, I passed!",
                }
                return {"text": json.dumps({"rows": [row]})}
            if "items" in wanted:
                return {
                    "text": json.dumps({"items": [{"i": i, "text": f"T{i}"} for i in range(9)]})
                }
            rows = [{"n": n, "translated": f"Line {n}", "spoken": f"Say {n}"} for n in range(1, 6)]
            return {"text": json.dumps({"lines": rows})}
        if capability == "image.illustrate@1":
            if self.art_down:
                raise RuntimeError("không vẽ được")
            return {"images": [{"id": s["id"], "path": "nen.png"} for s in payload["shots"]]}
        if capability == "audio.narrate@1":
            self.voices.append(payload["voice"])
            return {
                "scenes": [
                    {
                        "id": s["id"], "path": f"{s['id']}.wav",
                        "duration_sec": 2.0 * len(s["lines"]),
                        "cues": [{"duration_sec": 2.0}] * len(s["lines"]),
                    }
                    for s in payload["scenes"]
                ]
            }  # fmt: skip
        self.toon = payload
        return {"video": {"path": "v.mp4", "srt_path": "v.srt", "duration_sec": payload["seconds"]}}

    async def write_artifact(self, _kind: str, name: str, _content: str, **_kw: Any) -> str:
        self.saved.append(name)
        return name

    async def write_artifact_file(self, _kind: str, name: str, _path: Path, **_kw: Any) -> str:
        self.saved.append(name)
        return name


async def _step(ctx: _Ctx, mode: str, project: dict[str, Any]) -> dict[str, Any]:
    agent = DialogueAgent()
    await agent.initialize(ctx)  # type: ignore[arg-type]
    plan = await agent.think({"toon": {"mode": mode, "project": project}})
    return (await agent.execute(plan)).data


async def _run(ctx: _Ctx, mode: str = "make", text: str = _TEXT, **settings: Any) -> dict[str, Any]:
    """`make` đi đúng đường của người dùng: viết, xác nhận, rồi mới dựng."""
    project = {"text": text, "settings": settings}
    script = await _step(ctx, "write", project)
    if mode == "write":
        return script
    return await _step(ctx, "make", {**project, "script": script, "confirmed": fingerprint(script)})


async def test_vietnamese_video_says_exactly_what_was_typed() -> None:
    ctx = _Ctx()
    await _run(ctx, language="vi")
    said = [x["spoken"] for x in ctx.toon["lines"]]
    assert said == [x["original"] for x in parse.dialogue(_TEXT)]
    assert [x["subtitle"] for x in ctx.toon["lines"]] == said
    assert len(set(ctx.voices)) == 2
    assert "text.assist@1" not in ctx.calls  # không chọn ChatGPT thì chữ không rời máy
    assert ctx.saved == [
        "kich-ban.json",
        "canh-p1-16x9.png",
        "hoat-hinh-16x9.srt",
        "hoat-hinh-16x9.mp4",
    ]


async def test_translation_keeps_every_version_of_a_line() -> None:
    script = await _run(_Ctx(), "write", language="en", engine="chatgpt")
    first = script["lines"][0]
    assert first["original"] == "Minh ơi, tớ đậu rồi!"
    assert first["translated"] == "Line 1"
    assert first["spoken"] == first["subtitle"] == "Minh, I passed!"  # lượt soát đã sửa câu này
    assert script["engine"] == "chatgpt"


async def test_a_dead_chatgpt_falls_back_and_says_so() -> None:
    ctx = _Ctx(outside_down=True)
    script = await _run(ctx, "write", engine="chatgpt")
    assert ctx.calls.count("text.assist@1") == 1
    assert "hết lượt" in script["notes"][0]
    assert script["engine"] == "local"


async def test_a_missing_background_does_not_stop_the_video() -> None:
    ctx = _Ctx(art_down=True)
    done = await _run(ctx)
    assert ctx.toon["places"][0]["image"] == ""
    assert "nền dựng sẵn" in done["notes"][0]


async def test_empty_and_overcrowded_dialogues_are_refused() -> None:
    with pytest.raises(AgentError, match="Chưa có nội dung"):
        await _run(_Ctx(), text="  \n ")
    with pytest.raises(AgentError, match="Tối đa 5 nhân vật"):
        await _run(_Ctx(), text="\n".join(f"Người {c}: Chào nhé" for c in "abcdef"))


async def test_shots_cover_the_whole_video_without_cutting_on_every_line() -> None:
    ctx = _Ctx()
    await _run(ctx, text=_TEXT + "\nMinh: Ừ.\nLan: Ừ.\nMinh: Đi nhé.\nLan: Đi đây.")
    shots, lines = ctx.toon["shots"], ctx.toon["lines"]
    assert shots[0]["start"] == 0
    assert shots[-1]["end"] == ctx.toon["seconds"]
    assert all(a["end"] == b["start"] for a, b in itertools.pairwise(shots))
    assert all(s["end"] - s["start"] >= 1.0 for s in shots)
    assert shots[0]["kind"] == "wide"
    assert "close" in {s["kind"] for s in shots}
    assert all(a["end"] <= b["start"] for a, b in itertools.pairwise(lines))


def test_a_new_place_starts_a_new_scene() -> None:
    lines = [
        {"n": n, "speaker": "AB"[n % 2], "original": "x", "emotion": "neutral", "seconds": 2.0,
         "listener": "neutral", "to": "BA"[n % 2]}
        for n in range(1, 7)
    ]  # fmt: skip
    places = [{"id": "p1", "from_line": 1}, {"id": "p2", "from_line": 4}]
    scenes, total = director.timeline(lines, places, 1.0)
    shots = director.plan_shots(lines, scenes, 2)
    assert [s["place"] for s in scenes] == ["p1", "p2"]
    assert scenes[0]["end"] == scenes[1]["start"] <= lines[3]["start"]
    assert scenes[1]["end"] == total
    assert [s["transition"] for s in shots if "transition" in s] == ["open", "fade"]


# --- ADR-0053: mười hình thức, năm ngôn ngữ, bắt buộc xác nhận ----------------------------------
async def test_nothing_is_made_before_the_user_confirms_exactly_this_script() -> None:
    ctx = _Ctx()
    project: dict[str, Any] = {"text": _TEXT, "settings": {}}
    with pytest.raises(AgentError, match="Chưa có kịch bản"):
        await _step(ctx, "make", project)
    script = await _step(ctx, "write", project)
    ctx.calls.clear()
    with pytest.raises(AgentError, match="chưa được bạn xác nhận"):
        await _step(ctx, "make", {**project, "script": script})
    agreed = fingerprint(script)
    script["lines"][0]["spoken"] = "Câu khác"
    with pytest.raises(AgentError, match="chưa được bạn xác nhận"):
        await _step(ctx, "make", {**project, "script": script, "confirmed": agreed})
    assert ctx.calls == []  # chưa xác nhận thì không vẽ, không đọc, không dựng gì


async def test_edited_lines_are_the_ones_spoken_and_the_only_ones_retranslated() -> None:
    ctx = _Ctx()
    project: dict[str, Any] = {"text": _TEXT, "settings": {"language": "en", "engine": "chatgpt"}}
    script = await _step(ctx, "write", project)
    assert script["lines"][0]["back"] == "Minh, tớ đậu rồi"
    script["notes"] = ["Cần bạn soát"]
    script["lines"][1]["spoken"] = "My own words"
    script["lines"][2] |= {"original": "Câu mới", "stale": True}
    again = await _step(ctx, "translate", {**project, "script": script})
    assert again["notes"] == ["Cần bạn soát"]
    assert again["lines"][1]["spoken"] == "My own words"
    assert again["lines"][2]["spoken"] == "Say 3"
    assert "stale" not in again["lines"][2]
    again["lines"].pop(0)
    await _step(ctx, "make", {**project, "script": again, "confirmed": fingerprint(again)})
    said = ctx.toon["lines"]
    assert [x["n"] for x in said] == [1, 2, 3, 4]
    assert all(x["subtitle"] == x["spoken"] for x in said)


def test_every_form_has_its_own_structure() -> None:
    assert len(FORMS) == 10
    flows = [tuple(k for k, _ in f.beats) for k, f in FORMS.items() if k != "conversation"]
    assert len(set(flows)) == 9
    assert all(5 <= len(x) <= 6 for x in flows)
    for form in FORMS.values():
        low, high = forms.line_target(30, form)
        assert len(form.beats) <= low < high


def _news(numbers: str = "Cầu dài 320 mét.", drop: str = "") -> dict[str, Any]:
    beats = [b[0] for b in FORMS["news"].beats if b[0] != drop]
    line = {"speaker": "Minh Anh", "emotion": "neutral", "action": "talk", "listener": "neutral"}
    lines = [{**line, "beat": b, "text": numbers, "shows": []} for b in beats]
    card = {
        "kind": "bars", "from_line": 1, "to_line": 2, "title": "Dài", "left": "", "right": "",
        "items": [{"label": "A", "text": "m", "value": v} for v in ("320", "9")],
    }  # fmt: skip
    return {
        "title": "Tin", "lines": lines, "cards": [card, {**card, "kind": "versus"}],
        "characters": [{"name": "Minh Anh", "part": "anchor", "gender": "female"}],
    }  # fmt: skip


def test_made_up_numbers_missing_parts_and_wrong_charts_are_caught() -> None:
    form, source = FORMS["news"], "Cầu dài 320 mét, vốn 1.200 tỷ."
    good = scriptwriter.build(form, _news(), source, "office")
    assert scriptwriter.problems(form, good, source) == []
    assert good["cards"] == []  # một cột có số lạ thì còn một cột: không đủ thành biểu đồ
    bad = scriptwriter.build(form, _news("Cầu dài 999 mét.", drop="lead"), source, "office")
    found = "; ".join(scriptwriter.problems(form, bad, source))
    assert "999" in found
    assert "lead" in found
    assert scriptwriter.numbers("1.200 và 1,200 và 05") == {"1200", "5"}


async def test_a_script_that_stays_wrong_is_kept_but_flagged() -> None:
    ctx = _Ctx()
    ctx.script = _news("Cầu dài 999 mét.")
    script = await _run(ctx, "write", text="Cầu dài 320 mét.", form="news", engine="chatgpt")
    assert ctx.calls.count("text.assist@1") == 3
    assert any("999" in x for x in script["notes"])


async def test_a_narrated_story_shows_the_people_not_the_narrator() -> None:
    ctx = _Ctx()
    beats = [b[0] for b in FORMS["story"].beats]
    base = {"emotion": "neutral", "action": "none", "listener": "sad"}
    ctx.script = {
        "title": "T", "characters": [
            {"name": "Người kể", "part": "narrator"},
            {"name": "Tí", "part": "other", "age": "child"},
        ],
        "lines": [
            {**base, "speaker": "Người kể" if i % 2 == 0 else "Tí", "beat": b, "text": f"Lời {b}",
             "shows": ["Tí"] if i == 2 else []}
            for i, b in enumerate(beats)
        ],
    }  # fmt: skip
    await _run(ctx, text="Chuyện Tí đi tìm mẹ", form="story", engine="chatgpt")
    kinds = {s["kind"] for s in ctx.toon["shots"]}
    assert "scenery" in kinds
    assert not any("Người kể" in s["focus"] for s in ctx.toon["shots"])
    assert len(set(ctx.voices)) == 2


def test_language_of_the_input_and_of_the_output() -> None:
    assert language.detect("Hôm nay trời đẹp quá") == "vi"
    assert language.detect("What is the plan for today, and is it good?") == "en"
    assert language.detect("今日はいい天気ですね") == "ja"
    assert language.detect("今天天气很好") == "zh"
    assert language.detect("오늘 날씨가 좋네요") == "ko"
    assert not language.fits("Tớ nhớ cậu", "ja", [])
    assert not any(language.fits(x, code, []) for x in ("", " … ") for code in language.LANGUAGES)
    assert not language.fits("こんにちは", "zh", [])
    assert language.fits("君に会いたい", "ja", [])


@pytest.mark.parametrize(
    ("text", "code", "ok"),
    [
        ("나는 이 밥盒을 선물했어요.", "ko", False), ("너무 잘 behaves.", "ko", False),
        ("iPhone을 샀어요.", "ko", True), ("とても优秀ですね", "ja", False),
        ("とても優秀ですね", "ja", True), ("我回來了，坐下吧", "zh", False),
        ("我回来了，坐下吧", "zh", True), ("I like 寿司", "en", False),
    ],
)  # fmt: skip
def test_mixed_scripts_are_not_a_translation(text: str, code: str, ok: bool) -> None:
    assert language.fits(text, code, []) is ok


@pytest.mark.parametrize("code", ["vi", "en", "ja", "ko", "zh"])
def test_each_language_has_enough_different_voices(code: str) -> None:
    people = [
        {"name": n, "gender": g, "age": a, "manner": "calm"}
        for n, g, a in (("A", "female", "adult"), ("B", "male", "adult"), ("C", "female", "elder"),
                        ("D", "male", "teen"), ("E", "male", "child"))
    ]  # fmt: skip
    casting.cast_voices(people, code, FORMS["debate"])
    assert len({p["voice"]["id"] for p in people}) == 5


def test_numbers_are_not_cut_and_east_asian_sentences_are() -> None:
    assert parse.sentences("Giá 1.200 đồng. Rẻ 3.5 lần!") == ["Giá 1.200 đồng.", "Rẻ 3.5 lần!"]
    assert parse.sentences("そうだね。行こう！") == ["そうだね。", "行こう！"]


async def test_previewing_one_line_keeps_its_action_and_partner() -> None:
    ctx = _Ctx()
    project: dict[str, Any] = {"text": _TEXT, "settings": {}}
    script = await _step(ctx, "write", project)
    hug = {"character": "Minh", "action": "hug", "target": "Lan", "prop": ""}
    script["lines"][3]["act"] = hug
    project |= {"script": script, "confirmed": fingerprint(script), "settings": {"only": 4}}
    await _step(ctx, "make", project)
    lines = ctx.toon["lines"]
    assert len(lines) == 1
    assert lines[0]["act"]["action"] == "hug"
    assert lines[0]["act"]["target"] == lines[0]["to"] == "Lan"
    assert "action" in {s["kind"] for s in ctx.toon["shots"]}


async def test_each_frame_has_its_own_subtitles_and_one_failure_spares_the_rest() -> None:
    ctx = _Ctx()
    seen: list[dict[str, Any]] = []
    call = ctx.call

    async def film(capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability == "video.toon@1":
            seen.append(payload)
            if payload["aspect"] == "1:1":
                raise RuntimeError("hết chỗ")
        return await call(capability, payload)

    ctx.call = film  # type: ignore[method-assign]
    outputs = [
        {"aspect": "9:16", "subtitles": "yes", "captions": {"look": "full"}},
        {"aspect": "1:1", "subtitles": "yes", "captions": {}},
        {"aspect": "16:9", "subtitles": "none", "captions": {}},
    ]
    out = await _run(ctx, outputs=outputs)
    assert [(x["aspect"], x["subtitles"], x["captions"]["look"]) for x in seen] == [
        ("9:16", True, "full"), ("1:1", True, "karaoke"), ("16:9", False, "karaoke"),
    ]  # fmt: skip
    assert out["outputs"] == ["9:16", "16:9"]
    assert any("1:1" in x for x in out["notes"])
    assert {"hoat-hinh-9x16.mp4", "hoat-hinh-16x9.mp4"} <= set(ctx.saved)
    assert ctx.calls.count("audio.narrate@1") == 2  # mỗi người thu giọng một lần cho mọi khung


def test_an_old_confirmation_still_counts_and_a_new_picture_needs_a_new_one() -> None:
    line = {"speaker": "A", "original": "x", "spoken": "x", "act": None}
    old = {"lines": [line]}
    shown = {"lines": [{**line, "thing": {"key": "book", "place": "near"}}]}
    assert fingerprint(old) == fingerprint({"lines": [{**line, "thing": None}]})
    assert fingerprint(old) != fingerprint(shown)


async def test_the_traditional_cast_is_filmed_as_a_conversation() -> None:
    ctx = _Ctx()
    films: list[dict[str, Any]] = []
    call = ctx.call

    async def film(capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability == "text.translate@1":
            return {"text": f"{payload['target']}: {payload['text']}"}
        if capability == "video.lesson@1":
            films.append(payload)
            if payload["aspects"] == ["16:9"]:
                raise RuntimeError("hết chỗ")
            return {"video": {"videos": [{"path": "v.mp4"}], "srt_path": "v.srt",
                              "duration_sec": 9.0}}  # fmt: skip
        return await call(capability, payload)

    ctx.call = film  # type: ignore[method-assign]
    outputs = [{"aspect": a, "subtitles": "yes", "captions": {}} for a in ("9:16", "16:9", "1:1")]
    brief = {"title": "Tin vui", "scene": "gian bếp", "people": {"Lan": "bright_woman"}}
    out = await _run(ctx, style="puppet", english=True, outputs=outputs, brief=brief)
    lesson = films[0]["lesson"]
    assert lesson["title"] == "Tin vui"
    assert lesson["cast"]["c0"] == "bright_woman"
    assert len({t["who"] for t in lesson["turns"]}) == 2
    assert all(t["en"].startswith("en: ") for t in lesson["turns"])
    assert set(films[0]["voices"]) == {f"t{n}" for n in range(len(lesson["turns"]))}
    assert len(lesson["places"]) == 3  # một nơi, ba góc máy
    assert out["outputs"] == ["9:16"]  # khung hỏng không kéo theo khung đã xong
    assert any("khung vuông" in x for x in out["notes"])
    assert any("16:9" in x for x in out["notes"])


async def test_the_whole_script_can_be_shown_beside_the_traditional_cast() -> None:
    ctx = _Ctx()
    films: list[dict[str, Any]] = []
    drawn: list[tuple[int, int]] = []
    call = ctx.call

    async def film(capability: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability == "video.lesson@1":
            films.append(payload)
            return {"video": {"videos": [{"path": "v.mp4"}], "duration_sec": 9.0}}
        if capability == "image.illustrate@1":
            drawn.extend((s["width"], s["height"]) for s in payload["shots"])
        return await call(capability, payload)

    ctx.call = film  # type: ignore[method-assign]
    outputs = [
        {"aspect": "9:16", "subtitles": "both", "captions": {"look": "full", "size": "large"}},
        {"aspect": "16:9", "subtitles": "none", "captions": {}},
    ]
    await _run(ctx, style="puppet", outputs=outputs)
    tall, wide = films
    assert tall["captions"]["9:16"]["look"] == "full"
    assert tall["captions"]["9:16"]["size"] == "large"
    assert tall["lesson"]["places"] == wide["wide_places"]  # phần hình nằm ngang: dùng chung tranh
    assert all(w > h for w, h in drawn)
    assert len(drawn) == 3
    assert (tall["lesson"]["bare"], wide["lesson"]["bare"]) == (False, True)
