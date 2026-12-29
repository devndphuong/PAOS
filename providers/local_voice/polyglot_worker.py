# ruff: noqa — chạy bằng Python của `polyglot-venv`, KHÔNG chạy trong tiến trình paosd.
"""`python polyglot_worker.py <thư mục mô hình>`: mỗi dòng stdin là một file job
{"voice": "st:F1" | "kk:zf_001", "language", "lines": [{"text", "out"}]}. Giữ mô hình đã nạp
(ADR-0053)."""

from __future__ import annotations

import json

import sys
import wave
from pathlib import Path

ROOT = Path(sys.argv[1])


class Supertonic:
    rate = 44100

    def __init__(self):
        from supertonic import TTS

        self.tts = TTS(model="supertonic-3", model_dir=ROOT / "supertonic3", auto_download=False)
        self.rate = int(self.tts.sample_rate)
        self.styles = {}

    def say(self, text, voice, language):
        if voice not in self.styles:
            self.styles[voice] = self.tts.get_voice_style(voice)
        wav, _seconds = self.tts.synthesize(
            text, voice_style=self.styles[voice], lang=language, total_steps=12, speed=1.0
        )
        return wav.reshape(-1), None


class KokoroChinese:
    rate = 24000

    def __init__(self):
        import onnxruntime
        from misaki import espeak, zh

        base = ROOT / "kokoro-zh"
        self.net = onnxruntime.InferenceSession(
            str(base / "onnx" / "model.onnx"), providers=["CPUExecutionProvider"]
        )
        self.vocab = json.loads((base / "tokenizer.json").read_text(encoding="utf-8"))["model"][
            "vocab"
        ]
        english = espeak.EspeakG2P(language="en-us")  # tên riêng, nhãn hiệu viết bằng chữ Latin
        self.g2p = zh.ZHG2P(version="1.1", en_callable=lambda t: english(t)[0])
        self.voices = {}

    def say(self, text, voice, _language):
        import numpy as np
        from pypinyin import Style, pinyin

        if voice not in self.voices:
            raw = np.fromfile(ROOT / "kokoro-zh" / "voices" / f"{voice}.bin", np.float32)
            self.voices[voice] = raw.reshape(-1, 1, 256)
        sounds, _ = self.g2p(text)
        ids = [self.vocab[c] for c in sounds if c in self.vocab][:508]
        if not ids:
            raise ValueError(f"không đọc được: {text[:40]}")
        feed = {
            "input_ids": np.array([[0, *ids, 0]], np.int64),
            "style": self.voices[voice][len(ids) - 1],
            "speed": np.array([1.0], np.float32),
        }
        audio = self.net.run(None, feed)[0].reshape(-1)
        spoken = [x[0] for x in pinyin(text, style=Style.NORMAL, errors=lambda s: list(s))]
        return audio, spoken if len(spoken) == len(text) else None


DICTIONARY = {}


def reading(text, language):
    """Cách đọc từng từ cho phụ đề; ngôn ngữ không cần thì trả rỗng."""
    import readings

    if language == "ko":
        return readings.korean(text)
    if language == "ja":
        if "ja" not in DICTIONARY:
            from janome.tokenizer import Tokenizer

            DICTIONARY["ja"] = Tokenizer()
        words = readings.japanese(text, list(DICTIONARY["ja"].tokenize(text)))
    elif language == "zh":
        import jieba
        from pypinyin import Style, lazy_pinyin

        def say(word):
            return "".join(lazy_pinyin(word, style=Style.TONE, errors="ignore"))

        words = readings.chinese(jieba.lcut(text), say)
    else:
        return []
    return readings.tidy(words)


MAKERS = {"st": Supertonic, "kk": KokoroChinese}
LOADED = {}


def trim(audio, rate):
    """Bỏ khoảng lặng đầu cuối để nhịp do đạo diễn đặt, không phải do mô hình."""
    import numpy as np

    loud = np.flatnonzero(np.abs(audio) > 0.012 * max(1e-6, float(np.abs(audio).max())) + 1e-4)
    if not len(loud):
        return audio
    pad = int(0.04 * rate)
    return audio[max(0, loud[0] - pad) : loud[-1] + 2 * pad]


def speak(job):
    import numpy as np

    kind, _, voice = job["voice"].partition(":")
    for line in job["lines"]:
        words = reading(line["text"], job["language"])
        Path(line["out"]).with_suffix(".words.json").write_text(
            json.dumps(words, ensure_ascii=False), encoding="utf-8"
        )
        if Path(line["out"]).is_file():  # đã có tiếng, chỉ thiếu cách đọc
            continue
        if kind not in LOADED:
            LOADED[kind] = MAKERS[kind]()
        engine = LOADED[kind]
        audio, sounds = engine.say(line["text"], voice, job["language"])
        audio = trim(np.asarray(audio, np.float32), engine.rate)
        pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
        out = Path(line["out"])
        if sounds:
            out.with_suffix(".sounds.json").write_text(
                json.dumps(sounds, ensure_ascii=False), encoding="utf-8"
            )
        partial = out.with_suffix(".part")
        with wave.open(str(partial), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(engine.rate)
            f.writeframes(pcm.tobytes())
        partial.replace(out)


for row in iter(sys.stdin.readline, ""):
    try:
        speak(json.loads(Path(row.strip()).read_text(encoding="utf-8")))
        print("@@ok", flush=True)
    except Exception as exc:
        print("@@err " + " ".join(f"{type(exc).__name__}: {exc}".split())[:600], flush=True)
