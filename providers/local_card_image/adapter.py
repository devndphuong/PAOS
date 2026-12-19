"""LocalCardImageAdapter — sinh ẢNH THẬT (PNG 1280x720) dạng thẻ chữ cho từng cảnh, bằng ffmpeg.

Máy không có GPU đủ mạnh cho Stable Diffusion, nên mỗi cảnh là một thẻ có nền gradient, số cảnh và
đoạn kịch bản tương ứng (chữ tiếng Việt, font hệ thống). Khi có ComfyUI/SD thật, provider đó có
quality_hint cao hơn sẽ được Router chọn thay thế. Prompt có dạng "...: <kịch bản>" — chỉ lấy
phần kịch bản, chia thành `count` cảnh."""

from __future__ import annotations

import asyncio
import textwrap
from pathlib import Path
from typing import Any

from providers import media_common as mc
from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_WIDTH, _HEIGHT = 1280, 720
_PALETTES = (("0x1b2a4a", "0x0d1017"), ("0x2a1b4a", "0x0d1017"), ("0x103a3a", "0x0d1017"))


def _card(ffmpeg: str, font: str, text: str, tag: str, index: int, out: Path) -> tuple[int, str]:
    work = out.parent
    body = work / f"card_{index}.txt"
    # write_bytes: write_text trên Windows đổi \n thành \r\n, drawtext hiểu thành 2 dòng
    body.write_bytes("\n".join(textwrap.wrap(text, 36)[:8]).encode("utf-8"))
    tagf = work / f"tag_{index}.txt"
    tagf.write_bytes(tag.encode("utf-8"))
    c0, c1 = _PALETTES[index % len(_PALETTES)]
    # font/textfile dùng đường dẫn tương đối trong cwd = work để khỏi phải thoát dấu ':' của Windows
    font_local = work / "font.ttf"
    if not font_local.exists():
        font_local.write_bytes(Path(font).read_bytes())
    vf = (
        f"drawbox=x=0:y=0:w={_WIDTH}:h=10:color=0x5b93ff:t=fill,"
        f"drawtext=fontfile=font.ttf:textfile={tagf.name}:fontcolor=0x98a0b5:fontsize=28:x=64:y=48,"
        f"drawtext=fontfile=font.ttf:textfile={body.name}:fontcolor=white:fontsize=44:"
        f"line_spacing=10:x=64:y=(h-text_h)/2-50"
    )
    src = f"gradients=s={_WIDTH}x{_HEIGHT}:c0={c0}:c1={c1}:x0=0:y0=0:x1=0:y1={_HEIGHT}:d=1"
    cmd = [
        ffmpeg, "-y", "-v", "error",
        "-f", "lavfi", "-i", src,
        "-vf", vf, "-frames:v", "1", out.name,
    ]  # fmt: skip
    return mc.run(cmd, cwd=work, timeout=120)


class LocalCardImageAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    def _ready(self) -> tuple[str, str] | None:
        if mc.stub_only():
            return None
        ffmpeg, font = mc.find_tool("ffmpeg"), mc.find_font()
        return (ffmpeg, font) if ffmpeg and font else None

    async def health(self) -> Health:
        if self._ready() is None:
            return Health(healthy=False, detail="Cần ffmpeg và một font hệ thống")
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=600 * int(payload.get("count", 1)), confidence=0.8)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        ready = self._ready()
        if ready is None:
            raise ProviderError(
                ErrorCode.PROVIDER_DOWN,
                "Thiếu ffmpeg hoặc font",
                hint="Cài ffmpeg: winget install Gyan.FFmpeg",
            )
        ffmpeg, font = ready
        prompt: str = payload["prompt"]
        script = prompt.split(": ", 1)[1] if ": " in prompt[:60] else prompt
        count = int(payload.get("count", 1))
        scenes = mc.split_scenes(script, count)
        work = mc.new_work_dir()
        images: list[dict[str, Any]] = []
        for i, scene in enumerate(scenes):
            out = work / f"scene_{i}.png"
            code, err = await asyncio.to_thread(
                _card, ffmpeg, font, scene, f"Cảnh {i + 1}/{len(scenes)}", i, out
            )
            if code != 0 or not out.is_file():
                raise ProviderError(
                    ErrorCode.INTERNAL,
                    f"ffmpeg vẽ ảnh lỗi: {err.strip()}",
                    hint="Kiểm tra font hệ thống (PAOS_FONT)",
                )
            images.append({"path": str(out), "placeholder_text": scene})
        return {"images": images, "meta": {"engine": "ffmpeg-card", "deterministic": True}}

    async def cancel(self, call_id: str) -> None:
        pass
