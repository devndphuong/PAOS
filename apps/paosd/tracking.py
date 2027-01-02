"""Một việc đã giao cho AI Manager đang ở đâu, và bạn làm gì được với nó (ADR-0076).

`stage` là hàm thuần: nhận dữ liệu thật, trả lời ba câu người dùng hỏi: đã nhận chưa, tới đâu rồi,
giờ cần ai làm gì."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

import aiosqlite

from apps.paosd.ai_manager import STATE_NAMES, AiManager
from apps.paosd.publisher import place
from apps.paosd.records import CAMPAIGNS, CONTENTS, MESSAGES, PUBLICATIONS, Records
from apps.paosd.runner import Runner
from kernel.process.manager import ProcessManager
from kernel.state.db import StateStore

_QUEUED = ("CREATED", "PLANNING", "QUEUED")
_ALIVE = (*_QUEUED, "RUNNING", "WAITING", "PAUSED")
_STEPS = ("Đã nhận", "Lập kế hoạch", "Bạn duyệt kế hoạch", "Dựng video", "Bạn duyệt video", "Đăng")
_POSTING = ("SCHEDULED", "PUBLISHING")


def _plan_stage(job: dict[str, Any]) -> tuple[str, str, int] | None:
    """(chữ, màu, đang ở bước nào) khi kế hoạch chưa được duyệt; None khi đã duyệt."""
    state = job["state"]
    if state in ("FAILED", "FAILED_FINAL") and job["error"].startswith("Bạn đã từ chối"):
        return "bạn đã từ chối", "off", 2
    words = {
        **dict.fromkeys(_QUEUED, ("đã nhận, chờ tới lượt", "info", 1)),
        "RUNNING": (f"đang lập kế hoạch {round(job['progress'] or 0)}%", "RUNNING", 1),
        "WAITING": ("chờ bạn duyệt kế hoạch", "warn", 2),
        "PAUSED": ("tạm dừng", "warn", 1),
        "COMPENSATING": ("đang dừng lại", "warn", 1),
        "CANCELLED": ("đã dừng", "off", 1),
        **dict.fromkeys(("FAILED", "FAILED_FINAL"), ("không làm được", "bad", 1)),
    }
    return words.get(state)


def _video_stage(videos: list[dict[str, Any]], paused: bool) -> tuple[str, str, int]:
    live = [v for v in videos if v["state"] != "CANCELLED"]
    count, total = Counter(v["state"] for v in live), len(live)
    made = total - count["PLANNED"] - count["PRODUCING"] - count["NEEDS_ATTENTION"]
    current = next((v for v in live if v["state"] == "PRODUCING"), None)
    if not live:
        return "không còn video nào", "off", 3
    if current:
        return f"đang dựng video {made + 1}/{total} ({current['progress']}%)", "RUNNING", 3
    choices = (
        (paused and count["PLANNED"], f"tạm dừng, đã dựng {made}/{total}", "warn", 3),
        (count["NEEDS_ATTENTION"], f"{count['NEEDS_ATTENTION']} video cần bạn xử lý", "bad", 3),
        (count["READY"], f"chờ bạn xem {count['READY']} video", "warn", 4),
        (count["PLANNED"], f"chờ tới lượt dựng, đã dựng {made}/{total}", "info", 3),
        (sum(count[s] for s in _POSTING), "đang đăng", "RUNNING", 5),
        (count["APPROVED"], "đã duyệt, chờ đăng", "ok", 5),
    )
    for hit, text, color, step in choices:
        if hit:
            return text, color, step
    return "xong, đã đăng", "ok", len(_STEPS)


def stage(
    message: dict[str, Any], job: dict[str, Any] | None, campaign: dict[str, Any] | None,
    videos: list[dict[str, Any]],
) -> dict[str, Any]:  # fmt: skip
    if job is None:
        if message["process_id"]:
            return _result("việc này đã bị xóa", "off", [], stop=False, resume=False, redo=True)
        known = message["kind"] == "report"
        text, color = ("đã trả lời", "ok") if known else ("chưa nhận, xem lý do", "warn")
        return _result(text, color, [], stop=False, resume=False, redo=True)
    early = _plan_stage(job)
    paused = campaign is not None and campaign["state"] == "PAUSED"
    if early:
        text, color, at = early
    elif campaign is None:
        text, color, at = "đã duyệt, chưa có video nào", "info", 3
    else:
        text, color, at = _video_stage(videos, paused)
    broken = color in ("bad", "off") and at < len(_STEPS)
    marks = [
        "done" if n < at else ("bad" if broken else "now") if n == at else "wait"
        for n in range(len(_STEPS))
    ]
    waiting = any(v["state"] in ("PLANNED", "PRODUCING") for v in videos)
    steps = [{"name": name, "state": mark} for name, mark in zip(_STEPS, marks, strict=True)]
    return _result(
        text, color, steps,
        stop=job["state"] in _ALIVE or (waiting and not paused and campaign is not None),
        resume=paused and waiting, redo=not videos,
    )  # fmt: skip


def _result(
    text: str, color: str, steps: list[dict[str, str]], *, stop: bool, resume: bool, redo: bool
) -> dict[str, Any]:
    """`redo`: sửa rồi giao lại sẽ THAY việc này. Đã có video thì việc mới đứng riêng."""
    can = {"stop": stop, "resume": resume, "replace": redo}
    return {"text": text, "color": color, "steps": steps, "can": can}


class Tracker:
    def __init__(
        self, store: StateStore, records: Records, processes: ProcessManager, runner: Runner,
        manager: AiManager,
    ) -> None:  # fmt: skip
        self._store, self._records, self._processes = store, records, processes
        self._runner, self._manager = runner, manager

    async def all(self, limit: int = 50) -> list[dict[str, Any]]:
        """Mọi lượt giao việc gần đây, mới nhất trước."""
        return [await self._one(m) for m in await self._records.find(MESSAGES, limit=limit)]

    async def _job(self, process_id: str | None) -> dict[str, Any] | None:
        process = await self._processes.get(process_id) if process_id else None
        if process is None:
            return None
        return {
            "pid": process.pid, "state": process.state.value, "progress": process.progress,
            "error": str(json.loads(process.error_json or "{}").get("message") or ""),
            "started_at": process.started_at, "ended_at": process.ended_at,
        }  # fmt: skip

    async def _one(self, message: dict[str, Any]) -> dict[str, Any]:
        job = await self._job(message["process_id"])
        key = f"camp_{str(message['process_id'] or '').removeprefix('proc_')}"
        found = await self._records.find(CAMPAIGNS, campaign_id=key) if job else []
        videos = []
        for c in await self._records.find(CONTENTS, campaign_id=key) if found else []:
            run = await self._job(c["process_id"]) if c["state"] != "PLANNED" else None
            videos.append({
                **{k: c[k] for k in ("content_id", "title", "state", "error", "planned_at")},
                "label": STATE_NAMES.get(c["state"], c["state"]),
                "pid": run["pid"] if run else None,
                "progress": round(run["progress"] or 0) if run else 0,
            })  # fmt: skip
        campaign = found[0] if found else None
        return {
            **{
                k: message[k]
                for k in ("message_id", "process_id", "request", "kind", "reply", "created_at")
            },
            "state": job["state"] if job else None,
            "pid": job["pid"] if job else None,
            "progress": job["progress"] if job else None,
            "error": job["error"] if job else "",
            "campaign_id": key if campaign else None,
            "stage": stage(message, job, campaign, videos),
            "videos": videos,
        }

    async def detail(self, message_id: str) -> dict[str, Any]:
        message = await self._records.get(MESSAGES, message_id)
        found = await self._one(message)
        for video in found["videos"]:
            video["posts"] = [
                {"place": place(p), "state": p["state"], "url": p["url"], "error": p["error"]}
                for p in await self._records.find(PUBLICATIONS, content_id=video["content_id"])
            ]

        async def _select(conn: aiosqlite.Connection) -> tuple[list[Any], Any, Any]:
            moves = await conn.execute(
                "SELECT at, to_state, reason FROM process_transitions WHERE process_id = ? "
                "ORDER BY id",
                (message["process_id"],),
            )
            log = list(await moves.fetchall())
            plan = await conn.execute(
                "SELECT detail_json, expires_at FROM approvals WHERE process_id = ? "
                "ORDER BY requested_at DESC LIMIT 1",
                (message["process_id"],),
            )
            order = await conn.execute(
                "SELECT j.spec_json FROM jobs j JOIN processes p USING (job_id) "
                "WHERE p.process_id = ?",
                (message["process_id"],),
            )
            return log, await plan.fetchone(), await order.fetchone()

        log, plan, order = await self._store.read(_select)
        spec = json.loads(order[0]) if order else {}
        return {
            **found,
            "log": [{"at": r[0], "state": r[1], "reason": r[2] or ""} for r in log],
            "sources": str(spec.get("sources") or ""),
            "english": bool(spec.get("english")),
            "photos": [str(x) for x in spec.get("photos") or []],
            "plan": "\n".join(str(v) for v in json.loads(plan[0]).values()) if plan else "",
            "expires_at": plan[1] if plan and found["state"] == "WAITING" else None,
        }

    async def stop(self, message_id: str) -> dict[str, Any]:
        """Dừng ngay cả lúc đang dựng dở. Video đã xong vẫn còn, video dở quay về chờ dựng."""
        message = await self._records.get(MESSAGES, message_id)
        found = await self._one(message)
        if not found["stage"]["can"]["stop"]:
            raise ValueError(f"Việc này {found['stage']['text']}, không có gì để dừng")
        if found["state"] in _ALIVE:
            await self._runner.cancel(message["process_id"])
            return await self._one(message)
        async with self._manager.editing():
            await self._records.change(CAMPAIGNS, found["campaign_id"], state="PAUSED")
            for c in await self._records.find(
                CONTENTS, campaign_id=found["campaign_id"], state="PRODUCING"
            ):
                # Trả về chờ dựng TRƯỚC khi hủy: sự kiện "đã hủy" tới sau sẽ không báo nhầm là lỗi.
                await self._records.change(
                    CONTENTS, c["content_id"], state="PLANNED", process_id=None,
                    attempts=max(0, c["attempts"] - 1),
                )  # fmt: skip
                run = await self._processes.get(c["process_id"]) if c["process_id"] else None
                if run is not None and run.state.value in _ALIVE:
                    await self._runner.cancel(run.process_id)
        return await self._one(message)

    async def resume(self, message_id: str) -> dict[str, Any]:
        message = await self._records.get(MESSAGES, message_id)
        found = await self._one(message)
        if not found["stage"]["can"]["resume"]:
            raise ValueError(f"Việc này {found['stage']['text']}, không chạy tiếp được")
        await self._manager.set_campaign(found["campaign_id"], "ACTIVE")
        return await self._one(message)
