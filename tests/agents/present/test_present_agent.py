"""Một nội dung thành cảnh: đúng hình thức của kênh, nói rõ khi thiếu tranh (ADR-0071)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agents.present.agent import PresentAgent, script
from sdk.agent import AgentError

_ITEM = {
    "title": "Nồi mini", "punch": "Có đáng mua không?", "hook": "Ở một mình nên mua không?",
    "points": ["Dễ rửa.", "Dây ngắn.", "Hợp người ở một mình."],
    "keys": ["Dễ rửa", "Dây ngắn", "Một mình"],
    "kinds": ["true", "false", "step"], "tags": ["ĐƯỢC", "CHƯA ĐƯỢC", "HỢP VỚI AI"],
    "cta": "Bình luận giúp mình nhé", "pictures": ["a rice cooker", "a sink", "a cord", "a bowl"],
}  # fmt: skip
_LOOK = {"palette": "sky", "voice": "Trúc Ly", "art": "photo", "host": ""}


class _Ctx:
    def __init__(self, root: Path, draws: bool = True, speaks: bool = True) -> None:
        self.root, self.draws, self.speaks = root, draws, speaks
        self.calls: dict[str, dict[str, Any]] = {}
        self.files: list[str] = []

    async def progress(self, *_a: Any) -> None:
        return None

    async def call(self, ref: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls[ref] = payload
        if ref == "text.generate@1":
            return {"text": '{"pictures": ["a pot", "a sink", "a plug", "a table"]}'}
        if ref == "audio.narrate@1":
            path = "a.wav" if self.speaks else ""
            return {"scenes": [{"id": s["id"], "path": path} for s in payload["scenes"]]}
        if ref == "image.illustrate@1":
            if not self.draws:
                raise RuntimeError("card bận")
            return {"images": [{"id": s["id"], "path": f"{s['id']}.png"} for s in payload["shots"]]}
        made = [
            {"aspect": a, "path": "v.mp4", "cover_path": "c.png", "stills": ["1.png"], "qc": {}}
            for a in payload["aspects"]
        ]
        return {"video": {"duration_sec": 20.0, "srt_path": "s.srt", "videos": made}}

    async def write_artifact_file(self, _k: str, name: str, _p: Path, mime: str = "") -> str:
        self.files.append(name)
        return name

    async def write_artifact(self, _k: str, name: str, _t: str, mime: str = "") -> str:
        self.files.append(name)
        return name


async def _run(ctx: _Ctx, **over: Any) -> Any:
    agent = PresentAgent()
    await agent.initialize(ctx)  # type: ignore[arg-type]
    inputs = {"item": _ITEM, "look": _LOOK, "aspects": ["9:16", "16:9"], **over}
    checked = await agent.validate(inputs)
    assert checked.ok, checked.reason
    return await agent.execute(await agent.think(inputs))


async def test_every_shape_cover_and_still_is_kept(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path)
    await _run(ctx)
    assert ctx.files[-1] == "video-doc.mp4"
    assert {"video-ngang.mp4", "bia-doc.png", "bo-anh-ngang-1.png", "phu-de.srt"} <= set(ctx.files)
    shots = ctx.calls["image.illustrate@1"]
    assert shots["checkpoint"] == "realistic"
    assert [s["id"] for s in shots["shots"]] == ["hook", "p1", "p2", "p3"]
    assert "no " not in shots["shots"][0]["prompt"]  # bộ vẽ nhanh hiểu ngược lời phủ định


async def test_own_photos_replace_drawings(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path)
    await _run(ctx, photos=["a.jpg", "b.png", "clip.mp4"])
    assert "image.illustrate@1" not in ctx.calls
    used = ctx.calls["video.present@1"]["pictures"]
    assert used == {"hook": "a.jpg", "p1": "b.png", "p2": "a.jpg", "p3": "b.png"}


async def test_older_content_still_gets_one_picture_per_scene(tmp_path: Path) -> None:
    ctx = _Ctx(tmp_path)
    await _run(ctx, item={**_ITEM, "pictures": None})
    prompts = [s["prompt"] for s in ctx.calls["image.illustrate@1"]["shots"]]
    assert len(set(prompts)) == 4


async def test_missing_pictures_are_told_and_missing_voice_stops(tmp_path: Path) -> None:
    result = await _run(_Ctx(tmp_path, draws=False))
    assert "chưa vẽ được tranh" in result.data["notes"][0]
    with pytest.raises(AgentError, match="Giọng đọc"):
        await _run(_Ctx(tmp_path, speaks=False))


async def test_mismatched_script_is_refused() -> None:
    agent = PresentAgent()
    bad = {"item": {**_ITEM, "keys": ["một"]}, "look": _LOOK, "aspects": ["9:16"]}
    assert not (await agent.validate(bad)).ok


def test_last_scene_says_what_the_call_to_action_asks() -> None:
    assert script(_ITEM)[-1]["key"] == "Bình luận nhé!"
    assert script({**_ITEM, "cta": "Lưu lại để dùng"})[-1]["key"] == "Lưu lại nhé!"
