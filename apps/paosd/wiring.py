"""Nối StateStore + EventBus + Registry + ProcessManager + Runner + app HTTP
thành một daemon hoàn chỉnh (doc 19 P-M0-5, lát 5c).

Dùng chung bởi `apps/paosd/__main__.py` (chạy thật) và test: gọi lại
`build_daemon()` trên CÙNG file DB mô phỏng chính xác một lần restart thật
(doc 18 §7.1 #7 / R17) — không có đường tắt nào khác giữa 2 nơi gọi.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from apps.paosd.ai_manager import AiManager
from apps.paosd.app import create_app
from apps.paosd.artifact_store import ArtifactStore
from apps.paosd.backup import BackupStore
from apps.paosd.decision_engine import DecisionEngine
from apps.paosd.knowledge_extractor import KnowledgeExtractor
from apps.paosd.knowledge_provider import KnowledgeProviderAdapter
from apps.paosd.knowledge_store import KnowledgeStore
from apps.paosd.launcher import JobLauncher
from apps.paosd.lesson_routes import LessonBook
from apps.paosd.media_store import MediaStore
from apps.paosd.memory_store import MemoryStore
from apps.paosd.memory_writer import MemoryWriter
from apps.paosd.plugin_manager import PluginManager
from apps.paosd.provider_stats import ProviderCorrectionUpdater, ProviderStats
from apps.paosd.runner import Runner
from apps.paosd.tenancy import Directory
from kernel.events.bus import EventBus
from kernel.events.types import EventType
from kernel.permission.guard import PermissionGuard
from kernel.process.manager import ProcessManager, ProcessState
from kernel.registry.registry import Registry
from kernel.state.db import StateStore

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PAOS_VERSION = "0.0.1"  # khớp [project].version ở pyproject.toml

# Việc nặng cùng loại chạy lần lượt: card 4 GB không chứa nổi hai mô hình, còn mỗi lượt dựng hình
# đã tự chia nhiều tiến trình (ADR-0061). Trước đây bảng này rỗng nên `resources:` vô tác dụng.
_CAPACITY = {"gpu": 1, "cpu_heavy": 1}


@dataclass
class Daemon:
    store: StateStore
    events: EventBus
    registry: Registry
    manager: ProcessManager
    runner: Runner
    app: FastAPI
    started_at: float
    worker_task: asyncio.Task[None]
    housekeeping_task: asyncio.Task[None] | None = None

    async def stop(self) -> None:
        """Tắt có kiểm soát: hủy worker trước — KHÔNG đợi job đang chạy xong,
        nhất quán với triết lý "kill -9 rồi phục hồi" đã kiểm ở M0/M1-1 (resume
        thật từ checkpoint là M1-4, ngoài phạm vi M1-2) — rồi phát kernel.shutdown,
        rồi mới đóng StateStore (event này cần actor loop còn sống để ghi được)."""
        for task in (self.housekeeping_task, self.worker_task):
            if task is None:
                continue
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        await self.runner.stop()
        await self.events.publish(
            EventType.KERNEL_SHUTDOWN.value,
            source="paosd",
            payload={"version": _PAOS_VERSION, "uptime": time.monotonic() - self.started_at},
        )
        await self.store.stop()


async def build_daemon(  # noqa: PLR0915 — nối dây tuần tự, tăng theo số thành phần
    db_path: Path,
    workspace_root: Path | None = None,
    *,
    max_parallel: int = 3,
    resource_capacity: dict[str, int] | None = None,
    adapter_overrides: dict[str, Any] | None = None,
    energy_policy_path: Path | None = None,
    time_policy_path: Path | None = None,
    backup_dir: Path | None = None,
    housekeeping: bool = False,
) -> Daemon:
    """`workspace_root` mặc định `<repo>/workspace` cho daemon thật — test truyền
    `tmp_path` riêng để không ghi artifact vào cây thư mục repo thật.
    `housekeeping` bật vòng nền (lịch chạy, sao lưu, dọn thùng rác) — chỉ daemon thật bật.
    `max_parallel`/`resource_capacity` xem `apps/paosd/runner.py::Runner` (M1-3a).
    `adapter_overrides` ({provider_id: instance}) chỉ dùng cho test — thay
    adapter thật bằng adapter giả điều khiển được (`Registry.preload_adapter()`,
    M2-1), production code không truyền tham số này.

    `energy_policy_path`/`time_policy_path` — forward thẳng xuống `Runner.__init__()`
    (đã tự xử lý None -> không ghi đè Router). `None` (mặc định) nghĩa là
    "dùng policy THẬT" (`policies/energy.yaml`/`policies/time.yaml`) — production
    (`apps/paosd/__main__.py`) không truyền 2 tham số này nên hành vi KHÔNG đổi.
    Test đi qua `build_daemon()` truyền 2 đường dẫn không tồn tại để tránh flaky
    theo tải CPU máy thật (energy) hoặc NGÀY/GIỜ chạy CI thật (time) — trả nợ
    BL-023, xem `docs/backlog.md`, doc 19 P-M7-3."""
    started_at = time.monotonic()
    store = StateStore(db_path)
    await store.start()

    events = EventBus(store)
    directory = Directory(store)
    resolved_workspace_root = workspace_root or _REPO_ROOT / "workspace"
    registry = Registry(
        _REPO_ROOT / "capabilities",
        _REPO_ROOT / "providers",
        _REPO_ROOT / "workflows",
        _REPO_ROOT / "agents",
        rubrics_dir=_REPO_ROOT / "rubrics",
        # plugins_dir (P-M8-1, ADR-0018) — plugin CÀI ĐẶT (paosctl plugin
        # install, P-M8-2) nằm trong workspace/, KHÔNG gốc repo (khác
        # providers/agents/... built-in ở trên) — xem docstring
        # kernel/registry/registry.py::Registry.__init__.
        plugins_dir=resolved_workspace_root / "plugins",
        events=events,
    )
    registry.load()
    for provider_id, adapter in (adapter_overrides or {}).items():
        registry.preload_adapter(provider_id, adapter)
    # local.knowledge (P-M9-2, ADR-0036) — adapter cần KnowledgeStore/MemoryStore nên preload
    # tại đây thay vì Registry nạp động. Mục Memory L4 đã hết hạn được dọn mỗi lần khởi động
    # (BL-014, P-M9-3).
    memory_for_knowledge = MemoryStore(store, events)
    if "local.knowledge" not in (adapter_overrides or {}):
        registry.preload_adapter(
            "local.knowledge",
            KnowledgeProviderAdapter(KnowledgeStore(store, events), memory_for_knowledge),
        )
    await memory_for_knowledge.purge_expired()
    manager = ProcessManager(store, events)
    # PluginManager dựng TRƯỚC Runner (P-M8-2) — Router cần 1 callback gọi
    # thẳng `plugin_manager.disable()` khi phát hiện vượt `spend.max_per_job`
    # (doc 09 §5), nên PluginManager phải tồn tại trước khi Router (bên trong
    # Runner) được tạo. `create_app()` tái dùng CÙNG instance này cho
    # `paosctl plugin install/list/...` — không dựng 2 lần (khác CostEngine,
    # nhẹ hơn nên chấp nhận dựng lại được; PluginManager giữ tham chiếu tới
    # Registry đang sống, dựng 2 lần vẫn AN TOÀN nhưng không có lý do gì).
    plugin_manager = PluginManager(
        registry, events, PermissionGuard(store, events), resolved_workspace_root / "plugins"
    )

    async def _on_plugin_spend_exceeded(
        plugin_id: str, capability_ref: str, amount: float, max_allowed: float
    ) -> None:
        await plugin_manager.disable(
            plugin_id,
            f"vượt spend.max_per_job ở {capability_ref}: {amount:.2f} > {max_allowed:.2f}",
        )

    runner = Runner(
        manager,
        events,
        registry,
        store,
        resolved_workspace_root,
        max_parallel=max_parallel,
        resource_capacity=_CAPACITY if resource_capacity is None else resource_capacity,
        energy_policy_path=energy_policy_path,
        time_policy_path=time_policy_path,
        on_plugin_spend_exceeded=_on_plugin_spend_exceeded,
        directory=directory,
    )
    events.subscribe("runner", "kernel.process.created", runner.on_process_created)

    # DecisionEngine (P-M6-1, doc 06 §1.1/§1.3) — chọn workflow từ JobSpec khi
    # caller không truyền workflow_ref thẳng (apps/paosd/app.py::create_job).
    # 2 tên subscriber riêng cho record_outcome() — cùng lý do MemoryWriter/
    # KnowledgeExtractor bên dưới (EventBus.subscribe ánh xạ 1 tên -> ĐÚNG 1
    # pattern): completed/failed là 2 pattern khác nhau, cùng 1 handler.
    decision_engine = DecisionEngine(
        registry, store, events, _REPO_ROOT / "policies" / "intents.yaml"
    )
    events.subscribe(
        "decision_engine_completed", "kernel.process.completed", decision_engine.record_outcome
    )
    events.subscribe(
        "decision_engine_failed", "kernel.process.failed", decision_engine.record_outcome
    )

    # AI Manager (ADR-0068): đăng ký TRƯỚC events.start() để nhận bù event lỡ lúc daemon tắt.
    ai_manager = AiManager(
        store,
        manager,
        JobLauncher(manager, decision_engine, MediaStore(resolved_workspace_root)),
        directory,
        LessonBook(resolved_workspace_root),
    )
    for ending in ("completed", "failed", "cancelled"):
        events.subscribe(
            f"ai_manager_{ending}",
            f"kernel.process.{ending}",
            directory.scoped(ai_manager.on_process_ended),
        )

    # MemoryWriter (P-M5-2, doc 07 §2) — quan sát Event để tự học sở thích.
    # 2 tên subscriber riêng vì EventBus.subscribe() ánh xạ 1 tên -> ĐÚNG 1
    # pattern (kernel/events/bus.py::_subscribers dict) — không gộp được 2
    # pattern khác nhau dưới cùng 1 tên.
    memory_writer = MemoryWriter(MemoryStore(store, events))
    events.subscribe(
        "memory_writer_process",
        "kernel.process.created",
        directory.scoped(memory_writer.on_process_created),
    )
    events.subscribe(
        "memory_writer_edit",
        "quality.artifact.edited",
        directory.scoped(memory_writer.on_artifact_edited),
    )

    # KnowledgeExtractor (P-M5-3, doc 07 §4) — quan sát 3 event tạo-artifact
    # THẬT đã có caller (agents/planning|script|summarize), trích entity vào
    # Knowledge Graph. 3 tên subscriber riêng — cùng lý do 2 tên của
    # MemoryWriter ở trên (EventBus.subscribe ánh xạ 1 tên -> ĐÚNG 1 pattern),
    # cả 3 trỏ về CÙNG 1 handler (logic giống hệt nhau, chỉ khác nguồn event).
    knowledge_extractor = KnowledgeExtractor(
        KnowledgeStore(store, events), ArtifactStore(store, resolved_workspace_root)
    )
    events.subscribe(
        "knowledge_extractor_plan",
        "plan.created",
        directory.scoped(knowledge_extractor.on_artifact_event),
    )
    events.subscribe(
        "knowledge_extractor_script",
        "script.created",
        directory.scoped(knowledge_extractor.on_artifact_event),
    )
    events.subscribe(
        "knowledge_extractor_summary",
        "summary.created",
        directory.scoped(knowledge_extractor.on_artifact_event),
    )

    # ProviderCorrectionUpdater (P-M6-2, doc 06 §2.4) — "user.correction.made"
    # CHÍNH LÀ quality.artifact.edited đã có từ M4-3 (xem docstring
    # apps/paosd/provider_stats.py), phạt x3 provider đã sinh artifact bị sửa.
    provider_stats = ProviderStats(store)
    provider_correction = ProviderCorrectionUpdater(
        provider_stats, ArtifactStore(store, resolved_workspace_root)
    )
    events.subscribe(
        "provider_stats_correction",
        "quality.artifact.edited",
        directory.scoped(provider_correction.on_artifact_edited),
    )

    await events.start()  # giao lại event chưa dispatch cho từng subscriber (REL-01) —
    # quan trọng nếu daemon crash giữa lúc xử lý event chưa kịp xong.

    worker_task = asyncio.create_task(runner.worker_loop())

    # asyncio.Queue của Runner sống trong bộ nhớ, không sống sót qua restart —
    # khác với event catch-up ở trên (đã "delivered" nên không redeliver). Process
    # nào còn ở QUEUED từ phiên daemon trước phải đưa lại vào hàng đợi thủ công
    # (doc 19 P-M1-2). Process kẹt ở RUNNING lúc crash cũng đưa lại — Runner tự
    # nhận ra đây là resume (không transition lại) và chạy lại agent từ đầu
    # (doc 19 P-M1-4, Process = 1 agent nên không có tiến độ nội bộ để tiếp).
    for state in (ProcessState.QUEUED, ProcessState.RUNNING):
        stuck = await manager.list(state=state, every_scope=True)
        for process in stuck:
            await runner.enqueue_existing(process.process_id)

    await events.publish(
        EventType.KERNEL_STARTUP.value,
        source="paosd",
        payload={"version": _PAOS_VERSION, "uptime": 0},
    )

    app = create_app(
        manager,
        events,
        runner,
        store,
        resolved_workspace_root,
        decision_engine,
        registry,
        plugin_manager,
        BackupStore(db_path, resolved_workspace_root, backup_dir),
        directory,
        ai_manager,
    )
    return Daemon(
        store=store,
        events=events,
        registry=registry,
        manager=manager,
        runner=runner,
        app=app,
        started_at=started_at,
        worker_task=worker_task,
        housekeeping_task=asyncio.create_task(app.state.housekeeping()) if housekeeping else None,
    )
