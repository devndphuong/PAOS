"""paosd — daemon Kernel + HTTP API cục bộ. Toàn bộ mã HTTP sống ở đây (ADR-0021)."""

from __future__ import annotations

import json
from functools import partial
from pathlib import Path
from typing import Any

import aiosqlite
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from apps.paosd import build_id
from apps.paosd.ai_manager import AiManager
from apps.paosd.artifact_store import ArtifactNotEditable, ArtifactNotFound, ArtifactStore
from apps.paosd.backup import BackupStore
from apps.paosd.business_routes import register_business_routes
from apps.paosd.care_routes import register_care_routes
from apps.paosd.chatgpt_routes import register_chatgpt_routes
from apps.paosd.checkup import examine
from apps.paosd.control_routes import register_control_routes
from apps.paosd.cost_engine import CostEngine
from apps.paosd.dashboard import build_overview, build_registry, read_policies
from apps.paosd.data_routes import register_data_routes
from apps.paosd.decision_engine import DecisionEngine
from apps.paosd.erase_routes import register_erase_routes, register_tracking_routes
from apps.paosd.eraser import Eraser
from apps.paosd.flow_routes import register_flow_routes
from apps.paosd.housekeeping import run_forever
from apps.paosd.insights import Insights
from apps.paosd.knowledge_provider import query_topic
from apps.paosd.knowledge_store import KGEdge, KGNode, KnowledgeStore
from apps.paosd.launcher import JobLauncher
from apps.paosd.lesson_routes import LessonBook, register_lesson_routes
from apps.paosd.local_only import LocalOnly
from apps.paosd.manager_routes import register_manager_routes
from apps.paosd.media_routes import register_media_routes
from apps.paosd.media_store import MediaStore
from apps.paosd.memory_retriever import MemoryRetriever, RetrievedMemory
from apps.paosd.memory_store import MemoryItem, MemoryStore
from apps.paosd.notifier import Notifier
from apps.paosd.own_videos import OwnVideos
from apps.paosd.plugin_manager import PluginManager, PluginSummary
from apps.paosd.process_admin import ProcessAdmin
from apps.paosd.process_routes import register_process_routes
from apps.paosd.publisher import Publisher
from apps.paosd.records import Records
from apps.paosd.results import Results, register_result_routes
from apps.paosd.review_routes import register_review_routes
from apps.paosd.runner import Runner
from apps.paosd.scheduler import Scheduler
from apps.paosd.social_auth import SocialAuth
from apps.paosd.social_routes import register_social_routes
from apps.paosd.tenancy import BrandScope, Directory, brand_dir
from apps.paosd.toon_library import register_library_routes
from apps.paosd.toon_routes import register_toon_routes
from apps.paosd.tracking import Tracker
from apps.paosd.trash import Trash
from apps.paosd.vault import Vault
from apps.paosd.workspace_export import ExportFormatError, WorkspaceExporter
from kernel import clock
from kernel.errors import PaosError
from kernel.events.bus import EventBus, EventEnvelope
from kernel.events.types import EventType
from kernel.process.manager import Process, ProcessManager, ProcessState
from kernel.registry.registry import Registry
from kernel.state.db import StateStore
from providers.social import base as social
from sdk.preference import decide_promotion


class CreateJobRequest(BaseModel):
    intent: str
    spec: dict[str, Any] = {}
    name: str
    # Optional từ P-M6-1 (doc 19): thiếu -> DecisionEngine tự chọn theo `intent`
    # (policies/intents.yaml). Truyền thẳng vẫn hợp lệ — bỏ qua Decision Engine
    # hoàn toàn, đúng đường cũ M0-M5.
    workflow_ref: str | None = None
    priority: int = 5


class CreateJobResponse(BaseModel):
    process_id: str
    pid: int
    workflow_ref: str


class ReplayRequest(BaseModel):
    from_ts: str
    to_ts: str
    to_subscriber: str


class ReplayResponse(BaseModel):
    replayed: int


_UI_DIR = Path(__file__).parent / "ui"


class ProcessResponse(BaseModel):
    process_id: str
    pid: int
    job_id: str
    name: str
    workflow_ref: str
    state: str
    progress: float
    started_at: str | None
    ended_at: str | None
    error_code: str | None


class EventResponse(BaseModel):
    event_id: str
    seq: int
    type: str
    version: int
    ts: str
    source: str
    process_id: str | None
    task_id: str | None
    correlation_id: str | None
    causation_id: str | None
    payload: dict[str, Any]


class DeadLetterResponse(BaseModel):
    event_id: str
    subscriber: str
    attempts: int
    last_error: str | None
    type: str
    ts: str
    process_id: str | None


