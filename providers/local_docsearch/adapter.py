"""LocalDocSearchAdapter — `web.search@1` trên tài liệu `.txt`/`.md` cục bộ (P2: rút mạng
vẫn có kết quả, doc 13 M9). Thư mục lấy từ `PAOS_DOCS_DIR` (mặc định `workspace/docs`).
Xếp hạng thuần đếm số lần từ khóa xuất hiện — tất định, không cần model."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from sdk.provider import CallContext, Estimate, Health, load_provider_manifest

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_DIR_ENV = "PAOS_DOCS_DIR"
_DEFAULT_DIR = "workspace/docs"
_SUFFIXES = {".txt", ".md"}
_SNIPPET_CHARS = 300
_MAX_FILES = 2000
_WORD = re.compile(r"\w{3,}", re.UNICODE)


def _terms(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


class LocalDocSearchAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    @property
    def _docs_dir(self) -> Path:
        return Path(os.environ.get(_DIR_ENV, _DEFAULT_DIR))

    async def health(self) -> Health:
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=20, confidence=0.4)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        query_terms = set(_terms(str(payload["query"])))
        limit = int(payload.get("max_results", 5))
        scored: list[tuple[int, Path, str]] = []
        root = self._docs_dir
        files = sorted(p for p in root.rglob("*") if p.suffix.lower() in _SUFFIXES and p.is_file())
        for path in files[:_MAX_FILES]:
            text = path.read_text(encoding="utf-8", errors="replace")
            hits = sum(1 for t in _terms(text) if t in query_terms)
            if hits:
                scored.append((hits, path, text))
        scored.sort(key=lambda item: (-item[0], str(item[1])))
        results = []
        for _, path, text in scored[:limit]:
            first = next((t for t in text.splitlines() if t.strip()), path.stem)
            results.append(
                {
                    "title": first.strip().lstrip("# ")[:200],
                    "url": f"local:{path.relative_to(root).as_posix()}",
                    "snippet": " ".join(text.split())[:_SNIPPET_CHARS],
                }
            )
        return {"results": results, "source": "local_docs"}

    async def cancel(self, call_id: str) -> None:
        return None
