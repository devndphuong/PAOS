# ruff: noqa — chạy bằng Python của `voice-venv` (có vieneu), KHÔNG chạy trong tiến trình paosd.
"""`python worker.py job.json`: {"voice", "temperature", "lines": [{"text", "out"}]}.

Nạp mô hình một lần, mỗi câu lưu ngay thành WAV 16-bit mono, nên chạy lại chỉ đọc phần thiếu.
`python worker.py --serve` thì đọc đường dẫn job từ stdin và giữ mô hình (ADR-0052)."""

from __future__ import annotations

import json
import sys
import wave
from pathlib import Path


def speak(tts, job: dict) -> None:
    import numpy as np

    rate = int(getattr(tts, "sample_rate", 48000))
    for line in job["lines"]:
        audio = tts.infer(line["text"], voice=job["voice"], temperature=job["temperature"])
        pcm = (np.clip(np.asarray(audio, dtype=np.float32).reshape(-1), -1, 1) * 32767).astype(
            np.int16
        )
        out = Path(line["out"])
        partial = out.with_suffix(".part")
        with wave.open(str(partial), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(rate)
            f.writeframes(pcm.tobytes())
        partial.replace(out)
        print("doc xong", out.name, flush=True)


def main() -> None:
    from vieneu import Vieneu

    tts = Vieneu()
    if sys.argv[1] != "--serve":
        speak(tts, json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
        return
    for line in iter(sys.stdin.readline, ""):
        try:
            speak(tts, json.loads(Path(line.strip()).read_text(encoding="utf-8")))
            print("@@ok", flush=True)
        except Exception as exc:
            print("@@err " + " ".join(f"{type(exc).__name__}: {exc}".split())[:600], flush=True)


if __name__ == "__main__":
    main()
