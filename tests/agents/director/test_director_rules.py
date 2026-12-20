"""Creative Engine không LLM (ADR-0042): đọc brief, chia cảnh, không bao giờ đọc nhãn kỹ thuật."""

# ruff: noqa: RUF001
from __future__ import annotations

import re

import pytest

from agents.director.rules import (
    TEMPLATES,
    build_storyboard,
    clean_text,
    normalize_storyboard,
    parse_brief,
    spoken,
)

_BRIEF = """Ý tưởng nội dung
- Thông điệp: Ấm áp trong mùa đông, tự tin trong phong cách.
- Khách hàng: Nam nữ 18–35 tuổi.
- Sản phẩm: Áo khoác, áo len, hoodie, áo phao.
- Phong cách: Thời trang Hàn Quốc, sang trọng, trẻ trung."""


def test_brief_fields_and_fashion_storyboard() -> None:
    brief = parse_brief(_BRIEF)
    assert brief["message"].startswith("Ấm áp")
    assert brief["points"] == []  # dòng tiêu đề "Ý tưởng nội dung" không thành lời thoại
    board = build_storyboard(_BRIEF, ["a.jpg", "b.jpg"])
    assert board["template"] == "fashion"
    assert board["aspect"] == "9:16"
    roles = [s["role"] for s in board["scenes"]]
    assert roles[0] == "hook"
    assert roles[-1] == "cta"
    assert {s["media"] for s in board["scenes"]} == {"a.jpg", "b.jpg"}
    voices = " ".join(s["voice"] for s in board["scenes"])
    assert "từ 18 đến 35" in voices
    assert "Mùa đông" in voices
    assert "{" not in voices + "".join(s["title"] for s in board["scenes"])


def test_every_template_builds_scenes_from_free_text() -> None:
    text = "Đi bộ buổi sáng. Tim khỏe hơn. Ngủ ngon hơn. Đầu óc tỉnh táo hơn."
    for name in TEMPLATES:
        board = build_storyboard(text, [], template=name, aspect="16:9")
        assert board["template"] == name
        assert len(board["scenes"]) >= 2, name
        assert all(s["voice"] for s in board["scenes"]), name
        assert not any(re.search(r"\{\w+\}", s["voice"]) for s in board["scenes"])


def test_seed_changes_wording_but_is_repeatable() -> None:
    one = [s["voice"] for s in build_storyboard(_BRIEF, [], seed=1)["scenes"]]
    assert one == [s["voice"] for s in build_storyboard(_BRIEF, [], seed=1)["scenes"]]
    others = [
        [s["voice"] for s in build_storyboard(_BRIEF, [], seed=n)["scenes"]] for n in range(2, 8)
    ]
    assert any(o != one for o in others)


def test_technical_labels_are_never_spoken() -> None:
    assert clean_text("Voice-over: Đoạn 1: Xin chào") == "Xin chào"
    assert clean_text("**Scene 02** - Mời bạn xem\nCảnh 3: tiếp nhé") == "Mời bạn xem tiếp nhé"
    assert spoken("giảm 20% cho tuổi 18-35") == "giảm 20 phần trăm cho tuổi từ 18 đến 35"


def test_edited_storyboard_is_cleaned_and_bounded() -> None:
    board = normalize_storyboard(
        {"scenes": [{"title": "Đoạn 1: CHÀO", "voice": "Voice-over: Chào", "duration": 999}]}
    )
    scene = board["scenes"][0]
    assert (scene["id"], scene["title"], scene["voice"], scene["duration"]) == (
        "s01",
        "CHÀO",
        "Chào",
        30.0,
    )


@pytest.mark.parametrize("template", ["edu", "story", "news", "cinematic"])
def test_point_based_templates_still_get_a_full_video_from_a_product_brief(template: str) -> None:
    brief = (
        "- Thông điệp: Ấm áp ngày đông\n- Sản phẩm: Áo khoác, áo len\n"
        "- Ưu đãi: giảm 30 phần trăm\n- Giá: 399.000đ"
    )
    scenes = build_storyboard(brief, [], template=template)["scenes"]
    assert len(scenes) >= 4
    voices = [s["voice"] for s in scenes]
    assert len(set(voices)) == len(voices)
