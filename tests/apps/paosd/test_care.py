"""Thùng rác, sao lưu, chặn trang lạ, chặn bản giả lập (ADR-0061); lịch chạy bền (ADR-0062)."""

from __future__ import annotations

import asyncio
import json
import shutil
import sqlite3
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from apps.paosd import backup as backup_module
from apps.paosd import config
from apps.paosd.backup import BackupError, BackupStore
from apps.paosd.housekeeping import care
from apps.paosd.process_admin import ProcessAdmin
from apps.paosd.scheduler import Scheduler
from apps.paosd.trash import Trash, TrashError
from apps.paosd.wiring import Daemon, build_daemon
from kernel import clock

_NONE = Path("Z:/khong-ton-tai.yaml")
_JOB = {
    "name": "Tóm tắt",
    "intent": "summarize",
    "spec": {"text": "xin chào"},
    "workflow_ref": "agent:summarize.agent@1",
}


async def _daemon(root: Path) -> Daemon:
    return await build_daemon(
        root / ".paos" / "state.db", root, energy_policy_path=_NONE, time_policy_path=_NONE
    )


@pytest.fixture
async def daemon(tmp_path: Path) -> AsyncIterator[Daemon]:
    made = await _daemon(tmp_path)
    yield made
    await made.stop()


@pytest.fixture
async def web(daemon: Daemon) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=daemon.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8787") as client:
        yield client


def _scheduler(daemon: Daemon) -> Scheduler:
    found = daemon.app.state.housekeeping.args[0]
    assert isinstance(found, Scheduler)
    return found


async def _rows(daemon: Daemon, sql: str) -> list[Any]:
    async def _select(conn: Any) -> list[Any]:
        return list(await (await conn.execute(sql)).fetchall())

    return await daemon.store.read(_select)


async def _finished(web: httpx.AsyncClient, pid: int) -> dict[str, Any]:
    for _ in range(300):
        body: dict[str, Any] = (await web.get(f"/v1/processes/{pid}")).json()
        if body["state"] in ("SUCCEEDED", "FAILED"):
            return body
        await asyncio.sleep(0.02)
    raise TimeoutError(body)


def _at(monkeypatch: pytest.MonkeyPatch, moment: datetime) -> None:
    monkeypatch.setattr(clock, "now", lambda: moment)


def _old_trash(daemon: Daemon) -> ProcessAdmin:
    """Thùng rác giữ 30 ngày, như trước ADR-0076: mục cũ vẫn phải khôi phục được."""
    root = daemon.app.state.workspace
    return ProcessAdmin(daemon.store, root, Trash(daemon.store, root))


# --- Thùng rác -------------------------------------------------------------


async def test_deleted_job_can_be_restored_and_leaves_an_audit_trail(
    web: httpx.AsyncClient, daemon: Daemon
) -> None:
    pid = (await web.post("/v1/jobs", json=_JOB)).json()["pid"]
    before = await _finished(web, pid)
    detail = (await web.get(f"/v1/processes/{pid}/detail")).json()
    tasks = await _rows(daemon, "SELECT * FROM process_transitions ORDER BY id")

    trash_id = (await _old_trash(daemon).delete(pid))["trash_id"]
    assert (await web.get(f"/v1/processes/{pid}")).status_code == 404
    assert not Path(detail["folder"]).exists()

    assert (await web.post(f"/v1/trash/{trash_id}/restore")).status_code == 200
    assert (await web.get(f"/v1/processes/{pid}")).json() == before
    assert (await web.get(f"/v1/processes/{pid}/detail")).json() == detail
    assert await _rows(daemon, "SELECT * FROM process_transitions ORDER BY id") == tasks
    assert (await web.get("/v1/trash")).json() == []
    actions = [r[0] for r in await _rows(daemon, "SELECT action FROM audit_log ORDER BY id")]
    assert actions == ["process.trash", "process.restore"]


