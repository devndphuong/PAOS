"""Cổng CI: dữ liệu của thương hiệu này không bao giờ lộ sang thương hiệu khác (ADR-0067)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.routing import APIRoute

from apps.paosd.records import (
    ACCOUNTS,
    CAMPAIGNS,
    CONTENTS,
    PROJECTS,
    PUBLICATIONS,
    VARIANTS,
    RecordMissing,
    RecordRefused,
    Records,
)
from apps.paosd.scheduler import Scheduler
from apps.paosd.trash import Trash
from apps.paosd.wiring import Daemon, build_daemon
from kernel import clock, scope
from kernel.errors import PaosError
from kernel.scope import Scope

_NONE = Path("Z:/khong-ton-tai.yaml")
_MARK = "bimatcuaA"
_JOB = {
    "name": _MARK,
    "intent": "summarize",
    "spec": {"text": _MARK, "tone": _MARK},
    "workflow_ref": "agent:summarize.agent@1",
}

# Đường API của cả hệ thống, không mang dữ liệu khách. Thêm đường mới thì phải quyết định: hoặc nó
# nằm trong kiểm thử bên dưới (SCOPED), hoặc ghi vào đây kèm lý do.
SYSTEM = {
    "/v1/approvals/{approval_id}": "kiểm riêng ở test_control",
    "/v1/autostart": "cài đặt máy",
    "/v1/backups": "sao lưu cả hệ thống",
    "/v1/brands/{brand_id}": "quản trị",
    "/v1/channels": "tổng quan các kênh của chủ sở hữu; không gồm khách hàng (test_ai_manager)",
    "/v1/checkup": "sức khỏe máy",
    "/v1/config": "cài đặt máy",
    "/v1/directory": "quản trị: tên các thương hiệu",
    "/v1/events/dead-letters": "chẩn đoán",
    "/v1/events/replay": "chẩn đoán",
    "/v1/formats": "thư viện định dạng dùng chung",
    "/v1/health": "sức khỏe máy",
    "/v1/lessons/{lesson_id}": "kiểm riêng ở test_lesson_routes",
    "/v1/memory/import": "ghi vào thương hiệu hiện tại",
    "/v1/open-folder": "mở thư mục trên máy",
    "/v1/organizations": "quản trị",
    "/v1/organizations/{org_id}": "quản trị",
    "/v1/organizations/{org_id}/brands": "quản trị",
    "/v1/plugins": "cài đặt máy",
    "/v1/plugins/inspect": "cài đặt máy",
    "/v1/plugins/{plugin_id}": "cài đặt máy",
    "/v1/plugins/{plugin_id}/disable": "cài đặt máy",
    "/v1/plugins/{plugin_id}/enable": "cài đặt máy",
    "/v1/policies": "cài đặt máy",
    "/v1/registry": "cài đặt máy",
    "/v1/reports/monthly": "tổng chi phí của chủ máy",
    "/v1/restart": "cài đặt máy",
    "/v1/samples/{name}": "video mẫu kèm mã nguồn",
    "/v1/shutdown-all": "cài đặt máy",
    "/v1/social/{platform}/app": "mã ứng dụng của chủ hệ thống, dùng chung cho mọi kênh",
    "/v1/social/youtube/file": "mã ứng dụng của chủ hệ thống, dùng chung cho mọi kênh",
    "/v1/social/{platform}/connect": "kiểm riêng ở test_publisher",
    "/v1/social/facebook/pages": "nối vào kênh hiện tại; kiểm ở test_publisher",
    "/oauth/{platform}/callback/": "gắn với kênh đã bấm nối; kiểm ở test_publisher",
    "/v1/voices": "giọng dùng chung",
    "/v1/voices/{index}/sample": "giọng dùng chung",
    "/v1/workspace/export": "xuất cả hệ thống",
    "/v1/workspace/import": "nhập cả hệ thống",
}
_SHARED_PREFIXES = ("/v1/chatgpt", "/v1/toon/")  # engine dùng chung; hồ sơ nhân vật kiểm bên dưới


@pytest.fixture(autouse=True)
def _no_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scope, "fallback", None)  # như khi chạy thật


@pytest.fixture
async def daemon(tmp_path: Path) -> AsyncIterator[Daemon]:
    made = await build_daemon(
        tmp_path / ".paos" / "state.db", tmp_path, energy_policy_path=_NONE, time_policy_path=_NONE
    )
    yield made
    await made.stop()


def _web(daemon: Daemon, brand: str = "") -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=daemon.app),
        base_url="http://127.0.0.1",
        headers={"x-paos-brand": brand} if brand else {},
    )


async def _brand(daemon: Daemon, name: str) -> str:
    async with _web(daemon) as web:
        org = (await web.post("/v1/organizations", json={"name": f"Khách {name}"})).json()["org_id"]
        made = await web.post(f"/v1/organizations/{org}/brands", json={"name": name})
        return str(made.json()["brand_id"])


async def _done(web: httpx.AsyncClient, pid: int) -> dict[str, Any]:
    for _ in range(300):
        body: dict[str, Any] = (await web.get(f"/v1/processes/{pid}")).json()
        if body.get("state") in ("SUCCEEDED", "FAILED"):
            return body
        await asyncio.sleep(0.02)
    raise AssertionError(body)


async def _fill(daemon: Daemon, web: httpx.AsyncClient, brand: str) -> dict[str, str]:
    """Tạo mỗi thứ một cái trong thương hiệu A. Trả mã của chúng để B thử với tay lấy."""
    await daemon.app.state.notifier.beat()  # lần đầu chỉ ghi mốc bắt đầu
    pid = (await web.post("/v1/jobs", json=_JOB)).json()["pid"]
    process = await _done(web, pid)
    await daemon.app.state.notifier.beat()
    note = (await web.get("/v1/notifications")).json()["items"][0]["notification_id"]
    artifact = (await web.get("/v1/artifacts")).json()[0]["artifact_id"]
    await web.put(f"/v1/media/{_MARK}.png", content=b"x")
    await web.put(f"/v1/flows/{_MARK}", json={"graph": {"a": 1}})
    toon = {"id": f"{_MARK.lower()}1", "title": _MARK}
    for kind in ("toons", "reviews"):
        assert (await web.put(f"/v1/{kind}/{toon['id']}", json=toon)).status_code == 200
    story = {"id": toon["id"], "series": _MARK}
    assert (await web.put(f"/v1/stories/{toon['id']}", json=story)).status_code == 200
    cast = {"id": toon["id"], "name": _MARK, "gender": "male", "age": "adult"}
    assert (await web.put(f"/v1/toon/cast/{toon['id']}", json=cast)).status_code == 200
    run_at = (clock.now() + timedelta(hours=1)).isoformat()
    schedule = (await web.post("/v1/schedules", json={**_JOB, "run_at": run_at})).json()
    message = (await web.post("/v1/manager", json={"request": _MARK})).json()["message_id"]
    project = (await web.post("/v1/projects", json={"name": _MARK})).json()["project_id"]
    campaign = (
        await web.post("/v1/campaigns", json={"project_id": project, "name": _MARK})
    ).json()["campaign_id"]
    with scope.use(await daemon.runner._directory.scope_of(brand)):
        content = await Records(daemon.store).add(CONTENTS, campaign_id=campaign, title=_MARK)
        made_variant = await Records(daemon.store).add(
            VARIANTS, content_id=content["content_id"], platform="tiktok", title=_MARK,
            caption=_MARK, hashtags=[], aspect="9:16",
        )  # fmt: skip
        root = daemon.app.state.workspace
        (root / "rac.txt").write_text("x", encoding="utf-8")
        trash = (await Trash(daemon.store, root).put("media", _MARK, [root / "rac.txt"]))["id"]
        account = await Records(daemon.store).add(
            ACCOUNTS, platform="tiktok", handle=_MARK, external_id=f"tt-{brand}", state="CONNECTED"
        )
        post = await Records(daemon.store).add(
            PUBLICATIONS, content_id=content["content_id"], variant_id=made_variant["variant_id"],
            account_id=account["account_id"], platform="tiktok", path=_MARK, sha256="x",
            publish_at="2099-01-01T00:00:00+00:00", next_at="2099-01-01T00:00:00+00:00",
        )  # fmt: skip
        from apps.paosd.knowledge_store import KnowledgeStore  # noqa: PLC0415

        node = await KnowledgeStore(daemon.store, daemon.events).create_or_reinforce_node(
            type="topic", label=_MARK
        )
    memory = (await web.get("/v1/memory", params={"tier": "L3"})).json()[0]
    assert memory["content"] == _MARK
    return {
        "pid": str(pid),
        "process_id": process["process_id"],
        "artifact_id": artifact,
        "name": _MARK,
        "project_id": toon["id"],
        "character_id": toon["id"],
        "schedule_id": schedule["schedule_id"],
        "item_id": trash,
        "message_id": message,
        "notification_id": note,
        "campaign_id": campaign,
        "content_id": content["content_id"],
        "variant_id": made_variant["variant_id"],
        "account_id": account["account_id"],
        "publication_id": post["publication_id"],
        "video_id": "own-" + "0" * 24,
        "action": "cancel",
        "node_id": node.node_id,
        "memory_id": memory["memory_id"],
    }


_PARAMS = {
    "/v1/memory": {"tier": "L3"},
    "/v1/knowledge/search": {"topic": _MARK},
    "/v1/media/{name}": {},
}
_BODIES: dict[str, Any] = {
    "/v1/contents/{content_id}/publish": {"platforms": ["tiktok"]},
    "/v1/contents/{content_id}/release": {"targets": []},
    "/v1/processes/{pid}": {"name": "đổi"},
    "/v1/artifacts/{artifact_id}/edited": {"text": "đổi"},
    "/v1/contents/{content_id}": {"title": "đổi"},
    "/v1/contents/{content_id}/decide": {"action": "drop"},
    "/v1/contents/{content_id}/edit": {"hook": "x"},
    "/v1/variants/{variant_id}": {"title": "x", "caption": "x"},
    "/v1/campaigns/{campaign_id}/state": {"state": "PAUSED"},
}


async def test_no_route_leaks_or_touches_another_brand(daemon: Daemon) -> None:
    a, b = await _brand(daemon, "A"), await _brand(daemon, "B")
    async with _web(daemon, a) as mine, _web(daemon, b) as other, _web(daemon) as default:
        made = await _fill(daemon, mine, a)
        checked = 0
        for web in (other, default):
            for route in daemon.app.routes:
                path = getattr(route, "path", "")
                if not isinstance(route, APIRoute) or path in SYSTEM:
                    continue
                if path.startswith(_SHARED_PREFIXES) and "/cast" not in path:
                    continue
                values = dict(made)
                if "/flows/" in path or "/media/" in path:
                    values["name"] = _MARK + (".png" if "/media/" in path else "")
                if "/work/" in path:
                    values["action"] = "stop"
                url = path.format(**values)
                for method in route.methods - {"HEAD"}:
                    if method in ("PUT", "POST") and "{" not in path:
                        continue  # tạo mới trong thương hiệu của chính mình
                    if method == "PUT":
                        continue  # ghi vào kho riêng, kiểm "không đụng" ở cuối
                    resp = await web.request(
                        method, url, params=_PARAMS.get(path), json=_BODIES.get(path)
                    )
                    echo = f"'{values['name']}'"  # "không có file 'x'": nhắc lại tên người hỏi gõ
                    assert _MARK not in resp.text.replace(echo, ""), (method, path)
                    if "{" in path and "/toon" not in path and "/reviews" not in path:
                        if method == "DELETE" and "/stories" in path:
                            continue  # xóa thứ không có: 200, không làm gì
                        assert resp.status_code in (404, 400), (method, path, resp.text)
                    checked += 1
        assert checked > 60

        # Sau tất cả những lần thử trên, dữ liệu của A còn nguyên.
        assert (await mine.get(f"/v1/processes/{made['pid']}")).json()["name"] == _MARK
        for url in ("media", "flows", "toons", "stories", "reviews", "toon/cast", "schedules"):
            assert _MARK in (await mine.get(f"/v1/{url}")).text, url
        assert (await mine.get("/v1/contents")).json()[0]["title"] == _MARK
        assert (await mine.get("/v1/contents")).json()[0]["state"] == "PLANNED"
        assert (await mine.get("/v1/campaigns")).json()[0]["state"] == "ACTIVE"
        assert (await mine.get("/v1/publications")).json()[0]["state"] == "WAITING"
        assert (await mine.get("/v1/social")).json()["accounts"][0]["handle"] == _MARK
        assert (await mine.get("/v1/schedules")).json()[0]["state"] == "ACTIVE"


async def test_same_names_do_not_collide(daemon: Daemon, tmp_path: Path) -> None:
    a, b = await _brand(daemon, "A"), await _brand(daemon, "B")
    for brand, data in ((a, b"cua A"), (b, b"cua B"), ("", b"mac dinh")):
        async with _web(daemon, brand) as web:
            assert (await web.put("/v1/media/logo.png", content=data)).json()["name"] == "logo.png"
    for brand, data in ((a, b"cua A"), (b, b"cua B"), ("", b"mac dinh")):
        async with _web(daemon, brand) as web:
            assert (await web.get("/v1/media/logo.png/raw")).content == data
    assert (tmp_path / "media" / "logo.png").read_bytes() == b"mac dinh"


async def test_preferences_and_cache_do_not_cross(daemon: Daemon) -> None:
    a, b = await _brand(daemon, "A"), await _brand(daemon, "B")
    async with _web(daemon, a) as mine, _web(daemon, b) as other:
        for web, tone in ((mine, "vui"), (other, "trang trọng")):
            body = {**_JOB, "spec": {"text": "cùng một câu", "tone": tone}}
            await _done(web, (await web.post("/v1/jobs", json=body)).json()["pid"])
        tones = [
            [m["content"] for m in (await w.get("/v1/memory", params={"tier": "L3"})).json()]
            for w in (mine, other)
        ]
    assert tones == [["vui"], ["trang trọng"]]
    from apps.paosd.cache_store import CacheStore  # noqa: PLC0415

    keys = {CacheStore.compute_key(x, "c", 1, {"p": 1}, ["p"], "local") for x in (a, b)}
    assert len(keys) == 2


async def test_scheduled_job_runs_in_the_brand_that_booked_it(
    daemon: Daemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = await _brand(daemon, "A")
    now = clock.now()
    async with _web(daemon, a) as mine, _web(daemon) as default:
        run_at = (now + timedelta(minutes=5)).isoformat()
        await mine.post("/v1/schedules", json={**_JOB, "run_at": run_at})
        monkeypatch.setattr(clock, "now", lambda: now + timedelta(minutes=6))
        scheduler = daemon.app.state.housekeeping.args[0]
        assert isinstance(scheduler, Scheduler)
        assert await scheduler.tick() == 1
        assert len((await mine.get("/v1/processes")).json()) == 1
        assert (await default.get("/v1/processes")).json() == []


async def test_database_refuses_rows_without_or_across_brands(daemon: Daemon) -> None:
    a, b = await _brand(daemon, "A"), await _brand(daemon, "B")
    directory, records = daemon.runner._directory, Records(daemon.store)
    with scope.use(await directory.scope_of(a)):
        project = await records.add(PROJECTS, name="của A")
        process = await daemon.manager.create(intent="x", spec={}, name="a", workflow_ref="agent:k")
    with scope.use(await directory.scope_of(b)):
        with pytest.raises(RecordMissing):
            await records.get(PROJECTS, project["project_id"])
        with pytest.raises(RecordRefused):  # khóa ngoại ghép
            await records.add(CAMPAIGNS, project_id=project["project_id"], name="lấy trộm")
        with pytest.raises(RecordRefused):
            await records.find(PROJECTS, brand_id=a)

    async def _run(sql: str, *params: Any) -> None:
        await daemon.store.write(lambda conn: conn.execute(sql, params))

    insert = "INSERT INTO artifacts(artifact_id, process_id, path, brand_id) VALUES (?, ?, 'x', ?)"
    for brand in (None, b, "brand_khong_co"):
        with pytest.raises(sqlite3.IntegrityError):
            await _run(insert, f"art_{brand}", process.process_id, brand)
    with pytest.raises(sqlite3.IntegrityError):
        await _run("UPDATE processes SET brand_id = ? WHERE process_id = ?", b, process.process_id)


async def test_forgetting_the_scope_is_an_error_not_a_guess(daemon: Daemon) -> None:
    with pytest.raises(PaosError, match="ngoài phạm vi"):
        await daemon.manager.list()
    with pytest.raises(PaosError, match="ngoài phạm vi"):
        await daemon.manager.create(intent="x", spec={}, name="a", workflow_ref="agent:k")


async def test_roles_limit_what_a_member_can_do(daemon: Daemon) -> None:
    records = Records(daemon.store)
    base = (scope.DEFAULT_ORG, scope.DEFAULT_BRAND)
    with scope.use(Scope(*base, role="viewer")):
        assert await records.find(PROJECTS) == []
        with pytest.raises(PaosError, match="không được phép"):
            await records.add(PROJECTS, name="x")
        with pytest.raises(PaosError, match="không được phép"):
            await daemon.manager.create(intent="x", spec={}, name="a", workflow_ref="agent:k")
    with scope.use(Scope(*base, role="manager")):
        await records.add(PROJECTS, name="x")
        with pytest.raises(PaosError, match="không được phép"):
            await daemon.runner._directory.add_org("x", "client")
    with scope.use(Scope(*base, role="la")), pytest.raises(PaosError):
        await records.find(PROJECTS)


async def test_archived_brand_is_closed_but_kept(daemon: Daemon) -> None:
    a = await _brand(daemon, "A")
    async with _web(daemon) as web:
        archived = {"state": "ARCHIVED"}
        assert (await web.patch(f"/v1/brands/{a}", json=archived)).status_code == 200
        assert (await web.patch("/v1/brands/brand_default", json=archived)).status_code == 400
    async with _web(daemon, a) as closed:
        resp = await closed.get("/v1/processes")
        assert (resp.status_code, resp.json()["code"]) == (409, "BRAND_MISSING")
    async with _web(daemon) as web:
        await web.patch(f"/v1/brands/{a}", json={"state": "ACTIVE"})
    async with _web(daemon, a) as again:
        assert (await again.get("/v1/processes")).status_code == 200


async def test_outside_ai_needs_the_brand_to_allow_it(daemon: Daemon) -> None:
    a, router = await _brand(daemon, "A"), daemon.runner.router
    directory = daemon.runner._directory
    with scope.use(scope.DEFAULT):
        assert await router._consented("text.assist")
    with scope.use(await directory.scope_of(a)):
        assert not await router._consented("text.assist")
    async with _web(daemon) as web:
        await web.patch(f"/v1/brands/{a}", json={"cloud_ai": True})
    with scope.use(await directory.scope_of(a)):
        assert await router._consented("text.assist")
        assert not await router._consented("text.generate")


async def test_backup_and_export_include_every_brand(daemon: Daemon, tmp_path: Path) -> None:
    a = await _brand(daemon, "A")
    async with _web(daemon, a) as mine:
        await _fill(daemon, mine, a)
        import zipfile  # noqa: PLC0415

        made = (await mine.post("/v1/backups")).json()
        with zipfile.ZipFile(Path(made["path"]) / "projects.zip") as packed:
            assert f"brands/{a}/toons/bimatcuaa1.json" in packed.namelist()
        out = tmp_path / (await mine.post("/v1/workspace/export")).json()["path"]
    memory = json.loads((out / "memory.json").read_text(encoding="utf-8"))
    assert {m["brand_id"] for m in memory} == {a}
    assert (out / "user" / "brands" / a / "media" / f"{_MARK}.png").is_file()

    other = await build_daemon(tmp_path / "moi" / ".paos" / "state.db", tmp_path / "moi")
    async with _web(other) as web:
        assert (await web.post("/v1/workspace/import", json={"source": str(out)})).is_success
        assert _MARK not in (await web.get("/v1/memory", params={"tier": "L3"})).text
    async with _web(other, a) as web:
        assert _MARK in (await web.get("/v1/memory", params={"tier": "L3"})).text
        assert _MARK in (await web.get("/v1/media")).text
    await other.stop()
