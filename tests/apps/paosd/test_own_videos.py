"""Đăng thẳng video có sẵn: đo khung, chọn nơi đăng, không lẫn kênh, không đăng trùng (ADR-0075)."""

from __future__ import annotations

import subprocess
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from apps.paosd import own_videos
from kernel import clock
from providers import media_common as mc
from tests.apps.paosd.test_publisher import _World, safe, world

__all__ = ["safe", "world"]  # fixture dùng chung
_FFMPEG = mc.find_tool("ffmpeg")
pytestmark = pytest.mark.skipif(_FFMPEG is None, reason="máy chưa có ffmpeg")
_ALL = ["shorts", "video", "facebook", "tiktok"]


def _clip(path: Path, size: str, seconds: float = 4, color: str = "red") -> Path:
    cmd = [str(_FFMPEG), "-y", "-v", "error", "-f", "lavfi", "-i",
           f"color={color}:s={size}:r=5:d={seconds}", "-pix_fmt", "yuv420p", str(path)]  # fmt: skip
    subprocess.run(cmd, check=True, timeout=60)  # noqa: S603
    return path


async def _up(web: httpx.AsyncClient, path: Path) -> dict[str, Any]:
    made = await web.put(f"/v1/own-videos/{path.name}", content=path.read_bytes())
    assert made.status_code == 200, made.text
    return dict(made.json())


def _order(videos: list[dict[str, Any]], targets: list[str], **more: Any) -> dict[str, Any]:
    return {"videos": [v["id"] for v in videos], "targets": targets, "title": "Video của tôi",
            "description": "Lời giới thiệu", "tags": ["#hoc tieng", "nhat"], **more}  # fmt: skip


async def test_one_pair_of_files_goes_everywhere(world: _World, tmp_path: Path) -> None:
    await world.connect()
    async with world.web() as web:
        tall = await _up(web, _clip(tmp_path / "doc.mp4", "90x160"))
        wide = await _up(web, _clip(tmp_path / "ngang.mov", "160x90"))
        assert (tall["places"]["video"], wide["places"]["facebook"]) != ("", "")
        each = {"facebook": {"description": "Lời riêng cho Facebook"}}
        sent = await web.post("/v1/own-posts", json=_order([tall, wide], _ALL, each=each))
        assert sent.status_code == 200, sent.text
        await world.publisher.beat()
        rows = {(r["platform"], r["aspect"]): r for r in await world.rows()}
        assert set(rows) == {("youtube", "9:16"), ("youtube", "16:9"), ("facebook", "9:16"),
                             ("tiktok", "9:16")}  # fmt: skip
        assert {r["state"] for k, r in rows.items() if k[0] != "tiktok"} == {"PUBLISHED"}
        assert rows["tiktok", "9:16"]["state"] == "HANDED"
        assert Path(rows["youtube", "16:9"]["path"]).stem == wide["id"]
        [draft] = [p for p in (await web.get("/v1/publications")).json() if p["state"] == "HANDED"]
        assert draft["caption"].startswith("Lời giới thiệu")  # để dán vào TikTok
        [content] = (await web.get("/v1/contents")).json()
        texts = {v["platform"]: v["caption"] for v in content["variants"]}
        assert texts["youtube"] == "Lời giới thiệu\n\n#hoctieng #nhat"
        assert texts["facebook"].startswith("Lời riêng cho Facebook")
        redo = await web.post(
            f"/v1/contents/{content['content_id']}/decide", json={"action": "retry"}
        )
        assert redo.status_code == 409  # không có gì để dựng lại
        again = await web.post("/v1/own-posts", json=_order([tall], ["shorts"]))
        assert "Đúng tệp video này đã đăng" in again.json()["detail"]
        states = [c["state"] for c in (await web.get("/v1/contents")).json()]
        assert sorted(states) == ["CANCELLED", "SCHEDULED"]  # TikTok còn đợi bạn bấm đăng


