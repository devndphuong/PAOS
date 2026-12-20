"""LocalTtsAdapter — đọc văn bản thành FILE ÂM THANH THẬT, hoàn toàn trên máy (không gửi đi đâu).

Thứ tự engine: (1) Piper + giọng tiếng Việt (`~/.paos/models/piper/*.onnx` hoặc
`PAOS_PIPER_MODEL`) — đọc tiếng Việt tự nhiên; (2) Windows SAPI (System.Speech) — có sẵn trên
Windows nhưng thường chỉ có giọng Anh/Nhật nên đọc tiếng Việt kém. Không engine nào → không khỏe,
Router tự chuyển sang stub. Trả `path` .wav + `duration_sec` ĐO THẬT từ file."""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import os
import shutil
import sys
import threading
import wave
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
_SAPI_SCRIPT = (
    "Add-Type -AssemblyName System.Speech;"
    "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "$s.SetOutputToWaveFile($args[0]);"
    "$s.Speak([IO.File]::ReadAllText($args[1],[Text.Encoding]::UTF8));$s.Dispose()"
)


def _piper_model() -> Path | None:
    env = os.environ.get("PAOS_PIPER_MODEL")
    if env and Path(env).is_file():
        return Path(env)
    models = sorted((Path.home() / ".paos" / "models" / "piper").glob("*.onnx"))
    return models[0] if models else None


def _piper_available() -> bool:
    # find_spec: không import (gói đổi tên piper -> piper_tts, import cũ sắp bị bỏ ở piper 2.0)
    installed = any(importlib.util.find_spec(n) for n in ("piper_tts", "piper"))
    return installed and _piper_model() is not None


def _sapi_available() -> bool:
    return sys.platform == "win32"


_VOICES: dict[str, Any] = {}  # nạp mô hình giọng MỘT lần (mỗi lần nạp mất vài giây)
_VOICE_LOCK = threading.Lock()


def _piper_voice(model: Path) -> Any | None:
    for name in ("piper_tts", "piper"):
        try:
            cls = importlib.import_module(name).PiperVoice
        except (ImportError, AttributeError):
            continue
        key = str(model)
        if key not in _VOICES:
            _VOICES[key] = cls.load(key)
        return _VOICES[key]
    return None


def _speak_piper(text: str, out: Path) -> tuple[int, str]:
    model = _piper_model()
    if model is None:
        return 1, "không tìm thấy giọng Piper"
    try:
        with _VOICE_LOCK:
            voice = _piper_voice(model)
            if voice is not None:
                with wave.open(str(out), "wb") as target:
                    voice.synthesize_wav(text, target)
                return 0, ""
    except Exception as exc:  # API đổi/thiếu: rơi về chạy lệnh như cũ
        out.unlink(missing_ok=True)
        _VOICES.clear()
        sys.stderr.write(f"piper trong tien trinh loi: {exc}\n")
    return mc.run([sys.executable, "-m", "piper", "-m", str(model), "-f", str(out), "--", text])


def _speak_sapi(text: str, out: Path) -> tuple[int, str]:
    txt = out.with_suffix(".txt")
    txt.write_text(text, encoding="utf-8")
    return mc.run(
        ["powershell", "-NoProfile", "-Command", _SAPI_SCRIPT, str(out), str(txt)], timeout=300
    )


def _cached_voice(engine: str, text: str) -> Path | None:
    base = os.environ.get("PAOS_DATA_DIR")
    if not base:
        return None
    model = _piper_model() if engine == "piper" else None
    key = hashlib.sha256(f"{engine}|{model.name if model else ''}|{text}".encode()).hexdigest()
    folder = Path(base) / "cache" / "tts"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{key[:24]}.wav"


class LocalTtsAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    def engine(self) -> str | None:
        if mc.stub_only():
            return None
        if _piper_available():
            return "piper"
        return "sapi" if _sapi_available() else None

    async def health(self) -> Health:
        if self.engine() is None:
            return Health(healthy=False, detail="Chưa có engine đọc: cài piper-tts + giọng Việt")
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(
            cost=0.0, latency_ms=2000 + len(payload.get("text", "")) * 8, confidence=0.6
        )

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        engine = self.engine()
        if engine is None:
            raise ProviderError(
                ErrorCode.PROVIDER_DOWN,
                "Không có engine TTS trên máy",
                hint="Cài giọng Việt: python -m piper.download_voices vi_VN-vais1000-medium",
            )
        out = mc.new_work_dir() / "voice.wav"
        speak = _speak_piper if engine == "piper" else _speak_sapi
        # nhớ theo (engine, giọng, câu): dựng lại hoặc chạy tiếp việc dở dùng đúng file cũ,
        # nhờ vậy độ dài cảnh không đổi và cảnh đã dựng được lấy lại từ cache
        cached = _cached_voice(engine, payload["text"])
        if cached is not None and cached.is_file():
            code, err = 0, ""
            await asyncio.to_thread(shutil.copyfile, cached, out)
        else:
            code, err = await asyncio.to_thread(speak, payload["text"], out)
            if cached is not None and code == 0 and out.is_file():
                await asyncio.to_thread(shutil.copyfile, out, cached)
        if code != 0 or not out.is_file():
            raise ProviderError(
                ErrorCode.INTERNAL,
                f"{engine} đọc lỗi (mã {code}): {err.strip()}",
                hint="Thử lại; kiểm tra giọng đã tải đủ",
            )
        return {
            "audio": {"path": str(out), "duration_sec": mc.wav_duration(out)},
            "meta": {"engine": engine, "deterministic": False},
        }

    async def cancel(self, call_id: str) -> None:
        pass