class DecisionResponse(BaseModel):
    decision_id: str
    scope: str
    question: str
    candidates: list[dict[str, Any]]
    chosen: str | None
    rationale: str
    policy_version: str | None
    created_at: str


class CostEntryResponse(BaseModel):
    provider_id: str | None
    capability: str | None
    unit: str | None
    qty: float | None
    amount: float
    currency: str
    estimated: bool
    at: str | None


class ProcessCostResponse(BaseModel):
    """`total` = tổng các dòng THỰC (estimated=False) — đúng con số hiện ở bảng Processes."""

    process_id: str
    currency: str
    total: float
    entries: list[CostEntryResponse]


class ArtifactSummaryResponse(BaseModel):
    artifact_id: str
    process_id: str
    type: str
    mime: str
    path: str
    created_at: str
    supersedes: str | None


class WorkspaceExportResponse(BaseModel):
    path: str
    table_rows: dict[str, int]
    memory_items: int
    artifact_files: int
    plugins: list[str]


class WorkspaceImportRequest(BaseModel):
    source: str


class WorkspaceImportResponse(BaseModel):
    memory_items: int
    rows_added: dict[str, int]
    artifact_files: int
    skipped: list[str]
    plugins_not_installed: list[str]


class ExplainResponse(BaseModel):
    process_id: str
    pid: int
    state: str
    trace: list[EventResponse]
    decisions: list[DecisionResponse]


class ArtifactResponse(BaseModel):
    artifact_id: str
    process_id: str
    type: str
    mime: str
    path: str
    content: str
    created_at: str
    binary: bool = False
    abs_path: str = ""


class ArtifactEditRequest(BaseModel):
    text: str


class ArtifactEditResponse(BaseModel):
    edited_artifact_id: str
    edit_rate: float


class MemoryItemResponse(BaseModel):
    memory_id: str
    tier: str
    scope_id: str | None
    kind: str | None
    key: str | None
    content: str
    confidence: float
    salience: float
    created_at: str
    last_used_at: str | None
    promotion: str
    expires_at: str | None = None
    score: float | None = None
    matched_via: str | None = None


class KGNodeResponse(BaseModel):
    node_id: str
    type: str
    label: str
    aliases: list[str]
    confidence: float
    first_seen: str
    last_seen: str


class KGEdgeResponse(BaseModel):
    edge_id: str
    src: str
    dst: str
    rel: str
    weight: float
    confidence: float
    provenance: dict[str, Any]
    created_at: str
    invalidated_at: str | None


class KGNodeDetailResponse(BaseModel):
    node: KGNodeResponse
    edges: list[KGEdgeResponse]


class KnowledgeSearchResponse(BaseModel):
    matched_topics: list[dict[str, Any]]
    findings: list[dict[str, Any]]
    snippets: list[dict[str, Any]]


class KGExportResponse(BaseModel):
    path: str
    node_count: int
    edge_count: int


class MemoryForgetResponse(BaseModel):
    memory_id: str
    forgotten: bool


class MemoryExportResponse(BaseModel):
    path: str
    count: int


class MemoryImportRequest(BaseModel):
    items: list[dict[str, Any]]


class MemoryImportResponse(BaseModel):
    count: int


class MonthlyReportResponse(BaseModel):
    year_month: str
    currency: str
    total_spent: float
    saved_cache: float
    saved_local: float
    total_saved: float


class PluginInstallRequest(BaseModel):
    path: str  # đường dẫn local đã có sẵn plugin.yaml — paosctl tự git clone
    # về 1 thư mục tạm TRƯỚC khi gọi (doc 12 §6, xem docstring plugin_manager.py)


class PluginPermissionsResponse(BaseModel):
    fs: dict[str, list[str]]
    network: dict[str, list[str]]
    exec: list[str]
    spend: dict[str, Any]


class PluginInstallResponse(BaseModel):
    plugin_id: str
    version: str
    paos_api_range: str
    compatible: bool
    permissions: PluginPermissionsResponse


class PluginSummaryResponse(BaseModel):
    plugin_id: str
    version: str
    status: str
    detail: str | None


class PluginDisableRequest(BaseModel):
    reason: str


def _to_plugin_install_response(preview: Any) -> PluginInstallResponse:
    return PluginInstallResponse(
        plugin_id=preview.plugin_id,
        version=preview.version,
        paos_api_range=preview.paos_api_range,
        compatible=preview.compatible,
        permissions=PluginPermissionsResponse(**preview.permissions),
    )


def _to_plugin_summary_response(summary: PluginSummary) -> PluginSummaryResponse:
    return PluginSummaryResponse(
        plugin_id=summary.plugin_id,
        version=summary.version,
        status=summary.status,
        detail=summary.detail,
    )


