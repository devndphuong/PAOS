"""Thư viện hành động và kiểm định bản dịch (ADR-0054)."""

from __future__ import annotations

import pytest

from agents.dialogue import actions, audit


def test_unknown_actions_never_reach_the_renderer() -> None:
    people = ["Lan", "Minh"]
    for raw in ("fly_to_moon", "", "none", "xyz table", None):
        act, _note = actions.resolve({"action": raw}, "Lan", people)
        assert act is None
    act, note = actions.resolve({"action": "embrace", "target": "Minh"}, "Lan", people)
    assert act is not None
    assert act["action"] == "hug"
    assert "Thay" in note
    act, note = actions.resolve({"action": "teleport"}, "Lan", people)
    assert act is None
    assert "không có trong thư viện" in note


def test_every_alias_points_to_a_real_action() -> None:
    assert set(actions._ALIASES.values()) <= set(actions.ACTS)
    assert all(actions.known(a.name) == key for key, a in actions.ACTS.items())
    assert set(actions._FLAT_INSTEAD) == {k for k, a in actions.ACTS.items() if not a.flat}


def test_two_person_actions_need_two_people() -> None:
    act, note = actions.resolve({"action": "shake_hands"}, "Lan", ["Lan"])
    assert act is None
    assert "một người" in note
    act, _ = actions.resolve(
        {"action": "give", "prop": "xe tăng", "target": "Ai đó"}, "Lan", ["Lan", "Minh"]
    )
    assert act is not None
    assert (act["target"], act["prop"]) == ("Minh", "gift")


def test_flat_styles_get_a_replacement_and_say_so() -> None:
    act, note = actions.resolve(
        {"action": "hug", "target": "Minh"}, "Lan", ["Lan", "Minh"], flat=True
    )
    assert act is not None
    assert act["action"] == "pat"
    assert "2D" in note


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("Giá 1.200.000 đồng", {1200000}), ("một triệu hai trăm nghìn đồng", {1200000}),
        ("hai mươi lăm phút", {25}), ("25 phút", {25}), ("145 tỷ đồng", {145e9}),
        ("ba mẹ năm nay khỏe", set()), ("mười hai người", {12}), ("tăng 3,5 lần", {3.5}),
        ("sáu trăm linh năm", {605}),
    ],
)  # fmt: skip
def test_numbers_are_read_the_same_in_words_and_digits(text: str, want: set[float]) -> None:
    assert audit.values(text) == want


def _line(original: str, back: str) -> dict[str, str]:
    return {"original": original, "back": back}


def test_the_audit_points_at_real_problems_only() -> None:
    names = ["Lan", "Tí"]
    good = _line("Lan gửi 100 triệu trong 12 năm.", "Lan gửi một trăm triệu trong mười hai năm.")
    assert audit.check(good, names) == []
    assert "12" in audit.check(_line(good["original"], "Lan gửi 100 triệu trong 20 năm."), names)[0]
    assert (
        "Lan" in audit.check(_line(good["original"], "Cô ấy gửi 100 triệu trong 12 năm."), names)[0]
    )
    short = _line("Hôm nay trời mưa rất to nên bà không ra chợ bán hoa được.", "Trời mưa.")
    assert "thiếu ý" in audit.check(short, names)[0]
    assert audit.check(_line("Xin chào", ""), names) == []
