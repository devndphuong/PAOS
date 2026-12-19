"""web.search@1 (P-M9-1): SearxNG (mock HTTP), tìm tài liệu cục bộ, và fallback khi rút mạng
(doc 13 M9: "rút mạng vẫn trả kết quả từ tài liệu local", P2)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from apps.paosd.router import Router
from kernel.events.bus import EventBus
from kernel.registry.registry import Registry
from kernel.state.db import StateStore
from providers.local_docsearch.adapter import LocalDocSearchAdapter
from providers.searxng.adapter import SearxngAdapter
from sdk.provider import CallContext, ErrorCode, ProviderError

_REPO = Path(__file__).resolve().parents[3]


def _ctx() -> CallContext:
    return CallContext(
        call_id="c1",
        process_id=None,
        task_id=None,
        deadline=None,
        budget_left=None,
        privacy_class="private",
        cancel_token=asyncio.Event(),
    )


def _searx(handler: httpx.MockTransport) -> SearxngAdapter:
    return SearxngAdapter(transport=handler)


async def test_searxng_maps_results_and_respects_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["format"] == "json"
        assert request.url.params["q"] == "mongodb index"
        body = {
            "results": [
                {"title": "A", "url": "https://a.example", "content": "x" * 900},
                {"title": "B", "url": "https://b.example", "content": "bb"},
                {"title": "no url", "content": "bỏ"},
            ]
        }
        return httpx.Response(200, json=body)

    out = await _searx(httpx.MockTransport(handler)).invoke(
        "web.search", {"query": "mongodb index", "max_results": 2}, _ctx()
    )
    assert out["source"] == "web"
    assert [r["url"] for r in out["results"]] == ["https://a.example", "https://b.example"]
    assert len(out["results"][0]["snippet"]) == 500


@pytest.mark.parametrize(
    ("handler", "code", "retryable"),
    [
        (lambda r: httpx.Response(403), ErrorCode.PROVIDER_DOWN, True),
        (
            lambda r: httpx.Response(200, text="<html>không phải json"),
            ErrorCode.PROVIDER_DOWN,
            True,
        ),
    ],
)
async def test_searxng_http_failures_are_provider_down(handler, code, retryable) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ProviderError) as info:
        await _searx(httpx.MockTransport(handler)).invoke("web.search", {"query": "x"}, _ctx())
    assert info.value.code == code
    assert info.value.retryable is retryable


async def test_searxng_connection_error_and_timeout() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    with pytest.raises(ProviderError) as down:
        await _searx(httpx.MockTransport(refuse)).invoke("web.search", {"query": "x"}, _ctx())
    assert down.value.code == ErrorCode.PROVIDER_DOWN
    with pytest.raises(ProviderError) as timeout:
        await _searx(httpx.MockTransport(slow)).invoke("web.search", {"query": "x"}, _ctx())
    assert timeout.value.code == ErrorCode.PROVIDER_TIMEOUT


async def test_searxng_health_reflects_reachability() -> None:
    ok = _searx(httpx.MockTransport(lambda r: httpx.Response(200)))
    assert (await ok.health()).healthy

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    assert not (await _searx(httpx.MockTransport(refuse)).health()).healthy


@pytest.fixture
def docs_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "mongo.md").write_text(
        "# MongoDB index\nIndex giúp truy vấn nhanh. MongoDB index compound.\n", encoding="utf-8"
    )
    (docs / "redis.txt").write_text("Redis cache là kho key-value.\n", encoding="utf-8")
    (docs / "ignore.bin").write_text("mongodb", encoding="utf-8")
    monkeypatch.setenv("PAOS_DOCS_DIR", str(docs))
    return docs


async def test_local_docsearch_ranks_by_term_hits(docs_dir: Path) -> None:
    out = await LocalDocSearchAdapter().invoke(
        "web.search", {"query": "mongodb index", "max_results": 5}, _ctx()
    )
    assert out["source"] == "local_docs"
    assert [r["url"] for r in out["results"]] == ["local:mongo.md"]
    assert out["results"][0]["title"] == "MongoDB index"


async def test_local_docsearch_empty_and_missing_dir(
    docs_dir: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert (await LocalDocSearchAdapter().invoke("web.search", {"query": "zzzzzz"}, _ctx()))[
        "results"
    ] == []
    monkeypatch.setenv("PAOS_DOCS_DIR", str(tmp_path / "khong-co"))
    assert (await LocalDocSearchAdapter().invoke("web.search", {"query": "mongodb"}, _ctx()))[
        "results"
    ] == []


async def test_offline_falls_back_to_local_documents(
    docs_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SearxNG không chạy (cổng đóng) -> Router rơi sang local.docsearch, vẫn có kết quả."""
    monkeypatch.setenv("PAOS_SEARXNG_URL", "http://127.0.0.1:9")  # cổng discard, không ai nghe
    store = StateStore(tmp_path / ".paos" / "state.db")
    await store.start()
    try:
        events = EventBus(store)
        registry = Registry(_REPO / "capabilities", _REPO / "providers")
        registry.load()
        router = Router(
            registry,
            events,
            store,
            {},
            tmp_path / "workspace",
            energy_policy_path=Path("Z:/khong-ton-tai-energy.yaml"),
            time_policy_path=Path("Z:/khong-ton-tai-time.yaml"),
        )
        result, provider = await router.call("web.search@1", {"query": "mongodb index"}, "proc_x")
        assert provider == "local.docsearch"
        assert result["source"] == "local_docs"
        assert result["results"][0]["url"] == "local:mongo.md"
    finally:
        await store.stop()
