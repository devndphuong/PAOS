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
    assert all(len(c) >= 2 for c in chunks)  # không cụm nào trơ một chữ
    assert [w for c in chunks for w in c] == words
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


def test_keyframes_interpolate_and_never_show_black_edges() -> None:
    from providers.local_studio.gfx import keyframe_at  # noqa: PLC0415

    keys = [{"t": 0, "zoom": 1, "x": 0.4}, {"t": 1, "zoom": 2, "x": 0.9, "y": -0.2}]
    assert keyframe_at(keys, 0) == (1, 0, 0)  # chưa phóng thì không kéo được
    assert keyframe_at(keys, 1) == (2, 0.5, -0.2)  # kéo tối đa đúng phần dôi ra
    zoom, x, _y = keyframe_at(keys, 0.5)
    assert zoom == pytest.approx(1.5)
    assert 0 < x < 0.5


def test_compose_plays_a_clip_with_keyframes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from providers.local_studio.compose import compose  # noqa: PLC0415

    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path / "data"))
    clip = tmp_path / "doan.mp4"
    cmd = [mc.find_tool("ffmpeg") or "ffmpeg", "-y", "-v", "error", "-f", "lavfi"]
    code, err = mc.run([*cmd, "-i", "testsrc=s=192x336:r=24:d=1", "-pix_fmt", "yuv420p", str(clip)])
    assert code == 0, err
    scene = {
        "id": "s01",
        "title": "ĐỘNG",
        "media": "doan.mp4",
        "duration": 2.0,
        "keyframes": [{"t": 0, "zoom": 1}, {"t": 1, "zoom": 1.4, "x": 0.2}],
    }
    out = compose(
        {
            "storyboard": {"template": "product", "aspect": "9:16", "scenes": [scene]},
            "files": {"doan.mp4": str(clip)},
            "preview": True,
        }
    )
    assert out["qc"]["errors"] == []
    assert out["duration_sec"] == pytest.approx(2.6, abs=0.7)


class _FakeSession:
    """Đóng vai mô hình tách người: coi vùng tối của ảnh là người."""

    class _Input:
        name = "x"

    def get_inputs(self) -> list[_Input]:
        return [self._Input()]

    def run(self, _outputs: object, feed: dict[str, object]) -> list[object]:
        x = feed["x"]
        return [(x[:, :1] < 0).astype("float32")]  # type: ignore[index]


def test_cutout_uses_the_model_when_present_and_refuses_empty_photos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import numpy as np  # noqa: PLC0415

    from providers.local_studio import cutout  # noqa: PLC0415

    model = tmp_path / cutout.MODEL_FILE
    model.write_bytes(b"gia")
    monkeypatch.setenv("PAOS_CUTOUT_MODEL", str(model))
    monkeypatch.setattr(cutout, "_session", lambda _path: _FakeSession())
    assert cutout.model_path() == model

    photo = np.full((600, 400, 3), 240, np.uint8)
    photo[150:600, 120:280] = 20  # "người" tối trên nền sáng
    parts = cutout.cut_out(photo)
    assert parts is not None
    alpha = parts[0][..., 3]
    assert alpha[400, 200] == 255
    assert alpha[50, 30] == 0
    assert parts[1].shape == photo.shape

    assert cutout.cut_out(np.full((600, 400, 3), 240, np.uint8)) is None  # ảnh không có người

    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path / "data"))
    first = cutout.cut_out(photo)
    monkeypatch.setattr(cutout, "_separate", lambda *_: pytest.fail("phải lấy từ cache"))
    again = cutout.cut_out(photo)
    assert first is not None and again is not None
    assert (first[0] == again[0]).all() and (first[1] == again[1]).all()


def test_cutout_falls_back_to_grabcut_without_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    import numpy as np  # noqa: PLC0415

    from providers.local_studio import cutout  # noqa: PLC0415

    monkeypatch.setattr(cutout, "model_path", lambda: None)
    photo = np.full((300, 200, 3), 230, np.uint8)
    photo[90:290, 60:140] = (180, 30, 40)
    parts = cutout.cut_out(photo, [0.2, 0.2, 0.6, 0.78])
    assert parts is not None
    assert parts[0][200, 100, 3] > 200
    assert parts[0][20, 20, 3] < 20


