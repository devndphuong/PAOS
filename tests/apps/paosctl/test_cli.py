"""Kiểm paosctl — CLI thật gọi HTTP thật tới paosd thật (doc 19 P-M0-5, lát 5c).

Dựng uvicorn trong một thread nền, RIÊNG event loop (qua `asyncio.run()` bên
trong thread đó) — không tái sử dụng loop của pytest-asyncio. `build_daemon()`
PHẢI được gọi bên trong cùng loop sẽ phục vụ HTTP, vì StateStore's actor task
và `asyncio.Queue` không chia sẻ được giữa 2 loop khác nhau (bài học từ
`tests/apps/paosd/test_app.py`, xem docstring ở đó). Nhờ đó `paosctl` được
kiểm bằng HTTP THẬT — đúng ràng buộc doc 04 §1 "CLI chỉ nói chuyện qua HTTP".
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import threading
from collections.abc import Awaitable, Callable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
import yaml
from click.testing import CliRunner

from apps.paosctl import __main__ as ctl
from apps.paosctl.__main__ import cli
from apps.paosd import build_id, killswitch
from apps.paosd.memory_store import MemoryStore
from apps.paosd.wiring import Daemon, build_daemon
from providers.stub_embed.adapter import _embed

# File KHÔNG BAO GIỜ tồn tại — build_daemon() forward xuống Runner/Router,
# EnergyEngine/TimeEngine trả None -> check() luôn allowed=True (BL-023,
# doc 19 P-M7-3). CLI test này gọi qua HTTP THẬT (docstring đầu file) nên
# không kiểm Energy/Time Engine — tránh flaky theo tải CPU/NGÀY GIỜ máy thật.
_MISSING_ENERGY_POLICY = Path("Z:/paos-test-energy-policy-khong-ton-tai.yaml")
_MISSING_TIME_POLICY = Path("Z:/paos-test-time-policy-khong-ton-tai.yaml")


def _free_port() -> int:
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


class _ReadyServer(uvicorn.Server):
    """`uvicorn.Server` không có sẵn cách await "đã sẵn sàng" — ghi đè `startup()`
    để bắn `asyncio.Event` thay vì phải poll `self.started` (ASYNC110)."""

    def __init__(self, config: uvicorn.Config) -> None:
        super().__init__(config)
        self.ready = asyncio.Event()

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        self.ready.set()


class _BackgroundDaemon(threading.Thread):
    def __init__(
        self,
        db_path: Path,
        workspace_root: Path,
        port: int,
        *,
        seed: Callable[[Any], Awaitable[None]] | None = None,
    ) -> None:
        super().__init__(daemon=True)
        self._db_path = db_path
        self._workspace_root = workspace_root
        self.port = port
        self._seed = seed
        self._started = threading.Event()
        self._server: _ReadyServer | None = None

    def run(self) -> None:
        asyncio.run(self._main())

    async def _main(self) -> None:
        daemon = await build_daemon(
            self._db_path,
            workspace_root=self._workspace_root,
            energy_policy_path=_MISSING_ENERGY_POLICY,
            time_policy_path=_MISSING_TIME_POLICY,
        )
        if self._seed is not None:
            # PHẢI chạy TRONG cùng loop với daemon (bài học docstring đầu file)
            # — không thể seed từ loop của test sau khi fixture trả về URL.
            await self._seed(daemon)
        config = uvicorn.Config(daemon.app, host="127.0.0.1", port=self.port, log_level="warning")
        server = _ReadyServer(config)
        server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        self._server = server
        serve_task = asyncio.create_task(server.serve())
        await server.ready.wait()
        self._started.set()
        await serve_task
        await daemon.stop()

    def wait_ready(self, timeout: float = 5.0) -> None:
        if not self._started.wait(timeout):
            raise RuntimeError("uvicorn không khởi động kịp trong test")

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        self.join(timeout=5)


@pytest.fixture
def api_url(tmp_path: Path) -> Iterator[str]:
    port = _free_port()
    server = _BackgroundDaemon(tmp_path / ".paos" / "state.db", tmp_path / "workspace", port)
    server.start()
    server.wait_ready()
    yield f"http://127.0.0.1:{port}"
    server.stop()


async def _seed_memory(daemon: Daemon) -> None:
    ms = MemoryStore(daemon.store, daemon.events)
    await ms.write(tier="L3", content="thích video 60-90 giây", key="pref.duration")
    target = "tone chuyên nghiệp trong video"
    await ms.write(
        tier="L3", content=target, key="pref.tone", embedding=(_embed(target), "stub.embed")
    )


@pytest.fixture
def api_url_with_memory(tmp_path: Path) -> Iterator[str]:
    port = _free_port()
    server = _BackgroundDaemon(
        tmp_path / ".paos" / "state.db", tmp_path / "workspace", port, seed=_seed_memory
    )
    server.start()
    server.wait_ready()
    yield f"http://127.0.0.1:{port}"
    server.stop()


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def test_doctor_reports_ok(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(cli, ["--api-url", api_url, "doctor"])
    assert result.exit_code == 0
    assert "✓" in result.output


def test_doctor_reports_connection_failure(runner: CliRunner) -> None:
    result = runner.invoke(cli, ["--api-url", "http://127.0.0.1:1", "doctor"])
    assert result.exit_code == 1
    assert "✗" in result.output


def test_run_summarizes_and_reports_success(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(
        cli,
        ["--api-url", api_url, "run", "PAOS là một hệ điều hành AI cá nhân chạy local-first."],
    )
    assert result.exit_code == 0
    assert "Hoàn tất" in result.output
    assert "paosctl explain" in result.output


def test_run_empty_text_reports_failure(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(cli, ["--api-url", api_url, "run", "   "])
    assert result.exit_code == 1
    assert "FAILED" in result.output


def test_ps_lists_created_process(runner: CliRunner, api_url: str) -> None:
    runner.invoke(cli, ["--api-url", api_url, "run", "văn bản để tóm tắt"])
    result = runner.invoke(cli, ["--api-url", api_url, "ps"])
    assert result.exit_code == 0
    assert "SUCCEEDED" in result.output


def test_cancel_unknown_pid_reports_error(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(cli, ["--api-url", api_url, "cancel", "999999"])
    assert result.exit_code == 1
    assert "✗" in result.output


def test_cancel_already_finished_pid_reports_conflict(runner: CliRunner, api_url: str) -> None:
    run_result = runner.invoke(cli, ["--api-url", api_url, "run", "văn bản để tóm tắt"])
    pid = run_result.output.splitlines()[0].split("pid=")[1].split(" ")[0]

    result = runner.invoke(cli, ["--api-url", api_url, "cancel", pid])
    assert result.exit_code == 1
    assert "✗" in result.output


def test_status_shows_process_detail(runner: CliRunner, api_url: str) -> None:
    run_result = runner.invoke(cli, ["--api-url", api_url, "run", "văn bản để tóm tắt"])
    pid = run_result.output.splitlines()[0].split("pid=")[1].split(" ")[0]

    result = runner.invoke(cli, ["--api-url", api_url, "status", pid])
    assert result.exit_code == 0
    assert "state: SUCCEEDED" in result.output


def test_status_unknown_pid_fails_clean(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(cli, ["--api-url", api_url, "status", "999999"])
    assert result.exit_code == 1
    assert "✗" in result.output


def test_explain_shows_full_trace(runner: CliRunner, api_url: str) -> None:
    run_result = runner.invoke(cli, ["--api-url", api_url, "run", "văn bản để tóm tắt"])
    pid = run_result.output.splitlines()[0].split("pid=")[1].split(" ")[0]

    result = runner.invoke(cli, ["--api-url", api_url, "explain", pid])
    assert result.exit_code == 0
    assert "kernel.process.created" in result.output
    assert "summary.created" in result.output
    assert "kernel.process.completed" in result.output


def test_explain_without_flag_hides_decisions(runner: CliRunner, api_url: str) -> None:
    run_result = runner.invoke(cli, ["--api-url", api_url, "run", "văn bản để tóm tắt"])
    pid = run_result.output.splitlines()[0].split("pid=")[1].split(" ")[0]

    result = runner.invoke(cli, ["--api-url", api_url, "explain", pid])
    assert result.exit_code == 0
    assert "quyết định:" not in result.output


def test_explain_decisions_flag_shows_decision_record(runner: CliRunner, api_url: str) -> None:
    """P-M6-3 — `explain --decisions` phải in Decision Record thật (Router đã
    ghi scope=provider_selection cho lượt gọi text.generate@1 của SummarizeAgent)."""
    run_result = runner.invoke(cli, ["--api-url", api_url, "run", "văn bản để tóm tắt"])
    pid = run_result.output.splitlines()[0].split("pid=")[1].split(" ")[0]

    result = runner.invoke(cli, ["--api-url", api_url, "explain", pid, "--decisions"])
    assert result.exit_code == 0
    assert "quyết định:" in result.output
    assert "provider_selection" in result.output
    assert "chosen:" in result.output
    assert "rationale:" in result.output


def test_events_tail_without_follow_returns_one_batch(runner: CliRunner, api_url: str) -> None:
    runner.invoke(cli, ["--api-url", api_url, "run", "văn bản để tóm tắt"])
    result = runner.invoke(cli, ["--api-url", api_url, "events", "tail"])
    assert result.exit_code == 0
    assert "kernel.process.created" in result.output


def test_events_dlq_empty_by_default(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(cli, ["--api-url", api_url, "events", "dlq"])
    assert result.exit_code == 0
    assert "không có event nào" in result.output


def test_events_replay_to_runner_reports_count(runner: CliRunner, api_url: str) -> None:
    runner.invoke(cli, ["--api-url", api_url, "run", "văn bản để tóm tắt"])
    result = runner.invoke(
        cli,
        [
            "--api-url",
            api_url,
            "events",
            "replay",
            "--from",
            "0001-01-01T00:00:00",
            "--to",
            "9999-12-31T23:59:59",
            "--to-subscriber",
            "runner",
        ],
    )
    assert result.exit_code == 0
    assert "Đã giao lại" in result.output


def _run_and_get_artifact_id(runner: CliRunner, api_url: str) -> str:
    run_result = runner.invoke(
        cli, ["--api-url", api_url, "run", "PAOS là một hệ điều hành AI cá nhân chạy local-first."]
    )
    pid = run_result.output.splitlines()[0].split("pid=")[1].split(" ")[0]
    explain = runner.invoke(cli, ["--api-url", api_url, "explain", pid])
    line = next(line for line in explain.output.splitlines() if "summary.created" in line)
    return line.split('"artifact_id": "')[1].split('"')[0]


def test_artifact_show_prints_content(runner: CliRunner, api_url: str) -> None:
    artifact_id = _run_and_get_artifact_id(runner, api_url)
    result = runner.invoke(cli, ["--api-url", api_url, "artifact", "show", artifact_id])
    assert result.exit_code == 0
    assert artifact_id in result.output
    assert "summary" in result.output


def test_artifact_show_unknown_id_reports_error(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(cli, ["--api-url", api_url, "artifact", "show", "art_khong_ton_tai"])
    assert result.exit_code == 1
    assert "✗" in result.output


def test_artifact_edit_reports_edit_rate(runner: CliRunner, api_url: str, tmp_path: Path) -> None:
    artifact_id = _run_and_get_artifact_id(runner, api_url)
    edited_file = tmp_path / "edited.txt"
    edited_file.write_text("bản đã tự tay sửa hoàn toàn khác", encoding="utf-8")

    result = runner.invoke(
        cli, ["--api-url", api_url, "artifact", "edit", artifact_id, str(edited_file)]
    )
    assert result.exit_code == 0
    assert "edit_rate=" in result.output

    # bản sửa đọc lại được qua chính `artifact show`.
    edited_artifact_id = result.output.split("Đã ghi bản sửa ")[1].split(" ")[0]
    show_result = runner.invoke(cli, ["--api-url", api_url, "artifact", "show", edited_artifact_id])
    assert "bản đã tự tay sửa hoàn toàn khác" in show_result.output


def test_artifact_edit_unknown_id_reports_error(
    runner: CliRunner, api_url: str, tmp_path: Path
) -> None:
    edited_file = tmp_path / "edited.txt"
    edited_file.write_text("nội dung", encoding="utf-8")
    result = runner.invoke(
        cli, ["--api-url", api_url, "artifact", "edit", "art_khong_ton_tai", str(edited_file)]
    )
    assert result.exit_code == 1
    assert "✗" in result.output


def test_events_replay_unknown_subscriber_reports_error(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(
        cli,
        [
            "--api-url",
            api_url,
            "events",
            "replay",
            "--from",
            "0001-01-01T00:00:00",
            "--to",
            "9999-12-31T23:59:59",
            "--to-subscriber",
            "chua_dang_ky",
        ],
    )
    assert result.exit_code == 1
    assert "✗" in result.output


def test_memory_list_shows_seeded_items(runner: CliRunner, api_url_with_memory: str) -> None:
    result = runner.invoke(cli, ["--api-url", api_url_with_memory, "memory", "list", "L3"])
    assert result.exit_code == 0
    assert "pref.duration" in result.output
    assert "pref.tone" in result.output


def test_memory_list_empty_tier_reports_none(runner: CliRunner, api_url_with_memory: str) -> None:
    result = runner.invoke(cli, ["--api-url", api_url_with_memory, "memory", "list", "L4"])
    assert result.exit_code == 0
    assert "không có ký ức nào" in result.output


def test_memory_search_finds_similar_item(runner: CliRunner, api_url_with_memory: str) -> None:
    result = runner.invoke(
        cli,
        [
            "--api-url",
            api_url_with_memory,
            "memory",
            "search",
            "tone chuyên nghiệp trong video",
            "--tier",
            "L3",
        ],
    )
    assert result.exit_code == 0
    assert "tone chuyên nghiệp trong video" in result.output
    assert "vector" in result.output


def test_memory_search_no_match_reports_none(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(
        cli, ["--api-url", api_url, "memory", "search", "câu bất kỳ", "--tier", "L3"]
    )
    assert result.exit_code == 0
    assert "không tìm thấy" in result.output


async def _seed_learned_preference(daemon):  # type: ignore[no-untyped-def]
    """3 job THẬT qua daemon để MemoryWriter tự học — không ghi tay qua
    MemoryStore, đúng con đường production (khác _seed_memory ở trên)."""
    transport = httpx.ASGITransport(app=daemon.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        for i in range(3):
            await client.post(
                "/v1/jobs",
                json={
                    "intent": "video",
                    "name": f"job-{i}",
                    "workflow_ref": "wf@1",
                    "spec": {"duration_sec": 75},
                },
            )


@pytest.fixture
def api_url_with_learned_preference(tmp_path: Path) -> Iterator[str]:
    port = _free_port()
    server = _BackgroundDaemon(
        tmp_path / ".paos" / "state.db",
        tmp_path / "workspace",
        port,
        seed=_seed_learned_preference,
    )
    server.start()
    server.wait_ready()
    yield f"http://127.0.0.1:{port}"
    server.stop()


def test_memory_review_groups_by_promotion_status(
    runner: CliRunner, api_url_with_learned_preference: str
) -> None:
    result = runner.invoke(cli, ["--api-url", api_url_with_learned_preference, "memory", "review"])
    assert result.exit_code == 0
    assert "Chỉ gợi ý" in result.output
    assert "pref.duration_sec" in result.output
    assert "confidence=0.50" in result.output


def test_memory_review_empty_tier_reports_none(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(cli, ["--api-url", api_url, "memory", "review", "--tier", "L4"])
    assert result.exit_code == 0
    assert "chưa có sở thích nào" in result.output


_FAKE_PLUGIN_SRC = Path(__file__).resolve().parents[2] / "kernel" / "fixtures" / "plugin_process"


def _write_source_plugin(root: Path, plugin_id: str) -> Path:
    src = root / "src" / plugin_id
    src.mkdir(parents=True)
    manifest = {
        "id": plugin_id,
        "name": "Demo Plugin",
        "version": "1.0.0",
        "paos_api": ">=1.0,<2.0",
        "provides": {
            "agents": [],
            "workflows": [],
            "capabilities": [],
            "providers": ["plugin.demo.echo@1"],
            "rubrics": [],
        },
        "permissions": {
            "fs": {"read": [], "write": []},
            "network": {"allow": []},
            "exec": [],
            "spend": {"max_per_job": 5, "currency": "JPY"},
        },
        "runtime": {
            "type": "process",
            "entry": f"{sys.executable} fake_plugin.py",
            "isolation": "subprocess",
            "limits": {},
        },
        "signature": None,
    }
    (src / "plugin.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    (src / "fake_plugin.py").write_text(
        (_FAKE_PLUGIN_SRC / "fake_plugin.py").read_text(encoding="utf-8"), encoding="utf-8"
    )
    provider_dir = src / "providers" / "plugin_demo_echo"
    provider_dir.mkdir(parents=True)
    (provider_dir / "provider.yaml").write_text(
        "id: plugin.demo.echo\nimplements: [text.generate@1]\nclass: local\n"
        "privacy: private\ncost: {unit: token, in: 0, out: 0, currency: JPY}\n"
        "limits: {}\nresources: []\nhealth_check: {}\nquality_hint: {}\n",
        encoding="utf-8",
    )
    return src


def test_plugin_install_shows_permissions_and_installs_with_yes(
    runner: CliRunner, api_url: str, tmp_path: Path
) -> None:
    source = _write_source_plugin(tmp_path, "paos.plugin.demo")
    result = runner.invoke(cli, ["--api-url", api_url, "plugin", "install", str(source), "--yes"])
    assert result.exit_code == 0
    assert "Quyền yêu cầu" in result.output
    assert "✓ Đã cài paos.plugin.demo" in result.output


def test_plugin_install_without_yes_prompts_and_aborts_on_no(
    runner: CliRunner, api_url: str, tmp_path: Path
) -> None:
    source = _write_source_plugin(tmp_path, "paos.plugin.demo")
    result = runner.invoke(
        cli, ["--api-url", api_url, "plugin", "install", str(source)], input="n\n"
    )
    assert result.exit_code != 0
    assert "Đã cài" not in result.output


def test_plugin_list_and_uninstall_round_trip(
    runner: CliRunner, api_url: str, tmp_path: Path
) -> None:
    source = _write_source_plugin(tmp_path, "paos.plugin.demo")
    runner.invoke(cli, ["--api-url", api_url, "plugin", "install", str(source), "--yes"])

    result_list = runner.invoke(cli, ["--api-url", api_url, "plugin", "list"])
    assert result_list.exit_code == 0
    assert "paos.plugin.demo" in result_list.output
    assert "enabled" in result_list.output

    result_uninstall = runner.invoke(
        cli, ["--api-url", api_url, "plugin", "uninstall", "paos.plugin.demo"]
    )
    assert result_uninstall.exit_code == 0
    assert "✓ Đã gỡ paos.plugin.demo" in result_uninstall.output

    result_list_after = runner.invoke(cli, ["--api-url", api_url, "plugin", "list"])
    assert "chưa cài plugin nào" in result_list_after.output


def test_plugin_disable_enable_round_trip(runner: CliRunner, api_url: str, tmp_path: Path) -> None:
    source = _write_source_plugin(tmp_path, "paos.plugin.demo")
    runner.invoke(cli, ["--api-url", api_url, "plugin", "install", str(source), "--yes"])

    result_disable = runner.invoke(
        cli, ["--api-url", api_url, "plugin", "disable", "paos.plugin.demo", "vượt quyền"]
    )
    assert result_disable.exit_code == 0
    assert "✓ Đã tắt paos.plugin.demo" in result_disable.output

    result_list = runner.invoke(cli, ["--api-url", api_url, "plugin", "list"])
    assert "disabled" in result_list.output

    result_enable = runner.invoke(
        cli, ["--api-url", api_url, "plugin", "enable", "paos.plugin.demo"]
    )
    assert result_enable.exit_code == 0
    assert "✓ Đã bật paos.plugin.demo" in result_enable.output


def test_export_then_import_round_trip(runner: CliRunner, api_url: str, tmp_path: Path) -> None:
    exported = runner.invoke(cli, ["--api-url", api_url, "export"])
    assert exported.exit_code == 0
    assert "✓ Đã xuất -> exports" in exported.output
    folders = list((tmp_path / "workspace" / "exports").iterdir())
    assert len(folders) == 1
    assert (folders[0] / "README.md").is_file()

    imported = runner.invoke(cli, ["--api-url", api_url, "import", str(folders[0])])
    assert imported.exit_code == 0
    assert "✓ Đã nạp" in imported.output


def test_import_foreign_directory_fails_clean(
    runner: CliRunner, api_url: str, tmp_path: Path
) -> None:
    result = runner.invoke(cli, ["--api-url", api_url, "import", str(tmp_path)])
    assert result.exit_code != 0


def test_cost_and_artifacts_commands_exist_for_ui_endpoints(
    runner: CliRunner, api_url: str
) -> None:
    """UX-04: mọi endpoint UI dùng đều có lệnh CLI (CLI đủ chức năng trước UI)."""
    made = runner.invoke(cli, ["--api-url", api_url, "run", "tóm tắt: PAOS chạy cục bộ."])
    assert made.exit_code == 0
    pid = made.output.split("pid=")[1].split()[0]
    cost = runner.invoke(cli, ["--api-url", api_url, "cost", pid])
    assert cost.exit_code == 0
    assert "Tổng thực:" in cost.output
    listed = runner.invoke(cli, ["--api-url", api_url, "artifacts", "--limit", "5"])
    assert listed.exit_code == 0
    assert "summary" in listed.output or "chưa có artifact" in listed.output


def test_plugin_install_removes_temp_git_clone_but_keeps_local_source(
    runner: CliRunner, api_url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """POR-04 (P-HARD-1): bản clone tạm từ git URL phải bị xóa (kể cả file chỉ-đọc kiểu .git);
    thư mục local do người dùng đưa vào thì tuyệt đối không được xóa."""
    import apps.paosctl.__main__ as cli_module  # noqa: PLC0415

    clone = tmp_path / "clone"
    (clone / ".git").mkdir(parents=True)
    locked = clone / ".git" / "pack.idx"
    locked.write_text("x")
    locked.chmod(0o444)
    monkeypatch.setattr(cli_module, "_resolve_plugin_source", lambda _s: clone)
    monkeypatch.setattr(cli_module, "_install_from_path", lambda *_a: None)
    assert (
        runner.invoke(cli, ["--api-url", api_url, "plugin", "install", "https://x/y.git"]).exit_code
        == 0
    )
    assert not clone.exists()

    mine = tmp_path / "mine"
    mine.mkdir()
    monkeypatch.setattr(cli_module, "_resolve_plugin_source", lambda _s: mine.resolve())
    assert (
        runner.invoke(cli, ["--api-url", api_url, "plugin", "install", str(mine), "-y"]).exit_code
        == 0
    )
    assert mine.exists()


def test_demo_seeds_data_visible_in_overview(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(cli, ["--api-url", api_url, "demo"])
    assert result.exit_code == 0, result.output
    assert "Đã nạp dữ liệu mẫu" in result.output
    body = httpx.get(f"{api_url}/v1/overview", timeout=10).json()
    assert body["memory_by_tier"]["L4"]["expired"] == 1  # mục mẫu đã hết hạn để minh họa TTL
    assert sum(body["processes_by_state"].values()) >= 3
    listed = runner.invoke(cli, ["--api-url", api_url, "memory", "list", "--tier", "L4"])
    assert "đã hết hạn" not in listed.output  # mục hết hạn không còn được liệt kê


def test_app_command_does_not_start_second_daemon_when_alive(
    runner: CliRunner, api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import apps.paosctl.__main__ as cli_module  # noqa: PLC0415

    opened: list[str] = []
    monkeypatch.setattr(cli_module.webbrowser, "open", opened.append)
    spawned: list[Any] = []
    monkeypatch.setattr(cli_module.subprocess, "Popen", lambda *a, **k: spawned.append(a))
    result = runner.invoke(cli, ["--api-url", api_url, "app", "--browser"])
    assert result.exit_code == 0, result.output
    assert opened == [api_url]
    assert spawned == []  # daemon đã chạy → không khởi động thêm


def test_config_set_show_reset(
    runner: CliRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PAOS_CONFIG", str(tmp_path / "c.json"))
    monkeypatch.delenv("PAOS_DATA_DIR", raising=False)
    target = str(tmp_path / "DB")
    assert runner.invoke(cli, ["config", "set", "data_dir", target]).exit_code == 0
    shown = runner.invoke(cli, ["config", "show"])
    assert target in shown.output
    assert "[file]" in shown.output
    bad = runner.invoke(cli, ["config", "set", "data_dir", "tuong/doi"])
    assert bad.exit_code != 0
    assert "tuyệt đối" in bad.output
    assert runner.invoke(cli, ["config", "reset", "data_dir"]).exit_code == 0
    assert "[default]" in runner.invoke(cli, ["config", "show"]).output


def test_stop_shuts_down_daemon_gracefully_or_reports_unsupported(
    runner: CliRunner, api_url: str
) -> None:
    # daemon test không có hook request_exit -> 501, lệnh phải báo lỗi rõ ràng chứ không treo
    result = runner.invoke(cli, ["--api-url", api_url, "stop"])
    assert result.exit_code != 0
    assert "501" in result.output or "không hỗ trợ" in result.output


def test_stop_when_not_running_is_not_an_error(runner: CliRunner) -> None:
    result = runner.invoke(cli, ["--api-url", "http://127.0.0.1:9", "stop"])
    assert result.exit_code == 0
    assert "không chạy" in result.output


def test_video_command_runs_pipeline_and_prints_path(runner: CliRunner, api_url: str) -> None:
    result = runner.invoke(
        cli, ["--api-url", api_url, "video", "MongoDB là cơ sở dữ liệu NoSQL.", "--timeout", "60"]
    )
    assert result.exit_code == 0, result.output
    assert "✓ Video:" in result.output
    assert "video.txt" in result.output  # test chạy stub-only → bản mô tả, lệnh phải nói rõ
    assert "paosctl media status" in result.output


def test_media_status_lists_tools(runner: CliRunner) -> None:
    result = runner.invoke(cli, ["media", "status"])
    assert result.exit_code == 0
    for name in ("ffmpeg", "piper-tts", "Ollama"):
        assert name in result.output


def test_stale_daemon_is_detected_by_build_id(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert ctl._stale_daemon(api_url) is False
    monkeypatch.setattr(build_id, "current", lambda: "ma-nguon-moi-hon")
    assert ctl._stale_daemon(api_url) is True


def test_killall_dry_run_lists_without_killing(
    runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    procs = [killswitch.Proc(999999, 1, "python.exe", "python -m apps.paosd")]
    monkeypatch.setattr(killswitch, "list_processes", lambda: procs)
    monkeypatch.setattr(killswitch, "kill", lambda _: pytest.fail("dry-run không được tắt gì"))
    result = runner.invoke(cli, ["killall", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "sẽ tắt PID 999999" in result.output


def test_cli_survives_a_legacy_windows_codepage() -> None:
    """Nút "Tắt toàn bộ" chạy `killall` với đầu ra chuyển hướng: bảng mã cp1258 không được làm
    lệnh chết trước khi kịp tắt."""
    result = subprocess.run(
        [sys.executable, "-m", "apps.paosctl", "killall", "--dry-run"],
        cwd=Path(__file__).resolve().parents[3],
        env={**os.environ, "PYTHONIOENCODING": "cp1258", "PYTHONUTF8": "0"},
        capture_output=True,
        timeout=90,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
