"""Đánh giá bài đã đăng bằng số liệu thật (ADR-0073). Hàm thuần: số liệu truyền từ ngoài vào.

So bài với bài CÙNG kênh, CÙNG nền tảng, ở CÙNG tuổi, nếu không bài cũ luôn thắng. Ít bài thì nói là
chưa đủ, không kết luận."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from itertools import pairwise
from statistics import median
from typing import Any

AGE, _LATE = 24.0, 60.0  # giờ: mốc so sánh; đọc muộn hơn mức sau thì không dùng để so
_LEAST, _SURE = 3, 6  # số bài tối thiểu để gợi ý, để tin
_STRONG, _WEAK = 1.5, 0.6
_HELD, _LEFT = 70.0, 40.0  # phần trăm xem trung bình


@dataclass
class Post:
    publication_id: str
    title: str
    platform: str
    format: str
    category: str
    published: datetime
    url: str = ""
    shots: list[dict[str, Any]] = field(default_factory=list)  # theo thời gian

    def latest(self) -> dict[str, Any]:
        return self.shots[-1] if self.shots else {}

    def at_age(self) -> int | None:
        """Lượt xem ở mốc 24 giờ, nội suy giữa hai lần đọc. None: bài còn quá mới."""
        known = [(0.0, 0), *((s["age_hours"], s["views"]) for s in self.shots
                             if s["views"] is not None)]  # fmt: skip
        for (a, x), (b, y) in pairwise(known):
            if b >= AGE:
                if b > _LATE:
                    return None  # lần đọc đầu đã quá muộn: nội suy sẽ sai
                return round(x + (y - x) * (AGE - a) / (b - a)) if b > a else y
        return None


def _scores(posts: list[Post]) -> dict[str, float]:
    """Gấp mấy lần mức giữa của các bài cùng nền tảng. Chỉ tính khi có ít nhất ba bài để so."""
    out: dict[str, float] = {}
    for platform in {p.platform for p in posts}:
        found = {p.publication_id: v for p in posts
                 if p.platform == platform and (v := p.at_age()) is not None}  # fmt: skip
        if len(found) < _LEAST:
            continue
        middle = max(1.0, median(found.values()))
        out |= {k: round(v / middle, 2) for k, v in found.items()}
    return out


def _verdict(post: Post, score: float | None) -> tuple[str, str]:
    now, held = post.latest(), post.latest().get("watched")
    if score is None:
        old = bool(now) and now["age_hours"] >= AGE
        return "waiting", (
            "Chưa có số liệu" if not now or now["views"] is None
            else "Cần ít nhất ba bài cùng nền tảng để so" if old else "Chưa đủ 24 giờ để so"
        )  # fmt: skip
    if score >= _STRONG:
        stay = " và người xem ở lại lâu" if held is not None and held >= _HELD else ""
        return "strong", f"Gấp {score:g} lần mức thường của kênh{stay}"
    if score > _WEAK:
        return "normal", "Ngang mức thường của kênh"
    if held is None:
        return "weak", f"Bằng {score:g} lần mức thường của kênh"
    if held < _LEFT:
        return "weak", f"Người xem rời sớm (xem {held:g}%): nên đổi mở màn hoặc cắt ngắn"
    return "weak", f"Xem thì ở lại ({held:g}%) nhưng ít người bấm: nên đổi chữ mở màn, giờ đăng"


def _group(
    posts: list[Post], scores: dict[str, float], key: Callable[[Post], str]
) -> list[dict[str, Any]]:
    groups: dict[str, list[float]] = {}
    for post in posts:
        if key(post) and post.publication_id in scores:
            groups.setdefault(key(post), []).append(scores[post.publication_id])
    rows = [
        {"name": k, "posts": len(v), "score": round(median(v), 2), "sure": len(v) >= _SURE,
         "enough": len(v) >= _LEAST}
        for k, v in groups.items()
    ]  # fmt: skip
    return sorted(rows, key=lambda r: (-r["enough"], -r["score"]))


def weights(posts: list[Post]) -> dict[str, float]:
    """Định dạng nào nên làm nhiều hơn. Kẹp trong 0,5 đến 2 để luôn còn chỗ thử kiểu khác."""
    rows = _group(posts, _scores(posts), lambda p: p.format)
    return {r["name"]: min(2.0, max(0.5, r["score"])) for r in rows if r["enough"]}


def evaluate(
    posts: list[Post], names: dict[str, str], hour: Callable[[datetime], int]
) -> dict[str, Any]:
    scores = _scores(posts)
    shown = []
    for post in sorted(posts, key=lambda p: p.published, reverse=True):
        now = post.latest()
        mark, why = _verdict(post, scores.get(post.publication_id))
        shown.append({
            "publication_id": post.publication_id, "title": post.title, "platform": post.platform,
            "format": names.get(post.format, ""), "published": post.published.isoformat(),
            "url": post.url, "score": scores.get(post.publication_id), "mark": mark, "why": why,
            **{k: now.get(k) for k in ("views", "likes", "comments", "shares", "watched")},
        })  # fmt: skip
    formats = _group(posts, scores, lambda p: p.format)
    for row in formats:
        row["name"] = names.get(row["name"], row["name"])
    parts = ((5, 11, "sáng"), (11, 14, "trưa"), (14, 18, "chiều"), (18, 23, "tối"))

    def time_of(post: Post) -> str:
        at = hour(post.published)
        return next((name for a, b, name in parts if a <= at < b), "đêm")

    groups = {
        "formats": formats,
        "categories": _group(posts, scores, lambda p: p.category),
        "times": _group(posts, scores, time_of),
    }
    return {"posts": shown, **groups, "advice": _advice(len(scores), groups)}


def _advice(compared: int, groups: dict[str, list[dict[str, Any]]]) -> list[str]:
    """Chỉ nói điều số liệu cho phép nói, kèm số bài."""
    if compared < _LEAST:
        return [f"Mới so được {compared} bài. Cần ít nhất {_LEAST} bài cùng nền tảng, đủ 24 giờ."]
    out = []
    labels = {"formats": "Định dạng", "categories": "Chuyên mục", "times": "Đăng buổi"}
    for key, label in labels.items():
        rows = [r for r in groups[key] if r["enough"]]
        if len(rows) < 2:  # noqa: PLR2004 — một nhóm thì không có gì để so
            continue
        best, worst = rows[0], rows[-1]
        if best["score"] < worst["score"] * 1.25:
            continue
        tone = "nên làm nhiều hơn" if best["sure"] else "có vẻ hợp hơn, cần thêm bài để chắc"
        out.append(f"{label} “{best['name']}” được xem gấp {best['score']:g} lần mức thường "
                   f"({best['posts']} bài): {tone}.")  # fmt: skip
        if worst["score"] <= _WEAK and worst["sure"]:
            out.append(f"{label} “{worst['name']}” chỉ bằng {worst['score']:g} lần mức thường "
                       f"({worst['posts']} bài): nên đổi cách làm.")  # fmt: skip
    return out or ["Các kiểu đang ngang nhau. Cứ đăng đều để có thêm bài so sánh."]
