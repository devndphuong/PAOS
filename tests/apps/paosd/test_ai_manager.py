"""AI Manager đi trọn vòng: lời nói -> kế hoạch -> duyệt -> dựng -> báo cáo (ADR-0068)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from apps.paosd import ai_manager as module
from apps.paosd.ai_manager import AiManager
from apps.paosd.production import aspect_for, headline, storyboard, variant
from apps.paosd.records import CONTENTS, Records
from apps.paosd.wiring import Daemon, build_daemon
from kernel import scope
from sdk.provider import CallContext, Estimate, Health, ProviderError, ProviderManifest

_NONE = Path("Z:/khong-ton-tai.yaml")
_NAMES = ("Pha phin đúng nhiệt", "Chọn hạt cho người mới", "Rửa phin mỗi ngày")


def _manifest(provider: str, capability: str) -> ProviderManifest:
    return ProviderManifest(
        provider_id=provider,
        implements=[capability],
        provider_class="local",
        privacy="private",
        cost={},
        limits={},
        resources=[],
        health_check={},
        quality_hint={},
    )


class _Base:
    async def health(self) -> Health:
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=0, confidence=1.0)

    async def cancel(self, call_id: str) -> None:
        return None


class _Writer(_Base):
    manifest = _manifest("stub.deterministic", "text.generate@1")

    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def invoke(self, _c: str, payload: dict[str, Any], _x: CallContext) -> dict[str, Any]:
        self.prompts.append(payload["prompt"])
        count = payload["json_schema"]["properties"]["items"]["minItems"]
        items = [
            {
                "title": name,
                "hook": f"Bạn đã biết {name.lower()}?",
                "points": [f"{name}, bước {word}" for word in ("một", "hai", "ba")],
                "cta": "Ghé quán nhé",
                "tags": ["caphe", "phin", "saigon"],
            }
            for name in _NAMES[:count]
        ]
        return {"text": json.dumps({"items": items}), "usage": {}, "meta": {}}


class _Studio(_Base):
    manifest = _manifest("stub.compose", "video.compose@1")

    def __init__(self) -> None:
        self.fail = 0
        self.boards: list[dict[str, Any]] = []
        self.gate = asyncio.Event()
        self.gate.set()

    async def invoke(self, _c: str, payload: dict[str, Any], _x: CallContext) -> dict[str, Any]:
        self.boards.append(payload["storyboard"])
        await self.gate.wait()
        if self.fail:
            self.fail -= 1
            raise ProviderError("PROVIDER_DOWN", "ffmpeg hỏng", retryable=False, hint="thử lại")
        return {"video": {"placeholder_text": "[video]", "duration_sec": 9.0}}


class _Crash(BaseException):
    """Máy tắt ngang: không `except Exception` nào bắt được."""


class _World:
    def __init__(self, root: Path) -> None:
        self.root, self.writer, self.studio = root, _Writer(), _Studio()
        self.daemon: Daemon = None  # type: ignore[assignment]

    async def start(self) -> None:
        self.daemon = await build_daemon(
            self.root / ".paos" / "state.db",
            self.root,
            energy_policy_path=_NONE,
            time_policy_path=_NONE,
            adapter_overrides={"stub.deterministic": self.writer, "stub.compose": self.studio},
        )
        await self.channel(scope.DEFAULT_BRAND, formats=["tips"])

    async def channel(self, brand: str, **profile: Any) -> None:
        """Hồ sơ tối thiểu để AI Manager nhận việc (ADR-0070)."""
        known = {"niche": "cà phê", "audience": "người mới pha", **profile}
        with scope.use(scope.DEFAULT):
            await self.daemon.runner._directory.change("brands", brand, {"profile": known})

    def web(self, brand: str = "") -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.daemon.app),
            base_url="http://127.0.0.1",
            headers={"x-paos-brand": brand} if brand else {},
        )

    @property
    def manager(self) -> AiManager:
        found = self.daemon.app.state.housekeeping.args[-1]
        assert isinstance(found, AiManager)
        return found


@pytest.fixture
async def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[_World]:
    monkeypatch.setattr(scope, "fallback", None)
    made = _World(tmp_path)
    await made.start()
    yield made
    await made.daemon.stop()


async def _poll(read: Any, good: Any) -> Any:
    value = None
    for _ in range(600):
        value = (await read()).json()
        if good(value):
            return value
        await asyncio.sleep(0.02)
    raise AssertionError(value)


async def _planned(web: httpx.AsyncClient, request: str) -> dict[str, Any]:
    reply = (await web.post("/v1/manager", json={"request": request})).json()
    assert reply["kind"] == "campaign", reply
    found = await _poll(lambda: web.get("/v1/approvals"), bool)
    ask: dict[str, Any] = found[0]
    return ask


async def _decide(web: httpx.AsyncClient, ask: dict[str, Any], approved: bool = True) -> None:
    body = {"approved": approved}
    assert (await web.post(f"/v1/approvals/{ask['approval_id']}", json=body)).is_success


def _states(contents: list[dict[str, Any]]) -> list[str]:
    return [c["state"] for c in contents]


_ASK = "Làm 3 video TikTok và Facebook về cà phê phin, từ ngày mai lúc 9 giờ"


async def test_from_one_sentence_to_finished_videos(world: _World) -> None:
    async with world.web() as web:
        ask = await _planned(web, _ASK)
        assert "Pha phin đúng nhiệt (09:00" in ask["detail"]["Kế hoạch"]
        assert (await web.get("/v1/contents")).json() == []  # chưa duyệt thì chưa tạo gì
        assert world.studio.boards == []

        await _decide(web, ask)
        done = await _poll(lambda: web.get("/v1/contents"), lambda c: _states(c) == ["READY"] * 3)
        assert [c["title"] for c in done] == list(_NAMES)
        assert [v["platform"] for v in done[0]["variants"]] == ["tiktok", "facebook"]
        assert "#caphe" in done[0]["variants"][0]["caption"]
        assert [b["scenes"][0]["title"] for b in world.studio.boards] == [n.upper() for n in _NAMES]
        [campaign] = (await web.get("/v1/campaigns")).json()
        assert campaign["platforms"] == ["tiktok", "facebook"]

        report = (await web.post("/v1/manager", json={"request": "tình hình tới đâu"})).json()
        assert report["kind"] == "report"
        assert "3 dựng xong" in report["reply"]

        # lần sau: tiêu đề cũ được đưa vào danh sách tránh trùng
        await web.post("/v1/manager", json={"request": "Làm 1 video tiktok cà phê"})
        await _poll(
            lambda: web.get("/v1/manager"),
            lambda m: m[0]["state"] in ("FAILED", "WAITING"),
        )
        assert f"- {_NAMES[0]}" in world.writer.prompts[-1]


async def test_denied_plan_creates_nothing(world: _World) -> None:
    async with world.web() as web:
        await _decide(web, await _planned(web, _ASK), approved=False)
        await _poll(lambda: web.get("/v1/manager"), lambda m: m[0]["state"] == "FAILED")
        await world.manager.beat()
        assert (await web.get("/v1/contents")).json() == []
        assert (await web.get("/v1/campaigns")).json() == []


async def test_failure_is_retried_once_then_shown(world: _World) -> None:
    world.studio.fail = 3  # video đầu hỏng 2 lần, video hai hỏng 1 lần rồi được
    async with world.web() as web:
        await _decide(web, await _planned(web, _ASK))
        done = await _poll(
            lambda: web.get("/v1/contents"),
            lambda c: len(c) == 3 and not {"PLANNED", "PRODUCING"} & set(_states(c)),
        )
        assert _states(done) == ["NEEDS_ATTENTION", "READY", "READY"]
        assert "ffmpeg hỏng" in done[0]["error"]
        assert [c["attempts"] for c in done] == [2, 2, 1]
        assert "⚠ Pha phin đúng nhiệt" in (await web.get("/v1/manager/report")).json()["report"]

        url = f"/v1/contents/{done[0]['content_id']}/decide"
        assert (await web.post(url, json={"action": "approve"})).status_code == 409
        assert (await web.post(url, json={"action": "retry"})).is_success
        await _poll(lambda: web.get("/v1/contents"), lambda c: _states(c) == ["READY"] * 3)
        refused = await web.post(url, json={"action": "approve"})
        assert refused.status_code == 409
        assert "chưa xác nhận" in refused.json()["detail"]
        yes = {"action": "approve", "checked": done[0]["body"]["checks"]}
        assert (await web.post(url, json=yes)).json()["state"] == "APPROVED"


async def test_one_video_at_a_time_and_pause_stops_the_rest(world: _World) -> None:
    world.studio.gate.clear()
    async with world.web() as web:
        await _decide(web, await _planned(web, _ASK))
        now = await _poll(
            lambda: web.get("/v1/contents"), lambda c: "PRODUCING" in _states(c) and len(c) == 3
        )
        assert _states(now) == ["PRODUCING", "PLANNED", "PLANNED"]
        [campaign] = (await web.get("/v1/campaigns")).json()
        url = f"/v1/campaigns/{campaign['campaign_id']}/state"
        await web.post(url, json={"state": "PAUSED"})
        world.studio.gate.set()
        await _poll(lambda: web.get("/v1/contents"), lambda c: _states(c)[0] == "READY")
        await world.manager.beat()
        assert _states((await web.get("/v1/contents")).json()) == ["READY", "PLANNED", "PLANNED"]
        await web.post(url, json={"state": "ACTIVE"})
        await _poll(lambda: web.get("/v1/contents"), lambda c: _states(c) == ["READY"] * 3)


async def test_restart_in_the_middle_loses_and_repeats_nothing(world: _World) -> None:
    world.studio.gate.clear()
    async with world.web() as web:
        await _decide(web, await _planned(web, _ASK))
        await _poll(lambda: web.get("/v1/contents"), lambda c: "PRODUCING" in _states(c))
    await world.daemon.stop()
    world.studio.gate.set()
    await world.start()
    await world.manager.beat()
    async with world.web() as web:
        done = await _poll(lambda: web.get("/v1/contents"), lambda c: _states(c) == ["READY"] * 3)
        assert [c["attempts"] for c in done] == [1, 1, 1]
        jobs = [p for p in (await web.get("/v1/processes")).json() if p["name"] in _NAMES]
        assert len(jobs) == 3


async def test_crash_between_marking_and_creating_the_job(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with world.web() as web:
        ask = await _planned(web, "Làm 1 video tiktok cà phê từ mai")
        real = world.manager._launcher.launch

        async def _die(**_k: Any) -> Any:
            raise _Crash

        monkeypatch.setattr(world.manager._launcher, "launch", _die)
        await _decide(web, ask)
        await asyncio.sleep(0.5)
        monkeypatch.setattr(world.manager._launcher, "launch", real)
        await world.manager.beat()
        done = await _poll(lambda: web.get("/v1/contents"), lambda c: _states(c) == ["READY"])
        assert done[0]["attempts"] == 1


async def test_carrying_out_twice_changes_nothing(world: _World) -> None:
    async with world.web() as web:
        await _decide(web, await _planned(web, _ASK))
        await _poll(lambda: web.get("/v1/contents"), lambda c: _states(c) == ["READY"] * 3)
        plan = (await web.get("/v1/manager")).json()[0]["process_id"]
        with scope.use(scope.DEFAULT):
            await world.manager._carry_out(plan)
        assert _states((await web.get("/v1/contents")).json()) == ["READY"] * 3


async def test_success_without_a_real_video_is_not_success(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _no(_self: Any, _p: str) -> bool:
        return False

    monkeypatch.setattr(module.AiManager, "_has_video", _no)
    async with world.web() as web:
        await _decide(web, await _planned(web, "Làm 1 video tiktok cà phê từ mai"))
        done = await _poll(
            lambda: web.get("/v1/contents"), lambda c: _states(c) == ["NEEDS_ATTENTION"]
        )
        assert "không có tệp video" in done[0]["error"]


async def test_two_brands_work_side_by_side(world: _World) -> None:
    async with world.web() as admin:
        made = await admin.post("/v1/organizations", json={"name": "Khách"})
        org = made.json()["org_id"]
        body = {"name": "Hương", "profile": {"tone": "thân mật", "avoid": "thuốc lá"}}
        body["profile"] |= {"niche": "cà phê", "audience": "dân văn phòng"}  # type: ignore[operator]
        brand = (await admin.post(f"/v1/organizations/{org}/brands", json=body)).json()["brand_id"]
        async with world.web(brand) as client:
            ask = await _planned(client, _ASK)
            assert "Giọng điệu: thân mật" in world.writer.prompts[-1]
            assert (await admin.get("/v1/approvals")).json() == []
            url = f"/v1/approvals/{ask['approval_id']}"
            assert (await admin.post(url, json={"approved": True})).status_code == 404
            await _decide(client, ask)
            await _poll(lambda: client.get("/v1/contents"), lambda c: _states(c) == ["READY"] * 3)
            assert world.studio.boards[0]["brand"] == "Hương"
        assert (await admin.get("/v1/contents")).json() == []
        assert (await admin.get("/v1/manager")).json() == []
        with scope.use(scope.DEFAULT):
            assert await Records(world.daemon.store).find(CONTENTS) == []


async def test_japanese_lessons_use_the_lesson_workflow(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[dict[str, Any]] = []

    async def invoke(cap: str, payload: dict[str, Any], _x: CallContext) -> dict[str, Any]:
        if cap == "audio.narrate@1":
            return {"scenes": [{"id": x["id"], "path": "a.wav"} for x in payload["scenes"]]}
        if cap == "image.illustrate@1":
            return {"images": [{"id": x["id"], "path": "a.png"} for x in payload["shots"]]}
        made.append(payload["lesson"])
        video = world.root / "bai.mp4"
        video.write_bytes(b"video")
        return {"video": {"path": str(video), "duration_sec": 30.0}}

    monkeypatch.setattr(world.studio, "invoke", invoke)
    async with world.web() as web:
        await _decide(web, await _planned(web, "Làm 2 video TikTok hội thoại tiếng Nhật"))
        done = await _poll(lambda: web.get("/v1/contents"), lambda c: _states(c) == ["READY"] * 2)
        assert [c["title"] for c in done] == [x["title"] for x in made]
        assert world.studio.boards == []  # không rơi về kiểu mẹo bằng chữ
        assert "コーヒーを一つください" in done[0]["variants"][0]["caption"]


async def test_other_languages_are_declined_instead_of_replaced(world: _World) -> None:
    async with world.web() as web:
        ask = {"request": "Làm 5 video dạy tiếng Hàn"}
        reply = (await web.post("/v1/manager", json=ask)).json()
        assert "chưa làm được video dạy tiếng Hàn" in reply["reply"]
        assert (await web.get("/v1/processes")).json() == []


async def test_each_channel_gets_its_own_formats_look_and_checks(world: _World) -> None:
    async with world.web() as web:
        orgs = (await web.get("/v1/directory")).json()["organizations"]
        url = f"/v1/organizations/{orgs[0]['org_id']}/brands"
        made = (await web.post(url, json={"name": "RevAll"})).json()["brand_id"]
        async with world.web(made) as other:
            reply = (await other.post("/v1/manager", json={"request": _ASK})).json()
            assert "chưa có lĩnh vực và khán giả" in reply["reply"]
            assert (await other.get("/v1/processes")).json() == []  # chưa đủ hồ sơ thì không viết

            await world.channel(
                made, niche="đồ gia dụng", kind="review", formats=["comparison", "myth"],
                pillars="bếp\ndọn nhà", quality="Nói rõ giá mua", platforms=["youtube"],
            )  # fmt: skip
            reply = (await other.post("/v1/manager", json={"request": "Làm 3 video"})).json()
            ask = (await _poll(lambda: other.get("/v1/approvals"), bool))[0]
            assert "Kênh: RevAll" in ask["detail"]["Kế hoạch"]
            assert "Chuyên mục: dọn nhà" in world.writer.prompts[-1]
            await _decide(other, ask)
            done = await _poll(
                lambda: other.get("/v1/contents"), lambda c: _states(c) == ["READY"] * 3
            )
        bodies = [c["body"] for c in done]
        assert [b["format"] for b in bodies] == ["comparison", "myth", "comparison"]
        assert [b["category"] for b in bodies] == ["bếp", "dọn nhà", "bếp"]
        assert {v["platform"] for c in done for v in c["variants"]} == {"youtube"}
        assert [b["template"] for b in world.studio.boards] == ["story", "news", "story"]
        assert "step" not in world.studio.boards[0]["scenes"][1]
        assert {"Nói rõ hạn chế", "Nói rõ giá mua"} <= set(bodies[0]["checks"])

        mine, theirs = (await web.get("/v1/channels")).json()
        assert (mine["states"], theirs["states"]) == ({}, {"READY": 3})
        assert theirs["mix"] == [
            {"format": "So sánh", "count": 2}, {"format": "Hiểu lầm thường gặp", "count": 1},
        ]  # fmt: skip

        lost = (await web.post("/v1/manager", json={"request": "làm 2 video cho revall"})).json()
        assert "nhắc tới kênh RevAll" in lost["reply"]


async def test_clients_are_not_channels(world: _World) -> None:
    async with world.web() as web:
        org = (await web.post("/v1/organizations", json={"name": "Khách"})).json()["org_id"]
        await web.post(f"/v1/organizations/{org}/brands", json={"name": "Hương"})
        assert [c["name"] for c in (await web.get("/v1/channels")).json()] == ["Mặc định"]


@pytest.mark.parametrize(
    "profile", [{"la": "x"}, {"formats": "tips"}, {"formats": ["interview"]}, {"kind": "x"}]
)
async def test_wrong_channel_settings_are_refused(world: _World, profile: dict[str, Any]) -> None:
    async with world.web() as web:
        reply = await web.patch("/v1/brands/brand_default", json={"profile": profile})
        assert reply.status_code == 400


def test_plan_waiting_since_before_the_library_still_runs() -> None:
    """Kế hoạch lập trước ADR-0070 không ghi định dạng; duyệt sau khi nâng cấp vẫn phải dựng."""
    lesson = {"title": "Cũ", "lesson": {"id": "goi-mon"}}
    assert module._engine(lesson) == "lesson"
    assert module._engine({"title": "Cũ", "hook": "h"}) == "studio"
    item = {"title": "Cũ", "hook": "h", "points": ["a", "b"], "cta": "c"}
    board = storyboard(item, "", "9:16", 1)
    assert (board["template"], board["scenes"][1]["step"]) == ("edu", 1)


async def test_unclear_request_gets_help_not_a_guess(world: _World) -> None:
    async with world.web() as web:
        reply = (await web.post("/v1/manager", json={"request": "xin chào"})).json()
        assert reply["kind"] == "unclear"
        assert "Ví dụ" in reply["reply"] or "ví dụ" in reply["reply"]
        assert (await web.get("/v1/processes")).json() == []


def test_one_content_fits_each_platform() -> None:
    item = {"title": "T" * 150, "hook": "h", "points": ["p1", "p2"], "cta": "c", "tags": ["a"]}
    assert (aspect_for(["youtube"]), aspect_for(["youtube", "tiktok"])) == ("16:9", "9:16")
    assert len(variant("youtube", item, "16:9")["title"]) <= 100
    assert variant("tiktok", item, "9:16")["caption"].endswith("#a")
    board = storyboard({**item, "photos": ["1.png", "2.png"]}, "B", "9:16", 1)
    assert [s["media"] for s in board["scenes"]] == ["1.png", "2.png", "1.png", "2.png"]


async def test_reminders_arriving_together_start_one_job(world: _World) -> None:
    world.studio.gate.clear()
    async with world.web() as web:
        await _decide(web, await _planned(web, _ASK))
        await _poll(lambda: web.get("/v1/contents"), lambda c: len(c) == 3)
        await asyncio.gather(*(world.manager.beat() for _ in range(8)))
        jobs = [p for p in (await web.get("/v1/processes")).json() if p["name"] in _NAMES]
        assert len(jobs) == 1
        world.studio.gate.set()
        await _poll(lambda: web.get("/v1/contents"), lambda c: _states(c) == ["READY"] * 3)


@pytest.mark.parametrize(
    ("sentence", "shown"),
    [
        ("Đừng quăng quật, hãy xoay nhẹ để bột đều khắp đáy.", "Đừng quăng quật"),
        ("Tinh chỉnh lượng nước mỗi lần rót giúp cà phê đậm hơn",
         "Tinh chỉnh lượng nước mỗi lần rót giúp cà"),
        ("Tưới nước đều khắp mặt lớp bột thay vì để dồn", "Tưới nước đều khắp mặt lớp bột thay vì"),
        ("Rửa phin", "Rửa phin"),
    ],
)  # fmt: skip
def test_text_on_screen_is_short_and_never_cut_with_dots(sentence: str, shown: str) -> None:
    assert headline(sentence) == shown
