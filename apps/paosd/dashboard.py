"""Dữ liệu cho màn hình Tổng quan / Hệ thống của giao diện (ADR-0037).

Chỉ ĐỌC và gom số liệu từ những gì đã có (bảng SQLite, Registry, thư mục asset, policies/) —
không có logic nghiệp vụ mới, không ghi gì. Tách khỏi `app.py` để file route không phình thêm."""

from __future__ import annotations

import asyncio
import platform
import sys
import time
from pathlib import Path
from typing import Any

import aiosqlite
import yaml

from kernel import clock, scope
from kernel.registry.registry import Registry
from kernel.state.db import StateStore

_REPO_ROOT = Path(__file__).resolve().parents[2]
_STARTED_AT = time.time()
_HEALTH_TIMEOUT_S = 2.0
_RECENT_EVENTS = 15
_RECENT_PROCESSES = 8
_POLICY_FILES = ("routing", "budget", "energy", "time", "intents")

_MINE = "IN (SELECT process_id FROM processes WHERE brand_id = :b)"
_COUNT_QUERIES = {
    "events": f"SELECT COUNT(*) FROM events WHERE process_id {_MINE}",  # noqa: S608 — hằng số
    "artifacts": "SELECT COUNT(*) FROM artifacts WHERE brand_id = :b",
    "kg_nodes": "SELECT COUNT(*) FROM kg_nodes WHERE brand_id = :b",
    "kg_edges": "SELECT COUNT(*) FROM kg_edges WHERE invalidated_at IS NULL "
    "AND src IN (SELECT node_id FROM kg_nodes WHERE brand_id = :b)",
    "decisions": f"SELECT COUNT(*) FROM decisions WHERE process_id {_MINE}",  # noqa: S608 — hằng số
    "audit_entries": "SELECT COUNT(*) FROM audit_log",
    "dead_letters": "SELECT COUNT(*) FROM event_deliveries WHERE state = 'dead_letter'",
}


async def _scalar(conn: aiosqlite.Connection, sql: str, params: dict[str, Any]) -> Any:
    cursor = await conn.execute(sql, params)
    row = await cursor.fetchone()
    return row[0] if row else 0


async def build_overview(
    store: StateStore, registry: Registry, workspace_root: Path, monthly: dict[str, Any] | None
) -> dict[str, Any]:
    now_iso = clock.now().isoformat()
    mine = {"b": scope.require("read").brand_id}

    async def _read(conn: aiosqlite.Connection) -> dict[str, Any]:
        out: dict[str, Any] = {
            k: await _scalar(conn, sql, mine) for k, sql in _COUNT_QUERIES.items()
        }
        cur = await conn.execute(
            "SELECT state, COUNT(*) FROM processes WHERE brand_id = :b GROUP BY state", mine
        )
        out["processes_by_state"] = {r[0]: r[1] for r in await cur.fetchall()}
        cur = await conn.execute(
            "SELECT tier, COUNT(*), SUM(CASE WHEN expires_at IS NOT NULL AND expires_at <= ? "
            "THEN 1 ELSE 0 END) FROM memory_items WHERE brand_id = ? GROUP BY tier ORDER BY tier",
            (now_iso, mine["b"]),
        )
        out["memory_by_tier"] = {
            r[0]: {"total": r[1], "expired": r[2] or 0} for r in await cur.fetchall()
        }
        cur = await conn.execute(
            f"SELECT seq, type, ts, source, process_id FROM events WHERE process_id {_MINE} "  # noqa: S608 — hằng số
            "ORDER BY seq DESC LIMIT :n",
            {**mine, "n": _RECENT_EVENTS},
        )
        out["recent_events"] = [
            {"seq": r[0], "type": r[1], "ts": r[2], "source": r[3], "process_id": r[4]}
            for r in await cur.fetchall()
        ]
        cur = await conn.execute(
            "SELECT pid, name, state, started_at, ended_at FROM processes "
            "WHERE brand_id = :b ORDER BY pid DESC LIMIT :n",
            {**mine, "n": _RECENT_PROCESSES},
        )
        out["recent_processes"] = [
            {"pid": r[0], "name": r[1], "state": r[2], "started_at": r[3], "ended_at": r[4]}
            for r in await cur.fetchall()
        ]
        return out

    data = await store.read(_read)
    db_file = workspace_root / ".paos" / "state.db"
    data["system"] = {
        "workspace": str(workspace_root),
        "db_path": str(db_file),
        "db_bytes": db_file.stat().st_size if db_file.is_file() else None,
        "uptime_s": round(time.time() - _STARTED_AT),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "now": now_iso,
    }
    data["registry"] = {
        "capabilities": len(registry.list_capabilities()),
        "plugins_enabled": len(registry.plugins()),
        "plugins_disabled": len(registry.disabled_plugins()),
        "plugin_errors": len(registry.plugin_load_errors()),
    }
    data["monthly"] = monthly
    return data


