"""Kiểm SummarizeAgent — đủ 6 bước, cưỡng chế manifest (doc 19 P-M0-5, lát 5b).

test_summarize_full_lifecycle_all_6_steps tích hợp THẬT: Registry (4a) +
StubAdapter (4b) + StateStore/EventBus (lát 1-2) + AgentContext (5a) — không
mock — chứng minh các lát cắt trước thật sự ráp được với nhau.
"""

import asyncio
import json
from pathlib import Path

import aiosqlite
import pytest

from agents.summarize.agent import SummarizeAgent
from kernel.events.bus import EventBus
from kernel.registry.registry import Registry
from kernel.state.db import StateStore
from providers.stub.adapter import StubAdapter
from sdk.agent import AgentContext, AgentError, AgentManifest, Artifact, ExecResult
from sdk.provider import CallContext, ErrorCode

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PROMPTS_DIR = _REPO_ROOT / "agents" / "summarize" / "prompts"

_TEST_MANIFEST = AgentManifest(
    agent_id="summarize.agent",
    version=1,
    needs=["text"],
    produces=["summary"],
    capabilities=["text.generate@1"],
    emits=["summary.created"],
)


async def _noop_persist(artifact: Artifact) -> None:
    pass


async def _noop_call(
    capability_ref: str,
    payload: dict,
    exclude_provider: str | None = None,
    contains_private_l3: bool = False,
) -> tuple[dict, str | None]:
    return {"text": "kết quả giả"}, None


async def _noop_emit(event_type: str, payload: dict) -> None:
    pass


def _bare_ctx(workspace_dir: Path, **overrides: object) -> AgentContext:
    kwargs: dict[str, object] = dict(
        process_id="proc_test",
        task_id=None,
        workspace_dir=workspace_dir,
        agent_id="summarize.agent",
        prompts_dir=_PROMPTS_DIR,
        manifest=_TEST_MANIFEST,
        persist_artifact=_noop_persist,
        call_capability=_noop_call,
        emit_event=_noop_emit,
    )
    kwargs.update(overrides)
    return AgentContext(**kwargs)  # type: ignore[arg-type]


async def test_call_allowed_capability_succeeds(tmp_path: Path) -> None:
    ctx = _bare_ctx(tmp_path)
    result = await ctx.call("text.generate@1", {"prompt": "x"})
    assert result == {"text": "kết quả giả"}


async def test_call_undeclared_capability_raises_permission_denied(tmp_path: Path) -> None:
    ctx = _bare_ctx(tmp_path)
    with pytest.raises(AgentError) as exc_info:
        await ctx.call("image.generate@1", {})
    assert exc_info.value.code == ErrorCode.PERMISSION_DENIED


def test_manifest_loaded_from_yaml() -> None:
    assert SummarizeAgent.manifest.agent_id == "summarize.agent"
    assert "text.generate@1" in SummarizeAgent.manifest.capabilities
    assert "summary.created" in SummarizeAgent.manifest.emits


async def test_validate_rejects_empty_text() -> None:
    agent = SummarizeAgent()
    result = await agent.validate({"text": "   "})
    assert result.ok is False
    assert result.reason == "MISSING_TEXT"


async def test_review_rejects_empty_summary() -> None:
    agent = SummarizeAgent()
    result = await agent.review(ExecResult(data={"summary": ""}))
    assert result.passed is False
    assert result.reason == "EMPTY_SUMMARY"


@pytest.fixture
async def store(tmp_path: Path):
    s = StateStore(tmp_path / ".paos" / "state.db")
    await s.start()
    yield s
    await s.stop()


async def test_summarize_full_lifecycle_all_6_steps(store: StateStore, tmp_path: Path) -> None:
    registry = Registry(_REPO_ROOT / "capabilities", _REPO_ROOT / "providers")
    registry.load()
    stub = StubAdapter()

    async def call_capability(
        capability_ref: str,
        payload: dict,
        exclude_provider: str | None = None,
        contains_private_l3: bool = False,
    ) -> tuple[dict, str | None]:
        cap_id, version = capability_ref.split("@")
        providers = registry.providers_for(cap_id, int(version))
        assert any(p.provider_id == "stub.deterministic" for p in providers), (
            "Registry phải tìm thấy provider stub qua provider.yaml thật"
        )
        call_ctx = CallContext(
            call_id="test",
            process_id=None,
            task_id=None,
            deadline=None,
            budget_left=None,
            privacy_class="private",
            cancel_token=asyncio.Event(),
        )
        return await stub.invoke(capability_ref, payload, call_ctx), None

    events = EventBus(store)
    received = []

    async def _handler(envelope):
        received.append(envelope)

    events.subscribe("test", "summary.created", _handler)

    async def emit_event(event_type: str, payload: dict) -> None:
        await events.publish(event_type, source="agent.summarize", payload=payload)

    workspace = tmp_path / "workspace"
    ctx = AgentContext(
        process_id="proc_test",
        task_id=None,
        workspace_dir=workspace,
        agent_id="summarize.agent",
        prompts_dir=_PROMPTS_DIR,
        manifest=SummarizeAgent.manifest,
        persist_artifact=lambda a: _persist_via_store(store, a),
        call_capability=call_capability,
        emit_event=emit_event,
    )

    agent = SummarizeAgent()
    await agent.initialize(ctx)

    inputs = {"text": "PAOS là một hệ điều hành AI cá nhân chạy local-first."}
    validation = await agent.validate(inputs)
    assert validation.ok is True

    plan = await agent.think(inputs)
    assert "PAOS là một hệ điều hành" in plan.prompt

    exec_result = await agent.execute(plan)
    assert "[stub:text.generate]" in exec_result.data["summary"]

    review = await agent.review(exec_result)
    assert review.passed is True

    artifacts = await agent.publish(exec_result)
    assert len(artifacts) == 1
    assert artifacts[0].type == "summary"
    assert (workspace / artifacts[0].path).read_text(encoding="utf-8") == exec_result.data[
        "summary"
    ]
    assert len(received) == 1
    assert received[0].payload == {"artifact_id": artifacts[0].artifact_id}


async def _persist_via_store(store: StateStore, artifact: Artifact) -> None:
    async def _insert(conn: aiosqlite.Connection) -> None:
        await conn.execute(
            "INSERT INTO artifacts(artifact_id, process_id, task_id, type, path, mime, "
            "sha256, bytes, produced_by_json, quality_json, supersedes, created_at, brand_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, 'brand_default')",
            (
                artifact.artifact_id,
                artifact.process_id,
                artifact.task_id,
                artifact.type,
                artifact.path,
                artifact.mime,
                artifact.sha256,
                artifact.bytes,
                json.dumps(artifact.produced_by),
                artifact.supersedes,
                artifact.created_at,
            ),
        )

    await store.write(_insert)
