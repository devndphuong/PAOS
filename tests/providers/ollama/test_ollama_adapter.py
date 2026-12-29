"""Kiểm OllamaAdapter (doc 19 P-M0-4, lát 4c).

Đường lỗi (không cần Ollama chạy thật — máy này CHƯA cài Ollama, đây chính là
môi trường thật để kiểm PROVIDER_DOWN) chạy trong make ci mặc định. Đường
thành công cần Ollama thật, đánh dấu requires_ollama, bị loại khỏi make ci.
"""

import asyncio
from pathlib import Path

import httpx
import pytest

from kernel.registry.registry import Registry
from providers.ollama import adapter as adapter_module
from providers.ollama.adapter import OllamaAdapter
from sdk.provider import CallContext, ProviderError

_REPO_ROOT = Path(__file__).resolve().parents[3]
_UNREACHABLE_URL = "http://localhost:59999"  # cổng chắc chắn không có gì nghe


def _ctx() -> CallContext:
    return CallContext(
        call_id="call_test",
        process_id=None,
        task_id=None,
        deadline=None,
        budget_left=None,
        privacy_class="private",
        cancel_token=asyncio.Event(),
    )


@pytest.fixture
def unreachable_adapter() -> OllamaAdapter:
    return OllamaAdapter(base_url=_UNREACHABLE_URL)


def test_manifest_declares_text_generate(unreachable_adapter: OllamaAdapter) -> None:
    assert unreachable_adapter.manifest.implements_capability("text.generate", 1)
    assert unreachable_adapter.manifest.provider_id == "ollama.qwen2.5-14b"


def test_load_adapter_via_registry_works_since_router_checks_health() -> None:
    # BL-004 đã trả (ADR-0039): provider.yaml khai `adapter:`; Router bỏ qua provider không khỏe
    # (Ollama chưa bật) TRƯỚC khi gọi, và PAOS_STUB_ONLY (tests/conftest.py) tắt Ollama trong test,
    # nên golden-path không còn phụ thuộc mạng/timing thật.
    registry = Registry(_REPO_ROOT / "capabilities", _REPO_ROOT / "providers")
    registry.load()
    assert isinstance(registry.load_adapter("ollama.qwen2.5-14b"), OllamaAdapter)
    assert registry.load_adapter("ollama.qwen2.5-3b")._model == "qwen2.5:3b"


async def test_health_reports_down_when_unreachable(unreachable_adapter: OllamaAdapter) -> None:
    health = await unreachable_adapter.health()
    assert health.healthy is False
    assert health.detail  # có lý do cụ thể, không rỗng


async def test_invoke_raises_provider_down_when_unreachable(
    unreachable_adapter: OllamaAdapter,
) -> None:
    with pytest.raises(ProviderError) as exc_info:
        await unreachable_adapter.invoke("text.generate@1", {"prompt": "x"}, _ctx())
    assert exc_info.value.code == "PROVIDER_DOWN"
    assert exc_info.value.retryable is True


async def test_estimate_does_not_call_network(unreachable_adapter: OllamaAdapter) -> None:
    # base_url không thể tới được — nếu estimate() lỡ gọi ra ngoài, test này sẽ raise.
    estimate = await unreachable_adapter.estimate("text.generate@1", {"prompt": "x"})
    assert estimate.cost == 0.0


async def test_invoke_unsupported_capability_raises_invalid_input(
    unreachable_adapter: OllamaAdapter,
) -> None:
    with pytest.raises(ProviderError) as exc_info:
        await unreachable_adapter.invoke("image.generate@1", {}, _ctx())
    assert exc_info.value.code == "INVALID_INPUT"


async def test_cancel_is_noop(unreachable_adapter: OllamaAdapter) -> None:
    await unreachable_adapter.cancel("call_test")  # không raise


# ---------------------------------------------------------------------------
# Cần Ollama thật đang chạy + model đã pull (doc 18 §2.2 E5) — chưa cài trên
# máy này, chạy sau khi cài theo docs/environment-baseline.md.
# ---------------------------------------------------------------------------


@pytest.mark.requires_ollama
async def test_invoke_real_generation_matches_schema() -> None:
    adapter = OllamaAdapter()
    registry = Registry(_REPO_ROOT / "capabilities", _REPO_ROOT / "providers")
    registry.load()
    spec = registry.get_capability("text.generate", 1)

    result = await adapter.invoke("text.generate@1", {"prompt": "Xin chào"}, _ctx())
    spec.validate_output(result)


@pytest.mark.requires_ollama
async def test_invoke_raises_not_found_when_model_not_pulled() -> None:
    adapter = OllamaAdapter()
    adapter._model = "khong-ton-tai:latest"  # model chắc chắn chưa pull
    with pytest.raises(ProviderError) as exc_info:
        await adapter.invoke("text.generate@1", {"prompt": "x"}, _ctx())
    assert exc_info.value.code == "NOT_FOUND"


def test_a_small_card_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-0058: card nhỏ thì yêu cầu CPU ngay lần đầu, không thử card rồi mới lùi."""
    sent: list[dict[str, object]] = []

    class _Client:
        def __init__(self, **_more: object) -> None: ...

        async def __aenter__(self) -> "_Client":
            return self

        async def __aexit__(self, *_error: object) -> None: ...

        async def post(self, _url: str, json: dict[str, object]) -> httpx.Response:
            sent.append(json)
            return httpx.Response(200, json={"response": "ok"})

    monkeypatch.setattr(adapter_module, "small_card", lambda: True)
    monkeypatch.setattr(adapter_module.httpx, "AsyncClient", _Client)
    out = asyncio.run(OllamaAdapter().invoke("text.generate@1", {"prompt": "chào"}, _ctx()))
    assert out["text"] == "ok"
    assert sent[0]["options"]["num_gpu"] == 0  # type: ignore[index]
    assert len(sent) == 1
