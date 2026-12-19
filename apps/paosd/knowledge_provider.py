"""Provider `local.knowledge` — `knowledge.query@1` / `knowledge.record@1` (P-M9-2, ADR-0036).

Cho Agent (chỉ có `ctx.call`) đọc/ghi Knowledge Graph + Memory L4 mà KHÔNG sửa Kernel: Agent gọi
capability, wiring.py preload adapter này (cần KnowledgeStore/MemoryStore nên không nạp động
được từ providers/). Cùng logic `query_topic()` phục vụ `GET /v1/knowledge/search`.

Mô hình đồ thị 1 lần nghiên cứu:
    (topic) --has_finding--> (finding)        provenance {sources, retrieved_at, process_id}
    (topic) --researched_from--> (source)     provenance {url, title, retrieved_at, process_id}
Chủ đề "liên quan" = chia sẻ từ khóa: |chung| / min(|từ khóa node|, |từ khóa câu hỏi|) >= 0.5."""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path
from typing import Any

from apps.paosd.knowledge_store import KnowledgeStore
from apps.paosd.memory_store import MemoryStore
from kernel import clock
from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = (
    Path(__file__).resolve().parents[2] / "providers" / "local_knowledge" / "provider.yaml"
)
_WORD = re.compile(r"\w{3,}", re.UNICODE)
_STOPWORDS = frozenset(
    "the and for with how what why when are was này cho của và các một những về với là có trong "
    "được không khi thì như cũng".split()
)
_MIN_OVERLAP = 0.5
_TOPIC_TYPE = "topic"
_FINDING_TYPE = "finding"
_SOURCE_TYPE = "source"
_SCAN_LIMIT = 100_000
_L4_KIND = "web_snippet"


def tokenize(text: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(text)} - _STOPWORDS


def overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


async def query_topic(
    knowledge: KnowledgeStore, memory: MemoryStore, topic: str, limit: int = 10
) -> dict[str, Any]:
    query_tokens = tokenize(topic)
    topics = await knowledge.list_nodes(type=_TOPIC_TYPE, limit=_SCAN_LIMIT)
    scored = [(overlap(query_tokens, tokenize(n.label)), n) for n in topics]
    matched = sorted(((s, n) for s, n in scored if s >= _MIN_OVERLAP), key=lambda p: -p[0])[:limit]

    findings: list[dict[str, Any]] = []
    for _, node in matched:
        edges = await knowledge.edges_for_node(node.node_id)
        for edge in edges:
            if edge.rel != "has_finding" or edge.src != node.node_id:
                continue
            finding = await knowledge.get_node(edge.dst)
            if finding is None:
                continue
            prov = edge.provenance
            findings.append(
                {
                    "text": finding.label,
                    "topic": node.label,
                    "confidence": edge.confidence,
                    "retrieved_at": prov.get("retrieved_at"),
                    "sources": [
                        {"url": u, "title": prov.get("titles", {}).get(u, "")}
                        for u in prov.get("sources", [])
                    ],
                }
            )
    findings = findings[:limit]

    # Đoạn trích L4: của nguồn đã gắn với chủ đề khớp, hoặc có từ khóa chung với câu hỏi.
    known_urls = {s["url"] for f in findings for s in f["sources"]}
    snippets = []
    for item in await memory.list_by_tier("L4", limit=200):  # đã loại mục hết hạn (P-M9-3)
        if item.kind != _L4_KIND:
            continue
        if item.key in known_urls or overlap(query_tokens, tokenize(item.content)) > 0:
            snippets.append(
                {"url": item.key or "", "text": item.content, "expires_at": item.expires_at}
            )
    return {
        "matched_topics": [
            {"node_id": n.node_id, "label": n.label, "overlap": round(s, 3)} for s, n in matched
        ],
        "findings": findings,
        "snippets": snippets[:limit],
    }


class KnowledgeProviderAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    def __init__(self, knowledge: KnowledgeStore, memory: MemoryStore) -> None:
        self._knowledge = knowledge
        self._memory = memory

    async def health(self) -> Health:
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=30, confidence=0.9)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        name = capability.partition("@")[0]
        if name == "knowledge.query":
            return await query_topic(
                self._knowledge, self._memory, payload["topic"], int(payload.get("limit", 10))
            )
        if name == "knowledge.record":
            return await self._record(payload, ctx.process_id)
        raise ProviderError(
            ErrorCode.INVALID_INPUT,
            f"local.knowledge không phục vụ {capability}",
            hint="Chỉ knowledge.query hoặc knowledge.record",
        )

    async def _record(self, payload: dict[str, Any], process_id: str | None) -> dict[str, Any]:
        topic = str(payload["topic"]).strip()
        sources = payload["sources"]
        retrieved_at = clock.now().isoformat()
        expires_at = (clock.now() + timedelta(days=int(payload.get("ttl_days", 7)))).isoformat()
        topic_node = await self._knowledge.create_or_reinforce_node(
            type=_TOPIC_TYPE, label=topic, process_id=process_id
        )
        urls = [s["url"] for s in sources]
        titles = {s["url"]: s.get("title", "") for s in sources}
        for source in sources:
            node = await self._knowledge.create_or_reinforce_node(
                type=_SOURCE_TYPE,
                label=source.get("title") or source["url"],
                props={"url": source["url"]},
                process_id=process_id,
            )
            await self._knowledge.create_edge(
                src=topic_node.node_id,
                dst=node.node_id,
                rel="researched_from",
                provenance={
                    "url": source["url"],
                    "title": source.get("title", ""),
                    "retrieved_at": retrieved_at,
                    "process_id": process_id,
                },
                process_id=process_id,
            )
        for text in payload["findings"]:
            finding = await self._knowledge.create_or_reinforce_node(
                type=_FINDING_TYPE, label=text.strip(), process_id=process_id
            )
            await self._knowledge.create_edge(
                src=topic_node.node_id,
                dst=finding.node_id,
                rel="has_finding",
                provenance={
                    "sources": urls,
                    "titles": titles,
                    "retrieved_at": retrieved_at,
                    "process_id": process_id,
                    "method": "web.search+synthesis",
                },
                process_id=process_id,
            )
        cached = 0
        for source in sources:
            if source.get("snippet"):
                await self._memory.write(
                    tier="L4",
                    kind=_L4_KIND,
                    key=source["url"],
                    content=source["snippet"],
                    expires_at=expires_at,
                    source={"topic": topic, "url": source["url"]},
                    process_id=process_id,
                )
                cached += 1
        return {
            "topic_node_id": topic_node.node_id,
            "findings_recorded": len(payload["findings"]),
            "sources_recorded": len(sources),
            "snippets_cached": cached,
        }

    async def cancel(self, call_id: str) -> None:
        return None
