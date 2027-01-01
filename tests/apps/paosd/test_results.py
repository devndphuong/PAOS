"""Màn kết quả: xem, duyệt, chọn bản cho từng nơi, đăng; tự viết thông tin bài đăng (ADR-0078)."""

from __future__ import annotations

from typing import Any

import pytest

from agents.lesson import bank, phrases
from apps.paosd import post_words
from apps.paosd.production import old_caption, variant
from apps.paosd.records import CONTENTS, VARIANTS, Records
from kernel import scope
from tests.apps.paosd import test_publisher as posting

safe, world = posting.safe, posting.world
_CHANNEL = {"name": "Kênh Nhật", "niche": "Tiếng Nhật", "cta": "Theo dõi để học mỗi ngày"}


def _lesson() -> dict[str, Any]:
    topic = phrases.topics()[0]
    return phrases.outline(phrases.build("3 câu chào hỏi", topic["phrases"][:3], "", topic["ask"]))


# --- tự viết ---------------------------------------------------------------------------------


def test_words_come_from_the_video_and_fit_each_place() -> None:
    made = {p: post_words.compose(p, _lesson(), _CHANNEL) for p in post_words.NAMES}
    for platform, text in made.items():
        full = post_words.caption(platform, text)
        for said in (
            "おはようございます。",
            "Konnichiwa",
            "Chào buổi tối",
            "Theo dõi để học mỗi ngày.",
        ):
            assert said in full, platform
        most, room = post_words.LIMITS[platform]
        assert len(text["title"]) <= most
        assert len(full) <= room
        assert full.endswith("#tiengnhatchonguoimoi")
    assert "nghĩa tiếng Việt" in made["youtube"]["title"]
    assert "Kênh Nhật: Tiếng Nhật." in made["youtube"]["text"]
    assert len({t["text"] for t in made.values()}) == 3  # mỗi nơi một kiểu viết


def test_long_words_are_cut_but_hashtags_stay() -> None:
    item = {
        "title": "T" * 300,
        "hook": "dài " * 2000,
        "points": [],
        "cta": "",
        "tags": ["#a b", "a"],
    }
    made = variant("tiktok", item, ["9:16"])
    assert len(made["caption"]) <= 2200
    assert made["caption"].endswith("#ab #a")


@pytest.mark.parametrize(
    ("name", "spec", "title", "inside"),
    [
        ("bai", {"lesson": bank.lessons()[0]}, "Gọi cà phê ở quán Nhật", "コーヒー"),
        ("x", {"item": {"title": "Pha phin", "hook": "Ngon", "points": ["Nén nhẹ"], "cta": ""}},
         "Pha phin", "Nén nhẹ"),
        ("tạo video · a", {"toon": {"project": {"title": "Chào Hùng", "text": "A: Chào\nB: Ừ"}}},
         "Chào Hùng", "A: Chào"),
        ("review dựng video · Chưa đặt tên",
         {"review": {"project": {"title": "Chưa đặt tên", "scenes": [{"text": "Ngày kia. Hết"}]}}},
         "Ngày kia.", "Ngày kia. Hết"),
        ("video 15:17:09 · 1 video", {"promo": {"items": []}}, "", ""),
    ],
)  # fmt: skip
def test_videos_made_on_any_screen_describe_themselves(
    name: str, spec: dict[str, Any], title: str, inside: str
) -> None:
    item = post_words.from_order(name, spec, ["the"])
    assert item["title"] == title
    assert inside in post_words.compose("youtube", {**item, "title": title or "x"}, {})["text"]


# --- xem, duyệt, đăng ------------------------------------------------------------------------


async def _ready(world: Any, state: str = "READY") -> str:
    body = {**_lesson(), "checks": ["Đúng"], "aspects": ["9:16", "16:9"], "youtube": "both"}
    return str(await world.content(state=state, body=body))


