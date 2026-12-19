"""Conformance cho web.search@1 (doc 04 §2.3, P-M9-1) — chỉ provider không cần dịch vụ ngoài
(local.docsearch); searxng.local được kiểm bằng mock HTTP ở tests/providers/web_search/."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import _suite
import pytest

from kernel.registry.registry import Registry

pytestmark = pytest.mark.contract

_REPO_ROOT = Path(__file__).resolve().parents[2]
_GARBAGE: list[dict[str, Any]] = [
    {},
    {"query": ""},
    {"query": 123},
    {"query": "x", "max_results": 0},
    {"query": "x", "max_results": 99},
    {"query": "x", "extra": 1},
]


@pytest.fixture(scope="module")
def registry() -> Registry:
    reg = Registry(_REPO_ROOT / "capabilities", _REPO_ROOT / "providers")
    reg.load()
    return reg


def test_garbage_input_rejected(registry: Registry) -> None:
    _suite.assert_garbage_input_rejected(registry.get_capability("web.search", 1), _GARBAGE)


async def test_local_docsearch_output_conforms(
    registry: Registry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# Tiêu đề\nmongodb index\n", encoding="utf-8")
    monkeypatch.setenv("PAOS_DOCS_DIR", str(docs))
    adapter = registry.load_adapter("local.docsearch")
    samples = [
        {"query": "mongodb"},
        {"query": "không có gì khớp"},
        {"query": "x", "max_results": 1},
    ]
    await _suite.run_samples_and_validate_schema(
        adapter, registry.get_capability("web.search", 1), "web.search@1", samples
    )
