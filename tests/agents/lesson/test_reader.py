# ruff: noqa: RUF001, E501
"""Đọc đề bài viết tự do: mỗi kiểu viết một bài kiểm, để không hỏng lại (ADR-0079)."""

from __future__ import annotations

from typing import Any

import pytest

from agents.lesson import phrases, reader

# Nguyên văn đề bài bị báo "không làm được" ngày 2027-01-02.
REAL = """Tạo video bài học tiếng Nhật N5:
Cách giới thiệu bản thân đơn giản.

Giáo viên hoạt hình hướng dẫn 4 mẫu câu:

1. 私（わたし）はミンです。
Tôi là Minh.

2. ベトナム人（じん）です。
Tôi là người Việt Nam.

3. 会社員（かいしゃいん）です。
Tôi là nhân viên công ty.

4. よろしくお願いします（おねがいします）。
Rất mong được giúp đỡ.

Giải thích cách sử dụng từng câu.
Cho nhân vật thực hành giới thiệu bản thân hoàn chỉnh.

Kết thúc bằng bài tập:
Hãy thử giới thiệu tên và quốc tịch của bạn.

Có giọng đọc tiếng Nhật, phụ đề và nghĩa tiếng Việt."""
SOURCES = """Ngữ pháp: N5.
Từ vựng:
私（わたし）: Tôi.
ベトナム人（じん）: Người Việt Nam.
会社員（かいしゃいん）: Nhân viên công ty.

Mẫu câu:
A は B です。"""


def _rows(paper: reader.Paper) -> list[tuple[Any, ...]]:
    return [(p["ja"], p.get("read"), p.get("vi")) for p in paper.phrases]


def test_the_real_request_is_understood_completely() -> None:
    paper = reader.read(REAL, SOURCES)
    assert paper.title == "Cách giới thiệu bản thân đơn giản"
    assert _rows(paper) == [
        ("私はミンです。", None, "Tôi là Minh"),
        ("ベトナム人です。", None, "Tôi là người Việt Nam"),
        ("会社員です。", None, "Tôi là nhân viên công ty"),
        ("よろしくお願いします。", None, "Rất mong được giúp đỡ"),
    ]
    assert [reader.kana(p) for p in paper.phrases][3] == "よろしくおねがいします。"
    assert paper.ask == "Hãy thử giới thiệu tên và quốc tịch của bạn."
    assert (paper.drill, paper.explain, paper.practice) == (True, True, True)
    assert paper.patterns == ["A は B です"]
    assert [w["kana"] for w in paper.vocab] == ["わたし", "ベトナムじん", "かいしゃいん"]
    assert paper.unclear == []


@pytest.mark.parametrize(
    ("text", "plain", "kana"),
    [
        ("私（わたし）は学生（がくせい）です", "私は学生です", "わたしはがくせいです"),
        ("お水(おみず)をください", "お水をください", "おみずをください"),
        ("日本人（にほんじん）", "日本人", "にほんじん"),
        ("食べ物（たべもの）が好（す）きです", "食べ物が好きです", "たべものがすきです"),
        ("こんにちは（Konnichiwa）", "こんにちは（Konnichiwa）", "こんにちは（Konnichiwa）"),
    ],
)
def test_furigana_in_brackets_is_not_part_of_the_sentence(text: str, plain: str, kana: str) -> None:
    assert reader.ruby(text)[:2] == (plain, kana)


@pytest.mark.parametrize(
    ("text", "rows"),
    [
        ("**1. これをください。**\n*Kore o kudasai.*\nCho tôi cái này.",
         [("これをください。", "Kore o kudasai", "Cho tôi cái này")]),
        ("A: 駅（えき）はどこですか。\nNhà ga ở đâu?\nB: あそこです。\nỞ đằng kia.",
         [("駅はどこですか。", None, "Nhà ga ở đâu?"), ("あそこです。", None, "Ở đằng kia")]),
        ("Xin chào:\nこんにちは。\nCảm ơn:\nありがとう。",
         [("こんにちは。", None, "Xin chào"), ("ありがとう。", None, "Cảm ơn")]),
        ("いただきます Mời cả nhà ăn cơm", [("いただきます", None, "Mời cả nhà ăn cơm")]),
        ("① おはよう (ohayou) = Chào buổi sáng", [("おはよう", "ohayou", "Chào buổi sáng")]),
        ("| Nhật | Đọc | Nghĩa |\n|---|---|---|\n| 好きです | Suki desu | Tôi thích |",
         [("好きです", "Suki desu", "Tôi thích")]),
        ("私は学生です。Tôi là sinh viên", [("私は学生です。", None, "Tôi là sinh viên")]),
        ("Dạy câu 日本語を勉強しています cho người mới", [("日本語を勉強しています", None, None)]),
    ],
)  # fmt: skip
def test_ways_people_write_a_phrase(text: str, rows: list[tuple[Any, ...]]) -> None:
    assert _rows(reader.read(text)) == rows


def test_orders_are_not_mistaken_for_meanings_and_unknown_ones_are_returned() -> None:
    paper = reader.read("1. すみません。\nDùng nhạc rock thật mạnh. Không giải thích.\n")
    assert _rows(paper) == [("すみません。", None, None)]
    assert paper.unclear == ["Dùng nhạc rock thật mạnh"]
    assert not paper.explain


def test_every_grammar_note_can_be_read_by_the_vietnamese_voice() -> None:
    for row in phrases._grammar():
        assert not reader.JAPANESE.search(row["note"]), row
        assert row["form"]
    for ja, form in (
        ("私はミンです。", "A は B です"), ("会社員です。", "danh từ + です"),
        ("お水をください。", "món đồ + をください"), ("駅はどこですか。", "nơi chốn + はどこですか"),
        ("学生ですか。", ""), ("日本に行きます。", "nơi chốn + に行きます"),
    ):  # fmt: skip
        assert phrases.explained({"ja": ja}, []).get("form", "") == form, ja
    own = phrases.explained({"ja": "私はミンです。", "note": "Lời của tôi"}, ["A は B です"])
    assert own == {"form": "A は B です", "note": "Lời của tôi"}


@pytest.mark.parametrize(
    ("title", "lines"),
    [
        ("Cách giới thiệu bản thân đơn giản", ["CÁCH GIỚI THIỆU", "BẢN THÂN", "ĐƠN GIẢN"]),
        ("3 câu chào hỏi người Nhật sử dụng hàng ngày",
         ["3 CÂU CHÀO HỎI", "NGƯỜI NHẬT", "SỬ DỤNG HÀNG NGÀY"]),
        ("2 câu cảm ơn tiếng Nhật", ["2 CÂU CẢM ƠN", "TIẾNG NHẬT"]),
        ("Chào", ["CHÀO"]),
    ],
)  # fmt: skip
def test_big_title_never_breaks_a_word_in_two(title: str, lines: list[str]) -> None:
    assert phrases._lines(title) == lines
