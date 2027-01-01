"""Đánh giá phải công bằng về tuổi bài và không kết luận khi ít dữ liệu (ADR-0073)."""

from __future__ import annotations

from datetime import UTC, datetime

from agents.strategist import library
from apps.paosd.evaluate import Post, evaluate, weights

_DAY = datetime(2027, 1, 1, 12, tzinfo=UTC)


def _post(
    key: str,
    views: int | None,
    *,
    kind: str = "tips",
    hours: float = 24,
    held: float | None = None,
    platform: str = "youtube",
) -> Post:
    shot = {"age_hours": hours, "views": views, "likes": 1, "comments": 0, "shares": 0,
            "watched": held}  # fmt: skip
    return Post(key, key, platform, kind, "", _DAY, shots=[shot])


def _marks(posts: list[Post]) -> dict[str, str]:
    found = evaluate(posts, {}, lambda at: at.hour)
    return {p["publication_id"]: p["mark"] for p in found["posts"]}


def test_old_posts_do_not_win_just_by_being_old() -> None:
    old = Post("cu", "cu", "youtube", "tips", "", _DAY, shots=[
        {"age_hours": 24, "views": 100, "watched": None},
        {"age_hours": 720, "views": 9000, "watched": None},
    ])  # fmt: skip
    assert old.at_age() == 100
    assert _marks([old, _post("a", 100), _post("b", 100)])["cu"] == "normal"


def test_value_at_24_hours_is_interpolated_but_never_guessed() -> None:
    post = Post("x", "x", "youtube", "", "", _DAY, shots=[
        {"age_hours": 20, "views": 100}, {"age_hours": 30, "views": 200},
    ])  # fmt: skip
    assert post.at_age() == 140
    assert _post("non", 50, hours=5).at_age() is None
    assert _post("tre", 50, hours=300).at_age() is None  # máy tắt lâu, lỡ mốc


def test_platforms_are_not_mixed() -> None:
    posts = [_post(f"y{n}", 1000) for n in range(3)]
    posts += [_post(f"t{n}", 10, platform="tiktok") for n in range(3)]
    assert set(_marks(posts).values()) == {"normal"}


def test_weak_posts_are_told_what_to_change() -> None:
    base = [_post(f"b{n}", 100) for n in range(4)]
    posts = [*base, _post("roi-som", 20, held=25.0), _post("it-bam", 20, held=80.0)]
    why = {p["publication_id"]: p["why"] for p in evaluate(posts, {}, lambda at: 9)["posts"]}
    assert "đổi mở màn" in why["roi-som"]
    assert "chữ mở màn, giờ đăng" in why["it-bam"]


def test_few_posts_mean_no_conclusion() -> None:
    found = evaluate([_post("a", 1), _post("b", 900)], {}, lambda at: 9)
    assert {p["mark"] for p in found["posts"]} == {"waiting"}
    assert "Cần ít nhất 3 bài" in found["advice"][0]
    assert weights([_post("a", 1), _post("b", 900)]) == {}


def test_what_works_is_made_more_often_but_not_only() -> None:
    posts = [_post(f"m{n}", 900, kind="myth") for n in range(6)]
    posts += [_post(f"t{n}", 100, kind="tips") for n in range(6)]
    liked = weights(posts)
    assert liked["myth"] > liked["tips"] >= 0.5
    channel = {"formats": ["tips", "myth"]}
    made = library.choose(9, channel, [], [], weights=liked)
    assert made.count("myth") > made.count("tips") >= 1
    advice = evaluate(posts, {"myth": "Hiểu lầm", "tips": "Mẹo"}, lambda at: 9)["advice"]
    assert advice[0].endswith("nên làm nhiều hơn.")