async def test_one_screen_approves_and_posts_the_version_chosen_for_each_place(world: Any) -> None:
    await world.connect()
    key = await _ready(world)
    async with world.web() as web:
        seen = (await web.get(f"/v1/contents/{key}/result")).json()
        assert set(seen["files"]) == {"9:16", "16:9"}
        assert (await web.get(seen["files"]["16:9"])).status_code == 200
        assert {k: p["aspects"] for k, p in seen["places"].items()} == {
            "shorts": ["9:16"], "video": ["16:9"], "facebook": ["9:16"], "tiktok": ["9:16", "16:9"],
        }  # fmt: skip
        assert not any(p["why"] for p in seen["places"].values())
        order = {
            "targets": [
                {"place": "video", "aspect": "16:9"}, {"place": "tiktok", "aspect": "16:9"},
            ],
            "texts": {"youtube": {"title": "Tên riêng", "caption": "Lời riêng"}},
        }  # fmt: skip
        url = f"/v1/contents/{key}/release"
        refused = await web.post(url, json=order)
        assert "chưa xác nhận" in refused.json()["detail"]  # chưa xem thì chưa đăng
        sent = await web.post(url, json={**order, "checked": ["Đúng"]})
        assert sent.status_code == 200, sent.text
        rows = {(r["platform"], r["aspect"]) for r in await world.rows()}
        assert rows == {("youtube", "16:9"), ("tiktok", "16:9")}  # không đăng thêm nơi nào khác
        after = sent.json()
        assert after["texts"]["youtube"] == {"title": "Tên riêng", "caption": "Lời riêng"}
        assert after["places"]["video"]["why"] == "đã có trong hàng đăng"
        assert after["places"]["shorts"]["why"] == ""
        await world.publisher.auto()
        assert len(await world.rows()) == 2
        more = {"targets": [{"place": "shorts", "aspect": "9:16"}]}
        assert (await web.post(url, json=more)).status_code == 200  # đăng thêm sau vẫn được


async def test_nothing_is_approved_or_posted_when_one_place_cannot_take_it(world: Any) -> None:
    await world.connect()
    key = await _ready(world)
    async with world.web() as web:
        url = f"/v1/contents/{key}/release"
        bad = {"checked": ["Đúng"], "targets": [{"place": "facebook", "aspect": "16:9"}]}
        assert "không nhận bản ngang" in (await web.post(url, json=bad)).json()["detail"]
        account = next(
            a for a in (await web.get("/v1/social")).json()["accounts"]
            if a["platform"] == "facebook"
        )  # fmt: skip
        await web.delete(f"/v1/social/accounts/{account['account_id']}")
        both = {
            "checked": ["Đúng"],
            "targets": [
                {"place": "shorts", "aspect": "9:16"}, {"place": "facebook", "aspect": "9:16"},
            ],
        }  # fmt: skip
        assert (await web.post(url, json=both)).status_code == 409
        assert await world.rows() == []
        now = (await web.get(f"/v1/contents/{key}/result")).json()
        assert now["state"] == "READY"
        assert now["places"]["facebook"]["why"] == "chưa nối tài khoản"
        only = await web.post(url, json={"checked": ["Đúng"], "targets": []})
        assert only.json()["state"] == "APPROVED"
        assert await world.rows() == []


async def test_words_you_edited_are_kept_and_old_ones_are_rewritten(world: Any) -> None:
    key = await _ready(world)
    records = Records(world.daemon.store)
    with scope.use(scope.DEFAULT):
        content = await records.get(CONTENTS, key)
        for v in await records.find(VARIANTS, content_id=key):
            text = old_caption(content["body"]) if v["platform"] == "youtube" else "Tôi tự viết"
            await records.change(VARIANTS, v["variant_id"], caption=text)
    async with world.web() as web:
        seen = (await web.get(f"/v1/contents/{key}/result")).json()
    assert seen["texts"]["youtube"]["caption"].startswith("Chảo <nào>? Mỗi câu có chữ Nhật")
    assert seen["texts"]["facebook"]["caption"] == "Tôi tự viết"
    assert seen["auto"]["facebook"]["caption"] != "Tôi tự viết"


async def test_a_finished_video_fills_in_its_own_post(world: Any) -> None:
    key = await _ready(world)
    async with world.web() as web:
        rows = (await web.get("/v1/own-videos")).json()
        assert {r["content_id"] for r in rows} == {key}
        assert len({r["run"] for r in rows}) == 1  # hai bản của một lần dựng
        words = (await web.get(f"/v1/own-videos/{rows[0]['id']}/words")).json()
        assert words["known"]
        assert words["title"] == "t"
        assert (await web.get("/v1/own-videos/own-" + "0" * 24 + "/words")).status_code == 404
