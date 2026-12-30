"""Export/Import workspace (doc 11 POR-01..05, doc 19 P-M8-5, ADR-0035).

Export = MỘT THƯ MỤC định dạng mở (JSON/JSON Lines/JSON-LD/Markdown + file artifact
nguyên bản), đọc được bằng tay, không cần PAOS (POR-01/02). Không nén, không mã hóa.
Import = nạp LẠI phần tri thức và sản phẩm (memory, Knowledge Graph, artifact);
lịch sử (process/event/chi phí) chỉ để đọc, KHÔNG nạp lại; plugin KHÔNG tự cài
(mã thực thi phải qua luồng duyệt quyền `paosctl plugin install`)."""

from __future__ import annotations

import base64
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import aiosqlite

from apps.paosd.backup import PROJECT_DIRS
from apps.paosd.knowledge_store import KnowledgeStore
from apps.paosd.memory_store import MemoryStore
from apps.paosd.tenancy import all_brand_dirs
from kernel import clock, scope
from kernel.redact import redact_deep
from kernel.state.db import StateStore

FORMAT = "paos-export"
FORMAT_VERSION = 1

# Bảng xuất ra data/<bảng>.jsonl (không có cột BLOB). Không xuất: memory_items (đã có
# memory.json), memory_vectors/cache_entries/checkpoints/provider_stats (dẫn xuất hoặc nhị phân).
_BUSINESS = (
    "organizations",
    "brands",
    "users",
    "memberships",
    "projects",
    "campaigns",
    "contents",
    "content_variants",
    "social_accounts",
    "manager_messages",
)
EXPORT_TABLES = (
    *_BUSINESS,
    "jobs",
    "processes",
    "process_transitions",
    "tasks",
    "events",
    "decisions",
    "decision_outcomes",
    "cost_entries",
    "savings_entries",
    "artifacts",
    "artifact_edits",
    "audit_log",
    "schedules",
    "schedule_runs",
    "kg_nodes",
    "kg_edges",
)
# Bảng được NẠP LẠI khi import (INSERT OR IGNORE theo khóa chính — không ghi đè dữ liệu có sẵn).
# Thư mục dự án và tư liệu của người dùng: chép nguyên cây, khi nhập không ghi đè file đã có.
USER_DIRS = (*PROJECT_DIRS, "media")
IMPORT_TABLES = (*_BUSINESS, "kg_nodes", "kg_edges", "artifacts", "artifact_edits")

_README = """# Xuất workspace PAOS

Thư mục này đọc được hoàn toàn bằng tay, không cần PAOS.

| Tệp | Nội dung | Mở bằng |
|---|---|---|
| `manifest.json` | phiên bản định dạng, thời điểm xuất, số dòng mỗi bảng | trình soạn thảo |
| `memory.json` | ký ức đã học (sở thích...), không gồm vector | trình soạn thảo |
| `knowledge.jsonld` | đồ thị tri thức (JSON-LD) | trình soạn thảo / công cụ JSON-LD |
| `data/<bảng>.jsonl` | mỗi dòng 1 bản ghi JSON (process, event...) | soạn thảo, `jq` |
| `artifacts/` | file sản phẩm nguyên bản, đường dẫn như trong workspace | bất kỳ ứng dụng nào |
| `user/` | dự án, nhân vật, quy trình (JSON) và ảnh/nhạc bạn đưa vào | bất kỳ ứng dụng nào |
| `plugins/` | mã plugin đã cài (cài lại bằng `paosctl plugin install`) | trình soạn thảo |

Lưu ý riêng tư: thư mục này chứa dữ liệu cá nhân của bạn (sở thích, nội dung tài liệu).
Giữ nó như giữ chính workspace. Chuyển workspace sang máy khác: copy thư mục `workspace/`
(POR-05) hoặc dùng `paosctl import <thư-mục-này>`.
"""


class ExportFormatError(ValueError):
    """Thư mục import không phải bản xuất PAOS hợp lệ."""


@dataclass
class ExportSummary:
    path: Path
    table_rows: dict[str, int]
    memory_items: int
    artifact_files: int
    plugins: list[str]


