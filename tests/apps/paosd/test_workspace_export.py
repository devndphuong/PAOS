"""Export/Import workspace (P-M8-5, ADR-0035): đọc được KHÔNG cần PAOS, import không ghi
đè, chặn đường dẫn nguy hiểm, không tự cài plugin."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from apps.paosd.knowledge_store import KnowledgeStore
from apps.paosd.memory_store import MemoryStore
from apps.paosd.workspace_export import ExportFormatError, WorkspaceExporter
from kernel.events.bus import EventBus
from kernel.state.db import StateStore


@dataclass
class Env:
    store: StateStore
    memory: MemoryStore
    knowledge: KnowledgeStore
    exporter: WorkspaceExporter
    root: Path


async def _make_env(base: Path) -> Env:
    store = StateStore(base / ".paos" / "state.db")
    await store.start()
    events = EventBus(store)
    memory = MemoryStore(store, events)
    knowledge = KnowledgeStore(store, events)
    root = base / "workspace"
    root.mkdir(parents=True, exist_ok=True)
    return Env(store, memory, knowledge, WorkspaceExporter(store, memory, knowledge, root), root)


@pytest.fixture
async def source_env(tmp_path: Path) -> AsyncIterator[Env]:
    env = await _make_env(tmp_path / "src")
    await env.memory.write(tier="L3", key="tone", kind="preference", content="thân mật")
    a = await env.knowledge.create_or_reinforce_node(type="topic", label="Doanh thu")
    b = await env.knowledge.create_or_reinforce_node(type="doc", label="Báo cáo Q3")
    await env.knowledge.create_edge(
        src=b.node_id, dst=a.node_id, rel="mentions", provenance={"artifact_id": "art_1"}
    )
    (env.root / "summary").mkdir()
    (env.root / "summary" / "s.txt").write_text("nội dung gốc", encoding="utf-8")
    plugin = env.root / "plugins" / "demo_plugin"
    plugin.mkdir(parents=True)
    (plugin / "plugin.yaml").write_text("id: demo\n", encoding="utf-8")

    async def _seed(conn: Any) -> None:
        await conn.execute(
            "INSERT INTO artifacts(artifact_id, process_id, type, path, mime, created_at, "
            "brand_id) "
            "VALUES ('art_1', 'proc_1', 'summary', 'summary/s.txt', 'text/plain', '2026-01-01', "
            "'brand_default')"
        )

    await env.store.write(_seed)
    yield env
    await env.store.stop()


async def test_export_is_readable_with_stdlib_only(source_env: Env) -> None:
    """Chứng minh POR-01: chỉ dùng json/pathlib, không import gì của PAOS để đọc."""
    summary = await source_env.exporter.export()
    out = summary.path
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["format"] == "paos-export"
    assert manifest["format_version"] == 1
    assert manifest["tables"]["artifacts"] == 1
    memory = json.loads((out / "memory.json").read_text(encoding="utf-8"))
    assert memory[0]["content"] == "thân mật"
    graph = json.loads((out / "knowledge.jsonld").read_text(encoding="utf-8"))
    assert "@context" in graph
    rows = [
        json.loads(line)
        for line in (out / "data" / "artifacts.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert rows[0]["artifact_id"] == "art_1"
    assert (out / "artifacts" / "summary" / "s.txt").read_text(encoding="utf-8") == "nội dung gốc"
    assert (out / "plugins" / "demo_plugin" / "plugin.yaml").is_file()
    assert (out / "README.md").is_file()
    assert manifest["artifact_files"] == 1


async def test_two_exports_do_not_collide(source_env: Env) -> None:
    first = await source_env.exporter.export()
    second = await source_env.exporter.export()
    assert first.path != second.path


async def test_import_into_fresh_workspace_restores_knowledge_and_artifacts(
    source_env: Env, tmp_path: Path
) -> None:
    exported = (await source_env.exporter.export()).path
    target = await _make_env(tmp_path / "dst")
    try:
        result = await target.exporter.import_dir(exported)
        assert result.memory_items == 1
        assert result.rows_added["kg_nodes"] == 2
        assert result.rows_added["kg_edges"] == 1
        assert result.rows_added["artifacts"] == 1
        assert (target.root / "summary" / "s.txt").read_text(encoding="utf-8") == "nội dung gốc"
        assert len(await target.knowledge.list_nodes()) == 2
        assert result.plugins_not_installed == ["demo_plugin"]
        assert not (target.root / "plugins").exists()  # KHÔNG tự cài mã thực thi
    finally:
        await target.store.stop()


async def test_import_twice_is_idempotent_for_rows_and_never_overwrites_files(
    source_env: Env, tmp_path: Path
) -> None:
    exported = (await source_env.exporter.export()).path
    target = await _make_env(tmp_path / "dst")
    try:
        await target.exporter.import_dir(exported)
        (target.root / "summary" / "s.txt").write_text("đã sửa tay", encoding="utf-8")
        again = await target.exporter.import_dir(exported)
        assert {"kg_nodes", "kg_edges", "artifacts", "brands"} <= set(again.rows_added)
        assert set(again.rows_added.values()) == {0}
        assert again.artifact_files == 0
        assert (target.root / "summary" / "s.txt").read_text(encoding="utf-8") == "đã sửa tay"
    finally:
        await target.store.stop()


async def test_import_rejects_unsafe_artifact_paths(source_env: Env, tmp_path: Path) -> None:
    exported = (await source_env.exporter.export()).path
    evil = {
        "artifact_id": "art_evil",
        "process_id": "p",
        "type": "x",
        "mime": "text/plain",
        "path": "../escape.txt",
        "created_at": "2026-01-01",
    }
    absolute = dict(evil, artifact_id="art_abs", path=str(tmp_path / "abs.txt"))
    data = exported / "data" / "artifacts.jsonl"
    data.write_text(
        data.read_text(encoding="utf-8") + json.dumps(evil) + "\n" + json.dumps(absolute) + "\n",
        encoding="utf-8",
    )
    (exported / "artifacts" / ".." / "escape.txt").resolve().write_text("x", encoding="utf-8")
    target = await _make_env(tmp_path / "dst")
    try:
        result = await target.exporter.import_dir(exported)
        assert len(result.skipped) == 2
        assert result.rows_added["artifacts"] == 1
        assert not (target.root.parent / "escape.txt").exists()
    finally:
        await target.store.stop()


async def test_import_ignores_unknown_columns(source_env: Env, tmp_path: Path) -> None:
    exported = (await source_env.exporter.export()).path
    data = exported / "data" / "kg_nodes.jsonl"
    lines = [json.loads(x) for x in data.read_text(encoding="utf-8").splitlines()]
    lines[0]["evil); DROP TABLE kg_nodes; --"] = 1
    data.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    target = await _make_env(tmp_path / "dst")
    try:
        result = await target.exporter.import_dir(exported)
        assert result.rows_added["kg_nodes"] == 2
    finally:
        await target.store.stop()


async def test_import_rejects_missing_or_foreign_manifest(source_env: Env, tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ExportFormatError):
        await source_env.exporter.import_dir(empty)
    (empty / "manifest.json").write_text(
        '{"format": "khac", "format_version": 1}', encoding="utf-8"
    )
    with pytest.raises(ExportFormatError):
        await source_env.exporter.import_dir(empty)