def test_lookbook_video_and_ten_boards_from_one_garment_photo(tmp_path: Path) -> None:
    from PIL import Image, ImageDraw  # noqa: PLC0415

    from providers.local_studio import lookbook  # noqa: PLC0415

    photo = tmp_path / "ao.jpg"
    img = Image.new("RGB", (600, 800), (240, 240, 240))
    draw = ImageDraw.Draw(img)
    draw.rectangle((150, 200, 450, 650), fill=(40, 42, 50))
    for i in range(6):  # 6 họa tiết màu để kiểu "bung" có thứ mà bay
        x, y = 180 + (i % 3) * 90, 390 + (i // 3) * 110
        draw.ellipse((x, y, x + 55, y + 55), fill=(230, 60 + i * 25, 40))
    img.save(photo)

    boards = lookbook.render_boards({"outfits": [str(photo)], "title": "Mới"}, tmp_path)
    assert len(boards["images"]) == 10
    assert all(Path(b["path"]).stat().st_size > 5000 for b in boards["images"])

    out = tmp_path / "v.mp4"
    info = lookbook.render_video(
        {"outfits": [str(photo)], "style": "burst", "seconds": 5, "preview": True},
        mc.find_tool("ffmpeg") or "ffmpeg",
        out,
    )
    assert info["duration_sec"] == 5
    assert out.read_bytes()[4:8] == b"ftyp"


def test_sales_film_renders_segments_and_three_short_cuts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PIL import Image, ImageDraw  # noqa: PLC0415

    from providers.local_studio.film import compose_film  # noqa: PLC0415

    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path / "data"))
    photo = tmp_path / "ao.jpg"
    img = Image.new("RGB", (500, 700), (240, 240, 240))
    ImageDraw.Draw(img).rectangle((130, 160, 370, 580), fill=(60, 40, 90))
    img.save(photo)
    kinds = ["hook", "alive", "court", "board", "quiz", "stats", "chat", "versus", "eras", "offer"]
    segments = [
        {
            "kind": kind,
            "line": "Xin chào bạn.",
            "head": "THỬ",
            "media": "auto",
            "short": [1, 2, 3] if kind in ("hook", "offer") else [],
            "data": {"options": ["a", "b"], "answer": 0, "messages": [[0, "chào"]], "era": "80s"},
        }
        for kind in kinds
    ]
    made = compose_film(
        {"segments": segments, "photos": [str(photo)], "preview": True, "info": {"name": "Áo"}}
    )
    assert Path(made["video"]["path"]).read_bytes()[4:8] == b"ftyp"
    assert made["video"]["duration_sec"] == pytest.approx(9 * 4 + 6, abs=0.5)
    assert len(made["shorts"]) == 3


def test_promo_previews_every_template_in_every_style(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PIL import Image, ImageDraw  # noqa: PLC0415

    from providers.local_studio.promo import TEMPLATES, compose_promo  # noqa: PLC0415

    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path / "data"))
    photo = tmp_path / "ao.jpg"
    img = Image.new("RGB", (400, 560), (240, 240, 240))
    ImageDraw.Draw(img).rectangle((100, 130, 300, 470), fill=(30, 90, 170))
    img.save(photo)
    styles = ("trending", "cinematic", "minimal", "ugc")
    items = [{"template": t, "style": styles[i % 4]} for i, t in enumerate(TEMPLATES)]
    made = compose_promo({"items": items, "photos": [str(photo)], "preview": True})
    assert [v["template"] for v in made["videos"]] == list(TEMPLATES)
    assert made["color"] == "Xanh dương"
    for video in made["videos"]:
        assert Path(video["path"]).stat().st_size > 8000  # không ra video đen rỗng


def test_beat_detection_finds_the_tempo_of_a_click_track() -> None:
    import numpy as np  # noqa: PLC0415

    from providers.local_studio import audio, music  # noqa: PLC0415

    track, beats = music.compose_track("fashion", 8.0, seed=3)
    assert beats[1] - beats[0] == pytest.approx(60 / 118, abs=1e-3)
    clicks = np.zeros(audio.SR * 12)
    for i in range(24):  # 120 BPM
        start = int(i * 0.5 * audio.SR)
        clicks[start : start + 800] = np.random.default_rng(i).standard_normal(800)
    bpm, found = music.detect_beats(clicks)
    assert bpm == pytest.approx(120, abs=2)
    assert found[1] - found[0] == pytest.approx(0.5, abs=0.02)
    assert len(track) == int(8.0 * audio.SR)
