"""Provider dựng video THẬT (ffmpeg/Piper) — chạy thật nếu máy có ffmpeg, bỏ qua nếu không.

tests/conftest.py đặt PAOS_STUB_ONLY=1 (test luôn dùng stub); ở đây chủ động bật lại."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest

from providers import media_common as mc
from providers.local_card_image.adapter import LocalCardImageAdapter
from providers.local_ffmpeg.adapter import LocalFfmpegAdapter, rescale_srt
from providers.local_tts.adapter import LocalTtsAdapter
from sdk.provider import ProviderError

needs_ffmpeg = pytest.mark.skipif(mc.find_tool("ffmpeg") is None, reason="máy chưa cài ffmpeg")


@pytest.fixture
def real_media(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PAOS_STUB_ONLY", raising=False)


def test_stub_only_makes_real_providers_unhealthy() -> None:
    import asyncio  # noqa: PLC0415

    for adapter in (LocalTtsAdapter(), LocalCardImageAdapter(), LocalFfmpegAdapter()):
        assert asyncio.run(adapter.health()).healthy is False


def test_split_scenes_balances_sentences() -> None:
    text = "Một. Hai. Ba. Bốn. Năm. Sáu."
    scenes = mc.split_scenes(text, 3)
    assert len(scenes) == 3
    assert " ".join(scenes) == text
    assert mc.split_scenes("", 2) == ["PAOS"]
    assert len(mc.split_scenes("Chỉ một câu.", 5)) == 1  # không nhiều cảnh hơn số câu


def test_rescale_srt_stretches_last_cue_to_audio_length() -> None:
    srt = "1\n00:00:00,000 --> 00:00:02,000\nA\n\n2\n00:00:02,000 --> 00:00:04,000\nB\n"
    out = rescale_srt(srt, 8.0)
    assert "00:00:08,000" in out
    assert "00:00:04,000 --> 00:00:08,000" in out
    assert rescale_srt("không có mốc", 5.0) == "không có mốc"


def test_find_tool_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = tmp_path / "ffmpeg.exe"
    fake.write_text("x")
    monkeypatch.setenv("PAOS_FFMPEG", str(fake))
    assert mc.find_tool("ffmpeg") == str(fake)


@needs_ffmpeg
async def test_card_image_and_render_produce_real_mp4(real_media: None, tmp_path: Path) -> None:
    ffmpeg = mc.find_tool("ffmpeg")
    assert ffmpeg is not None
    wav = tmp_path / "v.wav"
    subprocess.run(  # noqa: S603, ASYNC221 — chỉ tạo file mẫu trong test
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=3",
            str(wav),
        ],
        check=True,
    )
    images = await LocalCardImageAdapter().invoke(
        "image.generate@1",
        {"prompt": "Minh hoạ: Xin chào. Đây là PAOS. Cảm ơn.", "count": 2},
        None,  # type: ignore[arg-type]
    )
    assert len(images["images"]) == 2
    assert all(Path(i["path"]).read_bytes()[:4] == b"\x89PNG" for i in images["images"])
    srt = "1\n00:00:00,000 --> 00:00:02,000\nXin chào\n"
    out = await LocalFfmpegAdapter().invoke(
        "video.render@1",
        {
            "images": images["images"],
            "voice": {"path": str(wav), "duration_sec": 3.0},
            "subtitle": {"text": srt},
        },
        None,  # type: ignore[arg-type]
    )
    video = Path(out["video"]["path"])
    assert video.read_bytes()[4:8] == b"ftyp"  # đúng container MP4
    assert out["video"]["image_count"] == 2
    assert out["video"]["bytes"] > 1000


async def test_render_without_real_voice_file_fails_cleanly(real_media: None) -> None:
    with pytest.raises(ProviderError):
        await LocalFfmpegAdapter().invoke(
            "video.render@1",
            {"voice": {"duration_sec": 3.0}, "subtitle": {"text": "x"}},
            None,  # type: ignore[arg-type]
        )


def _ffmpeg(*args: str) -> None:
    ffmpeg = mc.find_tool("ffmpeg")
    assert ffmpeg is not None
    subprocess.run([ffmpeg, "-y", "-v", "error", *args], check=True)  # noqa: S603


@needs_ffmpeg
async def test_render_from_user_photo_and_clip(real_media: None, tmp_path: Path) -> None:
    wav, photo, clip = tmp_path / "v.wav", tmp_path / "anh.jpg", tmp_path / "nguoi.mp4"
    await asyncio.to_thread(_ffmpeg, "-f", "lavfi", "-i", "sine=duration=4", str(wav))
    # ảnh DỌC và clip VUÔNG, ngắn hơn thời lượng cảnh
    await asyncio.to_thread(
        _ffmpeg, "-f", "lavfi", "-i", "testsrc=s=600x900", "-frames:v", "1", str(photo)
    )
    await asyncio.to_thread(
        _ffmpeg, "-f", "lavfi", "-i", "testsrc2=s=480x480:d=1", "-pix_fmt", "yuv420p", str(clip)
    )
    out = await LocalFfmpegAdapter().invoke(
        "video.render@1",
        {
            "images": [{"path": str(photo), "kind": "photo"}, {"path": str(clip), "kind": "clip"}],
            "voice": {"path": str(wav), "duration_sec": 4.0},
            "subtitle": {"text": "1\n00:00:00,000 --> 00:00:02,000\nXin chào\n"},
        },
        None,  # type: ignore[arg-type]
    )
    ffprobe = mc.find_tool("ffprobe")
    assert ffprobe is not None
    probe = [ffprobe, "-v", "error", "-show_entries", "stream=width,height,duration"]
    info = await asyncio.to_thread(
        subprocess.check_output, [*probe, "-of", "csv=p=0", out["video"]["path"]], text=True
    )
    width, height, duration = info.splitlines()[0].split(",")
    assert (width, height) == ("1280", "720")
    assert 3.8 < float(duration) < 4.3  # hai cảnh mỗi cảnh đủ 2s, clip 1s được lặp
