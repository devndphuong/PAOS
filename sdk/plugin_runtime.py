"""Vòng lặp JSON-RPC 2.0 qua stdio PHÍA PLUGIN (đối xứng `kernel/plugin/protocol.py`
+ `kernel/plugin/process.py` phía Kernel, ADR-0032, doc 19 P-M8-3).

Tác giả plugin Python chỉ cần viết 1 `ProviderAdapter` (`health`/`estimate`/
`invoke`, đúng Protocol `sdk.provider`) rồi gọi `serve_stdio(adapter)` ở
`main.py` — không phải tự dựng khung newline-delimited JSON. Module này chỉ
import `sdk.provider` (không import `kernel/`, không phụ thuộc ngoài stdlib)."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime
from typing import Any, TextIO

from sdk.provider import CallContext, ProviderAdapter, ProviderError

_JSONRPC = "2.0"
_METHOD_NOT_FOUND = -32601
_INTERNAL_ERROR = -32000


def _error(request_id: Any, code: int, message: str, **data: Any) -> dict[str, Any]:
    payload = {"paos_code": "INTERNAL", "retryable": False, "hint": "", "context": {}} | data
    return {
        "jsonrpc": _JSONRPC,
        "id": request_id,
        "error": {"code": code, "message": message, "data": payload},
    }


def _build_ctx(raw: dict[str, Any]) -> CallContext:
    deadline = raw.get("deadline")
    return CallContext(
        call_id=raw.get("call_id", ""),
        process_id=raw.get("process_id"),
        task_id=raw.get("task_id"),
        deadline=datetime.fromisoformat(deadline) if deadline else None,
        budget_left=raw.get("budget_left"),
        privacy_class=raw.get("privacy_class", "private"),
        cancel_token=asyncio.Event(),
    )


async def _dispatch(adapter: ProviderAdapter, method: str, params: dict[str, Any]) -> Any:
    if method == "health":
        health = await adapter.health()
        return {"healthy": health.healthy, "detail": health.detail}
    if method == "estimate":
        est = await adapter.estimate(params["capability"], params["payload"])
        return {"cost": est.cost, "latency_ms": est.latency_ms, "confidence": est.confidence}
    if method == "invoke":
        return await adapter.invoke(
            params["capability"], params["payload"], _build_ctx(params.get("ctx") or {})
        )
    raise KeyError(method)


async def handle_request(adapter: ProviderAdapter, request: dict[str, Any]) -> dict[str, Any]:
    """Xử lý 1 request đã parse -> response dict. Tách riêng để test không cần stdio."""
    request_id = request.get("id")
    method = str(request.get("method"))
    try:
        result = await _dispatch(adapter, method, request.get("params") or {})
    except KeyError:
        return _error(
            request_id,
            _METHOD_NOT_FOUND,
            f"method không tồn tại: {method}",
            paos_code="INVALID_INPUT",
        )
    except ProviderError as exc:
        return _error(
            request_id,
            _INTERNAL_ERROR,
            str(exc),
            paos_code=str(getattr(exc.code, "value", exc.code)),
            retryable=exc.retryable,
            hint=exc.hint,
            context=exc.context,
        )
    except Exception as exc:
        return _error(request_id, _INTERNAL_ERROR, f"{type(exc).__name__}: {exc}")
    return {"jsonrpc": _JSONRPC, "id": request_id, "result": result}


def serve_stdio(
    adapter: ProviderAdapter, stdin: TextIO | None = None, stdout: TextIO | None = None
) -> None:
    """Đọc từng dòng JSON-RPC từ stdin, ghi response 1 dòng ra stdout. Kernel gọi
    tuần tự (1 lượt/lần, ADR-0032) nên mỗi request chạy trọn trong 1 event loop riêng."""
    source = stdin or sys.stdin
    sink = stdout or sys.stdout
    for raw_line in source:
        line = raw_line.strip()
        if not line:
            continue
        response = asyncio.run(handle_request(adapter, json.loads(line)))
        sink.write(json.dumps(response, ensure_ascii=False) + "\n")
        sink.flush()
