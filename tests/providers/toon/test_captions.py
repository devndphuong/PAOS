# ruff: noqa: RUF001
"""Phụ đề và bảng minh họa (ADR-0053): đúng chữ, đúng ngôn ngữ, đúng con số."""

from __future__ import annotations

import itertools

import pytest

np = pytest.importorskip("numpy")
skia = pytest.importorskip("skia")

from providers.local_toon import boards, captions, lipsync, produce, transcript  # noqa: E402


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


def _sheet(
    language: str, count: int, width: int = 1080, height: int = 1268
) -> transcript.Transcript:
    lines = []
    for i in range(count):
        words = [
            {"w": w, "low": "abc", "parts": [[w, "あ"]]} for w in ("今日は", "寒いです", "ね。")
        ]
        line = {
            "n": i, "speaker": "A", "subtitle": "x", "original": "Hôm nay lạnh nhỉ.", "cues": [2.0],
            "sentences": ["今日は寒いですね。"], "words": [words],
            "start": 3.0 * i, "end": 3.0 * i + 2,
        }  # fmt: skip
        produce.score_line(line, np.random.default_rng(1).normal(0, 0.2, 88200), 44100, language)
        lines.append(line)
    job = {"language": language, "captions": {"second": True}}
    return transcript.Transcript(job, lines, width, height)


def test_the_full_list_follows_the_voice() -> None:
    sheet = _sheet("ja", 14)
    assert sheet.total > sheet.h
    shifts = [sheet.offset(t / 10) for t in range(420)]
    assert shifts[0] == 0
    assert all(b >= a for a, b in itertools.pairwise(shifts))
    assert max(b - a for a, b in itertools.pairwise(shifts)) < 160  # cuộn mượt, không nhảy
    for i, line in enumerate(sheet.lines):  # lời đang nói luôn nằm trọn trong bảng
        t = line["start"] + 1.0
        block = sheet.blocks[i]
        assert sheet.current(t) == i
        assert sheet.offset(t) <= block["top"]
        assert block["bottom"] <= sheet.offset(t) + sheet.h + 1


def test_only_the_chosen_language_and_vietnamese_are_listed() -> None:
    assert _sheet("ja", 1).blocks[0]["meaning"] == ["Hôm nay lạnh nhỉ."]
    lines = [{"original": "Xin chào", "chunks": [[{"w": "Xin", "start": 0, "end": 1}]], "start": 0}]
    alone = transcript.Transcript({"language": "vi", "captions": {}}, lines, 1080, 1200)
    assert alone.blocks[0]["meaning"] == []


@pytest.mark.parametrize(
    "size", [(1920, 1080), (1080, 1920), (1080, 1080), (1280, 720), (540, 960)]
)
def test_picture_and_list_fill_the_frame(size: tuple[int, int]) -> None:
    (sw, sh), (x, y, w, h) = transcript.windows(*size)
    assert sw * sh + w * h == size[0] * size[1]
    assert (x, y) in ((sw, 0), (0, sh))
    assert all(v % 2 == 0 for v in (sw, sh, w, h))


@pytest.mark.parametrize(
    ("language", "letters"), [("zh", "āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ"), ("ja", "āīūēō'"), ("ko", "abeo")]
)
def test_every_reading_letter_has_a_glyph(language: str, letters: str) -> None:
    for weight in ("Regular", "Bold"):
        kind = captions.Type()  # giữ lại: skia giải phóng mặt chữ khi không còn ai giữ
        font = kind.latin(20, language, weight)
        face = font.getTypeface()
        assert [c for c in letters if not face.unicharToGlyph(ord(c))] == []


@pytest.mark.parametrize(
    ("language", "text"), [("ja", "漢字かな"), ("ko", "한국어"), ("zh", "们说")]
)
def test_every_script_has_a_font(language: str, text: str) -> None:
    kind = captions.Type()
    font = kind.get(20, language)
    face = font.getTypeface()
    assert all(face.unicharToGlyph(ord(c)) for c in text)
