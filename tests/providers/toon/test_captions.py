# ruff: noqa: RUF001
"""Phụ đề và bảng minh họa (ADR-0053): đúng chữ, đúng ngôn ngữ, đúng con số."""

from __future__ import annotations

import itertools

import pytest

np = pytest.importorskip("numpy")
skia = pytest.importorskip("skia")

from providers.local_toon import boards, captions, lipsync, produce  # noqa: E402


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("vi", "Tớ đậu phỏng vấn rồi, vui quá!"),
        ("en", "I got the job, can you believe it?"),
        ("ja", "靴磨きの少年は、「ありがとう」と言って iPhone を見た。"),
        ("zh", "昨天晚上，我一边想着你说的话，一边走回了家。"),
        ("ko", "어젯밤에는 네가 한 말을 생각했어요."),
    ],
)
def test_the_subtitle_is_exactly_the_spoken_text(language: str, text: str) -> None:
    line = {"n": 1, "subtitle": text, "sentences": [text], "cues": [4.0], "start": 0.0, "end": 4.0}
    produce.score_line(line, np.random.default_rng(1).normal(0, 0.2, 44100 * 4), 44100, language)
    shown = [w for chunk in line["chunks"] for w in chunk]
    assert lipsync.joined(shown) == " ".join(text.split())
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in itertools.pairwise(shown))


def test_punctuation_never_starts_a_line() -> None:
    words = lipsync.tokens("今日は、ちょっと「行こう」よ。", "ja")
    assert not any(w["w"][0] in "、。」ょっ" for w in words)
    chunks = lipsync.phrases(lipsync.tokens("あ" * 30 + "、" + "い" * 12, "ja"), 20)
    assert all(len(c) <= 20 for c in chunks)


def test_mouth_shapes_exist_in_every_script() -> None:
    assert (
        lipsync.vowel(lipsync.sound_of("き")) > 0.5 > -0.5 > lipsync.vowel(lipsync.sound_of("む"))
    )
    assert (
        lipsync.vowel(lipsync.sound_of("무")) < -0.5 < 0.5 < lipsync.vowel(lipsync.sound_of("미"))
    )
    assert lipsync.sound_of("무").startswith("m")
    assert len(lipsync.vowels("beautiful")) >= 3


@pytest.mark.parametrize(
    ("text", "value"),
    [("1.200", 1200), ("3,5", 3.5), ("145 tỷ", 145), ("60.000 đồng", 60000), ("", 0)],
)
def test_chart_values_read_vietnamese_numbers(text: str, value: float) -> None:
    assert boards.value_of(text) == value


def test_lines_fit_the_frame_and_are_balanced() -> None:
    font = captions.Type().get(50)
    words = lipsync.tokens("Còn chuyện giữ nóng giữ lạnh thì sao nghe quảng cáo phải hỏi", "vi")
    rows = captions.lay_out(words, font, 600)
    widths = [r[-1][1] + font.measureText(r[-1][0]["w"]) for r in rows]
    assert max(widths) <= 600
    assert min(widths) > 0.45 * max(widths)
