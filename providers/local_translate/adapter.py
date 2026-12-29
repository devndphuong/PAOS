"""`text.translate@1` — Hy-MT3 của Tencent (Apache-2.0) chạy trên máy, thay ChatGPT (ADR-0055).

Mô hình chỉ biết dịch, không viết chuyện. Cài: `python -m providers.local_translate.install`."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx

from providers import media_common as mc
from providers.local_translate import engine
from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_NAMES = {
    "vi": "Vietnamese", "en": "English", "ja": "Japanese", "ko": "Korean",
    "zh": "Simplified Chinese",
}  # fmt: skip


def prompt(payload: dict[str, Any]) -> str:
    """Khuôn đề bài theo thẻ mô hình. Bối cảnh đứng đầu vì ít đổi giữa các câu: máy nhớ phần đầu
    giống nhau, không phải đọc lại."""
    target = _NAMES[payload["target"]]
    terms = "".join(f"\n{t['from']} translates to {t['to']}" for t in payload.get("terms") or [])
    reference = f"Reference the following translations:{terms}\n\n" if terms else ""
    if payload.get("lines"):
        return (
            f"[Background Information]\n{payload.get('background') or ''}\n\n{reference}"
            f"Please translate the following dialogue into natural spoken {target}, taking the "
            "background into consideration. Keep one line per line, keep the number at the start "
            "of each line and keep the speaker in brackets unchanged. Only output the translated "
            f"result.\n\n[Source Text]\n{payload['text']}"
        )
    if payload.get("background"):
        return (
            f"[Background Information]\n{payload['background']}\n\n{reference}"
            f"Please translate the following text into {target}, taking the provided background "
            "information into consideration. Only output the translated result.\n\n"
            f"[Source Text]\n{payload['text']}"
        )
    return (
        f"{reference}Translate the following text into {target}. Note that you should only output "
        f"the translated result without any additional explanation:\n\n{payload['text']}"
    )


def _translate(payload: dict[str, Any]) -> dict[str, Any]:
    weights = engine.installed(bool(payload.get("quick")))
    if weights is None:
        raise ProviderError(
            ErrorCode.PROVIDER_DOWN,
            "Chưa cài máy dịch trên máy",
            retryable=False,
            hint="Chạy: python -m providers.local_translate.install",
        )
    try:
        size = 200 + 70 * str(payload["text"]).count("\n")
        text = engine.say(weights, prompt(payload), int(payload.get("variant") or 0), tokens=size)
    except httpx.TimeoutException as exc:
        raise ProviderError(
            ErrorCode.PROVIDER_TIMEOUT, "Máy dịch quá lâu không trả lời", retryable=True,
            hint="Đóng bớt chương trình nặng rồi chạy lại",
        ) from exc  # fmt: skip
    except (httpx.HTTPError, RuntimeError, OSError) as exc:
        raise ProviderError(
            ErrorCode.PROVIDER_DOWN, f"Máy dịch không chạy được: {exc}", retryable=True,
            hint="Chạy lại; nếu vẫn lỗi hãy cài lại Ollama và máy dịch",
        ) from exc  # fmt: skip
    return {"text": text, "meta": {"model": weights.name}}


class LocalTranslateAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        if mc.stub_only():
            return Health(healthy=False, detail="PAOS_STUB_ONLY")
        if not await asyncio.to_thread(engine.installed):
            return Health(healthy=False, detail="Chưa cài (providers.local_translate.install)")
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=3_000, confidence=0.6)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        return await asyncio.to_thread(_translate, payload)

    async def cancel(self, call_id: str) -> None:
        return None