async def test_deleted_files_go_to_trash_and_never_overwrite_on_restore(
    web: httpx.AsyncClient, daemon: Daemon, tmp_path: Path
) -> None:
    await web.put("/v1/media/a.png", content=b"cu")
    await Trash(daemon.store, tmp_path).put("media", "a.png", [tmp_path / "media" / "a.png"])
    await web.put("/v1/media/a.png", content=b"moi")
    [item] = (await web.get("/v1/trash")).json()
    assert (await web.post(f"/v1/trash/{item['id']}/restore")).status_code == 409
    assert (tmp_path / "media" / "a.png").read_bytes() == b"moi"
    assert (await web.post("/v1/trash/trash_x/restore")).status_code == 404


async def test_trash_puts_files_back_when_the_database_refuses(
    daemon: Daemon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "media" / "a.png"
    path.parent.mkdir()
    path.write_bytes(b"x")
    trash = Trash(daemon.store, tmp_path)

    async def _refuse(_work: Any) -> None:
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(trash, "_write", _refuse)
    with pytest.raises(sqlite3.OperationalError):
        await trash.put("media", "a.png", [path])
    assert path.read_bytes() == b"x"
    assert trash.list() == []


async def test_trash_purges_only_expired_days(daemon: Daemon, tmp_path: Path) -> None:
    trash = Trash(daemon.store, tmp_path)
    old = (clock.now().date() - timedelta(days=31)).isoformat()
    recent = (clock.now().date() - timedelta(days=5)).isoformat()
    for name in (old, recent, "ghi-chu-cua-toi"):
        (tmp_path / "trash" / name).mkdir(parents=True)
    assert await trash.purge_expired() == 1
    assert {p.name for p in (tmp_path / "trash").iterdir()} == {recent, "ghi-chu-cua-toi"}


# --- Sao lưu ---------------------------------------------------------------


async def test_backup_then_restore_brings_back_jobs_and_projects(tmp_path: Path) -> None:
    daemon = await _daemon(tmp_path)
    process = await daemon.manager.create(
        intent="x", spec={}, name="việc", workflow_ref="agent:k@1"
    )
    project = tmp_path / "toons" / "abc-123.json"
    project.parent.mkdir()
    project.write_text('{"title": "phim"}', encoding="utf-8")
    store = BackupStore(tmp_path / ".paos" / "state.db", tmp_path)
    assert store.due()
    made = store.create()  # paosd đang chạy
    assert not store.due()
    await daemon.stop()

    project.write_text('{"title": "hỏng"}', encoding="utf-8")
    (tmp_path / ".paos" / "state.db").write_bytes(b"khong phai co so du lieu")
    # luồng riêng: vòng sự kiện phải còn chạy để đóng nốt kết nối đọc của việc vừa bị cắt ngang
    aside = await asyncio.to_thread(store.restore, made["name"])

    assert json.loads(project.read_text(encoding="utf-8")) == {"title": "phim"}
    assert "hỏng" in (aside / "toons" / "abc-123.json").read_text(encoding="utf-8")
    daemon = await _daemon(tmp_path)
    assert await daemon.manager.get(process.process_id) is not None
    await daemon.stop()


def test_failed_restore_puts_current_data_back(tmp_path: Path) -> None:
    db = tmp_path / ".paos" / "state.db"
    db.parent.mkdir()
    sqlite3.connect(db).execute("CREATE TABLE t(x)").connection.close()
    store = BackupStore(db, tmp_path)
    name = store.create()["name"]
    (store.root / name / "projects.zip").write_bytes(b"hong")
    current = db.read_bytes()
    with pytest.raises(BackupError):
        store.restore(name)
    assert db.read_bytes() == current
    with pytest.raises(BackupError):
        store.restore("../..")


async def test_daily_care_keeps_a_limited_number_of_backups(
    daemon: Daemon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backup_module, "KEEP", 2)
    store = BackupStore(tmp_path / ".paos" / "state.db", tmp_path, tmp_path / "o-khac")
    start = clock.now()
    for day in range(4):
        _at(monkeypatch, start + timedelta(days=day))
        await care(store, Trash(daemon.store, tmp_path))
        await care(store, Trash(daemon.store, tmp_path))  # cùng ngày: không sao lưu lần nữa
    names = [b["name"] for b in store.list()]
    assert len(names) == 2
    assert names[0].startswith((start + timedelta(days=3)).strftime("%Y%m%d"))


# --- An toàn ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "headers", "status"),
    [
        ("GET", {"host": "evil.example"}, 403),  # DNS rebinding
        ("GET", {"host": "127.0.0.1.evil.example"}, 403),
        ("POST", {"origin": "https://evil.example"}, 403),
        ("POST", {"origin": "null"}, 403),
        ("POST", {"origin": "http://localhost:3000"}, 403),  # ứng dụng khác trên cùng máy
        ("POST", {"sec-fetch-site": "cross-site"}, 403),
        ("POST", {"origin": "http://127.0.0.1:8787", "sec-fetch-site": "same-origin"}, 200),
        ("POST", {}, 200),  # paosctl không gửi Origin
        ("GET", {"host": "localhost:8787"}, 200),
    ],
)
async def test_only_this_machine_may_give_orders(
    web: httpx.AsyncClient, method: str, headers: dict[str, str], status: int
) -> None:
    assert (await web.request(method, "/v1/backups", headers=headers)).status_code == status


