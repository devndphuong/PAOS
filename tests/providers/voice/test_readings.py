"""Cách đọc trên phụ đề (ADR-0054): furigana, romaji, pinyin, chữ Latin cho Hangul."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from providers.local_voice import readings


def _token(surface: str, reading: str, pos: str, sound: str = "", base: str = "") -> Any:
    return SimpleNamespace(
        surface=surface, reading=reading, phonetic=sound or reading, part_of_speech=pos,
        base_form=base or surface,
    )  # fmt: skip


def test_the_example_from_the_user() -> None:
    tokens = [
        _token("りん", "*", "名詞,固有名詞"), _token("さん", "サン", "名詞,接尾"),
        _token("、", "、", "記号,読点"), _token("遅刻", "チコク", "名詞,サ変接続"),
        _token("です", "デス", "助動詞,*"), _token("よ", "ヨ", "助詞,終助詞"),
        _token("。", "。", "記号,句点"),
    ]  # fmt: skip
    words = readings.tidy(readings.japanese("", tokens))
    assert [w["low"] for w in words] == ["rinsan", "chikoku", "desu", "yo"]
    assert words[1]["parts"] == [["遅刻", "ちこく"]]
    assert "".join(w["w"] for w in words) == "りんさん、遅刻ですよ。"


@pytest.mark.parametrize(
    ("kana", "latin"),
    [("チコク", "chikoku"), ("トーキョー", "tōkyō"), ("マッテ", "matte"), ("ショーネン", "shōnen"),
     ("キンエン", "kin'en"), ("ジュギョウ", "jugyou"), ("マッチャ", "matcha")],
)  # fmt: skip
def test_kana_becomes_hepburn(kana: str, latin: str) -> None:
    assert readings.romaji(kana) == latin


def test_furigana_sits_only_on_kanji() -> None:
    assert readings.furigana("歩いて", "アルイテ") == [["歩", "ある"], ["いて", ""]]
    assert readings.furigana("ひらがな", "ヒラガナ") == [["ひらがな", ""]]
    assert readings.furigana("申し込み", "モウシコミ")[0] == ["申", "もう"]


@pytest.mark.parametrize(
    ("word", "latin"),
    [("한국어", "hangugeo"), ("감사합니다", "gamsahamnida"), ("독립", "dongnip"), ("같이", "gachi"),
     ("좋아요", "joayo"), ("신라", "silla"), ("없어요", "eopseoyo"), ("괜찮아요", "gwaenchanayo")],
)  # fmt: skip
def test_hangul_is_written_as_it_is_said(word: str, latin: str) -> None:
    assert readings.korean_word(word) == latin


def test_chinese_and_korean_have_readings_only_below() -> None:
    words = readings.tidy(readings.chinese(["我", "走", "了", "。"], lambda w: f"<{w}>"))
    assert [w["low"] for w in words] == ["<我>", "<走>", "<了>"]
    assert words[-1]["w"] == "了。"
    assert all(not top for w in [*words, *readings.korean("안녕 친구")] for _b, top in w["parts"])
