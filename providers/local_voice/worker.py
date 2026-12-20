# ruff: noqa — chạy bằng Python của `voice-venv` (có vieneu), KHÔNG chạy trong tiến trình paosd.
"""`python worker.py job.json`: {"voice", "temperature", "lines": [{"text", "out"}]}.

Nạp mô hình một lần, mỗi câu lưu ngay thành WAV 16-bit mono, nên chạy lại chỉ đọc phần thiếu."""

from __future__ import annotations

import json
import sys
import wave
from pathlib import Path


def main() -> None:
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    import numpy as np
    from vieneu import Vieneu

    tts = Vieneu()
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


if __name__ == "__main__":
    main()
