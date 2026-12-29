"""Dịch trên máy: số tiền, ngày thứ và thành ngữ không được sai, câu đáng ngờ phải bị nêu ra."""

from __future__ import annotations

from typing import Any

import pytest

from agents.dialogue import audit, terms, writer
from agents.dialogue.interpreter import Interpreter, background

_MONEY = "Doanh thu 1.250 triệu đồng, tăng 12,5%"


@pytest.mark.parametrize(
    ("code", "want"),
    [("ja", "12億5,000万"), ("ko", "12억5,000만"), ("zh", "12.5亿"), ("en", "1.25 billion")],
)
def test_big_amounts_have_one_right_spelling(code: str, want: str) -> None:
    assert terms.fixed(_MONEY, code) == [("1.250 triệu", want)]


def test_ordinals_are_not_weekdays() -> None:
    assert terms.fixed("Người thứ hai về đích", "ja") == []
    assert terms.fixed("Nộp trước thứ Sáu", "ja") == [("thứ Sáu", "金曜日")]
    assert terms.fixed("Chủ nhật đi ăn phở", "ko") == [("Chủ nhật", "일요일"), ("phở", "쌀국수")]


def test_idioms_become_plain_speech_and_other_words_stay() -> None:
    said = terms.plain("Đừng nước đến chân mới nhảy như lần trước.")
    assert said == "Đừng để đến phút chót mới làm như lần trước."
    assert terms.plain("Nước đến chân rồi") == "Nước đến chân rồi"


@pytest.mark.parametrize(
    ("original", "spoken", "code", "ok"),
    [
        (_MONEY, "売上は12億5,000万ドンで、12.5%増です", "ja", True),
        (_MONEY, "売上は1,250百万ドンで、12.5%増です", "ja", True),
        (_MONEY, "매출은 1,250만 동이고 12.5% 증가했어요", "ko", False),
        (_MONEY, "매출은 12억 5천만 동이고 12.5% 증가했어요", "ko", True),
        (_MONEY, "营业额12.5亿盾、增长12.5%", "zh", True),
        (_MONEY, "Revenue is 1.25 billion dong, up 12.5%", "en", True),
        ("Nộp trước 17 giờ thứ Sáu", "목요일 오후 5시 전에 낼게요", "ko", False),
        ("Nộp trước 17 giờ thứ Sáu", "周五下午五点前交", "zh", True),
        ("Nộp trước 17 giờ thứ Sáu", "I'll hand it in by 5 pm Friday", "en", True),
        ("Nộp trước 17 giờ thứ Sáu", "金曜日の18時までに出します", "ja", False),
    ],
)
def test_wrong_numbers_and_days_are_caught(original: str, spoken: str, code: str, ok: bool) -> None:
    assert (terms.faults(original, spoken, code) == []) is ok


def test_a_changed_object_is_doubtful_but_a_synonym_is_not() -> None:
    line = {"original": "Mai trời lạnh 5 độ, cháu nhớ quàng khăn kẻo ốm."}
    bad = audit.check({**line, "back": "Trời lạnh 5 độ, nên đeo găng tay để tránh bị cảm."}, [])
    assert "khăn" in bad[0]
    assert audit.check({**line, "back": "Mai lạnh 5 độ, nhớ quàng khăn kẻo cảm."}, []) == []
    same = {
        "original": "Em sợ là mình tính nhầm phần thuế.",
        "back": "Tôi lo đã tính sai phần thuế.",
    }
    assert audit.check(same, ["Minh"]) == []  # "mình" không phải tên Minh


_SCRIPT = {
    "characters": [
        {"name": "Bà", "role": "bà ngoại của Ken", "age_text": "72 tuổi", "gender": "female"},
        {"name": "Ken", "role": "cháu trai", "age_text": "10 tuổi", "gender": "male"},
    ]
}


class _Machine:
    """Máy dịch giả: trả lần lượt các bản dịch, dịch ngược theo bảng."""

    def __init__(self, tries: list[str], back: dict[str, str]) -> None:
        self.tries, self.back, self.asked = tries, back, [{}]
        self.asked.clear()

    async def __call__(self, ask: dict[str, Any]) -> str:
        self.asked.append(ask)
        if ask["target"] == "vi":
            return self.back[ask["text"]]
        return self.tries[ask["variant"] % len(self.tries)]


async def test_a_wrong_first_translation_is_replaced_by_a_right_one() -> None:
    machine = _Machine(
        ["木曜日に出します", "金曜日に出します"],
        {"木曜日に出します": "Tôi nộp thứ Năm", "金曜日に出します": "Tôi nộp thứ Sáu"},
    )
    line = {"original": "Cháu nộp thứ Sáu", "speaker": "Ken", "n": 1}
    assert await Interpreter(machine, "vi", "ja", ["Ken"]).line(line, _SCRIPT, [])
    assert line["spoken"] == "金曜日に出します"
    assert line["check"] == []
    assert machine.asked[0]["terms"] == [{"from": "thứ Sáu", "to": "金曜日"}]


async def test_the_least_wrong_version_is_kept_and_flagged() -> None:
    machine = _Machine(["木曜日に出します"], {"木曜日に出します": "Tôi nộp thứ Năm"})
    line = {"original": "Cháu nộp thứ Sáu", "speaker": "Ken", "n": 1}
    assert await Interpreter(machine, "vi", "ja", []).line(line, _SCRIPT, [])
    assert "金曜日" in line["check"][0]


async def test_a_translation_in_the_wrong_script_is_never_used() -> None:
    machine = _Machine(["Cháu nộp thứ Sáu"], {})
    line = {"original": "Cháu nộp thứ Sáu", "speaker": "Ken", "n": 1}
    assert not await Interpreter(machine, "vi", "ja", []).line(line, _SCRIPT, [])


def test_the_background_says_who_speaks_to_whom() -> None:
    before = [{"speaker": "Bà", "original": "Vào đây.", "n": 1}]
    text = background({"speaker": "Ken", "original": "Dạ"}, _SCRIPT, before)
    assert "bà ngoại của Ken" in text
    assert text.endswith("This is spoken by Ken to Bà.")


def test_afternoon_hours_are_the_same_time() -> None:
    line = {"original": "Em hứa sẽ nộp trước 17 giờ thứ Sáu."}
    assert audit.check({**line, "back": "Tôi hứa sẽ nộp trước 5 giờ chiều thứ Sáu."}, []) == []
    assert "17" in audit.check({**line, "back": "Tôi hứa sẽ nộp trước 6 giờ chiều."}, [])[0]


def test_a_small_models_random_acting_is_toned_down() -> None:
    def line(original: str, emotion: str, action: str) -> dict[str, Any]:
        act = {"character": "Lan", "action": action, "target": "", "prop": ""}
        return {"original": original, "emotion": emotion, "listener": "neutral",
                "action": "talk", "act": act}  # fmt: skip

    lines = [
        line("Em hứa sẽ nộp trước thứ Sáu.", "angry", "sit"),
        line("Mời anh ngồi ạ.", "happy", "sit"),
        line("Tôi tức lắm rồi!", "angry", "stand"),
    ]
    writer.second_guess(lines)
    assert [x["emotion"] for x in lines] == ["neutral", "happy", "angry"]
    assert [bool(x["act"]) for x in lines] == [False, True, False]
