"""ResearchAgent — UC3 (doc 01): hỏi Knowledge Graph TRƯỚC, chỉ ra web.search khi chưa có tri
thức liên quan; mọi kết quả mới được ghi lại vào KG kèm provenance. Chỉ import `sdk.*`.

RSK-12 / doc 09 §4 (Data ≠ Instruction): nội dung nguồn bị cắt ngắn, lọc ký tự điều khiển,
vô hiệu hóa thẻ phân cách, bọc trong <untrusted_source>; agent KHÔNG có đường nào để nội dung
đó thay đổi việc nó gọi capability nào (luồng gọi cố định trong code)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from sdk.agent import (
    AgentContext,
    AgentError,
    AgentManifest,
    Artifact,
    ExecResult,
    Plan,
    ReviewResult,
    ValidationResult,
    load_agent_manifest,
)
from sdk.provider import ErrorCode

_MANIFEST_PATH = Path(__file__).parent / "manifest.yaml"
_MAX_SOURCES = 5
_MAX_SOURCE_CHARS = 600
_MAX_FINDING_CHARS = 1000
_MAX_FINDINGS = 5
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TAG = re.compile(r"</?\s*untrusted", re.IGNORECASE)
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.*\S)\s*$")


def _clean(text: str, limit: int) -> str:
    text = _TAG.sub("[thẻ-bị-vô-hiệu]", _CONTROL.sub("", str(text)))
    return " ".join(text.split())[:limit]


def _untrusted_block(sources: list[dict[str, Any]]) -> str:
    blocks = []
    for i, s in enumerate(sources, start=1):
        url = _clean(s.get("url", ""), 300)
        title = _clean(s.get("title", ""), 200)
        body = _clean(s.get("snippet", ""), _MAX_SOURCE_CHARS)
        blocks.append(
            f'<untrusted_source index="{i}" url="{url}">\n{title}\n{body}\n</untrusted_source>'
        )
    return "\n".join(blocks)


def _parse_findings(text: str) -> list[str]:
    bullets = [m.group(1) for line in text.splitlines() if (m := _BULLET.match(line))]
    chosen = bullets or [" ".join(text.split())]
    return [f[:_MAX_FINDING_CHARS] for f in chosen if f][:_MAX_FINDINGS]


def _format_answer(findings: list[dict[str, Any]]) -> str:
    return "\n".join(f"- {f['text']}" for f in findings)


class ResearchAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        if not str(inputs.get("topic", "")).strip():
            return ValidationResult(ok=False, reason="MISSING_TOPIC")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        return Plan(prompt=str(inputs["topic"]).strip(), task_class="research_vi")

    async def execute(self, plan: Plan) -> ExecResult:
        topic = plan.prompt
        known = await self._ctx.call("knowledge.query@1", {"topic": topic})
        if known["findings"]:  # tri thức đã có -> dùng lại, KHÔNG nghiên cứu lại từ đầu
            sources = _unique_sources(known["findings"])
            return ExecResult(
                data={
                    "topic": topic,
                    "answer": _format_answer(known["findings"]),
                    "findings": known["findings"],
                    "sources": sources,
                    "reused": True,
                    "matched_topics": [t["label"] for t in known["matched_topics"]],
                }
            )

        search = await self._ctx.call("web.search@1", {"query": topic, "max_results": _MAX_SOURCES})
        results = search["results"][:_MAX_SOURCES]
        if not results:
            raise AgentError(
                ErrorCode.NOT_FOUND,
                f"Không tìm thấy nguồn nào cho chủ đề '{topic}'",
                hint="Thêm tài liệu .md/.txt vào workspace/docs hoặc bật SearxNG, rồi thử lại",
            )
        prompt = (
            self._ctx.prompt("v1")
            .replace("{{topic}}", _clean(topic, 300))
            .replace("{{sources}}", _untrusted_block(results))
        )
        generated = await self._ctx.call(
            "text.generate@1", {"prompt": prompt, "task_class": plan.task_class}
        )
        findings = _parse_findings(generated["text"])
        sources = [
            {"url": r["url"], "title": r.get("title", ""), "snippet": r.get("snippet", "")}
            for r in results
        ]
        await self._ctx.call(
            "knowledge.record@1", {"topic": topic, "findings": findings, "sources": sources}
        )
        return ExecResult(
            data={
                "topic": topic,
                "answer": generated["text"],
                "findings": [
                    {
                        "text": f,
                        "sources": [{"url": s["url"], "title": s["title"]} for s in sources],
                    }
                    for f in findings
                ],
                "sources": [{"url": s["url"], "title": s["title"]} for s in sources],
                "reused": False,
                "search_source": search["source"],
            }
        )

    async def review(self, result: ExecResult) -> ReviewResult:
        if not result.data.get("answer", "").strip():
            return ReviewResult(passed=False, reason="EMPTY_ANSWER")
        if not result.data.get("sources"):
            return ReviewResult(passed=False, reason="NO_PROVENANCE")
        return ReviewResult(passed=True)

    async def publish(self, result: ExecResult) -> list[Artifact]:
        lines = [f"# {result.data['topic']}", "", result.data["answer"].strip(), "", "## Nguồn"]
        lines += [f"- {s.get('title') or s['url']} — {s['url']}" for s in result.data["sources"]]
        if result.data["reused"]:
            lines += ["", "_(Dùng lại tri thức đã có trong Knowledge Graph, không tìm kiếm mới.)_"]
        artifact = await self._ctx.write_artifact(
            "research", "research.md", "\n".join(lines) + "\n"
        )
        return [artifact]

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL,
            "ResearchAgent không hỗ trợ resume() — manifest.checkpointable=False",
            hint="Chạy lại từ đầu",
        )


def _unique_sources(findings: list[dict[str, Any]]) -> list[dict[str, str]]:
    seen: dict[str, dict[str, str]] = {}
    for f in findings:
        for s in f["sources"]:
            seen.setdefault(s["url"], {"url": s["url"], "title": s.get("title", "")})
    return list(seen.values())