async def test_real_run_fails_instead_of_returning_a_fake_product(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    daemon = await _daemon(tmp_path)
    router = daemon.runner.router
    monkeypatch.setattr(router, "_allow_stubs", False)
    manifests = [
        m
        for m in daemon.registry.providers_for("video.compose", 1)
        if m.provider_id.startswith("stub.")
    ]
    assert [c.reason for c in router._classify(manifests)] == ["STUB_DISABLED"]
    await daemon.stop()


async def test_heavy_work_of_one_kind_runs_one_at_a_time(daemon: Daemon) -> None:
    router = daemon.runner.router
    running = peak = 0

    async def _work() -> None:
        nonlocal running, peak
        async with router._hold_resources(["gpu:1"]):
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.01)
            running -= 1

    await asyncio.gather(*(_work() for _ in range(4)))
    assert peak == 1


# --- Lịch chạy -------------------------------------------------------------


async def test_one_off_schedule_creates_exactly_one_job(
    web: httpx.AsyncClient, daemon: Daemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = clock.now()
    body = {**_JOB, "run_at": (now + timedelta(hours=1)).isoformat()}
    assert (await web.post("/v1/schedules", json=body)).status_code == 200
    scheduler = _scheduler(daemon)
    assert await scheduler.tick() == 0
    _at(monkeypatch, now + timedelta(hours=1, minutes=1))
    assert await scheduler.tick() == 1
    assert await scheduler.tick() == 0
    [saved] = await scheduler.list()
    assert (saved["state"], saved["runs"][0]["state"]) == ("DONE", "STARTED")
    [process] = await daemon.manager.list()
    assert process.process_id == saved["runs"][0]["process_id"]


@pytest.mark.parametrize("job_was_created", [True, False])
async def test_crash_while_starting_a_run_neither_loses_nor_doubles_it(
    daemon: Daemon, monkeypatch: pytest.MonkeyPatch, job_was_created: bool
) -> None:
    now = clock.now()
    scheduler = _scheduler(daemon)
    await scheduler.add(**_JOB, run_at=now + timedelta(minutes=5))
    _at(monkeypatch, now + timedelta(minutes=6))
    target, name = (scheduler, "_finish") if job_was_created else (scheduler, "_start")

    async def _die(*_a: Any, **_k: Any) -> None:
        raise SystemExit

    with monkeypatch.context() as patch:
        patch.setattr(target, name, _die)
        with pytest.raises(SystemExit):
            await scheduler.tick()
    await scheduler.recover()
    await scheduler.recover()
    assert await scheduler.tick() == 0
    assert len(await daemon.manager.list()) == 1
    assert (await scheduler.list())[0]["runs"][0]["state"] == "STARTED"


async def test_repeating_schedule_catches_up_once_in_local_time(
    daemon: Daemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    _at(monkeypatch, datetime(2027, 1, 1, 0, 0, tzinfo=UTC))
    scheduler = _scheduler(daemon)
    made = await scheduler.add(**_JOB, cron="0 8 * * *", timezone="Asia/Tokyo")
    assert made.next_run_at == "2027-01-01T23:00:00+00:00"  # 8 giờ sáng ở Tokyo
    _at(monkeypatch, datetime(2027, 1, 4, 1, 0, tzinfo=UTC))  # máy tắt ba ngày
    assert await scheduler.tick() == 0  # mốc cũ quá hạn chạy bù
    [saved] = await scheduler.list()
    assert saved["runs"][0]["state"] == "MISSED"
    assert saved["next_run_at"] == "2027-01-04T23:00:00+00:00"
    _at(monkeypatch, datetime(2027, 1, 5, 3, 0, tzinfo=UTC))  # trễ 4 giờ, còn trong hạn
    assert await scheduler.tick() == 1


async def test_paused_and_cancelled_schedules_do_not_run(
    web: httpx.AsyncClient, daemon: Daemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = clock.now()
    body = {**_JOB, "cron": "*/5 * * * *"}
    first, second = [(await web.post("/v1/schedules", json=body)).json() for _ in range(2)]
    await web.post(f"/v1/schedules/{first['schedule_id']}/pause")
    await web.delete(f"/v1/schedules/{second['schedule_id']}")
    _at(monkeypatch, now + timedelta(minutes=10))
    assert await _scheduler(daemon).tick() == 0
    resumed = (await web.post(f"/v1/schedules/{first['schedule_id']}/resume")).json()
    assert datetime.fromisoformat(resumed["next_run_at"]) > now + timedelta(minutes=10)
    assert (await web.post(f"/v1/schedules/{second['schedule_id']}/resume")).status_code == 404


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"run_at": "2020-01-01T00:00:00Z"},
        {"cron": "khong phai cron"},
        {"cron": "0 0 30 2 *"},
        {"cron": "0 8 * * *", "timezone": "Sao/Hoa"},
        {"cron": "0 8 * * *", "run_at": "2099-01-01T00:00:00Z"},
        {"cron": "0 8 * * *", "workflow_ref": None, "intent": "khong.co"},
        {"cron": "0 8 * * *", "spec": {"media": ["khong-co.png"]}},
    ],
)
async def test_bad_schedule_is_refused_right_away(
    web: httpx.AsyncClient, bad: dict[str, Any]
) -> None:
    resp = await web.post("/v1/schedules", json={**_JOB, **bad})
    assert resp.status_code == 400, resp.text
    assert (await web.get("/v1/schedules")).json() == []


