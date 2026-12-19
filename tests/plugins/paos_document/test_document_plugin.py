"""Plugin paos.document chạy qua loader THẬT (P-M8-3, ADR-0033): Registry quét
`plugins/`, provider chạy như tiến trình con JSON-RPC, agent + workflow + capability
nạp từ thư mục plugin. Chỉ `text.generate@1` dùng adapter giả (ghi lại prompt)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from apps.paosd.router import Router
from apps.paosd.workflow_runner import WorkflowRunner
from kernel.events.bus import EventBus
from kernel.process.manager import ProcessManager
from kernel.registry.registry import Registry
from kernel.state.db import StateStore
from sdk.provider import Estimate, Health

_REPO = Path(__file__).resolve().parents[3]
_PLUGIN_ID = "paos.document"
_FIXTURES = _REPO / "plugins" / "paos_document" / "fixtures"


class _Generator:
    def __init__(self, manifest: Any) -> None:
        self.manifest = manifest
        self.prompts: list[str] = []

    async def health(self) -> Health:
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=1, confidence=1.0)

    async def invoke(self, capability: str, payload: dict[str, Any], ctx: Any) -> dict[str, Any]:
        self.prompts.append(payload["prompt"])
        return {"text": "- tom tat"}

    async def cancel(self, call_id: str) -> None:
        return None


@pytest.fixture
async def env(tmp_path: Path):
    store = StateStore(tmp_path / ".paos" / "state.db")
    await store.start()
    events = EventBus(store)
    registry = Registry(
        _REPO / "capabilities",
        _REPO / "providers",
        _REPO / "workflows",
        None,
        plugins_dir=_REPO / "plugins",
        events=events,
    )
    registry.load()
    stub = next(
        m
        for m in registry.providers_for("text.generate", 1)
        if m.provider_id == "stub.deterministic"
    )
    generator = _Generator(stub)
    registry.preload_adapter("stub.deterministic", generator)
    router = Router(
        registry,
        events,
        store,
        {},
        tmp_path / "workspace",
        energy_policy_path=Path("Z:/khong-ton-tai-energy.yaml"),
        time_policy_path=Path("Z:/khong-ton-tai-time.yaml"),
    )
    runner = WorkflowRunner(
        ProcessManager(store, events), events, registry, store, router, tmp_path / "workspace"
    )
    yield registry, runner, generator, ProcessManager(store, events)
    process = registry.plugin_process(_PLUGIN_ID)
    if process is not None:
        await process.stop()
    await store.stop()


def test_plugin_assets_are_merged_into_registry(env: Any) -> None:
    registry, *_ = env
    assert _PLUGIN_ID in [m.plugin_id for m in registry.plugins()]  # có thể còn plugin khác
    assert registry.get_capability("doc.parse", 1).capability_id == "doc.parse"
    assert registry.get_capability("doc.ocr", 1).capability_id == "doc.ocr"
    assert registry.get_workflow("document.process", 1).workflow_id == "document.process"
    assert registry.load_agent("document.agent", 1).manifest.agent_id == "document.agent"
    assert registry.plugin_owner_of("paos.document.local") == _PLUGIN_ID


async def _run(env: Any, file_path: Path) -> dict[str, Any]:
    registry, runner, _, manager = env
    spec = registry.get_workflow("document.process", 1)
    process = await manager.create(
        intent="x", spec={}, name="x", workflow_ref="workflow:document.process@1"
    )
    return await runner.run(process.process_id, spec, {"file_path": str(file_path)})


async def test_text_file_skips_ocr(env: Any) -> None:
    context = await _run(env, _FIXTURES / "report.txt")
    _, _, generator, _ = env
    assert "Doanh thu quy 3" in generator.prompts[-1]
    assert context["steps"]["summarize"]["output"]["summary"] == "- tom tat"
    assert context["steps"]["summarize"]["output"]["used_ocr"] is False


async def test_scanned_file_goes_through_ocr(env: Any) -> None:
    context = await _run(env, _FIXTURES / "scan.pdf")
    _, _, generator, _ = env
    assert "Hoa don so 42" in generator.prompts[-1]
    assert context["steps"]["summarize"]["output"]["used_ocr"] is True


def test_plugin_does_not_import_kernel() -> None:
    """Quy tắc ADR-0033 cưỡng chế thêm ở lint-imports (contract plugin-chi-dung-sdk)."""
    for path in (_REPO / "plugins").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "import kernel" not in text
        assert "from kernel" not in text


def test_every_plugin_python_dir_is_a_package() -> None:
    """Luật tự động (nguyên tắc "mỗi lỗi thành 1 luật"): thư mục chứa .py mà thiếu
    `__init__.py` bị import-linter BỎ QUA -> contract plugin-chi-dung-sdk thành vô hình."""
    missing = sorted(
        {
            str(p.parent.relative_to(_REPO))
            for p in (_REPO / "plugins").rglob("*.py")
            if not (p.parent / "__init__.py").is_file()
        }
    )
    assert missing == []


def test_plugin_cannot_shadow_builtin_capability(tmp_path: Path) -> None:
    plugins_dir = tmp_path / "plugins"
    shutil.copytree(_REPO / "plugins" / "paos_document", plugins_dir / "paos_document")
    clash = plugins_dir / "paos_document" / "capabilities" / "text.generate" / "1"
    clash.mkdir(parents=True)
    for name in ("input.schema.json", "output.schema.json", "errors.json"):
        (clash / name).write_text("{}" if name != "errors.json" else "[]", encoding="utf-8")
    registry = Registry(_REPO / "capabilities", _REPO / "providers", plugins_dir=plugins_dir)
    registry.load()
    builtin = Registry(_REPO / "capabilities", _REPO / "providers")
    builtin.load()
    assert registry.get_capability("text.generate", 1) == builtin.get_capability("text.generate", 1)
    assert any("text.generate@1" in msg for _, msg in registry.plugin_load_errors())
