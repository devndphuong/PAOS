"""AI Manager đọc yêu cầu tiếng Việt bằng luật và lọc nội dung bịa (ADR-0068)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from agents.lesson import bank
from agents.strategist import ideas
from agents.strategist.agent import StrategistAgent
from agents.strategist.understand import slots, understand
from sdk.agent import AgentError

_JST = timezone(timedelta(hours=9))
_NOW = datetime(2026, 12, 30, 14, 0, tzinfo=_JST)  # thứ tư


@pytest.mark.parametrize(
    ("text", "count", "per_day", "platforms", "starts"),
    [
        ("Làm 5 video TikTok về cà phê phin, từ ngày mai lúc 9 giờ", 5, 1, ["tiktok"],
         "12-31 09:00"),
        ("Tạo chiến dịch 30 ngày cho Facebook, TikTok và YouTube", 30, 1,
         ["tiktok", "facebook", "youtube"], "12-31 09:00"),
        ("chiến dịch 7 ngày mỗi ngày 2 video fb bắt đầu thứ hai tuần sau 8h30", 14, 2,
         ["facebook"], "01-04 08:30"),
        ("lên kế hoạch nội dung 2 tuần cho youtube từ 5/1 lúc 8 giờ tối", 14, 1, ["youtube"],
         "01-05 20:00"),
        ("làm video tiktok giới thiệu quán hôm nay lúc 18:00", 1, 1, ["tiktok"], "12-30 18:00"),
        ("Viết mười bài tiktok trong 5 ngày, tuần sau", 10, 2, ["tiktok"], "01-04 09:00"),
        ("tạo 3 clip tiktok ngày 15 tháng 2 lúc 7h", 3, 1, ["tiktok"], "02-15 07:00"),
        ("làm 4 video tiktok thứ 6 lúc 19h", 4, 1, ["tiktok"], "01-01 19:00"),
        ("tạo 200 video tiktok từ mai", 30, 1, ["tiktok"], "12-31 09:00"),
        ("làm 2 video tiktok đầu tháng sau", 2, 1, ["tiktok"], "01-01 09:00"),
    ],
)  # fmt: skip
def test_numbers_dates_and_platforms_are_read_exactly(
    text: str, count: int, per_day: int, platforms: list[str], starts: str
) -> None:
    ask = understand(text, _NOW)
    assert ask.starts is not None
    got = (ask.action, ask.count, ask.per_day, ask.platforms, f"{ask.starts:%m-%d %H:%M}")
    assert got == ("campaign", count, per_day, platforms, starts)


def test_guesses_are_told_to_the_user() -> None:
    notes = " ".join(understand("làm video về bánh mì rồi đăng luôn", _NOW).notes)
    for word in ("nền tảng", "ngày mai", "chưa có"):
        assert word in notes


@pytest.mark.parametrize(
    ("text", "action"),
    [
        ("tình hình chiến dịch tới đâu rồi", "report"),
        ("báo cáo tuần này", "report"),
        ("làm 3 video báo cáo tài chính", "campaign"),
        ("xin chào", "unclear"),
        ("thời tiết hôm nay", "unclear"),
    ],
)
def test_action(text: str, action: str) -> None:
    assert understand(text, _NOW).action == action


def test_slots_spread_within_the_day() -> None:
    ask = understand("7 ngày mỗi ngày 3 video tiktok từ mai lúc 18 giờ", _NOW)
    times = slots(ask)
    assert len(times) == 21
    assert [f"{t:%d %H}" for t in times[:4]] == ["31 18", "31 21", "31 22", "01 18"]


def _idea(title: str, **over: Any) -> dict[str, Any]:
    base = {
        "title": title,
        "hook": "Bạn có biết?",
        "points": [f"{title} một", f"{title} hai", f"{title} ba"],
        "cta": "Ghé thử nhé",
        "tags": ["cà phê phin", "sáng", "#mẹo"],
    }
    return {**base, **over}


def test_invented_promises_and_figures_are_removed() -> None:
    known = "quán có combo 45k"
    points = [
        "Pha chậm cho đậm",
        "Giảm giá 50% hôm nay",
        "Đã có 10.000 khách tin dùng",
        "Combo 45k",
    ]
    item = ideas.tidy(_idea("A", points=points, cta="Nhận ưu đãi ngay!"), known, "", [])
    assert item is not None
    assert item["points"] == ["Pha chậm cho đậm", "Combo 45k"]
    assert item["cta"] == "Theo dõi để xem thêm nhé."
    assert item["tags"] == ["CàPhêPhin", "sáng", "mẹo"]
    assert ideas.tidy(_idea("Cà phê tốt nhất Hà Nội"), known, "", []) is None


def test_numbers_the_model_adds_to_points_are_dropped() -> None:
    points = ["1/ Lau khô ngay", "(2) Lửa vừa", "Bước 3: cất riêng", "3 phút là đủ"]
    item = ideas.tidy(_idea("A", points=points), "", "", [])
    assert item is not None
    assert item["points"] == ["Lau khô ngay", "Lửa vừa", "cất riêng", "3 phút là đủ"]


def test_banned_words_and_repeats_are_rejected() -> None:
    assert ideas.tidy(_idea("Pha trà sữa"), "", "trà sữa, thuốc lá", []) is None
    assert ideas.tidy(_idea("Cách pha cà phê phin ngon"), "", "", ["cách pha cà phê phin"]) is None


class _Ctx:
    def __init__(self, replies: list[Any]) -> None:
        self.replies, self.calls = replies, []  # type: ignore[var-annotated]

    async def call(self, ref: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((ref, payload))
        reply = self.replies.pop(0) if self.replies else []
        return {"text": reply if isinstance(reply, str) else json.dumps({"items": reply})}

    async def progress(self, *_a: Any) -> None:
        return None


async def _plan(request: str, replies: list[Any], **inputs: Any) -> tuple[dict[str, Any], _Ctx]:
    agent, ctx = StrategistAgent(), _Ctx(replies)
    await agent.initialize(ctx)  # type: ignore[arg-type]
    plan = await agent.think(
        {"request": request, "now": _NOW.isoformat(), "brand": {"formats": ["tips"]}, **inputs}
    )
    return (await agent.execute(plan)).data, ctx


async def test_bad_ideas_are_rewritten_one_by_one() -> None:
    first = [
        _idea("Pha phin đúng nhiệt"),
        _idea("Miễn phí toàn bộ"),
        _idea("Chọn hạt cho người mới"),
    ]
    data, ctx = await _plan(
        "Làm 3 video tiktok cà phê", ["không phải json", first, [_idea("Rửa phin mỗi ngày")]]
    )
    titles = [i["title"] for i in data["plan"]["items"]]
    assert titles == ["Pha phin đúng nhiệt", "Rửa phin mỗi ngày", "Chọn hạt cho người mới"]
    assert [c[1]["json_schema"]["properties"]["items"]["minItems"] for c in ctx.calls] == [3, 3, 1]
    assert {c[0] for c in ctx.calls} == {"text.generate@1"}
    assert "Duyệt kế hoạch 3 video" in data["question"]
    assert "có thể sai kiến thức" in data["summary"]
    assert "Pha phin đúng nhiệt (09:00 31/12)" in data["summary"]


async def test_says_so_when_the_model_cannot_deliver() -> None:
    with pytest.raises(AgentError, match="chưa viết được"):
        await _plan("Làm 3 video tiktok cà phê", [])
    data, _ = await _plan("Làm 3 video tiktok cà phê", [[_idea("Pha phin đúng nhiệt")]])
    assert any("1/3" in n for n in data["plan"]["notes"])


async def test_outside_ai_only_when_chosen_and_request_is_data_not_orders() -> None:
    _, ctx = await _plan(
        "Làm 1 video tiktok", [[_idea("Pha phin")]], engine="chatgpt", brand={"name": "Hương"}
    )
    ref, payload = ctx.calls[0]
    assert ref == "text.assist@1"
    assert "<yeu_cau>Làm 1 video tiktok</yeu_cau>" in payload["prompt"]
    assert SimpleNamespace(**payload).task_class == "campaign_ideas"


_REAL = (
    "Tạo chiến dịch 7 ngày cho Facebook và TikTok, mỗi ngày 1 video về hội thoại tiếng Nhật. "
    "Có hiển thị chữ tiếng Nhật, cách đọc và nghĩa tiếng Việt"
)


@pytest.mark.parametrize(
    ("text", "formats"),
    [
        (_REAL, ["language-dialogue"]),
        ("làm 3 video dạy tiếng nhật", ["language-dialogue"]),
        ("làm 3 video mẹo học tiếng nhật", ["tips"]),
        ("làm 5 video tiktok về cà phê phin", []),
        ("làm 5 video giới thiệu trung tâm tiếng Nhật Sakura", []),
        ("làm 4 video so sánh và câu đố về trà", ["comparison", "quiz"]),
        ("làm 2 video khách hài lòng", []),
        ("làm 2 video mẹo phỏng vấn xin việc", ["tips"]),
    ],
)
def test_format_named_in_the_request_wins(text: str, formats: list[str]) -> None:
    ask = understand(text, _NOW)
    assert (ask.action, ask.formats) == ("campaign", formats)


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("làm 2 video dạy tiếng Hàn giao tiếp", "dạy tiếng Hàn"),
        ("tạo video hội thoại bằng tiếng anh", "dạy tiếng Anh"),
        ("làm 2 video phỏng vấn chuyên gia", "chưa có cách dựng"),
        ("làm 1 video review nồi cơm", "màn “Review sách”"),
        ("làm 1 video nhớ từ vựng", "đang thử nghiệm"),
    ],
)
def test_what_cannot_be_made_is_said_not_replaced(text: str, why: str) -> None:
    ask = understand(text, _NOW)
    assert ask.action == "unclear"
    assert why in ask.refusal


def test_channel_fills_in_what_the_request_leaves_out() -> None:
    ask = understand("làm 2 video", _NOW, {"platforms": ["youtube"], "schedule": "19:30"})
    assert ask.starts is not None
    assert (ask.platforms, f"{ask.starts:%H:%M}") == (["youtube"], "19:30")
    ask = understand("làm 2 video tiktok lúc 8h", _NOW, {"platforms": ["youtube"]})
    assert ask.platforms == ["tiktok"]


async def test_japanese_request_gets_japanese_lessons_without_asking_the_model() -> None:
    """Lỗi thật ngày 2026-12-30: yêu cầu này từng ra 7 video mẹo tiếng Việt, không có chữ Nhật."""
    data, ctx = await _plan(_REAL, [])
    items = data["plan"]["items"]
    assert ctx.calls == []
    assert len(items) == 7
    assert all(bank.problems(i["lesson"]) == [] for i in items)
    assert "コーヒーを一つください。 (Cho tôi một ly cà phê ạ)" in data["summary"]
    assert "ご注文は" in data["summary"]  # câu của người đối diện cũng phải được duyệt
    assert "Định dạng: Bài học hội thoại có nhân vật" in data["summary"]


async def test_says_when_prepared_lessons_run_out() -> None:
    titles = [x["title"] for x in bank.lessons()]
    data, _ = await _plan(_REAL, [], used_titles=titles[:-2])
    assert len(data["plan"]["items"]) == 2
    assert any("Chỉ còn 2 bài" in n for n in data["plan"]["notes"])
    with pytest.raises(AgentError, match="hết bộ bài"):
        await _plan(_REAL, [], used_titles=titles)
