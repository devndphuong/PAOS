# ruff: noqa: RUF001
"""Đề bài viết sẵn, yêu cầu cụt và bài mẫu câu (ADR-0077)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from agents.lesson import bank, phrases
from agents.strategist import library
from agents.strategist.agent import StrategistAgent
from agents.strategist.understand import understand
from sdk.agent import AgentError
from tests.agents.strategist.test_strategist import _NOW, _Ctx, _idea, _plan

_CHANNEL = {
    "name": "JPN Conversation", "niche": "Hội thoại tiếng Nhật cho người Việt",
    "audience": "Người Việt mới học", "formats": [library.LESSON], "host": "kind_woman",
}  # fmt: skip
# Nguyên văn đề bài từng bị từ chối ngày 2027-01-02 vì có chữ "nhân vật hoạt hình".
REAL = """Sản xuất video số 01 cho kênh JPN Conversation.

CHỦ ĐỀ: 3 câu chào hỏi người Nhật sử dụng hàng ngày.

ĐỐI TƯỢNG: Người Việt mới học tiếng Nhật N5.

MỤC TIÊU:
Giúp người xem hiểu và sử dụng được 3 câu chào hỏi cơ bản.

NỘI DUNG:
1. おはようございます。
   Cách đọc: Ohayou gozaimasu.
   Nghĩa: Chào buổi sáng.

2. こんにちは。
   Cách đọc: Konnichiwa.
   Nghĩa: Xin chào (ban ngày).

3. こんばんは。
   Cách đọc: Konbanwa.
   Nghĩa: Chào buổi tối.

KỊCH BẢN:
Mở đầu: Một nhân vật người Việt gặp người bạn Nhật Bản.
Nhân vật Nhật lần lượt chào vào ba thời điểm khác nhau.

HÌNH ẢNH:
Sử dụng nhân vật hoạt hình có sẵn của JPN Conversation.
Minh họa ba bối cảnh: buổi sáng, ban ngày và buổi tối.

KẾT THÚC:
Đặt câu hỏi: Nếu gặp người Nhật vào buổi tối, bạn sẽ nói gì?