def _to_event_response(e: EventEnvelope) -> EventResponse:
    return EventResponse(
        event_id=e.event_id,
        seq=e.seq,
        type=e.type,
        version=e.version,
        ts=e.ts,
        source=e.source,
        process_id=e.process_id,
        task_id=e.task_id,
        correlation_id=e.correlation_id,
        causation_id=e.causation_id,
        payload=e.payload,
    )


async def _decisions_for_process(store: StateStore, process_id: str) -> list[DecisionResponse]:
    """doc 06 §1.1/§2.1 Decision Record — nguồn cho `paosctl explain --decisions`
    (P-M6-3). `candidates_json` NULL ở scope `cache_hit` (Router không xét ứng
    viên nào khi trúng cache, xem `Router._write_cache_hit_decision()`)."""

    async def _select(conn: aiosqlite.Connection) -> list[tuple[Any, ...]]:
        cursor = await conn.execute(
            "SELECT decision_id, scope, question, candidates_json, chosen, rationale, "
            "policy_version, created_at FROM decisions WHERE process_id = ? ORDER BY rowid",
            (process_id,),
        )
        return await cursor.fetchall()

    rows = await store.read(_select)
    return [
        DecisionResponse(
            decision_id=row[0],
            scope=row[1],
            question=row[2],
            candidates=json.loads(row[3]) if row[3] else [],
            chosen=row[4],
            rationale=row[5],
            policy_version=row[6],
            created_at=row[7],
        )
        for row in rows
    ]


