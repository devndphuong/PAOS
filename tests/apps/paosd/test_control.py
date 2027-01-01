"""Hủy việc, chờ duyệt, tự bật, kho bí mật, khám sức khỏe (ADR-0064, 0065, 0066)."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from apps.paosd import autostart, checkup, housekeeping
from apps.paosd.vault import Vault, VaultError
from apps.paosd.wiring import Daemon, build_daemon
from kernel import clock
from kernel.registry.registry import Registry
from kernel.workflow.spec import parse_workflow_spec
from providers import jobs
from sdk.provider import CallContext, Estimate, Health, ProviderManifest

_NONE = Path("Z:/khong-ton-tai.yaml")
_FLOW = """
id: t.approval
version: 1
steps:
  - {id: draft, kind: capability, ref: text.generate@1, with: {prompt: "${inputs.p}"}}
  - id: ok
    kind: approval
    with: {title: "Đăng bài này?", nội dung: "${steps.draft.output.text}"}
  - {id: use, kind: capability, ref: text.generate@1, with: {prompt: "${steps.ok.output.note}"}}
"""


class _Adapter:
    manifest = ProviderManifest(
        provider_id="stub.deterministic",
        implements=["text.generate@1"],
        provider_class="local",
        privacy="private",
        cost={},
        limits={},
        resources=[],
        health_check={},
        quality_hint={},
    )

    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.busy = asyncio.Event()

    async def health(self) -> Health:
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=0, confidence=1.0)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        self.prompts.append(payload["prompt"])
        if payload["prompt"] == "nặng":
            self.busy.set()
            sleeper = [sys.executable, "-c", "import time;time.sleep(60)"]
            await asyncio.to_thread(jobs.execute, sleeper, timeout=60)
        return {"text": f"bản {payload['prompt']}", "usage": {}, "meta": {}}

    async def cancel(self, call_id: str) -> None:
        return None


@pytest.fixture
def adapter() -> _Adapter:
    return _Adapter()


@pytest.fixture(autouse=True)
def _flow(monkeypatch: pytest.MonkeyPatch) -> None:
    """Quy trình thử phải có TRƯỚC khi daemon bật: việc dở được chạy tiếp ngay lúc khởi động."""
    spec, real = parse_workflow_spec(_FLOW), Registry.get_workflow

    def _get(self: Registry, workflow_id: str, version: int) -> Any:
        return spec if workflow_id == "t.approval" else real(self, workflow_id, version)

    monkeypatch.setattr(Registry, "get_workflow", _get)


async def _start(root: Path, adapter: _Adapter) -> Daemon:
    return await build_daemon(
        root / ".paos" / "state.db",
        root,
        energy_policy_path=_NONE,
        time_policy_path=_NONE,
        adapter_overrides={"stub.deterministic": adapter},
    )


@pytest.fixture
async def daemon(tmp_path: Path, adapter: _Adapter) -> AsyncIterator[Daemon]:
    made = await _start(tmp_path, adapter)
    yield made
    await made.stop()


def _web(daemon: Daemon) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=daemon.app), base_url="http://127.0.0.1"
    )


async def _job(web: httpx.AsyncClient, prompt: str, ref: str = "workflow:t.approval@1") -> int:
    body = {"intent": "t", "spec": {"p": prompt, "text": prompt}, "name": "việc"}
    return int((await web.post("/v1/jobs", json={**body, "workflow_ref": ref})).json()["pid"])


async def _until(web: httpx.AsyncClient, pid: int, state: str) -> dict[str, Any]:
    body: dict[str, Any] = {}
    for _ in range(400):
        body = (await web.get(f"/v1/processes/{pid}")).json()
        if body["state"] == state:
            return body
        await asyncio.sleep(0.02)
    raise AssertionError(f"chờ {state}: {body}")


# --- Hủy -------------------------------------------------------------------


async def test_cancelling_a_job_stops_its_work_and_frees_its_slot(
    daemon: Daemon, adapter: _Adapter
) -> None:
    async with _web(daemon) as web:
        pid = await _job(web, "nặng")
        await asyncio.wait_for(adapter.busy.wait(), 10)
        await asyncio.sleep(0.3)
        assert (await web.post(f"/v1/processes/{pid}/cancel")).status_code == 200
        for _ in range(300):
            if not daemon.runner.busy:
                break
            await asyncio.sleep(0.05)
        assert not daemon.runner.busy  # luồng đã kết thúc, không đợi hết 60 giây
        await _until(web, pid, "CANCELLED")


async def test_shutdown_during_work_is_quick_and_resumes_next_time(
    tmp_path: Path, adapter: _Adapter
) -> None:
    daemon = await _start(tmp_path, adapter)
    async with _web(daemon) as web:
        pid = await _job(web, "nặng")
        await asyncio.wait_for(adapter.busy.wait(), 10)
    await asyncio.wait_for(daemon.stop(), 20)

    again = await _start(tmp_path, adapter)
    async with _web(again) as web:
        body = (await web.get(f"/v1/processes/{pid}")).json()
        assert body["state"] == "RUNNING"
    await again.stop()


# --- Chờ duyệt -------------------------------------------------------------


async def test_approved_job_continues_without_redoing_earlier_steps(
    daemon: Daemon, adapter: _Adapter
) -> None:
    async with _web(daemon) as web:
        pid = await _job(web, "một")
        await _until(web, pid, "WAITING")
        assert not daemon.runner.busy  # chờ người thì không giữ chỗ chạy
        [ask] = (await web.get("/v1/approvals")).json()
        assert (ask["title"], ask["pid"]) == ("Đăng bài này?", pid)
        assert ask["detail"] == {"nội dung": "bản một"}
        decision = {"approved": True, "note": "nhớ thêm nhạc"}
        url = f"/v1/approvals/{ask['approval_id']}"
        assert (await web.post(url, json=decision)).status_code == 200
        await _until(web, pid, "SUCCEEDED")
        assert adapter.prompts == ["một", "nhớ thêm nhạc"]
        assert (await web.post(url, json=decision)).status_code == 409
        assert (await web.get("/v1/approvals")).json() == []


async def test_denied_job_fails_with_the_reason(daemon: Daemon, adapter: _Adapter) -> None:
    async with _web(daemon) as web:
        pid = await _job(web, "hai")
        await _until(web, pid, "WAITING")
        [ask] = (await web.get("/v1/approvals")).json()
        body = {"approved": False, "note": "sai giọng"}
        await web.post(f"/v1/approvals/{ask['approval_id']}", json=body)
        assert (await _until(web, pid, "FAILED"))["error_code"] == "PERMISSION_DENIED"
        detail = (await web.get(f"/v1/processes/{pid}/detail")).json()
        assert "sai giọng" in detail["error"]["message"]
        assert adapter.prompts == ["hai"]


async def test_silence_is_never_consent(
    daemon: Daemon, adapter: _Adapter, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _web(daemon) as web:
        pid = await _job(web, "ba")
        await _until(web, pid, "WAITING")
        later = clock.now() + timedelta(hours=25)
        monkeypatch.setattr(clock, "now", lambda: later)
        assert await daemon.runner.approvals.expire() == 1
        await daemon.runner.resume_decided()
        await _until(web, pid, "FAILED")
        assert adapter.prompts == ["ba"]


async def test_waiting_survives_restart_and_a_crash_right_after_the_decision(
    tmp_path: Path, adapter: _Adapter
) -> None:
    daemon = await _start(tmp_path, adapter)
    async with _web(daemon) as web:
        pid = await _job(web, "bốn")
        await _until(web, pid, "WAITING")
    await daemon.stop()

    daemon = await _start(tmp_path, adapter)
    async with _web(daemon) as web:
        [ask] = (await web.get("/v1/approvals")).json()
        await daemon.runner.approvals.decide(ask["approval_id"], True, "nhớ thêm nhạc")
    await daemon.stop()

    daemon = await _start(tmp_path, adapter)
    async with _web(daemon) as web:
        assert await daemon.runner.resume_decided() == 1
        await _until(web, pid, "SUCCEEDED")
        assert adapter.prompts == ["bốn", "nhớ thêm nhạc"]
    await daemon.stop()


async def test_approval_does_not_carry_over_to_different_content(daemon: Daemon) -> None:
    ask = daemon.runner.approvals.ask
    job = await daemon.manager.create(intent="t", spec={}, name="x", workflow_ref="agent:k")
    first = await ask(job.process_id, "ok", "Đăng?", {"text": "bản đầu"}, 1)
    await daemon.runner.approvals.decide(first.approval_id, True)
    assert (await ask(job.process_id, "ok", "Đăng?", {"text": "bản đầu"}, 1)).state == "APPROVED"
    assert (await ask(job.process_id, "ok", "Đăng?", {"text": "bản đã sửa"}, 1)).state == "PENDING"


async def test_cancelled_job_no_longer_asks(daemon: Daemon) -> None:
    async with _web(daemon) as web:
        pid = await _job(web, "năm")
        await _until(web, pid, "WAITING")
        await web.post(f"/v1/processes/{pid}/cancel")
        assert (await web.get("/v1/approvals")).json() == []


# --- Kho bí mật ------------------------------------------------------------


class _MemoryKeyring(KeyringBackend):
    priority = 1  # type: ignore[assignment]

    def __init__(self) -> None:
        self.saved: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.saved.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        assert len(password.encode("utf-16-le")) <= 2560  # giới hạn của Windows
        self.saved[service, username] = password

    def delete_password(self, service: str, username: str) -> None:
        if self.saved.pop((service, username), None) is None:
            raise PasswordDeleteError("không có")


async def test_vault_keeps_long_tokens_out_of_the_database(daemon: Daemon, tmp_path: Path) -> None:
    before, memory = keyring.get_keyring(), _MemoryKeyring()
    keyring.set_keyring(memory)
    try:
        vault, ref = Vault(daemon.store), "secret://org-a/kenh-1/access"
        token = "bimat-" + "x1Y2" * 900
        await vault.put(ref, token)
        assert await vault.get(ref) == token
        await vault.put(ref, "bimat-ngan")  # thay token ngắn hơn: không sót mảnh cũ
        assert await vault.get(ref) == "bimat-ngan"
        assert len(memory.saved) == 1
        assert await vault.refs("secret://org-b/") == []
        for file in (tmp_path / ".paos").glob("state.db*"):
            assert b"bimat-" not in file.read_bytes()
        memory.saved.clear()  # người dùng xóa tay ở Credential Manager
        with pytest.raises(VaultError, match="kết nối lại"):
            await vault.get(ref)
        await vault.delete(ref)
        assert await vault.refs() == []
        for bad in ("org-a/x", "secret://A/b", "secret://a b/c"):
            with pytest.raises(VaultError):
                await vault.put(bad, "x")
    finally:
        keyring.set_keyring(before)


# --- Tự bật và sức khỏe ----------------------------------------------------


class _Registry(SimpleNamespace):
    """winreg giả: test không được đụng registry thật của máy."""

    def __init__(self) -> None:
        super().__init__(HKEY_CURRENT_USER=0, REG_SZ=1, values={})

    def __enter__(self) -> _Registry:
        return self

    def __exit__(self, *_a: object) -> None:
        return None

    def OpenKey(self, *_a: Any) -> _Registry:
        return self

    CreateKey = OpenKey

    def QueryValueEx(self, _key: Any, name: str) -> tuple[str, int]:
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], 1

    def SetValueEx(self, _key: Any, name: str, _r: int, _t: int, value: str) -> None:
        self.values[name] = value

    def DeleteValue(self, _key: Any, name: str) -> None:
        del self.values[name]


def test_autostart_turns_on_off_and_notices_a_moved_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _Registry()
    fake.values["Khác"] = "giữ nguyên"
    monkeypatch.setattr(autostart, "_winreg", lambda: fake)
    assert not autostart.status()["on"]
    assert not autostart.turn(False)["on"]  # tắt khi chưa bật: không lỗi
    assert autostart.turn(True) == {"supported": True, "on": True, "stale": False}
    assert "paos_start.pyw" in fake.values["PAOS"]
    fake.values["PAOS"] = '"C:\\cu\\pythonw.exe" "D:\\cu\\paos_start.pyw"'
    assert autostart.status()["stale"]
    autostart.turn(False)
    assert fake.values == {"Khác": "giữ nguyên"}


async def test_checkup_names_problems_and_fixes(
    daemon: Daemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        autostart, "status", lambda: {"supported": True, "on": False, "stale": False}
    )
    monkeypatch.setattr(checkup.shutil, "disk_usage", lambda _p: SimpleNamespace(free=1024**3))
    async with _web(daemon) as web:
        job = {"name": "x", "intent": "s", "spec": {"text": "a"}, "cron": "0 8 * * *"}
        await web.post("/v1/schedules", json={**job, "workflow_ref": "agent:summarize.agent@1"})
        report = (await web.get("/v1/checkup")).json()
        levels = {i["name"]: i["level"] for i in report["items"]}
        assert report["level"] == "bad"
        assert levels["Sao lưu"] == "bad"
        assert levels["Tự bật"] == "warn"
        assert all(i["fix"] for i in report["items"] if i["level"] != "ok")
        await web.post("/v1/backups")
        items = (await web.get("/v1/checkup")).json()["items"]
        assert "cùng ổ" in next(i["text"] for i in items if i["name"] == "Sao lưu")


async def test_machine_is_kept_awake_only_while_needed(
    daemon: Daemon, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, backups, trash, runner, manager = daemon.app.state.housekeeping.args
    monkeypatch.setattr(backups, "due", lambda: False)
    asked: list[bool] = []
    awake: Any = SimpleNamespace(set=asked.append)
    parts = (scheduler, backups, trash, runner, manager)
    await housekeeping._beat(parts, awake, False, 0.0)
    job = {"name": "x", "intent": "s", "spec": {"text": "a"}}
    await scheduler.add(
        **job, workflow_ref="agent:summarize.agent@1", run_at=clock.now() + timedelta(minutes=20)
    )
    await housekeeping._beat(parts, awake, True, 0.0)
    assert asked == [False, True]