async def test_wrong_shape_is_refused_with_the_reason(world: _World, tmp_path: Path) -> None:
    await world.connect()
    async with world.web() as web:
        wide = await _up(web, _clip(tmp_path / "a.mp4", "160x90"))
        for target, word in (("shorts", "khung dọc"), ("facebook", "khung dọc")):
            sent = await web.post("/v1/own-posts", json=_order([wide], [target]))
            assert sent.status_code == 409
            assert word in sent.json()["detail"]
        ok = await web.post("/v1/own-posts", json=_order([wide], ["video", "tiktok"]))
        assert {(r["platform"], r["aspect"]) for r in ok.json()} == {("youtube", "16:9"),
                                                                    ("tiktok", "16:9")}  # fmt: skip
        other = await _up(web, _clip(tmp_path / "b.mp4", "160x90", color="blue"))
        both = await web.post("/v1/own-posts", json=_order([wide, other], ["video"]))
        assert "một bản dọc và một bản ngang" in both.json()["detail"]


async def test_scheduled_text_limits_and_past_time(world: _World, tmp_path: Path) -> None:
    await world.connect()
    async with world.web() as web:
        tall = await _up(web, _clip(tmp_path / "a.mp4", "90x160"))
        long = await web.post("/v1/own-posts", json=_order([tall], ["shorts"], title="x" * 101))
        assert "tối đa 100" in long.json()["detail"]
        past = (clock.now() - timedelta(hours=1)).isoformat()
        late = await web.post("/v1/own-posts", json=_order([tall], ["shorts"], publish_at=past))
        assert late.status_code == 409
        later = (clock.now() + timedelta(hours=5)).isoformat()
        made = await web.post("/v1/own-posts", json=_order([tall], ["tiktok"], publish_at=later))
        assert made.json()[0]["state"] == "WAITING"


async def test_only_real_videos_of_this_channel(world: _World, tmp_path: Path) -> None:
    async with world.web() as web:
        assert (await web.put("/v1/own-videos/a.exe", content=b"x")).status_code == 400
        broken = await web.put("/v1/own-videos/a.mp4", content=b"khong phai video")
        assert "không phải video" in broken.json()["detail"]
        assert list(world.daemon_root().glob("*")) == []
        mine = await _up(web, _clip(tmp_path / "a.mp4", "90x160"))
        assert (await web.get(f"/v1/own-videos/{mine['id']}/raw")).status_code == 200
        assert [v["id"] for v in (await web.get("/v1/own-videos")).json()] == [mine["id"]]
        for bad in ("own-../../x", "..%2F..%2Fstate", "art_" + "0" * 26):
            assert (await web.get(f"/v1/own-videos/{bad}")).status_code == 404
        org = (await web.get("/v1/directory")).json()["organizations"][0]["org_id"]
        other = (await web.post(f"/v1/organizations/{org}/brands", json={"name": "Khác"})).json()
    async with world.web(other["brand_id"]) as web:
        assert (await web.get("/v1/own-videos")).json() == []
        assert (await web.get(f"/v1/own-videos/{mine['id']}")).status_code == 404
        sent = await web.post("/v1/own-posts", json=_order([mine], ["tiktok"]))
        assert sent.status_code == 404


async def test_disk_is_never_filled(world: _World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(own_videos, "_MAX_BYTES", 10)

    async def big() -> AsyncIterator[bytes]:
        yield b"x" * 8
        yield b"x" * 8

    async with world.web() as web:
        sent = await web.put("/v1/own-videos/a.mp4", content=big())
    assert "quá lớn" in sent.json()["detail"]
    assert list(world.daemon_root().glob("*")) == []


def test_long_tall_video_is_a_normal_youtube_video() -> None:
    where = own_videos.places({"width": 1080, "height": 1920, "seconds": 400.0})
    assert where == {
        "shorts": "Shorts cần khung dọc, dài tối đa 3 phút", "video": "",
        "facebook": "Facebook Reels chỉ nhận video từ 3 đến 90 giây", "tiktok": "",
    }  # fmt: skip