@dataclass
class ImportSummary:
    memory_items: int = 0
    rows_added: dict[str, int] = field(default_factory=dict)
    artifact_files: int = 0
    user_files: int = 0
    skipped: list[str] = field(default_factory=list)
    plugins_not_installed: list[str] = field(default_factory=list)


def _json_default(value: Any) -> Any:
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    return str(value)


def _contained(root: Path, relative: str) -> Path | None:
    """`root/relative` nếu nằm TRONG `root` (chặn `..`, đường dẫn tuyệt đối), ngược lại None."""
    if not relative or Path(relative).is_absolute():
        return None
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    return candidate


def _copy_tree(source: Path, target: Path) -> int:
    """Chép các thư mục của người dùng; file đã có ở đích thì giữ nguyên. Trả số file đã chép."""
    copied = 0
    folders = [root / name for root in all_brand_dirs(source) for name in USER_DIRS]
    for folder in folders:
        for path in folder.glob("*"):
            wanted = target / path.relative_to(source)
            if path.is_file() and not path.is_symlink() and not wanted.exists():
                wanted.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, wanted)
                copied += 1
    return copied


class WorkspaceExporter:
    def __init__(
        self,
        store: StateStore,
        memory_store: MemoryStore,
        knowledge_store: KnowledgeStore,
        workspace_root: Path,
    ) -> None:
        self._store = store
        self._memory = memory_store
        self._knowledge = knowledge_store
        self._root = workspace_root

    async def _dump_table(self, table: str) -> list[dict[str, Any]]:
        async def _select(conn: aiosqlite.Connection) -> list[dict[str, Any]]:
            cursor = await conn.execute(f"SELECT * FROM {table}")  # noqa: S608 - tên bảng từ hằng số
            columns = [d[0] for d in cursor.description]
            return [dict(zip(columns, row, strict=True)) for row in await cursor.fetchall()]

        return await self._store.read(_select)

    async def _owners(self) -> list[scope.Scope]:
        """Xuất dữ liệu là việc của chủ hệ thống nên gồm mọi thương hiệu."""
        scope.require("admin")
        rows = await self._dump_table("brands")
        return [scope.Scope(r["org_id"], r["brand_id"]) for r in rows]

    async def _whole_graph(self) -> dict[str, Any]:
        graph: dict[str, Any] = {}
        for owner in await self._owners():
            with scope.use(owner):
                part = await self._knowledge.export_jsonld()
            for node in part["@graph"]:
                node["brand_id"] = owner.brand_id
            for key, value in part.items():
                graph[key] = graph.get(key, []) + value if isinstance(value, list) else value
        return graph

    async def export(self) -> ExportSummary:
        stamp = clock.now().strftime("%Y%m%dT%H%M%S")
        dest = self._root / "exports" / f"paos-export-{stamp}"
        suffix = 1
        while dest.exists():
            suffix += 1
            dest = self._root / "exports" / f"paos-export-{stamp}-{suffix}"
        (dest / "data").mkdir(parents=True)

        table_rows: dict[str, int] = {}
        artifact_rows: list[dict[str, Any]] = []
        for table in EXPORT_TABLES:
            rows = await self._dump_table(table)
            table_rows[table] = len(rows)
            if table == "artifacts":
                artifact_rows = rows
            lines = (json.dumps(r, ensure_ascii=False, default=_json_default) for r in rows)
            (dest / "data" / f"{table}.jsonl").write_text(
                "".join(line + "\n" for line in lines), encoding="utf-8"
            )

        memory: list[dict[str, Any]] = []
        for owner in await self._owners():
            with scope.use(owner):
                items = await self._memory.export_json()
            memory += [{**i, "brand_id": owner.brand_id} for i in items]
        (dest / "memory.json").write_text(
            json.dumps(memory, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        graph = await self._whole_graph()
        (dest / "knowledge.jsonld").write_text(
            json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        copied = 0
        for row in artifact_rows:
            source = _contained(self._root, str(row.get("path") or ""))
            target = _contained(dest / "artifacts", str(row.get("path") or ""))
            if source is not None and target is not None and source.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
                copied += 1

        user_files = _copy_tree(self._root, dest / "user")

        plugins: list[str] = []
        plugins_dir = self._root / "plugins"
        if plugins_dir.is_dir():
            for plugin_dir in sorted(p for p in plugins_dir.iterdir() if p.is_dir()):
                shutil.copytree(
                    plugin_dir,
                    dest / "plugins" / plugin_dir.name,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )
                plugins.append(plugin_dir.name)

        manifest = {
            "format": FORMAT,
            "format_version": FORMAT_VERSION,
            "created_at": clock.now().isoformat(),
            "tables": table_rows,
            "memory_items": len(memory),
            "artifact_files": copied,
            "user_files": user_files,
            "plugins": plugins,
        }
        (dest / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (dest / "README.md").write_text(_README, encoding="utf-8")
        return ExportSummary(dest, table_rows, len(memory), copied, plugins)

    async def import_dir(self, source: Path) -> ImportSummary:
        manifest_path = source / "manifest.json"
        if not manifest_path.is_file():
            raise ExportFormatError(f"Không thấy manifest.json trong {source}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("format") != FORMAT or manifest.get("format_version") != FORMAT_VERSION:
            raise ExportFormatError(
                "Định dạng không hỗ trợ: "
                f"{manifest.get('format')} v{manifest.get('format_version')}"
            )

        summary = ImportSummary()
        for table in IMPORT_TABLES:
            data_path = source / "data" / f"{table}.jsonl"
            if not data_path.is_file():
                continue
            rows = [
                json.loads(line)
                for line in data_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            if table == "artifacts":
                rows = self._restore_artifact_files(source, rows, summary)
            summary.rows_added[table] = await self._insert_ignore(table, rows)

        memory_path = source / "memory.json"
        if memory_path.is_file():
            items = json.loads(memory_path.read_text(encoding="utf-8"))
            for owner in await self._owners():
                mine = [
                    i for i in items if i.get("brand_id", scope.DEFAULT_BRAND) == owner.brand_id
                ]
                with scope.use(owner):
                    summary.memory_items += await self._memory.import_json(mine)
        summary.user_files = _copy_tree(source / "user", self._root)

        plugins_dir = source / "plugins"
        if plugins_dir.is_dir():
            summary.plugins_not_installed = sorted(
                p.name for p in plugins_dir.iterdir() if p.is_dir()
            )
        return summary

    def _restore_artifact_files(
        self, source: Path, rows: list[dict[str, Any]], summary: ImportSummary
    ) -> list[dict[str, Any]]:
        """Chỉ giữ hàng có đường dẫn an toàn; copy file nếu chưa có (không ghi đè)."""
        kept: list[dict[str, Any]] = []
        for row in rows:
            rel = str(row.get("path") or "")
            origin = _contained(source / "artifacts", rel)
            target = _contained(self._root, rel)
            if origin is None or target is None:
                summary.skipped.append(
                    f"artifact {row.get('artifact_id')}: đường dẫn không an toàn"
                )
                continue
            if origin.is_file() and not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(origin, target)
                summary.artifact_files += 1
            kept.append(row)
        return kept

    async def _insert_ignore(self, table: str, rows: list[dict[str, Any]]) -> int:
        async def _work(conn: aiosqlite.Connection) -> int:
            cursor = await conn.execute(f"PRAGMA table_info({table})")
            columns = {r[1] for r in await cursor.fetchall()}
            added = 0
            for raw in rows:
                row = redact_deep({k: v for k, v in raw.items() if k in columns})
                if not row:
                    continue
                if table in ("artifacts", "kg_nodes"):  # bản xuất cũ chưa có thương hiệu
                    row.setdefault("brand_id", scope.DEFAULT_BRAND)
                names = ", ".join(row)
                marks = ", ".join("?" for _ in row)
                cur = await conn.execute(
                    f"INSERT OR IGNORE INTO {table}({names}) VALUES ({marks})",  # noqa: S608 - cột đã lọc theo schema thật
                    tuple(row.values()),
                )
                added += cur.rowcount
            return added

        return await self._store.write(_work)