class _UiFiles(StaticFiles):
    """Giao diện tĩnh luôn được trình duyệt hỏi lại (ETag): không còn cảnh đã cập nhật mà cửa sổ
    vẫn hiện nút cũ."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def _to_response(p: Process) -> ProcessResponse:
    return ProcessResponse(
        process_id=p.process_id,
        pid=p.pid,
        job_id=p.job_id,
        name=p.name,
        workflow_ref=p.workflow_ref,
        state=p.state.value,
        progress=p.progress,
        started_at=p.started_at,
        ended_at=p.ended_at,
        error_code=p.error_code,
    )


def _memory_item_response(
    item: MemoryItem, *, score: float | None, matched_via: str | None
) -> MemoryItemResponse:
    return MemoryItemResponse(
        memory_id=item.memory_id,
        tier=item.tier,
        scope_id=item.scope_id,
        kind=item.kind,
        key=item.key,
        content=item.content,
        confidence=item.confidence,
        salience=item.salience,
        created_at=item.created_at,
        last_used_at=item.last_used_at,
        promotion=decide_promotion(item.confidence).value,
        expires_at=item.expires_at,
        score=score,
        matched_via=matched_via,
    )


def _kg_node_response(n: KGNode) -> KGNodeResponse:
    return KGNodeResponse(
        node_id=n.node_id,
        type=n.type,
        label=n.label,
        aliases=n.aliases,
        confidence=n.confidence,
        first_seen=n.first_seen,
        last_seen=n.last_seen,
    )


def _kg_edge_response(e: KGEdge) -> KGEdgeResponse:
    return KGEdgeResponse(
        edge_id=e.edge_id,
        src=e.src,
        dst=e.dst,
        rel=e.rel,
        weight=e.weight,
        confidence=e.confidence,
        provenance=e.provenance,
        created_at=e.created_at,
        invalidated_at=e.invalidated_at,
    )


def create_app(  # noqa: PLR0915, PLR0917 — đăng ký route tăng tuyến tính theo số endpoint, không phải độ phức tạp; 8 tham số đều là dependency nhận từ ngoài (doc 04 §1), không nhóm gọn hơn được mà không mất rõ ràng
    manager: ProcessManager,
    events: EventBus,
    runner: Runner,
    store: StateStore,
    workspace_root: Path,
    decision_engine: DecisionEngine,
    registry: Registry,
    plugin_manager: PluginManager,
    backups: BackupStore,
    directory: Directory | None = None,
    ai_manager: AiManager | None = None,
) -> FastAPI:
    """Lớp mỏng dịch HTTP <-> Kernel API (doc 04 §1) — không chứa logic nghiệp vụ.
    `store`/`workspace_root` chỉ dùng để dựng `ArtifactStore` (P-M4-3) — cùng
    tiền lệ `Router` tự dựng `CacheStore` nội bộ (`apps/paosd/router.py`),
    không cần một tầng "wiring" riêng cho 1 DAO nhỏ. `MemoryRetriever` (P-M5-1)
    tái dùng `runner.router` — KHÔNG dựng Router thứ 2 song song. `KnowledgeStore`
    (P-M5-3) cùng vai trò — dựng tại chỗ, không qua wiring riêng. `decision_engine`
    (P-M6-1) KHÁC — nhận từ ngoài (`wiring.py::build_daemon()`), không dựng tại
    chỗ, vì cùng 1 instance còn phải subscribe `record_outcome()` cho
    kernel.process.completed/failed — dựng 2 lần sẽ tách rời instance đang chấm
    điểm khỏi instance đang học từ outcome. `registry`/`plugin_manager` (P-M8-2)
    CŨNG nhận từ ngoài, cùng lý do — `wiring.py::build_daemon()` đã dựng
    `plugin_manager` TRƯỚC Router (Router cần callback `on_plugin_spend_exceeded`
    gọi thẳng nó), dựng lại 1 instance khác ở đây sẽ tách rời khỏi cái Router
    đang dùng."""
    app = FastAPI(title="paosd")
    directory = directory or Directory(store)
    app.add_middleware(BrandScope, directory=directory)
    app.add_middleware(LocalOnly)  # thêm sau nên chạy trước
    trash = Trash(store, workspace_root, keep=False)  # xóa là mất thật, cả trên đĩa (ADR-0076)
    artifacts = ArtifactStore(store, workspace_root)
    register_data_routes(app, artifacts, workspace_root)
    media = MediaStore(workspace_root)
    register_business_routes(app, directory, Records(store), manager, store, media)
    register_media_routes(app, media, trash)
    register_flow_routes(app, workspace_root, trash)
    register_chatgpt_routes(app)
    register_toon_routes(app)
    register_library_routes(app, workspace_root, trash)
    memory_store = MemoryStore(store, events)
    knowledge_store = KnowledgeStore(store, events)
    memory_retriever = MemoryRetriever(store, memory_store, runner.router, knowledge_store)
    # CostEngine dựng tại chỗ, cùng lý do ArtifactStore/MemoryStore/KnowledgeStore
    # ở trên — chỉ cần `monthly_report()` (P-M7-3), Router đã tự dựng instance
    # riêng của nó cho estimate/record_actual/check_budget (không dùng chung,
    # cùng tinh thần CacheStore).
    cost_engine = CostEngine(store)
    admin = ProcessAdmin(store, workspace_root, trash)
    register_process_routes(app, admin)
    launcher = JobLauncher(manager, decision_engine, media)
    book = LessonBook(workspace_root)
    register_lesson_routes(app, book)
    ai_manager = ai_manager or AiManager(store, manager, launcher, directory, book)
    register_manager_routes(app, ai_manager)
    scheduler = Scheduler(store, launcher, directory)
    register_care_routes(app, scheduler, trash, backups)
    register_control_routes(app, runner, partial(examine, store, runner, backups, workspace_root))
    records, vault = Records(store), Vault(store)
    auth = SocialAuth(records, vault, social.client)
    publisher = Publisher(
        store=store,
        records=records,
        auth=auth,
        vault=vault,
        directory=directory,
        workspace=workspace_root,
        http=social.client,
    )
    insights = Insights(
        store=store, records=records, auth=auth, directory=directory, http=social.client
    )
    ai_manager.learn_from(insights.weigh)
    own = OwnVideos(store, records, publisher, workspace_root, directory)
    register_social_routes(
        app, auth, publisher, insights, records, workspace=workspace_root, own=own
    )
    eraser = Eraser(
        store=store,
        records=records,
        processes=manager,
        runner=runner,
        admin=admin,
        manager=ai_manager,
        own=own,
        directory=directory,
        vault=vault,
        root=workspace_root,
    )
    notifier = Notifier(store)
    register_result_routes(app, Results(records, publisher, ai_manager, directory))
    register_review_routes(app, workspace_root, trash, eraser.project_runs)
    register_erase_routes(app, eraser, trash)
    register_tracking_routes(app, Tracker(store, records, manager, runner, ai_manager), notifier)
    app.state.publisher, app.state.insights = publisher, insights
    app.state.notifier, app.state.workspace = notifier, workspace_root
    app.state.housekeeping = partial(
        run_forever,
        scheduler,
        backups,
        trash,
        runner,
        ai_manager,
        publisher=publisher,
        notifier=notifier,
        posting_loop=partial(publisher.run_forever, insights.beat),
    )

    @app.post("/v1/jobs", response_model=CreateJobResponse)
    async def create_job(body: CreateJobRequest) -> CreateJobResponse:
        try:
            process = await launcher.launch(
                intent=body.intent,
                spec=body.spec,
                name=body.name,
                workflow_ref=body.workflow_ref,
                priority=body.priority,
            )
        except PaosError as exc:
            raise HTTPException(status_code=400, detail=exc.to_dict()) from exc
        return CreateJobResponse(
            process_id=process.process_id, pid=process.pid, workflow_ref=process.workflow_ref
        )

    @app.get("/v1/processes", response_model=list[ProcessResponse])
    async def list_processes(state: str | None = None) -> list[ProcessResponse]:
        parsed_state: ProcessState | None = None
        if state is not None:
            try:
                parsed_state = ProcessState(state)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"state không hợp lệ: {state}") from exc
        processes = await manager.list(state=parsed_state)
        return [_to_response(p) for p in processes]

    @app.get("/v1/processes/{pid}", response_model=ProcessResponse)
    async def get_process(pid: int) -> ProcessResponse:
        process = await manager.get_by_pid(pid)
        if process is None:
            raise HTTPException(status_code=404, detail=f"Process pid={pid} không tồn tại")
        return _to_response(process)

    @app.get("/v1/processes/{pid}/explain", response_model=ExplainResponse)
    async def explain(pid: int) -> ExplainResponse:
        process = await manager.get_by_pid(pid)
        if process is None:
            raise HTTPException(status_code=404, detail=f"Process pid={pid} không tồn tại")
        trace = await events.events_for_process(process.process_id)
        decisions = await _decisions_for_process(store, process.process_id)
        return ExplainResponse(
            process_id=process.process_id,
            pid=process.pid,
            state=process.state.value,
            trace=[_to_event_response(e) for e in trace],
            decisions=decisions,
        )

    @app.post("/v1/processes/{pid}/cancel", response_model=ProcessResponse)
    async def cancel_process(pid: int) -> ProcessResponse:
        process = await manager.get_by_pid(pid)
        if process is None:
            raise HTTPException(status_code=404, detail=f"Process pid={pid} không tồn tại")
        try:
            updated = await runner.cancel(process.process_id)
        except PaosError as exc:
            raise HTTPException(status_code=400, detail=exc.to_dict()) from exc
        return _to_response(updated)

    @app.get("/v1/events", response_model=list[EventResponse])
    async def list_events(
        pid: int | None = None, since_seq: int = 0, tail: int | None = None
    ) -> list[EventResponse]:
        process_id: str | None = None
        if pid is not None:
            process = await manager.get_by_pid(pid)
            if process is None:
                raise HTTPException(status_code=404, detail=f"Process pid={pid} không tồn tại")
            process_id = process.process_id
        trace = await events.events_since(since_seq, process_id)
        if process_id is None:  # chỉ event của việc thuộc thương hiệu này, và của chính hệ thống
            mine = {p.process_id for p in await manager.list()}
            trace = [e for e in trace if e.process_id in mine or e.type.startswith("kernel.s")]
        if tail is not None:  # `tail=N` → N event MỚI NHẤT (giao diện Sự kiện, ADR-0037)
            trace = trace[-max(tail, 0) :] if tail else []
        return [_to_event_response(e) for e in trace]

    @app.get("/v1/events/dead-letters", response_model=list[DeadLetterResponse])
    async def dead_letters() -> list[DeadLetterResponse]:
        rows = await events.dead_letters()
        return [DeadLetterResponse(**row) for row in rows]

    @app.post("/v1/events/replay", response_model=ReplayResponse)
    async def replay_events(body: ReplayRequest) -> ReplayResponse:
        try:
            count = await events.replay(body.from_ts, body.to_ts, body.to_subscriber)
        except PaosError as exc:
            raise HTTPException(status_code=400, detail=exc.to_dict()) from exc
        return ReplayResponse(replayed=count)

    @app.get("/v1/processes/{pid}/cost", response_model=ProcessCostResponse)
    async def process_cost(pid: int) -> ProcessCostResponse:
        """P-M8-4 — nguồn cho ô "Chi phí" của UI: từng dòng cost_entries, tổng = số hiển thị."""
        process = await manager.get_by_pid(pid)
        if process is None:
            raise HTTPException(status_code=404, detail=f"Process pid={pid} không tồn tại")
        entries = await cost_engine.entries_for_process(process.process_id)
        real = [e for e in entries if not e["estimated"]]
        currency = real[0]["currency"] if real else (entries[0]["currency"] if entries else "JPY")
        return ProcessCostResponse(
            process_id=process.process_id,
            currency=currency,
            total=sum(e["amount"] for e in real),
            entries=[CostEntryResponse(**e) for e in entries],
        )

    @app.get("/v1/artifacts", response_model=list[ArtifactSummaryResponse])
    async def list_artifacts(
        process_id: str | None = None, limit: int = 100
    ) -> list[ArtifactSummaryResponse]:
        """P-M8-4 — màn Projects: metadata artifact + `supersedes` (cây phiên bản)."""
        pairs = await artifacts.list_for(process_id, limit=min(max(limit, 1), 500))
        return [
            ArtifactSummaryResponse(
                artifact_id=r.artifact_id,
                process_id=r.process_id,
                type=r.type,
                mime=r.mime,
                path=r.path,
                created_at=r.created_at,
                supersedes=sup,
            )
            for r, sup in pairs
        ]

    @app.get("/v1/artifacts/{artifact_id}", response_model=ArtifactResponse)
    async def get_artifact(artifact_id: str) -> ArtifactResponse:
        record = await artifacts.get(artifact_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"Artifact '{artifact_id}' không tồn tại")
        binary = False
        try:
            content = await artifacts.read_content(record)
        except ArtifactNotEditable:  # video/ảnh/audio: không có text, UI dùng /raw
            content, binary = "", True
        return ArtifactResponse(
            binary=binary,
            abs_path=str((workspace_root / record.path).resolve()),
            artifact_id=record.artifact_id,
            process_id=record.process_id,
            type=record.type,
            mime=record.mime,
            path=record.path,
            content=content,
            created_at=record.created_at,
        )

    @app.post("/v1/artifacts/{artifact_id}/edited", response_model=ArtifactEditResponse)
    async def edit_artifact(artifact_id: str, body: ArtifactEditRequest) -> ArtifactEditResponse:
        """doc 08 §5, doc 13 M4 exit criteria — ghi `edit_rate` khi người dùng
        tự tay sửa 1 artifact. Đây là tín hiệu KHÁCH QUAN, không phải điểm
        rubric — apps/paosd/artifact_store.py::record_edit() làm toàn bộ việc
        đo lường + ghi bản artifact mới (supersedes)."""
        try:
            result = await artifacts.record_edit(artifact_id, body.text)
        except ArtifactNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ArtifactNotEditable as exc:
            raise HTTPException(status_code=415, detail=str(exc)) from exc
        record = await artifacts.get(artifact_id)
        await events.publish(
            EventType.ARTIFACT_EDITED.value,
            source="paosd",
            payload={
                "artifact_id": artifact_id,
                "edited_artifact_id": result.edited_artifact_id,
                "edit_rate": round(result.edit_rate, 4),
            },
            process_id=record.process_id if record else None,
        )
        return ArtifactEditResponse(
            edited_artifact_id=result.edited_artifact_id, edit_rate=result.edit_rate
        )

    @app.get("/v1/memory", response_model=list[MemoryItemResponse])
    async def query_memory(
        tier: str | None = None, q: str | None = None, key: str | None = None, limit: int = 20
    ) -> list[MemoryItemResponse]:
        """doc 04 §1 — truy vấn memory. `q` có → chạy truy hồi lai thật (doc 07
        §3, cần gọi `text.embed@1`); không có `q` → chỉ liệt kê theo `tier`
        (duyệt thô, không cần embed, đúng vai trò `paosctl memory list`)."""
        if q:
            results: list[RetrievedMemory] = await memory_retriever.search(q, tier=tier, key=key)
            return [
                _memory_item_response(r.item, score=r.score, matched_via=r.matched_via)
                for r in results
            ]
        if tier is None:
            raise HTTPException(status_code=400, detail="Cần ít nhất 'tier' hoặc 'q'")
        items = await memory_store.list_by_tier(tier, limit=limit)
        return [_memory_item_response(i, score=None, matched_via=None) for i in items]

    @app.get("/v1/memory/{memory_id}", response_model=MemoryItemResponse)
    async def get_memory_item(memory_id: str) -> MemoryItemResponse:
        """doc 07 §6 — `paosctl memory show <id>`."""
        item = await memory_store.get(memory_id)
        if item is None:
            raise HTTPException(status_code=404, detail=f"Memory '{memory_id}' không tồn tại")
        return _memory_item_response(item, score=None, matched_via=None)

    @app.delete("/v1/memory/{memory_id}", response_model=MemoryForgetResponse)
    async def forget_memory(memory_id: str) -> MemoryForgetResponse:
        """doc 07 §6, ADR-0029 — `paosctl memory forget <id>`. XÓA CỨNG THẬT,
        không qua Trash (ngoại lệ có chủ đích với ADR-0012, xem ADR-0029)."""
        forgotten = await memory_store.forget(memory_id)
        if not forgotten:
            raise HTTPException(status_code=404, detail=f"Memory '{memory_id}' không tồn tại")
        return MemoryForgetResponse(memory_id=memory_id, forgotten=True)

    @app.post("/v1/memory/export", response_model=MemoryExportResponse)
    async def export_memory() -> MemoryExportResponse:
        """doc 07 §6 — "Xuất toàn bộ memory dạng JSON để bạn tự soi và tự
        sửa". THỦ CÔNG, cùng tiền lệ `/v1/knowledge/export` (P-M5-3)."""
        items = await memory_store.export_json()
        out_path = brand_dir(workspace_root) / "memory" / "export.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        return MemoryExportResponse(
            path=str(out_path.relative_to(workspace_root)), count=len(items)
        )

    @app.post("/v1/memory/import", response_model=MemoryImportResponse)
    async def import_memory(body: MemoryImportRequest) -> MemoryImportResponse:
        """doc 07 §6 — nhập lại JSON đã xuất (và có thể đã tự sửa tay).
        Client (`paosctl memory import <file>`) đọc file cục bộ rồi gửi mảng
        item qua đây — server không tự đọc file theo đường dẫn (tránh path
        traversal, nhất quán `AgentContext.write_artifact` đã có)."""
        count = await memory_store.import_json(body.items)
        return MemoryImportResponse(count=count)

    @app.get("/v1/knowledge/nodes", response_model=list[KGNodeResponse])
    async def list_kg_nodes(type: str | None = None, limit: int = 100) -> list[KGNodeResponse]:
        """doc 07 §4 — duyệt Knowledge Graph. `paosctl knowledge list`."""
        nodes = await knowledge_store.list_nodes(type=type, limit=limit)
        return [_kg_node_response(n) for n in nodes]

    @app.get("/v1/knowledge/search", response_model=KnowledgeSearchResponse)
    async def search_knowledge(topic: str, limit: int = 10) -> KnowledgeSearchResponse:
        """P-M9-3 — hỏi KG + Memory L4 (chưa hết hạn) theo chủ đề: tri thức đã biết, mỗi ý kèm
        nguồn và thời điểm lấy. Đây cũng là lệnh Research Agent dùng để KHÔNG nghiên cứu lại.
        `paosctl knowledge search`."""
        result = await query_topic(knowledge_store, memory_store, topic, limit)
        return KnowledgeSearchResponse(**result)

    @app.get("/v1/knowledge/nodes/{node_id}", response_model=KGNodeDetailResponse)
    async def get_kg_node(node_id: str) -> KGNodeDetailResponse:
        """1 node kèm mọi cạnh chạm nó (cả 2 chiều) — `paosctl knowledge show`,
        trả lời "vì sao PAOS biết cái này" (doc 07 §4.4, provenance)."""
        node = await knowledge_store.get_node(node_id)
        if node is None:
            raise HTTPException(status_code=404, detail=f"Node '{node_id}' không tồn tại")
        edges = await knowledge_store.edges_for_node(node_id)
        return KGNodeDetailResponse(
            node=_kg_node_response(node), edges=[_kg_edge_response(e) for e in edges]
        )

    @app.post("/v1/knowledge/export", response_model=KGExportResponse)
    async def export_kg() -> KGExportResponse:
        """doc 07 §4.4 — xuất `knowledge/graph.jsonld`. THỦ CÔNG (doc 18 §8:
        "chạy thủ công thay vì lịch tự động" — không có scheduler infra tới
        trước M7), gọi qua `paosctl knowledge export`."""
        graph = await knowledge_store.export_jsonld()
        out_path = brand_dir(workspace_root) / "knowledge" / "graph.jsonld"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
        return KGExportResponse(
            path=str(out_path.relative_to(workspace_root)),
            node_count=len(graph["@graph"]),
            edge_count=len(graph["kg_edges"]),
        )

    @app.get("/v1/reports/monthly", response_model=MonthlyReportResponse)
    async def monthly_report(month: str | None = None) -> MonthlyReportResponse:
        """doc 13 M7 exit criteria "Báo cáo tháng: đã tiêu bao nhiêu, tiết kiệm
        bao nhiêu nhờ local + cache" (doc 06 §3.4, P-M7-3). `month` mặc định
        tháng hiện tại (UTC, cùng `clock.now()` — không có cấu hình timezone
        local, ADR-0031)."""
        year_month = month or clock.now().strftime("%Y-%m")
        try:
            report = await cost_engine.monthly_report(year_month)
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=f"month không hợp lệ: {year_month}"
            ) from exc
        return MonthlyReportResponse(
            year_month=report.year_month,
            currency=report.currency,
            total_spent=report.total_spent,
            saved_cache=report.saved_cache,
            saved_local=report.saved_local,
            total_saved=report.saved_cache + report.saved_local,
        )

    @app.get("/v1/plugins/inspect", response_model=PluginInstallResponse)
    async def inspect_plugin(path: str) -> PluginInstallResponse:
        """Doc 09 §2 "hiển thị quyền yêu cầu" TRƯỚC khi duyệt — `paosctl plugin
        install` gọi endpoint này trước, hiện quyền cho người dùng, RỒI mới
        gọi `POST /v1/plugins` nếu người dùng `click.confirm()` đồng ý."""
        try:
            preview = plugin_manager.inspect(Path(path))
        except PaosError as exc:
            raise HTTPException(status_code=400, detail=exc.to_dict()) from exc
        return _to_plugin_install_response(preview)

    @app.post("/v1/plugins", response_model=PluginInstallResponse)
    async def install_plugin(body: PluginInstallRequest) -> PluginInstallResponse:
        try:
            preview = await plugin_manager.install(Path(body.path))
        except PaosError as exc:
            raise HTTPException(status_code=400, detail=exc.to_dict()) from exc
        return _to_plugin_install_response(preview)

    @app.get("/v1/plugins", response_model=list[PluginSummaryResponse])
    async def list_plugins() -> list[PluginSummaryResponse]:
        return [_to_plugin_summary_response(s) for s in plugin_manager.list_all()]

    @app.delete("/v1/plugins/{plugin_id}")
    async def uninstall_plugin(plugin_id: str) -> dict[str, str]:
        try:
            await plugin_manager.uninstall(plugin_id)
        except PaosError as exc:
            raise HTTPException(status_code=404, detail=exc.to_dict()) from exc
        return {"plugin_id": plugin_id, "status": "removed"}

    @app.post("/v1/plugins/{plugin_id}/enable")
    async def enable_plugin(plugin_id: str) -> dict[str, str]:
        try:
            await plugin_manager.enable(plugin_id)
        except PaosError as exc:
            raise HTTPException(status_code=404, detail=exc.to_dict()) from exc
        return {"plugin_id": plugin_id, "status": "enabled"}

    @app.post("/v1/plugins/{plugin_id}/disable")
    async def disable_plugin(plugin_id: str, body: PluginDisableRequest) -> dict[str, str]:
        try:
            await plugin_manager.disable(plugin_id, body.reason)
        except PaosError as exc:
            raise HTTPException(status_code=404, detail=exc.to_dict()) from exc
        return {"plugin_id": plugin_id, "status": "disabled"}

    workspace_exporter = WorkspaceExporter(store, memory_store, knowledge_store, workspace_root)

    @app.post("/v1/workspace/export", response_model=WorkspaceExportResponse)
    async def export_workspace() -> WorkspaceExportResponse:
        """P-M8-5, ADR-0035 — ghi thư mục xuất định dạng mở vào `workspace/exports/`.
        Không nhận đường dẫn từ client (không có bề mặt path traversal)."""
        result = await workspace_exporter.export()
        return WorkspaceExportResponse(
            path=result.path.relative_to(workspace_root).as_posix(),
            table_rows=result.table_rows,
            memory_items=result.memory_items,
            artifact_files=result.artifact_files,
            plugins=result.plugins,
        )

    @app.post("/v1/workspace/import", response_model=WorkspaceImportResponse)
    async def import_workspace(body: WorkspaceImportRequest) -> WorkspaceImportResponse:
        """P-M8-5 — nạp lại memory/KG/artifact từ 1 thư mục xuất. `source` là đường dẫn
        trên CHÍNH máy này (daemon chỉ nghe 127.0.0.1, ADR-0021 — cùng mức tin cậy với
        việc chạy `paosctl`); đường dẫn artifact BÊN TRONG bản xuất được chặn `..`."""
        try:
            result = await workspace_exporter.import_dir(Path(body.source))
        except ExportFormatError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return WorkspaceImportResponse(
            memory_items=result.memory_items,
            rows_added=result.rows_added,
            artifact_files=result.artifact_files,
            skipped=result.skipped,
            plugins_not_installed=result.plugins_not_installed,
        )

    @app.get("/v1/overview")
    async def overview() -> dict[str, Any]:
        """Số liệu tổng quan cho màn hình đầu tiên của giao diện (ADR-0037) — chỉ đọc."""
        monthly = await monthly_report()
        return await build_overview(store, registry, workspace_root, monthly.model_dump())

    @app.get("/v1/registry")
    async def registry_view(health: bool = False) -> dict[str, Any]:
        """Capability / provider / agent / workflow / plugin đang nạp. `health=true` hỏi sức khỏe
        từng provider (timeout 2s mỗi cái) — mặc định tắt để trang mở nhanh."""
        return await build_registry(registry, with_health=health)

    @app.get("/v1/policies")
    async def policies() -> dict[str, str]:
        """Nội dung `policies/*.yaml` (chỉ đọc; sửa file là có hiệu lực ngay, hot reload)."""
        return read_policies()

    # Chụp MỘT LẦN lúc khởi động: là mã mà tiến trình này đang thật sự chạy.
    running_build = build_id.current()

    @app.get("/v1/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "build": running_build, "ui": build_id.screens()}

    # UI v1 (ADR-0017, P-M8-4) — mount SAU mọi route /v1/* để không che API; cùng
    # origin nên fetch() không cần CORS. Thư mục tĩnh nằm cạnh file này.
    app.mount("/", _UiFiles(directory=_UI_DIR, html=True), name="ui")

    return app
