"""Lõi dựng video (ADR-0042): timeline, phụ đề, âm thanh và một lần dựng THẬT cỡ xem trước."""

from __future__ import annotations

import importlib.util
import math
import struct
import wave
from pathlib import Path

import pytest

from providers import media_common as mc

_LIBS = all(importlib.util.find_spec(m) for m in ("skia", "moderngl", "PIL", "cv2", "numpy"))
pytestmark = pytest.mark.skipif(
    not _LIBS or mc.find_tool("ffmpeg") is None, reason="máy chưa có thư viện dựng hình/ffmpeg"
)


def _tone(path: Path, seconds: float) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(22050)
        n = int(22050 * seconds)
        f.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 8))) for i in range(n)))


def test_timeline_fits_voice_and_captions_break_sensibly() -> None:
    from providers.local_studio.compose import build_timeline  # noqa: PLC0415
    from providers.local_studio.gfx import caption_chunks, word_timings  # noqa: PLC0415

    board = {"template": "fashion", "scenes": [{"id": "s01", "voice": "a b"}, {"id": "s02"}]}
    scenes, total = build_timeline(board, {"s01": {"duration_sec": 5.0}}, {})
    assert scenes[0]["duration"] >= 5.5  # giọng 5s không bị cắt
    assert scenes[1]["start"] == pytest.approx(scenes[0]["duration"])
    assert total == pytest.approx(scenes[0]["duration"] + scenes[1]["duration"])
    words = word_timings("Áo khoác, áo len, hoodie, áo phao và khăn choàng rất ấm.", 6.0)
    chunks = caption_chunks(words)
    assert all(len(c) >= 2 for c in chunks[:-1])  # dấu phẩy không cắt vụn
    assert words[-1]["end"] == pytest.approx(6.15, abs=0.05)


def test_audio_is_generated_ducked_and_not_clipped() -> None:
    import numpy as np  # noqa: PLC0415

    from providers.local_studio import audio  # noqa: PLC0415

    bed = audio.music(4.0, 100, "major", drums=True)
    assert len(bed) == 4 * audio.SR
    voice = np.sin(np.arange(audio.SR) / 6.0)
    mixed, only_voice = audio.mix(4.0, [(1.0, voice)], [(0.5, "whoosh")], bed)
    assert float(np.max(np.abs(mixed))) <= 0.98
    music_only = np.abs(mixed - only_voice)
    assert (
        music_only[int(1.3 * audio.SR) : int(1.8 * audio.SR)].mean()
        < music_only[int(2.6 * audio.SR) : int(3.0 * audio.SR)].mean()
    )  # nhạc hạ xuống khi có giọng


def test_compose_real_preview_with_photo_clip_and_recorded_voice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PIL import Image, ImageDraw  # noqa: PLC0415

    from providers.local_studio.compose import compose  # noqa: PLC0415

    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path / "data"))
    photo = tmp_path / "nguoi.jpg"
    img = Image.new("RGB", (600, 900), (120, 170, 220))
    ImageDraw.Draw(img).ellipse((210, 300, 390, 850), fill=(180, 40, 60))
    img.save(photo)
    voice = tmp_path / "giong.wav"
    _tone(voice, 1.2)
    board = {
        "template": "news",
        "aspect": "9:16",
        "ticker": "Tin mới",
        "brand": "PAOS",
        "music": "auto",
        "boxes": {"nguoi.jpg": [0.25, 0.25, 0.5, 0.72]},
        "scenes": [
            {
                "id": "s01",
                "role": "hook",
                "title": "TIÊU ĐỀ RẤT DÀI " * 3,
                "voice": "Xin chào bạn.",
                "media": "nguoi.jpg",
                "cutout": True,
                "effects": ["snow", "confetti", "shake"],
            },
            {
                "id": "s02",
                "role": "cta",
                "title": "MUA NGAY",
                "cta": "Mua",
                "price": "99k",
                "rating": 4,
                "step": 2,
                "duration": 1.5,
                "transition": "circle",
            },
        ],
    }
    payload = {
        "storyboard": board,
        "files": {"nguoi.jpg": str(photo)},
        "voices": {"s01": {"path": str(voice), "duration_sec": 0}},
        "preview": True,
    }
    first = compose(payload)
    assert Path(first["path"]).read_bytes()[4:8] == b"ftyp"
    assert first["qc"]["errors"] == []
    assert first["qc"]["scenes_rendered"] == 2
    assert first["duration_sec"] == pytest.approx(3.0 + 1.5, abs=0.1)  # mẫu news: cảnh tối thiểu 3s
    assert "Xin chào bạn." in Path(first["srt_path"]).read_text(encoding="utf-8")
    again = compose(payload)
    assert again["qc"]["scenes_cached"] == 2  # không sửa gì thì không dựng lại
