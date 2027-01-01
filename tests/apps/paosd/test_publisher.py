"""Đăng bài: một nội dung chỉ lên một lần, và chỉ báo đã lên khi đọc lại được (ADR-0072)."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import keyring
import pytest

from apps.paosd import social_auth, social_files
from apps.paosd.publisher import Publisher
from apps.paosd.records import (
    CAMPAIGNS,
    CONTENTS,
    METRICS,
    PROJECTS,
    PUBLICATIONS,
    VARIANTS,
    Records,
)
from apps.paosd.wiring import Daemon, build_daemon
from kernel import clock, ids, scope
from providers.social import base
from tests.apps.paosd.fake_social import FakeSocial, PowerCut

_NONE = Path("Z:/khong-ton-tai.yaml")
_ALL = ["youtube", "facebook", "tiktok"]
_DONE = {"youtube": "PUBLISHED", "facebook": "PUBLISHED", "tiktok": "HANDED"}


@pytest.fixture
def safe(monkeypatch: pytest.MonkeyPatch) -> dict[tuple[str, str], str]:
    """Kho mật khẩu giả: kiểm thử không được chạm kho thật của Windows."""
    kept: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(keyring, "set_password", lambda s, n, v: kept.__setitem__((s, n), v))
    monkeypatch.setattr(keyring, "get_password", lambda s, n: kept.get((s, n)))
    monkeypatch.setattr(keyring, "delete_password", lambda s, n: kept.pop((s, n), None))
    return kept


class _World:
    def __init__(self, root: Path, social: FakeSocial) -> None:
        self.root, self.social = root, social
        self.daemon: Daemon = None  # type: ignore[assignment]

    async def start(self) -> None:
        self.daemon = await build_daemon(
            self.root / ".paos" / "state.db", self.root, energy_policy_path=_NONE,
            time_policy_path=_NONE,
        )  # fmt: skip

    async def restart(self) -> None:
        await self.daemon.stop()
        await self.start()

    @property
    def publisher(self) -> Publisher:
        found = self.daemon.app.state.publisher
        assert isinstance(found, Publisher)
        return found

    def web(self, brand: str = "") -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.daemon.app), base_url="http://127.0.0.1:8787",
            headers={"x-paos-brand": brand} if brand else {},
        )  # fmt: skip

    def daemon_root(self) -> Path:
        """Kho video tự đăng của kênh mặc định."""
        return self.root / "video-dang"

    async def connect(self, brand: str = "") -> None:
        async with self.web(brand) as web:
            for name in ("youtube", "tiktok"):
                keys = {"app_id": "ma-app", "secret": "khoa-app"}
                assert (await web.post(f"/v1/social/{name}/app", json=keys)).is_success
                url = (await web.post(f"/v1/social/{name}/connect")).json()["url"]
                state = httpx.URL(url).params["state"]
                back = await web.get(
                    f"/oauth/{name}/callback/", params={"state": state, "code": "c"}
                )
                assert "Đã nối" in back.text, back.text
            token = {"token": "EAAuser123456789", "page_id": "111"}
            assert (await web.post("/v1/social/facebook/pages", json=token)).is_success

    async def content(
        self, owner: scope.Scope = scope.DEFAULT, state: str = "APPROVED", **more: Any
    ) -> str:
        """Một nội dung đã duyệt, có tệp thật cho cả hai khung hình."""
        records = Records(self.daemon.store)
        with scope.use(owner):
            project = await records.add(PROJECTS, name="p")
            camp = await records.add(
                CAMPAIGNS, project_id=project["project_id"], name="c", platforms=_ALL
            )
            process = await self.daemon.manager.create(
                intent="t", spec={}, name="t", workflow_ref="agent:x@1"
            )
            made = await records.add(
                CONTENTS, campaign_id=camp["campaign_id"], title="Chảo <nào>?", state=state,
                process_id=process.process_id, **more,
            )  # fmt: skip
            for platform in _ALL:
                aspect = "16:9" if platform == "youtube" else "9:16"
                await records.add(
                    VARIANTS, content_id=made["content_id"], platform=platform, title="Chảo <nào>?",
                    caption="Lời", hashtags=["bep"], aspect=aspect,
                )  # fmt: skip
        for shape in ("doc", "ngang"):
            path = self.root / f"{made['content_id']}-video-{shape}.mp4"
            path.write_bytes(f"{shape}{made['content_id']}".encode() * 400)
            row = (ids.new_id("art"), process.process_id, str(path), owner.brand_id)

            async def _add(conn: Any, row: Any = row) -> None:
                await conn.execute(
                    "INSERT INTO artifacts(artifact_id, process_id, type, path, mime, created_at, "
                    "brand_id) VALUES (?, ?, 'video', ?, 'video/mp4', '2027', ?)",
                    row,
                )

            await self.daemon.store.write(_add)
        return str(made["content_id"])

    async def rows(self) -> list[dict[str, Any]]:
        with scope.use(scope.DEFAULT):
            return await Records(self.daemon.store).find(PUBLICATIONS)

    async def hurry(self) -> None:
        """Tới lượt ngay, khỏi đợi giờ hẹn thử lại."""
        with scope.use(scope.DEFAULT):
            for row in await self.rows():
                await Records(self.daemon.store).change(
                    PUBLICATIONS, row["publication_id"], next_at=clock.now().isoformat()
                )


@pytest.fixture
async def world(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, safe: dict[tuple[str, str], str]
) -> AsyncIterator[_World]:
    social = FakeSocial()
    monkeypatch.setattr(scope, "fallback", None)
    monkeypatch.setattr(base, "client", social.client)
    made = _World(tmp_path, social)
    await made.start()
    yield made
    await made.daemon.stop()


async def _post(world: _World, content: str, platforms: list[str], **over: Any) -> httpx.Response:
    async with world.web() as web:
        order = {"platforms": platforms, **over}
        return await web.post(f"/v1/contents/{content}/publish", json=order)


async def test_one_click_reaches_every_platform_and_is_read_back(world: _World) -> None:
    await world.connect()
    content = await world.content()
    assert (await _post(world, content, _ALL)).is_success
    assert (await _post(world, content, ["youtube"])).status_code == 409  # không đăng hai lần
    await world.publisher.beat()
    rows = {r["platform"]: r for r in await world.rows()}
    assert {p: r["state"] for p, r in rows.items()} == _DONE
    assert rows["youtube"]["url"] == "https://www.youtube.com/watch?v=yt0"
    assert rows["facebook"]["url"].startswith("https://www.facebook.com/reel/")
    assert rows["youtube"]["evidence"]["privacyStatus"] == "public"
    sent = world.social.videos["yt0"]
    assert sent["snippet"]["title"] == "Chảo nào?"  # YouTube không nhận dấu < >

    key = next(k for k, v in world.social.videos.items() if v["platform"] == "tiktok")
    world.social.videos[key]["posted"] = True  # người dùng bấm đăng trong TikTok
    await world.hurry()
    await world.publisher.beat()
    async with world.web() as web:
        posts = (await web.get("/v1/publications")).json()
        assert [p["state"] for p in posts] == ["PUBLISHED"] * 3
        assert (await web.get("/v1/contents")).json()[0]["state"] == "PUBLISHED"


@pytest.mark.parametrize("platform", _ALL)
@pytest.mark.parametrize("side", ["before", "after"])
async def test_power_cut_at_any_call_never_posts_twice(
    world: _World, platform: str, side: str
) -> None:
    """Rút điện lần lượt ở TỪNG lượt gọi ra ngoài, rồi bật lại: luôn đúng một bài."""
    await world.connect()
    for step in range(1, 12):
        content = await world.content()
        assert (await _post(world, content, [platform])).is_success
        before = len(world.social.videos)
        world.social.cut = (len(world.social.calls) + step, side)
        reached = False
        try:
            await world.publisher.beat()
        except PowerCut:
            reached = True
        world.social.cut = None
        await world.restart()
        for _ in range(3):
            await world.hurry()
            await world.publisher.beat()
        row = (await world.rows())[-1]
        assert row["state"] == _DONE[platform], (step, row["state"], row["error"])
        assert len(world.social.videos) == before + 1, f"đứt ở lượt {step} ({side})"
        if not reached:
            assert step > 3
            return
    raise AssertionError("chưa đi hết các lượt gọi")


async def test_far_posts_are_handed_over_so_the_pc_can_be_off(world: _World) -> None:
    await world.connect()
    content = await world.content()
    when = (clock.now() + timedelta(days=2)).isoformat()
    assert (await _post(world, content, _ALL, publish_at=when)).is_success
    await world.publisher.beat()
    states = {r["platform"]: r["state"] for r in await world.rows()}
    assert states == {"youtube": "SCHEDULED", "facebook": "SCHEDULED", "tiktok": "WAITING"}
    yt = world.social.videos["yt0"]["status"]
    assert yt["privacyStatus"] == "private"
    assert yt["publishAt"].endswith("Z")
    async with world.web() as web:
        posts = {
            p["platform"]: p["publication_id"] for p in (await web.get("/v1/publications")).json()
        }
        held = await web.post(f"/v1/publications/{posts['youtube']}/cancel")
        assert "hủy ngay trên YouTube" in held.json()["detail"]
        assert (await web.post(f"/v1/publications/{posts['tiktok']}/cancel")).is_success


async def test_only_approved_and_unchanged_videos_go_out(world: _World) -> None:
    await world.connect()
    raw = await world.content(state="READY")
    assert "xem và duyệt" in (await _post(world, raw, ["youtube"])).json()["detail"]
    content = await world.content()
    await _post(world, content, ["facebook"])
    (world.root / f"{content}-video-doc.mp4").write_bytes(b"khac")
    await world.publisher.beat()
    [row] = await world.rows()
    assert (row["state"], world.social.videos) == ("CANCELLED", {})
    assert "đã đổi" in row["error"]


async def test_network_trouble_waits_and_bad_requests_stop(world: _World) -> None:
    await world.connect()
    await _post(world, await world.content(), ["youtube"])
    world.social.fail = [httpx.Response(503)]
    await world.publisher.beat()
    [row] = await world.rows()
    assert (row["state"], row["attempts"]) == ("WAITING", 1)
    assert row["next_at"] > clock.now().isoformat()
    world.social.fail = [httpx.Response(400, json={"error": {"message": "sai"}})]
    await world.hurry()
    await world.publisher.beat()
    [row] = await world.rows()
    assert (row["state"], row["error"]) == ("FAILED", "YouTube: sai")
    async with world.web() as web:
        assert (await web.post(f"/v1/publications/{row['publication_id']}/retry")).is_success
    await world.publisher.beat()
    assert [r["state"] for r in await world.rows()] == ["PUBLISHED"]
    assert len(world.social.videos) == 1


async def test_lost_permission_asks_to_reconnect(world: _World) -> None:
    await world.connect()
    await _post(world, await world.content(), ["youtube"])
    world.social.fail = [httpx.Response(401, json={"error": {"message": "x"}})]
    await world.publisher.beat()
    [row] = await world.rows()
    assert row["state"] == "FAILED"
    assert "nối lại tài khoản YouTube" in row["error"]
    async with world.web() as web:
        states = {
            a["platform"]: a["state"] for a in (await web.get("/v1/social")).json()["accounts"]
        }
    assert states["youtube"] == "EXPIRED"


async def test_expiring_token_is_renewed_before_use(
    world: _World, safe: dict[tuple[str, str], str]
) -> None:
    await world.connect()
    name = ("PAOS", "secret://brand_default/social/youtube#0")
    safe[name] = json.dumps({**json.loads(safe[name]), "access_token": "cu", "until": 1})
    await _post(world, await world.content(), ["youtube"])
    await world.publisher.beat()
    assert [r["state"] for r in await world.rows()] == ["PUBLISHED"]
    assert "Bearer cu" not in world.social.auth
    assert json.loads(safe[name])["access_token"].startswith("moi-")


async def test_one_account_never_serves_two_channels(world: _World) -> None:
    await world.connect()
    async with world.web() as web:
        made = await web.post("/v1/organizations/org_default/brands", json={"name": "Kênh hai"})
        other = made.json()["brand_id"]
    async with world.web(other) as web:
        assert (await web.get("/v1/social")).json()["accounts"] == []
        url = (await web.post("/v1/social/youtube/connect")).json()["url"]
        state = httpx.URL(url).params["state"]
        back = await web.get("/oauth/youtube/callback/", params={"state": state, "code": "c"})
        assert "đang nối với một kênh khác" in back.text
        assert (await web.get("/v1/social")).json()["accounts"] == []
        content = await world.content()
        assert (await web.post(f"/v1/contents/{content}/publish", json={"platforms": ["youtube"]})
                ).status_code == 404  # fmt: skip


async def test_login_link_works_once_and_only_for_its_platform(world: _World) -> None:
    async with world.web() as web:
        assert (await web.post("/v1/social/youtube/connect")).status_code == 409  # chưa có mã app
        await world.connect()
        url = (await web.post("/v1/social/youtube/connect")).json()["url"]
        ask = httpx.URL(url).params
        assert ask["code_challenge_method"] == "S256"
        assert ask["redirect_uri"] == "http://127.0.0.1:8787/oauth/youtube/callback/"
        state = {"state": ask["state"], "code": "c"}
        assert "Chưa nối được" in (await web.get("/oauth/tiktok/callback/", params=state)).text
        assert "Chưa nối được" in (await web.get("/oauth/youtube/callback/", params=state)).text
        odd = await web.get("/oauth/youtube/callback/", params={"state": "<script>", "code": "c"})
        assert "<script>" not in odd.text


async def test_tokens_stay_out_of_database_api_and_logs(
    world: _World, caplog: pytest.LogCaptureFixture, safe: dict[tuple[str, str], str]
) -> None:
    caplog.set_level(logging.INFO)
    await world.connect()
    content = await world.content()
    await _post(world, content, _ALL)
    world.social.fail = [httpx.Response(500, json={"error": {"message": "EAApage123456789 hỏng"}})]
    await world.publisher.beat()
    async with world.web() as web:
        shown = "".join([(await web.get(u)).text for u in ("/v1/social", "/v1/publications")])
    dump = (world.root / ".paos" / "state.db").read_bytes()
    wal = world.root / ".paos" / "state.db-wal"
    dump += wal.read_bytes() if wal.exists() else b""
    for word in ("EAApage123456789", "moi-1", "khoa-app", "upload_id=", "secret://"):
        assert word not in shown, word
        assert word not in caplog.text, word
        if word != "secret://":  # cơ sở dữ liệu chỉ giữ TÊN của bí mật
            assert word.encode() not in dump, word
    assert any("moi-" in v for v in safe.values())


async def test_disconnect_erases_the_token(world: _World, safe: dict[tuple[str, str], str]) -> None:
    await world.connect()
    async with world.web() as web:
        for account in (await web.get("/v1/social")).json()["accounts"]:
            url = f"/v1/social/accounts/{account['account_id']}"
            assert (await web.delete(url)).is_success
        assert (await web.get("/v1/social")).json()["accounts"] == []
    left = [n for _, n in safe if "/social/" in n]
    assert left == []
    assert social_auth.app_ref("youtube") + "#0" in {n for _, n in safe}


async def test_auto_posting_only_covers_what_the_plan_promised(world: _World) -> None:
    """Bật tự đăng không được kéo theo nội dung cũ; lỡ giờ thì mỗi ngày một bài."""
    old = await world.content()
    past = (clock.now() - timedelta(days=1)).isoformat()
    made = [
        await world.content(body={"autopost": "approved"}, planned_at=past),
        await world.content(body={"autopost": "approved"}, planned_at=past),
        await world.content(body={"autopost": "plan"}, planned_at=past, state="READY"),
    ]
    waiting = await world.content(body={"autopost": "approved"}, planned_at=past, state="READY")
    await world.publisher.auto()
    assert await world.rows() == []  # chưa nối tài khoản nào thì chưa làm gì
    await world.connect()
    await world.publisher.auto()
    await world.publisher.auto()  # gọi lại không thêm bài
    rows = [r for r in await world.rows() if r["platform"] == "youtube"]
    assert sorted(r["content_id"] for r in rows) == sorted(made)
    assert len({r["publish_at"][:10] for r in rows}) == 3
    assert all(r["publish_at"] > clock.now().isoformat() for r in rows)
    assert not {old, waiting} & {r["content_id"] for r in await world.rows()}


async def test_cancelled_by_hand_is_not_posted_again_by_itself(world: _World) -> None:
    await world.connect()
    later = (clock.now() + timedelta(hours=3)).isoformat()
    await world.content(body={"autopost": "approved"}, planned_at=later)
    await world.publisher.auto()
    async with world.web() as web:
        for row in await world.rows():
            await web.post(f"/v1/publications/{row['publication_id']}/cancel")
    await world.publisher.auto()
    assert {r["state"] for r in await world.rows()} == {"CANCELLED"}


async def test_numbers_are_read_on_pace_and_compared_at_the_same_age(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.connect()
    insights, records = world.daemon.app.state.insights, Records(world.daemon.store)
    kinds = ["myth", "myth", "myth", "tips", "tips", "tips"]
    for kind in kinds:
        content = await world.content(body={"format": kind, "category": "bếp"})
        await _post(world, content, ["youtube"])
    await world.publisher.beat()
    rows = await world.rows()
    for row, kind in zip(rows, kinds, strict=True):
        world.social.views[row["ticket"]["id"]] = 400 if kind == "myth" else 100
    start = clock.now()
    for hours in (2, 3, 26):  # 3 giờ: mới đọc xong, chưa tới lượt
        now = start + timedelta(hours=hours)
        monkeypatch.setattr(clock, "now", lambda now=now: now)
        for _ in range(3):
            await insights.beat()
    with scope.use(scope.DEFAULT):
        assert len(await records.find(METRICS)) == 12
        report = await insights.report()
        weights = await insights.weigh()
    assert report["totals"]["views"] == 1500
    assert report["posts"][0]["watched"] == 55.0
    assert [(r["name"], r["posts"]) for r in report["formats"]] == [
        ("Hiểu lầm thường gặp", 3), ("Mẹo ngắn", 3),
    ]  # fmt: skip
    assert weights["myth"] > 1.2 > weights["tips"]
    assert "cần thêm bài để chắc" in report["advice"][0]


async def test_every_platform_reports_numbers(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.connect()
    await _post(world, await world.content(), _ALL)
    await world.publisher.beat()
    for video in world.social.videos.values():
        video["posted"] = True
    await world.hurry()
    await world.publisher.beat()
    now = clock.now() + timedelta(hours=2)
    monkeypatch.setattr(clock, "now", lambda: now)
    await world.daemon.app.state.insights.beat()
    with scope.use(scope.DEFAULT):
        found = {
            p["platform"]: p for p in (await world.daemon.app.state.insights.report())["posts"]
        }
    assert {k: v["views"] for k, v in found.items()} == {
        "YouTube video ngang": 100, "Facebook": 100, "TikTok": 100,
    }  # fmt: skip
    assert (found["Facebook"]["likes"], found["Facebook"]["watched"]) == (5, 50.0)
    assert found["TikTok"]["watched"] is None  # không biết thì để trống, không ghi 0


async def test_connection_can_be_checked_for_real(world: _World) -> None:
    await world.connect()
    async with world.web() as web:
        data = (await web.get("/v1/social")).json()
        assert all(data["guide"][p] for p in _ALL)
        for account in data["accounts"]:
            url = f"/v1/social/accounts/{account['account_id']}/check"
            assert (await web.post(url)).json()["name"] == account["handle"]
        world.social.fail = [httpx.Response(401, json={"error": {"message": "x", "code": 190}})]
        bad = next(a for a in data["accounts"] if a["platform"] == "facebook")
        assert (await web.post(f"/v1/social/accounts/{bad['account_id']}/check")).status_code == 409


async def test_downloaded_google_file_is_used_with_one_press(
    world: _World, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "client_secret_1.json").write_text(
        json.dumps({"installed": {"client_id": "ma-app", "client_secret": "KHOA-BI-MAT"}}), "utf-8"
    )
    monkeypatch.setattr(social_files, "places", lambda _workspace: [tmp_path])
    async with world.web() as web:
        before = await web.get("/v1/social")
        assert "KHOA-BI-MAT" not in before.text
        name = before.json()["found"][0]["file"]
        assert (await web.post("/v1/social/youtube/file", json={"file": "khac.json"})).is_error
        assert (await web.post("/v1/social/youtube/file", json={"file": name})).status_code == 200
        after = (await web.get("/v1/social")).json()
        assert (after["apps"]["youtube"], after["found"]) == (True, [])
        url = (await web.post("/v1/social/youtube/connect")).json()["url"]
    assert "client_id=ma-app" in url
    assert "KHOA-BI-MAT" not in url


async def test_private_posts_never_drag_the_channel_down(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.connect()
    content = await world.content()
    order = {"platforms": ["youtube"], "options": {"privacy": "private"}}
    async with world.web() as web:
        assert (await web.post(f"/v1/contents/{content}/publish", json=order)).status_code == 200
    await world.publisher.beat()
    now = clock.now() + timedelta(hours=26)
    monkeypatch.setattr(clock, "now", lambda: now)
    insights = world.daemon.app.state.insights
    await insights.beat()
    with scope.use(scope.DEFAULT):
        assert await Records(world.daemon.store).find(METRICS) == []
        assert "chưa công khai" in (await insights.report())["posts"][0]["note"]


@pytest.mark.parametrize(
    ("choice", "shapes"),
    [("shorts", ["9:16"]), ("video", ["16:9"]), ("both", ["16:9", "9:16"])],
)
async def test_youtube_takes_one_shape_or_both(
    world: _World, choice: str, shapes: list[str]
) -> None:
    await world.connect()
    content = await world.content(body={"aspects": ["9:16", "16:9"], "youtube": "both"})
    order = {"platforms": ["youtube", "facebook"], "youtube": choice}
    async with world.web() as web:
        assert (await web.post(f"/v1/contents/{content}/publish", json=order)).status_code == 200
        again = await web.post(f"/v1/contents/{content}/publish", json=order)
        assert "không đăng hai lần" in again.json()["detail"]
    await world.publisher.beat()
    rows = [r for r in await world.rows() if r["platform"] == "youtube"]
    assert sorted(r["aspect"] for r in rows) == shapes
    assert all(r["path"].endswith("ngang.mp4") == (r["aspect"] == "16:9") for r in rows)
    assert len({r["ticket"]["id"] for r in rows}) == len(shapes)
    assert {r["state"] for r in await world.rows()} == {"PUBLISHED"}


async def test_second_shape_can_follow_later_but_never_twice(world: _World) -> None:
    await world.connect()
    content = await world.content(body={"aspects": ["9:16", "16:9"], "youtube": "shorts"})
    async with world.web() as web:
        url = f"/v1/contents/{content}/publish"
        assert (await web.post(url, json={"platforms": ["youtube"]})).status_code == 200
        wide = {"platforms": ["youtube"], "youtube": "video"}
        assert (await web.post(url, json=wide)).status_code == 200
        assert (await web.post(url, json=wide)).status_code == 409


async def test_a_shape_that_was_never_made_is_refused(world: _World) -> None:
    await world.connect()
    content = await world.content(body={"aspects": ["9:16"], "youtube": "both"})
    async with world.web() as web:
        url = f"/v1/contents/{content}/publish"
        asked = await web.post(url, json={"platforms": ["youtube"], "youtube": "both"})
        assert "Dựng lại" in asked.json()["detail"]


async def test_auto_posting_follows_the_shape_chosen_at_approval(world: _World) -> None:
    await world.connect()
    later = (clock.now() + timedelta(hours=3)).isoformat()
    body = {"autopost": "approved", "aspects": ["9:16", "16:9"], "youtube": "both"}
    await world.content(body=body, planned_at=later)
    await world.publisher.auto()
    made = {(r["platform"], r["aspect"]) for r in await world.rows()}
    assert made == {("youtube", "9:16"), ("youtube", "16:9"), ("facebook", "9:16"),
                    ("tiktok", "9:16")}  # fmt: skip