async def test_a_broken_schedule_does_not_block_the_others(
    web: httpx.AsyncClient, daemon: Daemon, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = clock.now()
    await web.put("/v1/media/a.png", content=b"x")
    scheduler = _scheduler(daemon)
    await scheduler.add(
        **{**_JOB, "spec": {"text": "a", "media": ["a.png"]}}, run_at=now + timedelta(minutes=1)
    )
    await scheduler.add(**_JOB, run_at=now + timedelta(minutes=2))
    shutil.rmtree(tmp_path / "media")
    _at(monkeypatch, now + timedelta(minutes=3))
    assert await scheduler.tick() == 1
    states = sorted(s["runs"][0]["state"] for s in await scheduler.list())
    assert states == ["FAILED", "STARTED"]


def test_timezone_setting_is_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAOS_CONFIG", str(tmp_path / "config.json"))
    monkeypatch.delenv("PAOS_TIMEZONE")
    with pytest.raises(ValueError, match="múi giờ"):
        config.write_file({"timezone": "Sao/Hoa"})
    config.write_file({"timezone": "Asia/Tokyo"})
    assert str(config.zone()) == "Asia/Tokyo"


async def test_restore_refuses_when_the_job_already_exists(
    web: httpx.AsyncClient, daemon: Daemon, tmp_path: Path
) -> None:
    pid = (await web.post("/v1/jobs", json=_JOB)).json()["pid"]
    await _finished(web, pid)
    item = (await _old_trash(daemon).delete(pid))["trash_id"]
    [folder] = (tmp_path / "trash").glob(f"*/{item}")
    kept = tmp_path / "ban-chep"
    shutil.copytree(folder, kept)
    trash = Trash(daemon.store, tmp_path)
    await trash.restore(item)
    shutil.copytree(kept, folder)
    with pytest.raises(TrashError):
        await trash.restore(item)
    assert (await web.get(f"/v1/processes/{pid}")).status_code == 200
