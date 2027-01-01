"""Bộ bài tiếng Nhật và agent dựng bài (ADR-0069)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agents.lesson import bank, phrases
from agents.lesson.agent import LessonAgent
from sdk.agent import AgentError


def test_every_lesson_is_complete_and_teaches_by_changing_one_word() -> None:
    lessons = bank.lessons()
    assert len(lessons) >= 7  # đủ cho chiến dịch một tuần
    assert len({x["title"] for x in lessons}) == len({x["id"] for x in lessons}) == len(lessons)
    for lesson in lessons:
        assert bank.problems(lesson) == [], lesson["id"]
        slot, *rest = lesson["fix"]["parts"]
        tail = "".join(p["ja"] for p in rest)
        assert slot["slot"] is True
        assert lesson["right"]["ja"] == f"{slot['ja']}{tail}。", lesson["id"]
        for key in ("swap", "turn"):  # chỉ khác đúng phần đầu câu
            assert lesson[key]["ja"].endswith(f"{tail}。"), (lesson["id"], key)
        assert "…" in lesson["turn"]["blank"]
        assert lesson["cast"]["you"] != lesson["cast"]["other"]
        # 日本 có hai cách đọc: chữ hiện một đằng, giọng có thể nói một nẻo
        assert not any("日本" in lesson[k]["ja"] for k in bank.SPOKEN), lesson["id"]


def test_broken_lessons_are_named_not_rendered() -> None:
    lesson = bank.lessons()[0]
    lesson["turn"]["ja"] = "one tea please"
    lesson["why"] = "Chỉ có một câu."
    lesson["things"] = ["coffee"]
    assert len(bank.problems(lesson)) == 4  # câu turn vừa không phải tiếng Nhật, vừa sai khuôn
    spicy = bank.lessons()[0]
    spicy["ask"]["ja"] = "辛いのは大丈夫ですか。"  # từng hiện "tsurai" thay vì "karai"
    assert any("からい" in x for x in bank.problems(spicy))
    del lesson["reply"]
    assert bank.problems(lesson) == ["thiếu reply"]


def test_reader_sees_every_japanese_sentence_before_approving() -> None:
    lesson = bank.lessons()[0]
    item = bank.outline(lesson)
    shown = " ".join([*item["points"], *item["also"]])
    assert all(lesson[k]["ja"] in shown and lesson[k]["vi"] in shown for k in bank.SPOKEN)


def test_used_lessons_are_not_offered_again() -> None:
    first, second, *_ = bank.lessons()
    assert bank.unused([first["title"].upper()])[0]["id"] == second["id"]


class _Ctx:
    def __init__(self, root: Path, draws: bool = True) -> None:
        self.root, self.draws = root, draws
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.files: list[str] = []

    async def progress(self, *_a: Any) -> None:
        return None

    async def call(self, ref: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((ref, payload))
        if ref == "audio.narrate@1":
            return {"scenes": [{"id": s["id"], "path": "a.wav"} for s in payload["scenes"]]}
        if ref == "image.illustrate@1":
            if not self.draws:
                raise RuntimeError("card bận")
            return {"images": [{"id": s["id"], "path": f"{s['id']}.png"} for s in payload["shots"]]}
        video = self.root / "v.mp4"
        video.write_bytes(b"x")
        shapes = [{"aspect": a, "path": str(video)} for a in payload["aspects"]]
        return {"video": {"videos": shapes, "duration_sec": 30.0}}

    async def write_artifact_file(self, _k: str, name: str, _p: Path, mime: str = "") -> str:
        self.files.append(name)
        return name

    async def write_artifact(self, _k: str, name: str, _t: str, mime: str = "") -> str:
        self.files.append(name)
        return name


async def _run(
    ctx: _Ctx, lesson: dict[str, Any], aspects: list[str] | None = None
) -> tuple[LessonAgent, Any]:
    agent = LessonAgent()
    await agent.initialize(ctx)  # type: ignore[arg-type]
    assert (await agent.validate({"lesson": lesson})).ok
    return agent, await agent.execute(await agent.think({"lesson": lesson, "aspects": aspects}))


async def test_each_person_speaks_japanese_with_a_japanese_voice(tmp_path: Path) -> None:
    ctx, lesson = _Ctx(tmp_path), bank.lessons()[0]
    agent, result = await _run(ctx, lesson)
    reads = [p for ref, p in ctx.calls if ref == "audio.narrate@1"]
    voices = {p["voice"]: {s["id"] for s in p["scenes"]} for p in reads if p["language"] == "ja"}
    assert voices == {"st:M1": {"wrong", "right", "swap", "turn"}, "st:F1": {"huh", "reply"}}
    [job] = [p for ref, p in ctx.calls if ref == "video.lesson@1"]
    assert job["voices"]["right"]["text"] == lesson["right"]["ja"]
    assert job["lesson"]["places"] == {"other": "9:16 other.png", "you": "9:16 you.png"}
    await agent.publish(result)
    assert ctx.files == ["bai-hoc.mp4", "tu-cham.json"]


async def test_missing_picture_is_reported_not_hidden(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path, draws=False)
    _, result = await _run(ctx, bank.lessons()[0])
    assert "card bận" in result.data["notes"][0]


async def test_no_video_is_a_failure(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path)
    inner = ctx.call

    async def call(ref: str, payload: dict[str, Any]) -> dict[str, Any]:
        made = await inner(ref, payload)
        return {"video": {"duration_sec": 1}} if ref == "video.lesson@1" else made

    ctx.call = call  # type: ignore[method-assign]
    with pytest.raises(AgentError, match="Chưa dựng được"):
        await _run(ctx, bank.lessons()[0])


async def test_unknown_character_is_refused() -> None:
    lesson = bank.lessons()[0]
    lesson["cast"]["you"] = "ai-do"
    checked = await LessonAgent().validate({"lesson": lesson})
    assert not checked.ok
    assert "ai-do" in checked.reason


async def test_both_shapes_come_from_one_reading(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path)
    await _run(ctx, bank.lessons()[0], ["9:16", "16:9"])
    assert sum(ref == "audio.narrate@1" for ref, _ in ctx.calls) == 3  # giọng đọc đúng một lượt
    [art] = [p for ref, p in ctx.calls if ref == "image.illustrate@1"]
    assert {(s["width"], s["height"]) for s in art["shots"]} == {(512, 896), (896, 512)}
    [job] = [p for ref, p in ctx.calls if ref == "video.lesson@1"]
    assert job["wide_places"] == {"other": "16:9 other.png", "you": "16:9 you.png"}
    assert {"bai-hoc.mp4", "bai-hoc-ngang.mp4"} <= set(ctx.files)


async def test_a_phrase_lesson_has_a_scene_for_each_phrase_and_a_reply(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path)
    topic = phrases.topic_of("cảm ơn")
    assert topic is not None
    await _run(ctx, phrases.build("2 câu cảm ơn", topic["phrases"][:2], "kind_woman"))
    [job] = [p for ref, p in ctx.calls if ref == "video.lesson@1"]
    said = {k: v["text"] for k, v in job["voices"].items()}
    assert said["ja0"] == "ありがとうございます。"
    assert said["back0"] == "どういたしまして。"  # có câu đáp thì đáp đúng câu đó
    assert said["back1"] == said["ja1"]  # không có thì nói theo, không bịa thêm
    assert said["vi1"] == "Cảm ơn nhé."
    assert set(job["lesson"]["places"]) == {"s0", "s1"}


async def test_a_phrase_lesson_never_settles_for_a_plain_background(tmp_path: Path) -> None:
    lesson = phrases.build("2 câu", phrases.topics()[0]["phrases"][:2])
    with pytest.raises(RuntimeError, match="card bận"):
        await _run(_Ctx(tmp_path, draws=False), lesson)

    class _Once(_Ctx):
        async def call(self, ref: str, payload: dict[str, Any]) -> dict[str, Any]:
            self.draws = ref != "image.illustrate@1" or any(r == ref for r, _ in self.calls)
            return await super().call(ref, payload)

    ctx = _Once(tmp_path)  # lần đầu thiếu bộ nhớ, lần hai được
    await _run(ctx, lesson)
    [job] = [p for ref, p in ctx.calls if ref == "video.lesson@1"]
    assert set(job["lesson"]["places"]) == {"s0", "s1"}


async def test_reading_follows_the_furigana_you_wrote(tmp_path: Path) -> None:
    """Máy đọc 私 là "watakushi" trong khi đề bài ghi わたし: phải đọc lại theo đề bài."""

    class _Wrong(_Ctx):
        async def call(self, ref: str, payload: dict[str, Any]) -> dict[str, Any]:
            made = await super().call(ref, payload)
            if ref == "audio.narrate@1" and payload["language"] == "ja":
                for scene, asked in zip(made["scenes"], payload["scenes"], strict=True):
                    text = asked["lines"][0]["text"]
                    said = [[text, "わたくし" if "私" in text else ""]]
                    scene["cues"] = [{"words": [{"parts": said}]}]
            return made

    ctx = _Wrong(tmp_path)
    row = {"ja": "私です。", "kana": "わたしです。", "vi": "Là tôi", "place": "park", "label": ""}
    lesson = phrases.build("1 câu", [row])
    lesson = {**lesson, "practice": True, "phrases": [{**row, "why": {"form": "", "note": "Vậy."}}]}
    await _run(ctx, lesson)
    [job] = [p for ref, p in ctx.calls if ref == "video.lesson@1"]
    assert job["voices"]["ja0"]["text"] == "わたしです。"
    assert job["voices"]["why0"]["text"] == "Vậy."
