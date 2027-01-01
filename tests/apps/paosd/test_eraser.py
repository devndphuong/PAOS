"""Xóa là mất thật cả trên đĩa, trừ thứ đã gắn mạng xã hội; theo dõi việc; thông báo (ADR-0076)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from apps.paosd.notifier import Notifier
from apps.paosd.records import CONTENTS, MESSAGES, PUBLICATIONS, Records
from apps.paosd.tracking import stage
from kernel import clock, scope
from tests.apps.paosd import test_publisher as posting
from tests.apps.paosd.test_ai_manager import _ASK, _decide, _planned, _poll, _states, _World

safe = posting.safe


@pytest.fixture
async def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr(scope, "fallback", None)
    made = _World(tmp_path)
    await made.start()
    yield made
    await made.daemon.stop()


async def _dump(daemon: Any) -> str:
    """Mọi chữ đang nằm trong CSDL, để tìm xem còn sót gì của thứ đã xóa."""

    async def _select(conn: Any) -> str:
        names = await conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        out = []
        for (table,) in await names.fetchall():
            rows = await conn.execute(f"SELECT * FROM {table}")  # noqa: S608 — tên bảng từ CSDL
            out += [f"{table}: {tuple(r)}" for r in await rows.fetchall()]
        return "\n".join(out)

    return str(await daemon.store.read(_select))


async def _finished(world: _World, web: Any) -> list[dict[str, Any]]:
    await _decide(web, await _planned(web, _ASK))
    found: list[dict[str, Any]] = await _poll(
        lambda: web.get("/v1/contents"), lambda c: _states(c) == ["READY"] * 3
    )
    return found


# --- xóa -------------------------------------------------------------------------------------


async def test_erasing_an_assignment_leaves_nothing_behind(world: _World) -> None:
    async with world.web() as web:
        await _finished(world, web)
        await world.daemon.app.state.notifier.beat()
        [work] = (await web.get("/v1/manager")).json()
        files = [a["path"] for a in (await web.get("/v1/artifacts")).json()]
        assert files
        assert (await web.delete(f"/v1/manager/{work['message_id']}")).json() == {
            "deleted": 3, "kept": [],
        }  # fmt: skip
        for url in ("manager", "contents", "campaigns", "processes", "artifacts", "trash"):
            assert (await web.get(f"/v1/{url}")).json() == [], url
    assert not [f for f in files if (world.root / f).exists()]
    left = [x for x in (await _dump(world.daemon)).splitlines() if "phin" in x.lower()]
    assert left == []


async def test_erasing_while_it_is_still_building_stops_it_first(world: _World) -> None:
    world.studio.gate.clear()
    async with world.web() as web:
        await _decide(web, await _planned(web, _ASK))
        await _poll(lambda: web.get("/v1/contents"), lambda c: "PRODUCING" in _states(c))
        [work] = (await web.get("/v1/manager")).json()
        assert (await web.delete(f"/v1/manager/{work['message_id']}")).is_success
        world.studio.gate.set()
        await world.manager.beat()
        assert (await web.get("/v1/processes")).json() == []
        assert (await web.get("/v1/contents")).json() == []


async def test_what_is_linked_to_a_social_page_is_kept(world: _World) -> None:
    async with world.web() as web:
        done = await _finished(world, web)
        first = done[0]
        with scope.use(scope.DEFAULT):
            records = Records(world.daemon.store)
            from apps.paosd.records import ACCOUNTS  # noqa: PLC0415

            account = await records.add(
                ACCOUNTS, platform="tiktok", handle="t", external_id="1", state="CONNECTED"
            )
            post = await records.add(
                PUBLICATIONS, content_id=first["content_id"],
                variant_id=first["variants"][0]["variant_id"], account_id=account["account_id"],
                platform="tiktok", path="x", sha256="x", state="PUBLISHED",
                publish_at=clock.now().isoformat(), next_at=clock.now().isoformat(),
            )  # fmt: skip
        pid = first["pid"]
        for url in (
            f"contents/{first['content_id']}", f"processes/{pid}",
            f"publications/{post['publication_id']}",
        ):  # fmt: skip
            refused = await web.delete(f"/v1/{url}")
            assert refused.status_code == 409, url
            assert "TikTok" in refused.json()["detail"]
        [campaign] = (await web.get("/v1/campaigns")).json()
        kept = (await web.delete(f"/v1/campaigns/{campaign['campaign_id']}")).json()
        assert kept["deleted"] == 2
        assert len(kept["kept"]) == 1
        assert [c["content_id"] for c in (await web.get("/v1/contents")).json()] == [
            first["content_id"]
        ]
        with scope.use(scope.DEFAULT):  # bài chưa từng lên thì xóa được
            await records.change(PUBLICATIONS, post["publication_id"], state="FAILED")
        assert (await web.delete(f"/v1/publications/{post['publication_id']}")).is_success
        assert (await web.delete(f"/v1/contents/{first['content_id']}")).is_success


async def test_a_channel_is_erased_only_by_its_exact_name(world: _World) -> None:
    async with world.web() as web:
        org = (await web.post("/v1/organizations", json={"name": "Khách"})).json()["org_id"]
        url = f"/v1/organizations/{org}/brands"
        brand = (await web.post(url, json={"name": "Trà Sen"})).json()["brand_id"]
        async with world.web(brand) as other:
            await other.put("/v1/media/tra.png", content=b"x")
            assert (await other.get("/v1/media")).json()

        async def erase(path: str, name: str) -> Any:
            return await web.request("DELETE", f"/v1/{path}", json={"name": name})

        assert (await erase(f"brands/{brand}", "tra sen")).status_code == 409
        assert (await erase(f"brands/{scope.DEFAULT_BRAND}", "Mặc định")).status_code == 409
        assert (await erase("brands/khong-co", "x")).status_code == 404
        assert (await erase(f"brands/{brand}", "Trà Sen")).is_success
        assert not (world.root / "brands" / brand).exists()
        assert brand not in (await web.get("/v1/directory")).text
        assert (await erase(f"organizations/{org}", "Khách")).is_success
        assert org not in (await web.get("/v1/directory")).text
    assert "Trà Sen" not in await _dump(world.daemon)


async def test_a_schedule_is_erased_with_its_history(world: _World) -> None:
    async with world.web() as web:
        body = {
            "name": "l", "intent": "summarize", "spec": {"text": "x"}, "cron": "0 8 * * *",
            "workflow_ref": "agent:summarize.agent@1",
        }  # fmt: skip
        made = (await web.post("/v1/schedules", json=body)).json()["schedule_id"]
        assert (await web.delete(f"/v1/schedules/{made}")).is_success
        assert (await web.get("/v1/schedules")).json() == []


async def test_a_project_goes_together_with_the_videos_it_made(world: _World) -> None:
    async with world.web() as web:
        for key in ("du-an-1", "du-an-2"):
            await web.put(f"/v1/toons/{key}", json={"id": key, "title": key})
            with scope.use(scope.DEFAULT):
                made = await world.daemon.manager.create(
                    intent="t", spec={"toon": {"project": {"id": key}}}, name=key,
                    workflow_ref="agent:khong.co@1",
                )  # fmt: skip
                await world.daemon.runner.cancel(made.process_id)
        assert (await web.delete("/v1/toons/du-an-1")).json() == {"ok": True, "kept": []}
        assert [p["name"] for p in (await web.get("/v1/processes")).json()] == ["du-an-2"]


# --- theo dõi việc ---------------------------------------------------------------------------


async def test_an_assignment_says_where_it_is_and_can_stop_and_go_on(world: _World) -> None:
    async with world.web() as web:

        async def work() -> dict[str, Any]:
            return dict((await web.get("/v1/manager")).json()[0])

        ask = await _planned(web, _ASK)
        now = await work()
        assert now["stage"]["text"] == "chờ bạn duyệt kế hoạch"
        assert [s["state"] for s in now["stage"]["steps"]][:3] == ["done", "done", "now"]
        url = f"/v1/manager/work/{now['message_id']}"
        assert "Pha phin" in (await web.get(url)).json()["plan"]

        world.studio.gate.clear()
        await _decide(web, ask)
        await _poll(lambda: web.get("/v1/contents"), lambda c: "PRODUCING" in _states(c))
        assert "đang dựng video 1/3" in (await work())["stage"]["text"]
        stopped = (await web.post(f"{url}/stop")).json()
        assert stopped["stage"]["text"] == "tạm dừng, đã dựng 0/3"
        assert stopped["stage"]["can"]["resume"]
        world.studio.gate.set()
        await world.manager.beat()
        assert _states((await web.get("/v1/contents")).json()) == ["PLANNED"] * 3
        assert (await web.post(f"{url}/stop")).status_code == 409

        assert (await web.post(f"{url}/resume")).is_success
        await _poll(lambda: web.get("/v1/contents"), lambda c: _states(c) == ["READY"] * 3)
        end = (await web.get(url)).json()
        assert end["stage"]["text"] == "chờ bạn xem 3 video"
        assert [v["pid"] is not None for v in end["videos"]] == [True] * 3
        assert end["log"][0]["state"]


async def test_stopping_before_the_plan_is_approved(world: _World) -> None:
    async with world.web() as web:
        await _planned(web, _ASK)
        [now] = (await web.get("/v1/manager")).json()
        done = (await web.post(f"/v1/manager/work/{now['message_id']}/stop")).json()
        assert done["stage"]["text"] == "đã dừng"
        assert done["stage"]["can"] == {"stop": False, "resume": False, "replace": True}
        assert (await web.get("/v1/approvals")).json() == []


_MESSAGE = {"process_id": "proc_1", "kind": "campaign"}
_LIVE = {"state": "ACTIVE"}


@pytest.mark.parametrize(
    ("states", "text"),
    [
        (["PUBLISHED", "CANCELLED"], "xong, đã đăng"),
        (["NEEDS_ATTENTION", "READY"], "1 video cần bạn xử lý"),
        (["APPROVED", "PUBLISHED"], "đã duyệt, chờ đăng"),
        (["CANCELLED"], "không còn video nào"),
    ],
)
def test_words_for_each_situation(states: list[str], text: str) -> None:
    job = {"state": "SUCCEEDED", "progress": 100, "error": ""}
    videos = [{"state": s, "progress": 0} for s in states]
    assert stage(_MESSAGE, job, _LIVE, videos)["text"] == text


def test_a_failed_or_missing_job_is_told_plainly() -> None:
    failed = {"state": "FAILED", "progress": 0, "error": "hết bộ nhớ"}
    assert stage(_MESSAGE, failed, None, [])["text"] == "không làm được"
    denied = {**failed, "error": "Bạn đã từ chối: không hợp"}
    assert stage(_MESSAGE, denied, None, [])["text"] == "bạn đã từ chối"
    assert stage(_MESSAGE, None, None, [])["text"] == "việc này đã bị xóa"


# --- thông báo -------------------------------------------------------------------------------


async def _notes(web: Any) -> list[dict[str, Any]]:
    return list((await web.get("/v1/notifications")).json()["items"])


async def test_notifications_follow_the_work_and_never_repeat(world: _World) -> None:
    bell: Notifier = world.daemon.app.state.notifier
    await bell.beat()
    async with world.web() as web:
        ask = await _planned(web, _ASK)
        await bell.beat()
        await bell.beat()
        [note] = await _notes(web)
        assert note["title"] == "Chờ bạn duyệt"
        work = (await web.get("/v1/manager")).json()[0]["message_id"]
        assert note["link"] == f"manager/{work}"
        await web.post(f"/v1/notifications/{note['notification_id']}/read")
        assert (await web.get("/v1/notifications")).json()["unread"] == 0

        world.studio.fail = 2
        await _decide(web, ask)
        await _poll(
            lambda: web.get("/v1/contents"),
            lambda c: len(c) == 3 and not {"PLANNED", "PRODUCING"} & set(_states(c)),
        )
        await bell.beat()
        fresh = [n for n in await _notes(web) if not n["read_at"]]
        assert sorted(n["kind"] for n in fresh) == ["ask", "ask", "problem"]
        assert any("ffmpeg hỏng" in n["body"] for n in fresh)

        assert (await web.delete("/v1/notifications")).json()["deleted"] == 4
        await bell.beat()
        assert await _notes(web) == []  # đã xóa thì không báo lại


async def test_notifications_remove_themselves(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    bell: Notifier = world.daemon.app.state.notifier
    await bell.beat()
    async with world.web() as web:
        await _planned(web, _ASK)
        await bell.beat()
        start = clock.now()
        for days, later, left in ((0, 60, 1), (3, 2, 1), (3, 4, 0)):
            assert (await web.put("/v1/notifications/keep", json={"days": days})).is_success
            monkeypatch.setattr(clock, "now", lambda d=later: start + timedelta(days=d))
            await bell.beat()
            assert len(await _notes(web)) == left, (days, later)
            monkeypatch.setattr(clock, "now", lambda: start)
        assert (await web.put("/v1/notifications/keep", json={"days": 2})).status_code == 422


async def test_own_channels_share_one_bell_but_clients_stay_apart(world: _World) -> None:
    bell: Notifier = world.daemon.app.state.notifier
    await bell.beat()
    async with world.web() as web:
        own = (await web.get("/v1/directory")).json()["organizations"][0]["org_id"]
        mine = (await web.post(f"/v1/organizations/{own}/brands", json={"name": "K2"})).json()
        org = (await web.post("/v1/organizations", json={"name": "Khách"})).json()["org_id"]
        client = (await web.post(f"/v1/organizations/{org}/brands", json={"name": "KH"})).json()
        for brand in (mine["brand_id"], client["brand_id"]):
            with scope.use(await world.daemon.runner._directory.scope_of(brand)):
                made = await Records(world.daemon.store).add(
                    MESSAGES, request=brand, kind="campaign", reply="", process_id=None
                )
                assert made
                process = await world.daemon.manager.create(
                    intent="t", spec={}, name=brand, workflow_ref="agent:khong.co@1"
                )
            await world.daemon.runner.enqueue_existing(process.process_id)
        await _ended(world)
        await bell.beat()
        assert [n["body"].split(":")[0] for n in await _notes(web)] == [mine["brand_id"]]
        async with world.web(client["brand_id"]) as theirs:
            assert [n["brand_id"] for n in await _notes(theirs)] == [client["brand_id"]]


async def _ended(world: _World) -> None:
    async def _update(conn: Any) -> None:
        await conn.execute(
            "UPDATE processes SET state = 'FAILED', ended_at = ?", (clock.now().isoformat(),)
        )

    await world.daemon.store.write(_update)


async def test_old_trash_can_be_emptied(world: _World) -> None:
    from apps.paosd.trash import Trash  # noqa: PLC0415

    path = world.root / "cu.txt"
    path.write_text("x", encoding="utf-8")
    with scope.use(scope.DEFAULT):
        await Trash(world.daemon.store, world.root).put("media", "cũ", [path])
    async with world.web() as web:
        assert len((await web.get("/v1/trash")).json()) == 1
        assert (await web.delete("/v1/trash")).json() == {"deleted": 1}
        assert (await web.get("/v1/trash")).json() == []
    assert not list((world.root / "trash").glob("*/*"))
    assert CONTENTS.name == "contents"


async def test_a_learned_fact_can_be_erased(world: _World) -> None:
    from apps.paosd.knowledge_store import KnowledgeStore  # noqa: PLC0415

    with scope.use(scope.DEFAULT):
        store = KnowledgeStore(world.daemon.store, world.daemon.events)
        node = await store.create_or_reinforce_node(type="topic", label="sai")
    async with world.web() as web:
        url = f"/v1/knowledge/nodes/{node.node_id}"
        assert (await web.delete(url)).is_success
        assert (await web.delete(url)).status_code == 404
