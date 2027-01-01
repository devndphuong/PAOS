"""Mỗi kênh tự soạn bài; bài chưa đạt chỉ là nháp; kênh khác không thấy (ADR-0071)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from apps.paosd.wiring import Daemon, build_daemon
from kernel import scope

_NONE = Path("Z:/khong-ton-tai.yaml")


@pytest.fixture
async def daemon(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Daemon]:
    monkeypatch.setattr(scope, "fallback", None)
    made = await build_daemon(
        tmp_path / ".paos" / "state.db", tmp_path, energy_policy_path=_NONE, time_policy_path=_NONE
    )
    yield made
    await made.stop()


def _web(daemon: Daemon, brand: str = "") -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=daemon.app),
        base_url="http://127.0.0.1",
        headers={"x-paos-brand": brand} if brand else {},
    )


async def test_edit_draft_and_restore_stay_inside_one_channel(daemon: Daemon) -> None:
    async with _web(daemon) as web:
        made = await web.post("/v1/organizations/org_default/brands", json={"name": "Kênh hai"})
        other = made.json()["brand_id"]
        before = (await web.get("/v1/lessons")).json()
        assert all(not x["own"] and not x["problems"] for x in before["lessons"])

        lesson = before["lessons"][0]["lesson"] | {"title": "Bản của tôi"}
        saved = (await web.post("/v1/lessons", json={"lesson": lesson})).json()
        assert saved["problems"] == []
        mine = (await web.get("/v1/lessons")).json()["lessons"]
        assert len(mine) == len(before["lessons"])  # thay bài gốc, không thêm bản thứ hai
        assert (mine[0]["lesson"]["title"], mine[0]["own"]) == ("Bản của tôi", True)
        async with _web(daemon, other) as second:
            theirs = (await second.get("/v1/lessons")).json()["lessons"]
            assert not any(x["own"] for x in theirs)

        draft = before["blank"] | {"title": "Nháp"}
        draft["swap"] = {**draft["swap"], "ja": "水をお願いします。"}
        reply = (await web.post("/v1/lessons", json={"lesson": draft})).json()
        assert any("swap" in x for x in reply["problems"])
        assert reply["lesson"]["id"]

        await web.delete(f"/v1/lessons/{lesson['id']}")
        again = (await web.get("/v1/lessons")).json()["lessons"]
        assert before["lessons"][0]["lesson"] in [x["lesson"] for x in again]


async def test_nameless_or_broken_lessons_are_refused_or_kept_as_drafts(daemon: Daemon) -> None:
    async with _web(daemon) as web:
        assert (await web.post("/v1/lessons", json={"lesson": {"title": " "}})).status_code == 400
        reply = (await web.post("/v1/lessons", json={"lesson": {"title": "x"}})).json()
        assert reply["problems"]
