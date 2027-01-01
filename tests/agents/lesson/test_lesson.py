"""Bộ bài tiếng Nhật và agent dựng bài (ADR-0069)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agents.lesson import bank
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
