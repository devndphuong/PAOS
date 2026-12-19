"""Provider `paos.document.local` — chạy TRONG tiến trình con của plugin (ADR-0032).

`doc.parse@1`: đọc text layer của file văn bản thuần (.txt/.md). File khác (PDF,
ảnh) chưa có thư viện phân tích -> `has_text_layer=false` để agent gọi `doc.ocr@1`.
`doc.ocr@1`: STUB tất định — trả nội dung file `<file>.ocr.txt` cạnh file gốc nếu
có, ngược lại trả chuỗi giữ chỗ. Chưa có engine OCR thật (xem README.md)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_TEXT_SUFFIXES = {".txt", ".md"}
_MANIFEST_PATH = Path(__file__).parent / "providers" / "document_local" / "provider.yaml"


def _resolve(payload: dict[str, Any]) -> Path:
    path = Path(payload["file_path"])
    if not path.is_file():
        raise ProviderError(
            ErrorCode.NOT_FOUND,
            f"Không thấy file: {path}",
            hint="Truyền đường dẫn tuyệt đối tới file đã tồn tại",
            context={"file_path": str(path)},
        )
    return path


class DocumentLocalAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=5, confidence=0.9)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        path = _resolve(payload)
        capability = capability.partition("@")[0]
        if capability == "doc.parse":
            if path.suffix.lower() in _TEXT_SUFFIXES:
                return {"text": path.read_text(encoding="utf-8"), "has_text_layer": True}
            return {"text": "", "has_text_layer": False}
        if capability == "doc.ocr":
            sidecar = path.with_name(path.name + ".ocr.txt")
            text = (
                sidecar.read_text(encoding="utf-8")
                if sidecar.is_file()
                else f"[ocr-stub] {path.name}"
            )
            return {"text": text, "engine": "stub"}
        raise ProviderError(
            ErrorCode.INVALID_INPUT,
            f"Plugin không phục vụ capability {capability}",
            hint="Chỉ doc.parse hoặc doc.ocr",
        )
