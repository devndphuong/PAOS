"""SDK cho người viết Agent (doc 04 §3, doc 12 §3) — lát cắt 5a (doc 19 P-M0-5),
mở rộng đầy đủ ở P-M3-1 (doc 19).

Độc lập hoàn toàn với kernel/ — cùng lý do đã áp dụng cho sdk/provider.py:
agents/ bị cấm import kernel/ kể cả GIÁN TIẾP qua sdk/ (.importlinter
"agent-chi-dung-sdk" kiểm đường phụ thuộc bắc cầu). Việc nối AgentContext
với StateStore thật là trách nhiệm của apps/ (tầng cao nhất, được phép
import mọi tầng) — AgentContext chỉ nhận các callback đã cấu hình sẵn
(`persist_artifact`, `report_progress`, `write_checkpoint`...), không tự
import kernel.state.db.

ID artifact dùng thẳng thư viện `ulid` (không qua kernel/ids.py — bản đó có
thêm StrictMonotonicPolicy cho event_seq, không cần thiết ở đây). Timestamp
dùng datetime.now(UTC) trực tiếp, không qua kernel/clock.py — artifact
không nằm trên đường quyết định tính-tất-định như Event (doc 08 §7.3), nên
không cần injectable clock ở M0.

P-M3-1: manifest thêm resources/quality_rubric/max_retries/timeout_sec/
checkpointable/listens (doc 04 §3.2, "chừa cột" — cùng tiền lệ đã áp dụng
cho ProviderManifest.resources ở M0, Router mới thật sự ĐỌC resources ở
M2-3). Protocol thêm resume() (bắt buộc có mặt, chỉ agent có checkpointable:
true mới thực sự được Runner gọi tới — agent không checkpoint được có thể
raise AgentError NOT_IMPLEMENTED trong thân resume(), xem SummarizeAgent).
AgentContext thêm progress()/checkpoint() — 2 callback mới có giá trị mặc
định no-op để không phá vỡ chỗ khởi tạo AgentContext trực tiếp trong test
cũ (tests/sdk, tests/agents/summarize) chưa quan tâm tới progress/checkpoint.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import ulid
import yaml

from sdk.provider import ErrorCode

_PROGRESS_MIN = 0.0
_PROGRESS_MAX = 100.0


@dataclass(frozen=True)
class Artifact:
    """doc 03 §2.4 — bất biến, sửa = tạo bản mới có supersedes (ADR-0013)."""

    artifact_id: str
    process_id: str
    task_id: str | None
    type: str
    path: str
    mime: str
    sha256: str
    bytes: int
    produced_by: dict[str, str]
    supersedes: str | None
    created_at: str


class AgentError(Exception):
    """Lỗi phía Agent SDK — độc lập PaosError, cùng lý do ProviderError (xem module docstring).
    Dùng chung ErrorCode với sdk/provider.py — cùng gói sdk/, không phạm ranh giới."""

    def __init__(self, code: ErrorCode, message: str, *, hint: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint


@dataclass(frozen=True)
class AgentManifest:
    """doc 04 §3.2, đầy đủ từ P-M3-1. resources/max_retries/timeout_sec đã
    khai báo nhưng CHƯA có caller enforce ở lát này (Runner hiện không đọc
    timeout_sec, Scheduler hiện không giữ resources riêng cho Agent — chỉ
    Provider/Router mới giữ resource token, doc 19 P-M1-3a) — "chừa cột,
    đừng chừa code" (doc 18 §10), cùng tiền lệ ProviderManifest.resources.
    checkpointable=True là điều kiện DUY NHẤT để Runner gọi resume() thay vì
    chạy lại initialize()..execute() từ đầu (doc 04 §3.1)."""

    agent_id: str
    version: int
    needs: list[str]
    produces: list[str]
    capabilities: list[str]  # AgentContext.call() cưỡng chế danh sách này — xem docstring class
    emits: list[str]
    listens: list[str] = field(default_factory=list)
    resources: list[str] = field(default_factory=list)
    quality_rubric: str | None = None
    max_retries: int = 3
    timeout_sec: int = 600
    checkpointable: bool = False


def load_agent_manifest(path: Path) -> AgentManifest:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return AgentManifest(
        agent_id=data["id"],
        version=data["version"],
        needs=data.get("needs", []),
        produces=data.get("produces", []),
        capabilities=data.get("capabilities", []),
        emits=data.get("emits", []),
        listens=data.get("listens", []),
        resources=data.get("resources", []),
        quality_rubric=data.get("quality_rubric"),
        max_retries=data.get("max_retries", 3),
        timeout_sec=data.get("timeout_sec", 600),
        checkpointable=data.get("checkpointable", False),
    )


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    reason: str | None = None


@dataclass(frozen=True)
class Plan:
    prompt: str
    task_class: str | None = None
    # "chừa cột" (doc 18 §10, cùng tiền lệ AgentManifest.resources ở M0) — dữ
    # liệu có cấu trúc cần mang từ think() sang execute() mà không gói gọn
    # được trong 1 chuỗi prompt (P-M4-2, agents/review/: cần cả RubricSpec lẫn
    # text gốc, không chỉ 1 prompt). Agent cũ không set field này, mặc định
    # rỗng — hoàn toàn tương thích ngược.
    context: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExecResult:
    data: dict[str, Any]


@dataclass(frozen=True)
class ReviewResult:
    passed: bool
    reason: str | None = None


class Agent(Protocol):
    """doc 04 §3.1 — 6 bước bắt buộc + resume() (P-M3-1). resume() chỉ được
    Runner gọi khi `manifest.checkpointable` là True VÀ có checkpoint từ lần
    chạy trước (process crash giữa RUNNING, restart) — agent không checkpoint
    được (mặc định) không cần resume() thật, có thể raise ngay (xem
    SummarizeAgent.resume)."""

    manifest: AgentManifest

    async def initialize(self, ctx: AgentContext) -> None: ...
    async def validate(self, inputs: dict[str, Any]) -> ValidationResult: ...
    async def think(self, inputs: dict[str, Any]) -> Plan: ...
    async def execute(self, plan: Plan) -> ExecResult: ...
    async def review(self, result: ExecResult) -> ReviewResult: ...
    async def publish(self, result: ExecResult) -> list[Artifact]: ...
    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult: ...


ArtifactFolder = Callable[[], Awaitable[str]]
PersistArtifact = Callable[[Artifact], Awaitable[None]]
# (capability_ref, payload, exclude_provider, contains_private_l3) ->
# (result, chosen_provider_id).
# `exclude_provider` thêm ở P-M4-2 (ADR-0008, RSK-10) — Router cưỡng chế LLM
# judge không được dùng CÙNG provider đã sinh ra artifact đang bị chấm.
# `chosen_provider_id` cho AgentContext biết ai đã phục vụ lượt gọi vừa rồi
# (AgentContext.last_provider_id) — cần để Script Agent tự ghi lại provider
# đã sinh ra mình, cho Review Agent loại trừ đúng ở lượt review kế tiếp.
# `contains_private_l3` thêm ở P-M5-4 (doc 07 §6, doc 09 §7) — Privacy Filter:
# Agent tự khai payload đang gửi có mang Memory L3 riêng tư hay không, Router
# chặn vô điều kiện mọi provider `class: cloud` khi True (xem apps/paosd/
# router.py::Router._classify()). Callable type không hỗ trợ default cho
# riêng tham số này — AgentContext.call() (bên dưới) cung cấp default `False`
# ở TẦNG GỌI, nên 8 Agent thật hôm nay không cần sửa gì.
CallCapability = Callable[
    [str, dict[str, Any], "str | None", bool], Awaitable[tuple[dict[str, Any], "str | None"]]
]
EmitEvent = Callable[[str, dict[str, Any]], Awaitable[None]]
ReportProgress = Callable[[float, str], Awaitable[None]]
WriteCheckpoint = Callable[[dict[str, Any]], Awaitable[int]]


async def _noop_report_progress(pct: float, message: str) -> None:
    pass


async def _noop_write_checkpoint(state: dict[str, Any]) -> int:
    return 0


def _copy_with_hash(source: Path, target: Path) -> tuple[str, int]:
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    with source.open("rb") as src, target.open("wb") as dst:
        while chunk := src.read(1 << 20):
            digest.update(chunk)
            dst.write(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


_TYPE_SUBDIRS = {  # video nằm ngay thư mục gốc của việc
    "image": "hinh-anh",
    "voice": "am-thanh",
    "audio": "am-thanh",
    "plan": "kich-ban",
    "script": "kich-ban",
    "subtitle": "kich-ban",
    "storyboard": "storyboard",
    "report": "storyboard",
    "preview": "previews",
    "board": "anh-phong-cach",
    "short": "ban-ngan",
    "tryon": "nguoi-mau",
    "cutout": "tach-nen",
}


class AgentContext:
    """`call()` cưỡng chế theo `manifest.capabilities` — nhưng ở M0 đây là cưỡng
    chế PHÍA SDK, chưa phải Kernel: chưa có Capability Router (M2) làm cổng
    chặn không thể vượt qua. Đủ dùng cho M0, KHÔNG chống được agent cố tình đi
    vòng qua AgentContext. Cưỡng chế thật (không thể lách) là ở M2.
    """

    def __init__(
        self,
        *,
        process_id: str,
        task_id: str | None,
        workspace_dir: Path,
        agent_id: str,
        prompts_dir: Path,
        manifest: AgentManifest,
        persist_artifact: PersistArtifact,
        call_capability: CallCapability,
        emit_event: EmitEvent,
        report_progress: ReportProgress = _noop_report_progress,
        write_checkpoint: WriteCheckpoint = _noop_write_checkpoint,
        artifact_folder: ArtifactFolder | None = None,
    ) -> None:
        self._process_id = process_id
        self._task_id = task_id
        self._workspace_dir = workspace_dir
        self._artifact_folder = artifact_folder
        self._agent_id = agent_id
        self._prompts_dir = prompts_dir
        self._manifest = manifest
        self._persist_artifact = persist_artifact
        self._call_capability = call_capability
        self._emit_event = emit_event
        self._report_progress = report_progress
        self._write_checkpoint = write_checkpoint
        self._last_provider_id: str | None = None
        self._last_task_class: str | None = None

    async def call(
        self,
        capability_ref: str,
        payload: dict[str, Any],
        *,
        exclude_provider: str | None = None,
        contains_private_l3: bool = False,
    ) -> dict[str, Any]:
        """`contains_private_l3` (P-M5-4) — đánh dấu payload này mang nội
        dung Memory L3 riêng tư (đã đọc từ MemoryRetriever/MemoryStore và
        nhúng vào prompt), để Router chặn vô điều kiện mọi provider `class:
        cloud` (doc 07 §6). Mặc định `False` — hôm nay chưa Agent nào thật sự
        đọc lại L3 để dùng (docs/backlog.md BL-015), nên đây là hạ tầng SẴN
        SÀNG cho caller tương lai, không đổi hành vi Agent hiện có."""
        if capability_ref not in self._manifest.capabilities:
            raise AgentError(
                ErrorCode.PERMISSION_DENIED,
                f"Agent {self._manifest.agent_id} không khai báo capability {capability_ref}",
                hint=f"Thêm '{capability_ref}' vào capabilities trong manifest.yaml của agent",
            )
        result, provider_id = await self._call_capability(
            capability_ref, payload, exclude_provider, contains_private_l3
        )
        self._last_provider_id = provider_id
        self._last_task_class = payload.get("task_class")
        return result

    @property
    def last_provider_id(self) -> str | None:
        """Provider đã phục vụ lượt `call()` gần nhất (P-M4-2) — Script Agent
        dùng để tự ghi lại `generator_provider` vào `ExecResult.data`, cho
        Review Agent loại trừ đúng provider đó (ADR-0008, `exclude_provider`).
        `None` nếu chưa gọi `call()` lần nào."""
        return self._last_provider_id

    @property
    def last_task_class(self) -> str | None:
        """`task_class` của lượt `call()` gần nhất, nếu payload có khai (vd
        `text.generate@1`, doc 06 §2.2) — P-M6-2. `write_artifact()` tự đọc
        giá trị này để gắn vào `produced_by`, cho ProviderStats vòng phản hồi
        sau (`quality.artifact.edited`) tra lại được provider/task_class đã
        sinh ra artifact bị sửa. `None` nếu chưa `call()` lần nào, hoặc
        capability đó không khai `task_class` trong payload."""
        return self._last_task_class

    async def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        if event_type not in self._manifest.emits:
            raise AgentError(
                ErrorCode.PERMISSION_DENIED,
                f"Agent {self._manifest.agent_id} không khai báo emit {event_type}",
                hint=f"Thêm '{event_type}' vào emits trong manifest.yaml của agent",
            )
        await self._emit_event(event_type, payload)

    async def progress(self, pct: float, message: str = "") -> None:
        """doc 04 §3.3 quy tắc 4 — bắt buộc gọi nếu agent chạy > 30s. Runner nối
        callback này tới `ProcessManager.report_progress()` (throttle ≤1
        event/giây, doc 05 §3.1) — bản thân AgentContext không throttle, chỉ
        chuyển tiếp, tránh trùng logic 2 nơi."""
        if not _PROGRESS_MIN <= pct <= _PROGRESS_MAX:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"progress {pct} ngoài khoảng [0, 100]",
                hint="Gọi ctx.progress(pct, message) với pct trong khoảng 0-100",
            )
        await self._report_progress(pct, message)

    async def checkpoint(self, state: dict[str, Any]) -> int:
        """Ghi trạng thái nội bộ để `resume()` đọc lại sau crash — chỉ có ý
        nghĩa khi `manifest.checkpointable` là True (doc 04 §3.1/§3.2)."""
        return await self._write_checkpoint(state)

    def prompt(self, version: str) -> str:
        """Đọc agents/<agent_id>/prompts/<version>.md — không nhúng prompt trong code."""
        path = self._prompts_dir / f"{version}.md"
        if not path.is_file():
            raise AgentError(
                ErrorCode.NOT_FOUND,
                f"Không có prompt '{version}' cho agent {self._agent_id}",
                hint=f"Tạo file {path} trước khi gọi ctx.prompt('{version}')",
            )
        return path.read_text(encoding="utf-8")

    async def _artifacts_root(self, type: str) -> Path:
        """Thư mục ghi artifact. Không có `artifact_folder` → `artifacts/<process_id>/`; có
        (ADR-0041, theo tên việc) → `artifacts/<thư mục>/<loại>/` để các loại file không lẫn."""
        base = self._workspace_dir / "artifacts"
        if self._artifact_folder is None:
            return (base / self._process_id).resolve()
        folder = await self._artifact_folder()
        return (base / folder / _TYPE_SUBDIRS.get(type, "")).resolve()

    async def write_artifact(
        self, type: str, filename: str, content: str, *, mime: str = "text/plain"
    ) -> Artifact:
        """Ghi artifact vào workspace/artifacts/<process_id>/ — quy ước tạm cho M0
        (chưa có Project thật tới M3/M6, xem docs/backlog.md)."""
        artifacts_root = await self._artifacts_root(type)
        target = (artifacts_root / filename).resolve()
        if target != artifacts_root and artifacts_root not in target.parents:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"Đường dẫn artifact '{filename}' nằm ngoài phạm vi cho phép",
                hint="Không dùng '..' hay đường dẫn tuyệt đối trong tên file artifact",
            )

        target.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode("utf-8")
        target.write_bytes(data)
        return await self._register_artifact(
            type, target, mime, hashlib.sha256(data).hexdigest(), len(data)
        )

    async def write_artifact_file(
        self, type: str, filename: str, source: Path, *, mime: str
    ) -> Artifact:
        """Như `write_artifact` nhưng cho FILE NHỊ PHÂN do provider sinh ra (video .mp4,
        âm thanh .wav, ảnh .png): sao chép `source` vào workspace/artifacts/<process_id>/
        (cùng chống thoát thư mục), tính sha256 theo từng khối để không nạp cả file vào RAM."""
        artifacts_root = await self._artifacts_root(type)
        target = (artifacts_root / filename).resolve()
        if target != artifacts_root and artifacts_root not in target.parents:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"Đường dẫn artifact '{filename}' nằm ngoài phạm vi cho phép",
                hint="Không dùng '..' hay đường dẫn tuyệt đối trong tên file artifact",
            )
        try:
            digest, size = await asyncio.to_thread(_copy_with_hash, source, target)
        except FileNotFoundError as exc:
            raise AgentError(
                ErrorCode.NOT_FOUND,
                f"Provider báo file '{source}' nhưng nó không tồn tại",
                hint="Provider phải ghi file xong trước khi trả đường dẫn",
            ) from exc
        return await self._register_artifact(type, target, mime, digest, size)

    async def _register_artifact(
        self, type: str, target: Path, mime: str, sha256: str, size: int
    ) -> Artifact:

        # doc 03 §2.4 ví dụ produced_by có cả "provider" — trước P-M6-2 chỉ ghi
        # "agent" (thiếu provider). Lấy từ last_provider_id/last_task_class (lượt
        # call() gần nhất, thường là lượt sinh ra chính artifact này) — ProviderStats
        # (P-M6-2, apps/paosd/provider_stats.py) tra lại 2 field này từ artifact bị
        # sửa tay (quality.artifact.edited) để phạt đúng provider đã sinh ra nó.
        produced_by: dict[str, str] = {"agent": self._agent_id}
        if self._last_provider_id is not None:
            produced_by["provider"] = self._last_provider_id
        if self._last_task_class is not None:
            produced_by["task_class"] = self._last_task_class

        artifact = Artifact(
            artifact_id=f"art_{ulid.ULID()}",
            process_id=self._process_id,
            task_id=self._task_id,
            type=type,
            path=str(target.relative_to(self._workspace_dir.resolve())),
            mime=mime,
            sha256=sha256,
            bytes=size,
            produced_by=produced_by,
            supersedes=None,
            created_at=datetime.now(UTC).isoformat(),
        )
        await self._persist_artifact(artifact)
        return artifact