YÊU CẦU:
Video sinh động, dễ hiểu, có giá trị học tập.
Không thêm kiến thức ngoài nội dung được cung cấp."""


async def _items(request: str, **inputs: Any) -> list[dict[str, Any]]:
    data, ctx = await _plan(request, [], brand=_CHANNEL, **inputs)
    assert ctx.calls == []  # câu Nhật không bao giờ do mô hình trên máy viết
    return list(data["plan"]["items"])


async def test_a_written_brief_is_followed_word_for_word() -> None:
    [item] = await _items(REAL)
    lesson = item["lesson"]
    assert item["format"] == library.PHRASES
    assert item["title"] == "3 câu chào hỏi người Nhật sử dụng hàng ngày"
    assert [(p["ja"], p["read"], p["vi"]) for p in lesson["phrases"]] == [
        ("おはようございます。", "Ohayou gozaimasu", "Chào buổi sáng"),
        ("こんにちは。", "Konnichiwa", "Xin chào (ban ngày)"),
        ("こんばんは。", "Konbanwa", "Chào buổi tối"),
    ]
    assert [p["place"] for p in lesson["phrases"]] == ["morning", "noon", "evening"]
    assert lesson["ask"] == "Nếu gặp người Nhật vào buổi tối, bạn sẽ nói gì?"
    assert lesson["cast"]["other"] == "kind_woman"
    assert lesson["say"] == "Ba câu chào hỏi người Nhật sử dụng hàng ngày!"
    assert lesson["hook"] == ["3 CÂU CHÀO HỎI", "NGƯỜI NHẬT", "SỬ DỤNG HÀNG NGÀY"]


async def test_a_bare_topic_is_enough() -> None:
    data, _ = await _plan("3 câu chào hỏi người Nhật sử dụng hàng ngày.", [], brand=_CHANNEL)
    [item] = data["plan"]["items"]
    assert len(item["lesson"]["phrases"]) == 3
    assert any("chỉ đưa chủ đề" in n for n in data["plan"]["notes"])


async def test_many_briefs_in_one_paste() -> None:
    items = await _items("Video 1: 3 câu xin lỗi\nVideo 2: 2 câu hỏi đường\nVideo 3: 2 câu xin lỗi")
    assert [len(i["lesson"]["phrases"]) for i in items] == [3, 2, 2]
    said = [p["ja"] for i in items for p in i["lesson"]["phrases"]]
    assert len(set(said)) == len(said)  # cùng chủ đề thì không dạy lại câu cũ
    two = REAL + "\n\n" + REAL.replace("số 01", "số 02").replace("3 câu chào hỏi", "Lời chào")
    assert len(await _items(two)) == 2


async def test_short_ways_to_write_a_phrase() -> None:
    [item] = await _items(
        "Làm video mẫu câu tiếng Nhật:\n- すみません (Sumimasen) – Xin lỗi\n"
        "2) いくらですか | Ikura desu ka | Bao nhiêu tiền?\nさようなら: Tạm biệt"
    )
    got = [(p["read"], p["vi"]) for p in item["lesson"]["phrases"]]
    assert got == [
        ("Sumimasen", "Xin lỗi"), ("Ikura desu ka", "Bao nhiêu tiền?"), ("Sayounara", "Tạm biệt"),
    ]  # fmt: skip


async def test_what_is_missing_is_named() -> None:
    with pytest.raises(AgentError, match=r"犬がいます。.*thiếu nghĩa"):  # máy chưa có bộ dịch
        await _plan("Làm video 1 câu tiếng Nhật:\n犬がいます。", [], brand=_CHANNEL)
    with pytest.raises(AgentError, match=r"chưa có chủ đề này.*ChatGPT"):
        await _items("Làm video 3 câu tiếng Nhật về núi lửa")


async def test_outside_ai_writes_phrases_only_when_chosen() -> None:
    rows = [
        {
            "ja": "火山です。",
            "read": "Kazan desu",
            "vi": "Đó là núi lửa",
            "label": "",
            "place": "x",
        },
        {"ja": "not japanese", "read": "a", "vi": "b", "label": "", "place": "park"},
        {
            "ja": "あついです。",
            "read": "Atsui desu",
            "vi": "Nóng quá",
            "label": "",
            "place": "park",
        },
    ]

    class _Outside(_Ctx):
        async def call(self, ref: str, payload: dict[str, Any]) -> dict[str, Any]:
            self.calls.append((ref, payload))
            return {"text": json.dumps({"phrases": rows})}

    agent, ctx = StrategistAgent(), _Outside([])
    await agent.initialize(ctx)  # type: ignore[arg-type]
    ask = {
        "request": "Làm video 2 câu tiếng Nhật về núi lửa", "now": _NOW.isoformat(),
        "brand": _CHANNEL, "engine": "chatgpt",
    }  # fmt: skip
    data = (await agent.execute(await agent.think(ask))).data
    assert ctx.calls[0][0] == "text.assist@1"
    [item] = data["plan"]["items"]
    assert [p["ja"] for p in item["lesson"]["phrases"]] == ["火山です。", "あついです。"]
    assert any("ChatGPT viết" in n for n in data["plan"]["notes"])


async def test_a_vietnamese_brief_feeds_the_writer_with_its_own_content() -> None:
    request = (
        "CHỦ ĐỀ: Mẹo pha cà phê phin\nNỘI DUNG:\n- Tráng phin bằng nước sôi\n- Nén nhẹ tay\n"
        "- Ủ cà phê 30 giây\nHÌNH ẢNH: nhân vật hoạt hình vui nhộn"
    )
    ask = understand(request, _NOW)
    assert (ask.action, ask.formats, ask.count) == ("campaign", ["tips"], 1)
    points = ["Tráng phin bằng nước sôi", "Nén nhẹ tay", "Ủ cà phê 30 giây"]
    _, ctx = await _plan(request, [[_idea("Pha phin", points=points)]] * 3)
    assert "Ủ cà phê 30 giây" in ctx.calls[0][1]["prompt"]


@pytest.mark.parametrize(
    ("text", "action"),
    [
        ("bạn là ai và bạn làm được những gì", "unclear"),
        ("xin chào", "unclear"),
        ("vì sao người Nhật ít ăn sáng", "campaign"),
    ],
)
def test_small_talk_is_still_not_an_order(text: str, action: str) -> None:
    assert understand(text, _NOW).action == action


def test_every_topic_in_the_bank_makes_a_valid_lesson() -> None:
    topics = phrases.topics()
    assert len({t["id"] for t in topics}) == len(topics)
    for topic in topics:
        assert phrases.topic_of(f"3 câu {topic['name']}") == topic
        assert topic["answer"] in [p["ja"] for p in topic["phrases"]], topic["id"]
        lesson = phrases.build(f"{len(topic['phrases'])} câu {topic['name']}", topic["phrases"])
        assert bank.problems(lesson) == [], topic["id"]
        for p in topic["phrases"]:
            assert p["place"] in phrases._bank()["places"], p


async def test_the_lesson_has_every_part_that_was_asked_for() -> None:
    from tests.agents.lesson.test_reader import REAL as FREE  # noqa: PLC0415
    from tests.agents.lesson.test_reader import SOURCES  # noqa: PLC0415

    [item] = await _items(FREE, sources=SOURCES)
    lesson = item["lesson"]
    assert item["title"] == "Cách giới thiệu bản thân đơn giản"
    assert lesson["practice"]
    assert lesson["drill"]
    assert [p["why"]["form"] for p in lesson["phrases"]] == [
        "A は B です", "danh từ + です", "danh từ + です", "よろしくお願いします",
    ]  # fmt: skip
    assert lesson["phrases"][2]["why"]["note"] != lesson["phrases"][1]["why"]["note"]
    assert [w["ja"] for w in lesson["phrases"][0]["words"]] == ["私"]
    shown = " ".join(item["also"])
    assert "Giải thích" in shown  # người duyệt thấy mọi lời sẽ được nói
    assert "nói liền cả đoạn" in shown


async def test_a_missing_meaning_is_translated_and_flagged() -> None:
    class _Translator(_Ctx):
        async def call(self, ref: str, payload: dict[str, Any]) -> dict[str, Any]:
            self.calls.append((ref, payload))
            return {"text": "có một con chó."}

    agent, ctx = StrategistAgent(), _Translator([])
    await agent.initialize(ctx)  # type: ignore[arg-type]
    ask = {
        "request": "Dạy câu 犬がいます cho người mới",
        "now": _NOW.isoformat(),
        "brand": _CHANNEL,
    }
    data = (await agent.execute(await agent.think(ask))).data
    assert [c[0] for c in ctx.calls] == ["text.translate@1"]
    [item] = data["plan"]["items"]
    assert item["lesson"]["phrases"][0]["vi"] == "Có một con chó"
    assert any("do máy dịch" in n for n in data["plan"]["notes"])