def _yaml(path: Path) -> dict[str, Any]:
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _scan_assets(base: Path, source: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    agents: list[dict[str, Any]] = []
    for manifest in sorted((base / "agents").glob("*/manifest.yaml")):
        d = _yaml(manifest)
        if d.get("id"):
            agents.append(
                {
                    "id": d["id"],
                    "version": d.get("version", 1),
                    "source": source,
                    "needs": d.get("needs", []),
                    "produces": d.get("produces", []),
                    "capabilities": d.get("capabilities", []),
                    "emits": d.get("emits", []),
                }
            )
    workflows: list[dict[str, Any]] = []
    for wf in sorted((base / "workflows").glob("*/*/workflow.yaml")):
        d = _yaml(wf)
        if d.get("id"):
            steps = d.get("steps", [])
            workflows.append(
                {
                    "id": d["id"],
                    "version": d.get("version", 1),
                    "source": source,
                    "description": " ".join(str(d.get("description", "")).split()),
                    "steps": [
                        {"id": s.get("id"), "kind": s.get("kind"), "ref": s.get("ref")}
                        for s in steps
                        if isinstance(s, dict)
                    ],
                }
            )
    return agents, workflows


async def _provider_health(registry: Registry, provider_id: str) -> dict[str, Any]:
    try:
        adapter = registry.load_adapter(provider_id)
        health = await asyncio.wait_for(adapter.health(), timeout=_HEALTH_TIMEOUT_S)
    except TimeoutError:
        return {"healthy": False, "detail": f"không trả lời sau {_HEALTH_TIMEOUT_S}s"}
    except Exception as exc:
        return {"healthy": None, "detail": f"không kiểm được: {type(exc).__name__}: {exc}"}
    return {"healthy": bool(health.healthy), "detail": getattr(health, "detail", None)}


async def build_registry(registry: Registry, with_health: bool) -> dict[str, Any]:
    capabilities = []
    providers: dict[str, Any] = {}
    for spec in registry.list_capabilities():
        manifests = registry.providers_for(spec.capability_id, spec.version)
        capabilities.append(
            {
                "id": spec.capability_id,
                "version": spec.version,
                "cacheable": spec.cacheable,
                "errors": spec.errors,
                "providers": [m.provider_id for m in manifests],
                "input_fields": sorted(spec.input_schema.get("properties", {})),
            }
        )
        for m in manifests:
            providers.setdefault(
                m.provider_id,
                {
                    "id": m.provider_id,
                    "class": m.provider_class,
                    "privacy": m.privacy,
                    "implements": m.implements,
                    "cost": m.cost,
                    "quality": m.quality_hint.get("default"),
                    "resources": m.resources,
                    "plugin": registry.plugin_owner_of(m.provider_id),
                },
            )
    if with_health:
        results = await asyncio.gather(*[_provider_health(registry, p) for p in providers])
        for provider, health in zip(providers.values(), results, strict=True):
            provider["health"] = health

    agents, workflows = _scan_assets(_REPO_ROOT, "built-in")
    plugins = []
    for manifest in registry.plugins():
        plugin_agents, plugin_workflows = _scan_assets(manifest.plugin_dir, manifest.plugin_id)
        agents += plugin_agents
        workflows += plugin_workflows
        plugins.append({"id": manifest.plugin_id, "version": manifest.version, "status": "enabled"})
    for manifest in registry.disabled_plugins():
        plugins.append(
            {"id": manifest.plugin_id, "version": manifest.version, "status": "disabled"}
        )
    return {
        "capabilities": capabilities,
        "providers": sorted(providers.values(), key=lambda p: p["id"]),
        "agents": agents,
        "workflows": workflows,
        "plugins": plugins,
        "plugin_errors": [{"plugin": a, "error": b} for a, b in registry.plugin_load_errors()],
    }


def read_policies() -> dict[str, str]:
    """Nội dung thô các file policy (dữ liệu, không phải code — P10); chỉ đọc."""
    out: dict[str, str] = {}
    for name in _POLICY_FILES:
        path = _REPO_ROOT / "policies" / f"{name}.yaml"
        if path.is_file():
            out[name] = path.read_text(encoding="utf-8")
    return out
