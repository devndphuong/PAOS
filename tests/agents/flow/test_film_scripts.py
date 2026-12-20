"""Kịch bản phim bán hàng (ADR-0045): đủ dài, không bịa, đổi lời khi thiếu đoạn quay."""

from __future__ import annotations

import pytest

from agents.film.scripts import TEMPLATES, build, fit_to_footage, price_options

_INFO = {"name": "áo len", "price": "499.000đ", "sizes": "M, L"}


@pytest.mark.parametrize("template", list(TEMPLATES))
def test_every_template_is_long_enough_and_has_cuts_and_an_offer(template: str) -> None:
    segments = build(template, _INFO)
    words = sum(len(s["line"].split()) for s in segments)
    assert 22 <= len(segments) <= 60
    assert words >= 300  # ~2 phút trở lên ở tốc độ đọc thường
    assert any(s["kind"] == "offer" for s in segments)
    assert all(any(n in s["short"] for s in segments) for n in (1, 2, 3))


def test_nothing_is_claimed_that_the_seller_did_not_provide() -> None:
    lines = " ".join(s["line"] for s in build("alive", {"name": "áo"}))
    assert "Giá của nó" not in lines
    assert "Chất liệu" not in lines
    assert "bình luận chữ giá" in lines.lower()


def test_empty_footage_slots_do_not_pretend_someone_is_wearing_it() -> None:
    segments = build("alive", _INFO)
    bare = " ".join(s["line"] for s in fit_to_footage(segments, set(), False))
    assert "Xoay một vòng" not in bare
    filmed = " ".join(s["line"] for s in fit_to_footage(segments, {"turn"}, False))
    assert "Xoay một vòng" in filmed


def test_price_quiz_contains_the_real_price_once() -> None:
    options = price_options("349.000đ")
    assert options.count("349.000đ") == 1
    assert len(set(options)) == 3
