"""`audio.narrate@1` — giọng đọc truyện VieNeu-TTS trên máy, cache từng câu (ADR-0050).

Mỗi cảnh ghép các câu thành một file, chèn quãng nghỉ sau câu và sau đoạn văn cho giống người kể,
rồi trả độ dài thật của từng câu để phụ đề khớp tiếng."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import tempfile
import wave
from pathlib import Path
from typing import Any

from providers import keepwarm
from providers import media_common as mc
from providers.local_voice import install
from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_WORKER = Path(__file__).parent / "worker.py"


def cache_dir() -> Path:
    base = os.environ.get("PAOS_DATA_DIR")
    root = Path(base) if base else Path(tempfile.gettempdir())
    path = root / "cache" / "narrate"
    path.mkdir(parents=True, exist_ok=True)
    return path


def line_path(text: str, voice: str, temperature: float) -> Path:
    key = hashlib.sha256(json.dumps([text, voice, temperature]).encode("utf-8")).hexdigest()[:24]
    return cache_dir() / f"{key}.wav"


def voices(root: Path) -> list[list[str]]:
    """[[tên hiển thị, mã giọng], ...] do bộ cài ghi lại."""
    try:
        return list(json.loads(install.voices_file(root).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return []


def join(parts: list[tuple[Path, str, float]], out: Path) -> tuple[float, list[dict[str, Any]]]:
    """Ghép các câu kèm quãng nghỉ; trả (tổng giây, mốc từng câu)."""
    cues: list[dict[str, Any]] = []
    total = 0.0
    with wave.open(str(out), "wb") as target:
        for index, (path, text, pause) in enumerate(parts):
            with wave.open(str(path), "rb") as source:
                if index == 0:
                    target.setparams(source.getparams())
                rate = source.getframerate()
                frames = source.readframes(source.getnframes())
                speech = source.getnframes() / rate
            silence = int(pause * rate)
            target.writeframes(frames + b"\x00\x00" * silence)
            cues.append(
                {
                    "text": text,
                    "speech_sec": round(speech, 3),
                    "duration_sec": round(speech + silence / rate, 3),
                }
            )
            total += speech + silence / rate
    return round(total, 3), cues


def _run(root: Path, job: dict[str, Any]) -> None:
    work = mc.new_work_dir()
    spec = work / "narrate.json"
    spec.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    env = install.environment(root, offline=True)
    code, err = keepwarm.SPEAKER.run(
        [str(install.venv_python(root)), str(_WORKER), "--serve"], spec, timeout=3600, env=env
    )
    if code != 0 or not all(Path(x["out"]).is_file() for x in job["lines"]):
        raise RuntimeError(f"Đọc giọng lỗi (mã {code}): {err}")


class LocalVoiceAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        if mc.stub_only():
            return Health(healthy=False, detail="PAOS_STUB_ONLY")
        if not install.installed(mc.ai_dir()):
            return Health(
                healthy=False, detail="Chưa cài giọng đọc (providers.local_voice.install)"
            )
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        chars = sum(len(x["text"]) for s in payload.get("scenes") or [] for x in s["lines"])
        return Estimate(cost=0.0, latency_ms=20_000 + 60 * chars, confidence=0.6)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        root = mc.ai_dir()
        known = [v[1] for v in voices(root)]
        voice = str(payload.get("voice") or "") or (known[0] if known else "")
        if known and voice not in known:
            raise ProviderError(
                ErrorCode.INVALID_INPUT, f"Không có giọng '{voice}'", hint="Chọn lại giọng đọc"
            )
        temperature = round(float(payload.get("temperature") or 0.8), 2)
        missing = {}
        for scene in payload["scenes"]:
            for line in scene["lines"]:
                out = line_path(line["text"], voice, temperature)
                if not out.is_file():
                    missing[str(out)] = {"text": line["text"], "out": str(out)}
        if missing:
            job = {"voice": voice, "temperature": temperature, "lines": list(missing.values())}
            try:
                await asyncio.to_thread(_run, root, job)
            except RuntimeError as exc:
                raise ProviderError(
                    ErrorCode.PROVIDER_DOWN,
                    str(exc),
                    retryable=True,
                    hint="Câu đã đọc xong vẫn được giữ; chạy lại để đọc tiếp",
                ) from exc
        work = mc.new_work_dir()
        results = []
        for scene in payload["scenes"]:
            parts = [
                (
                    line_path(x["text"], voice, temperature),
                    x["text"],
                    float(x.get("pause") or 0.3),
                )
                for x in scene["lines"]
            ]
            out = work / f"{scene['id']}.wav"
            seconds, cues = await asyncio.to_thread(join, parts, out)
            results.append(
                {"id": scene["id"], "path": str(out), "duration_sec": seconds, "cues": cues}
            )
        return {"scenes": results}

    async def cancel(self, call_id: str) -> None:
        return None
