"""AI Manager trung tâm (ADR-0068): nhận lời, giao việc lập kế hoạch, và SAU KHI NGƯỜI DÙNG DUYỆT
thì tạo chiến dịch, dựng từng video, thử lại khi lỗi, báo cáo.

Chỉ một AI Manager cho mọi thương hiệu; mỗi lượt chạy trong phạm vi của đúng một thương hiệu. Mô
hình ngôn ngữ chỉ viết ý (agents/strategist). Mọi quyết định khác là mã, đi qua đúng những cửa mà
người dùng cũng đi: `JobLauncher` để tạo việc, `Records` để ghi dữ liệu.

Trạng thái nằm hết trong cơ sở dữ liệu. Event và nhịp nền chỉ là lời nhắc "xem lại đi", nên mọi hàm
ở đây chạy lại bao nhiêu lần cũng ra một kết quả."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, ClassVar

import aiosqlite

from agents.strategist import library
from agents.strategist.agent import lineup
from agents.strategist.ideas import headline
from agents.strategist.understand import understand
from apps.paosd import config
from apps.paosd.launcher import JobLauncher
from apps.paosd.lesson_routes import LessonBook
from apps.paosd.production import aspects_for, variant
from apps.paosd.records import CAMPAIGNS, CONTENTS, MESSAGES, PROJECTS, VARIANTS, Records
from apps.paosd.tenancy import Directory
from kernel import clock, scope
from kernel.events.bus import EventEnvelope
from kernel.process.manager import ProcessManager, ProcessState
from kernel.state.db import StateStore

PLAN_REF = "workflow:manager.plan@1"
MARKER = "_content_run"
_MAX_ATTEMPTS = 2
_LOW_PRIORITY = 2  # việc người dùng tự giao luôn được chạy trước
_NO_RETRY = {"INVALID_INPUT", "NOT_FOUND", "PERMISSION_DENIED", "BUDGET_EXCEEDED", "CANCELLED"}
_ENDED = {
    ProcessState.SUCCEEDED,
    ProcessState.FAILED,
    ProcessState.FAILED_FINAL,
    ProcessState.CANCELLED,
}
STATE_NAMES = {
    "PLANNED": "chờ dựng",
    "PRODUCING": "đang dựng",
    "READY": "dựng xong, chờ bạn xem",
    "APPROVED": "bạn đã duyệt",
    "SCHEDULED": "đã hẹn đăng",
    "PUBLISHING": "đang đăng",
    "PUBLISHED": "đã đăng",
    "NEEDS_ATTENTION": "cần bạn xử lý",
    "CANCELLED": "đã bỏ",
}
_HELP = (
    "Tôi chưa rõ bạn muốn làm video về gì. Bạn có thể gõ một chủ đề (ví dụ “3 câu chào hỏi người "
    "Nhật dùng hằng ngày”), một câu giao việc (“Làm 5 video TikTok về cà phê phin, từ ngày mai”), "
    "dán nguyên một đề bài có CHỦ ĐỀ và NỘI DUNG, hoặc hỏi “tình hình tới đâu rồi”."
)
_BODY = ("punch", "hook", "points", "keys", "pictures", "proof", "cta", "tags", "lesson",
         "format", "engine", "kinds", "labels", "category", "checks")  # fmt: skip
_log = logging.getLogger("paosd.manager")


def _engine(item: dict[str, Any]) -> str:
    """Bộ dựng của một nội dung. Nội dung làm trước ADR-0071 dựng lại bằng bộ dựng mới."""
    return "lesson" if item.get("lesson") else "present"


def _aspects(body: dict[str, Any]) -> list[str]:
    """Khung hình cần dựng; nội dung cũ chỉ ghi một khung, hoặc chưa ghi."""
    return list(body.get("aspects") or [body.get("aspect") or "9:16"])


class AiManager:
    def __init__(
        self,
        store: StateStore,
        processes: ProcessManager,
        launcher: JobLauncher,
        directory: Directory,
        lessons: LessonBook | None = None,
    ) -> None:
        self._store = store
        self._processes = processes
        self._launcher = launcher
        self._directory = directory
        self._lessons = lessons
        self._weigh: Callable[[], Awaitable[dict[str, float]]] | None = None
        self._records = Records(store)
        # Event và nhịp nền có thể tới cùng lúc; hai lượt xen nhau sẽ dựng một video hai lần.
        self._lock = asyncio.Lock()
        self._missed: list[tuple[scope.Scope, str]] | None = None

    @asynccontextmanager
    async def editing(self) -> AsyncIterator[None]:
        """Ai dừng hay xóa nội dung đang dựng thì làm trong khối này, để nhịp nền không chen vào.
        Hủy một việc sẽ báo về `on_process_ended` ngay trong lúc khối này đang giữ khóa, nên lời
        báo được ghi lại và xử lý sau khi ra khỏi khối; đợi khóa ở đó là tự khóa chính mình."""
        async with self._lock:
            self._missed = []
            try:
                yield
            finally:
                missed, self._missed = self._missed, None
        for owner, process_id in missed:
            with scope.use(owner):
                await self._ended(process_id)

    def learn_from(self, weigh: Callable[[], Awaitable[dict[str, float]]]) -> None:
        """Nguồn cho biết định dạng nào được xem nhiều hơn ở kênh đang làm việc."""
        self._weigh = weigh

    # --- Nhận lời ----------------------------------------------------------

    async def ask(
        self,
        request: str,
        *,
        engine: str = "",
        photos: list[str] | None = None,
        sources: str = "",
        english: bool = False,
    ) -> dict[str, Any]:
        now = clock.now().astimezone(config.zone())
        channel = await self._directory.profile()
        wanted = understand(request, now, channel)
        action = wanted.action
        process_id = None
        if action == "report":
            reply = await self.report()
        elif action == "unclear":
            reply = wanted.refusal or _HELP
        elif (name := library.lacks_sources(wanted.formats)) and not (
            sources.strip() or channel.get("facts") or any(b.get("content") for b in wanted.briefs)
        ):
            action = "unclear"
            reply = (
                f"Định dạng “{name}” cần dữ kiện thật, tôi không tự bịa. Hãy dán tư liệu vào ô "
                "“Tư liệu để AI dựa vào” rồi giao lại."
            )
        elif stop := await self._wrong_channel(request, channel):
            action, reply = "unclear", stop
        else:
            used = [
                c
                for c in await self._records.find(CONTENTS, limit=5000)
                if c["state"] != "CANCELLED"
            ]
            process = await self._launcher.launch(
                intent="manager.plan",
                spec={
                    "request": request,
                    "brand": channel,
                    "used_titles": [c["title"] for c in used[-200:]],
                    "used_formats": [c["body"].get("format") or "" for c in used[-60:]],
                    "now": now.isoformat(),
                    "engine": engine,
                    "sources": sources,
                    "english": english,
                    "used_casts": [
                        lineup(c["body"]["lesson"])
                        for c in reversed(used)
                        if c["body"].get("lesson")
                    ][:12],
                    "format_weights": await self._weigh() if self._weigh else {},
                    "own_lessons": self._lessons.own() if self._lessons else [],
                    "media": photos or [],
                    "photos": photos or [],
                },
                name="Kế hoạch: " + " ".join(request.split())[:60],
                workflow_ref=PLAN_REF,
                priority=7,
            )
            process_id = process.process_id
            what = ", ".join(library.formats()[k]["name"] for k in wanted.formats)
            reply = (
                f"Tôi đang lập kế hoạch cho kênh {channel['name']}, định dạng: "
                f"{what or 'chọn theo hồ sơ kênh'}. Xong sẽ hỏi bạn duyệt trước khi dựng video nào."
            )
        return await self._records.add(
            MESSAGES, request=request, kind=action, reply=reply, process_id=process_id
        )

    async def _wrong_channel(self, request: str, channel: dict[str, Any]) -> str:
        """Chưa biết chắc làm cho kênh nào, cho ai thì không viết (ADR-0070)."""
        other = await self._directory.other_channel(request)
        if other:
            return (
                f"Bạn nhắc tới kênh {other} nhưng đang làm việc ở kênh {channel['name']}. Hãy chọn "
                f"kênh {other} ở góc trái rồi giao lại, để không lẫn nội dung giữa hai kênh."
            )
        lacking = library.missing(channel)
        if lacking:
            return (
                f"Kênh {channel['name']} chưa có {' và '.join(lacking)}, nên tôi chưa biết viết "
                "cho ai. Điền ở màn “Kênh của tôi” rồi giao lại nhé."
            )
        return ""

    # --- Thực hiện kế hoạch đã duyệt ---------------------------------------

    async def on_process_ended(self, envelope: EventEnvelope) -> None:
        """Subscriber cho việc kết thúc; chạy trong phạm vi thương hiệu của việc đó."""
        if envelope.process_id is None:
            return
        if self._missed is not None:
            self._missed.append((scope.require("write"), envelope.process_id))
            return
        await self._ended(envelope.process_id)

    async def _ended(self, process_id: str) -> None:
        process = await self._processes.get(process_id)
        if process is None:
            return
        async with self._lock:
            if process.workflow_ref == PLAN_REF and process.state is ProcessState.SUCCEEDED:
                await self._carry_out(process.process_id)
            else:
                for content in await self._records.find(CONTENTS, process_id=process.process_id):
                    await self._settle(content)
            await self._next()

    async def _carry_out(self, process_id: str) -> None:
        """Kế hoạch đã duyệt -> chiến dịch và nội dung. Mã bản ghi suy ra từ mã việc nên gọi lại
        (event giao hai lần, tắt máy giữa chừng) chỉ bù phần còn thiếu."""
        plan = await self._approved_plan(process_id)
        if plan is None:
            return
        tail = process_id.removeprefix("proc_")
        owner = scope.current()
        channel = await self._directory.profile()
        project = await self._records.ensure(
            PROJECTS, f"proj_ai_{owner.brand_id}", name="Chiến dịch của AI Manager"
        )
        days = [i["planned_at"][:10] for i in plan["items"]]
        campaign = await self._records.ensure(
            CAMPAIGNS,
            f"camp_{tail}",
            project_id=project["project_id"],
            name=plan["name"][:120],
            goal=plan["request"][:2000],
            platforms=plan["platforms"],
            starts_on=min(days),
            ends_on=max(days),
        )
        for n, item in enumerate(plan["items"], 1):
            body = {k: item[k] for k in _BODY if k in item}
            if plan.get("autopost"):  # đã ghi trong bản kế hoạch mà bạn duyệt
                body["autopost"] = plan["autopost"]
            shapes = library.engines()[_engine(item)]["aspects"]
            youtube = str(plan.get("youtube") or "both")
            body["youtube"] = youtube
            aspects = aspects_for(plan["platforms"], shapes, youtube)
            content = await self._records.ensure(
                CONTENTS,
                f"cont_{tail}_{n:02d}",
                campaign_id=campaign["campaign_id"],
                title=item["title"],
                brief=item["hook"],
                body={**body, "photos": plan.get("photos") or [], "aspects": aspects, "seed": n},
                planned_at=datetime.fromisoformat(item["planned_at"]).isoformat(),
            )
            for platform in plan["platforms"]:
                await self._records.ensure(
                    VARIANTS,
                    f"var_{tail}_{n:02d}_{platform}",
                    content_id=content["content_id"],
                    **variant(platform, item, aspects, youtube, channel),
                )

    async def _approved_plan(self, process_id: str) -> dict[str, Any] | None:
        """Đọc đúng bản kế hoạch mà yêu cầu duyệt của việc này đã chấp nhận."""

        async def _select(conn: aiosqlite.Connection) -> Any:
            cursor = await conn.execute(
                "SELECT t.output_json FROM tasks t JOIN approvals a USING (process_id) "
                "WHERE t.process_id = ? AND t.step_id = 'plan' AND a.step_id = 'approve' "
                "AND a.state = 'APPROVED'",
                (process_id,),
            )
            return await cursor.fetchone()

        row = await self._store.read(_select)
        return None if row is None or row[0] is None else dict(json.loads(row[0])["plan"])

    async def _next(self) -> None:
        """Dựng nội dung kế tiếp của thương hiệu này, mỗi lúc một cái, theo thứ tự ngày dự kiến."""
        if await self._records.find(CONTENTS, limit=1, state="PRODUCING"):
            return
        active = [
            c["campaign_id"]
            for c in await self._records.find(CAMPAIGNS, state="ACTIVE", limit=5000)
        ]
        if not active:
            return
        waiting = await self._records.find(
            CONTENTS, limit=1, state="PLANNED", campaign_id=active, kind="video"
        )
        if waiting:
            await self._produce(waiting[0])

    async def _produce(self, content: dict[str, Any]) -> None:
        key, attempt = content["content_id"], content["attempts"] + 1
        # Ghi "đang dựng" TRƯỚC khi tạo việc: tắt máy ở giữa thì `_settle` tìm lại việc theo dấu.
        await self._records.change(
            CONTENTS, key, state="PRODUCING", attempts=attempt, process_id=None, error=None
        )
        body = content["body"]
        name = _engine(body)
        engine = library.engines()[name]
        try:
            spec = await self._SPECS[name](self, content)
            process = await self._launcher.launch(
                intent=engine["intent"],
                workflow_ref=engine.get("workflow"),
                spec=spec,
                name=content["title"],
                priority=_LOW_PRIORITY,
                marker={MARKER: f"{key}|{attempt}"},
            )
        except Exception as exc:  # vd ảnh đã bị xóa khỏi kho
            _log.exception("Không giao được việc dựng %s", key)
            await self._records.change(CONTENTS, key, state="NEEDS_ATTENTION", error=str(exc)[:500])
            return
        await self._records.change(CONTENTS, key, process_id=process.process_id)

    async def _lesson(self, content: dict[str, Any]) -> dict[str, Any]:
        return {"lesson": content["body"]["lesson"], "aspects": _aspects(content["body"])}

    async def _present(self, content: dict[str, Any]) -> dict[str, Any]:
        body, count = content["body"], len(content["body"]["points"])
        item = {
            "title": content["title"], "punch": body.get("punch") or headline(content["title"], 32),
            "keys": body.get("keys") or [headline(p, 30) for p in body["points"]],
            "kinds": (body.get("kinds") or ["step"] * count)[:count],
            "tags": (body.get("labels") or [f"Ý {n}" for n in range(1, count + 1)])[:count],
            **{k: body.get(k) for k in ("hook", "points", "cta", "pictures", "redo", "seed")},
        }  # fmt: skip
        return {
            "item": item,
            "look": library.look(await self._directory.profile()),
            "aspects": _aspects(body),
            "media": body.get("photos") or [],
        }

    # Mỗi bộ dựng tự động một cách viết đơn đặt hàng; `test_library` giữ hai bên khớp nhau.
    _SPECS: ClassVar = {"lesson": _lesson, "present": _present}

    async def _settle(self, content: dict[str, Any]) -> None:
        """Đối chiếu một nội dung đang dựng với việc thật của nó."""
        if content["state"] != "PRODUCING":
            return
        key = content["content_id"]
        process_id = content["process_id"] or await self._find_run(content)
        process = await self._processes.get(process_id) if process_id else None
        if process is None:  # chưa kịp tạo việc, hoặc việc đã bị xóa
            await self._records.change(
                CONTENTS, key, state="PLANNED", attempts=max(0, content["attempts"] - 1)
            )
            return
        if content["process_id"] is None:
            await self._records.change(CONTENTS, key, process_id=process.process_id)
        if process.state not in _ENDED:
            return
        if process.state is ProcessState.SUCCEEDED:
            if await self._has_video(process.process_id):
                await self._records.change(CONTENTS, key, state="READY", error=None)
            else:
                text = "Việc báo xong nhưng không có tệp video"
                await self._records.change(CONTENTS, key, state="NEEDS_ATTENTION", error=text)
            return
        message = json.loads(process.error_json or "{}").get("message") or "Việc dựng bị dừng"
        if process.state is ProcessState.CANCELLED:
            message = "Bạn đã hủy việc dựng"
        retry = process.error_code not in _NO_RETRY and content["attempts"] < _MAX_ATTEMPTS
        state = "PLANNED" if retry else "NEEDS_ATTENTION"
        await self._records.change(CONTENTS, key, state=state, error=message[:500])

    async def _find_run(self, content: dict[str, Any]) -> str | None:
        run = f"{content['content_id']}|{content['attempts']}"

        async def _select(conn: aiosqlite.Connection) -> Any:
            cursor = await conn.execute(
                "SELECT p.process_id FROM processes p JOIN jobs j USING (job_id) "
                "WHERE json_extract(j.spec_json, ?) = ?",
                (f"$.{MARKER}", run),
            )
            return await cursor.fetchone()

        row = await self._store.read(_select)
        return None if row is None else str(row[0])

    async def _has_video(self, process_id: str) -> bool:
        """Không tin lời "xong": phải có tệp video thật. Kiểm thử dùng bản giả lập thì bỏ qua."""
        if os.environ.get("PAOS_STUB_ONLY", "") not in ("", "0"):
            return True

        async def _select(conn: aiosqlite.Connection) -> Any:
            cursor = await conn.execute(
                "SELECT 1 FROM artifacts WHERE process_id = ? AND mime LIKE 'video/%' "
                "AND bytes > 0",
                (process_id,),
            )
            return await cursor.fetchone()

        return await self._store.read(_select) is not None

    async def beat(self) -> None:
        """Nhịp nền: bù mọi lời nhắc bị lỡ, cho từng thương hiệu có việc dở."""

        async def _busy(conn: aiosqlite.Connection) -> list[str]:
            cursor = await conn.execute(
                "SELECT DISTINCT c.brand_id FROM contents c JOIN brands b USING (brand_id) "
                "JOIN organizations o ON o.org_id = b.org_id AND o.state = 'ACTIVE' "
                "WHERE c.state IN ('PLANNED','PRODUCING') AND b.state = 'ACTIVE'"
            )
            return [r[0] for r in await cursor.fetchall()]

        for brand in await self._store.read(_busy):
            with scope.use(await self._directory.scope_of(brand)):
                async with self._lock:
                    for content in await self._records.find(CONTENTS, state="PRODUCING"):
                        await self._settle(content)
                    await self._next()

    # --- Người dùng can thiệp ----------------------------------------------

    async def decide(
        self, content_id: str, action: str, checked: list[str] | None = None, youtube: str = ""
    ) -> dict[str, Any]:
        """approve: đã xem và ưng · retry: dựng lại · drop: bỏ. Duyệt thì phải xác nhận đủ tiêu chí
        của kênh và định dạng (`checked`). `youtube`: khung muốn đăng; lúc dựng lại thì là
        khung muốn có."""
        async with self._lock:
            return await self._decide(content_id, action, checked or [], youtube)

    async def _decide(
        self, content_id: str, action: str, checked: list[str], youtube: str
    ) -> dict[str, Any]:
        content = await self._records.get(CONTENTS, content_id)
        allowed = {
            "approve": ({"READY"}, {"state": "APPROVED"}),
            "retry": (
                {"READY", "APPROVED", "NEEDS_ATTENTION", "CANCELLED"},
                {"state": "PLANNED", "attempts": 0, "error": None, "process_id": None},
            ),
            "drop": ({"PLANNED", "READY", "NEEDS_ATTENTION"}, {"state": "CANCELLED"}),
        }
        states, values = allowed[action]
        if content["body"].get("own"):
            raise ValueError("Video bạn tự đăng, xem ở màn Tài khoản và hàng đăng")
        if content["state"] not in states:
            now = STATE_NAMES.get(content["state"], content["state"])
            raise ValueError(f"Nội dung này {now} nên không làm được")
        unseen = [x for x in content["body"].get("checks") or [] if x not in checked]
        if action == "approve" and unseen:
            raise ValueError("Bạn chưa xác nhận: " + "; ".join(unseen))
        if youtube and action != "drop":
            values = {**values, "body": await self._reshape(content, action, youtube)}
        changed = await self._records.change(CONTENTS, content_id, **values)
        if action == "retry":
            await self._next()
            changed = await self._records.get(CONTENTS, content_id)
        return changed

    async def _reshape(self, content: dict[str, Any], action: str, youtube: str) -> dict[str, Any]:
        """Đổi khung YouTube. Duyệt: chọn trong các khung đã dựng. Dựng lại: dựng đủ khung mới."""
        body = {**content["body"], "youtube": youtube}
        if action == "approve":
            missing = set(aspects_for(["youtube"], ["9:16", "16:9"], youtube)) - set(_aspects(body))
            if missing:
                raise ValueError("Video này chưa dựng khung đó, hãy chọn khung rồi bấm Dựng lại")
            return body
        places = [
            v["platform"]
            for v in await self._records.find(VARIANTS, content_id=content["content_id"])
        ]
        body["aspects"] = aspects_for(places, library.engines()[_engine(body)]["aspects"], youtube)
        return body

    async def edit(self, content_id: str, values: dict[str, Any]) -> dict[str, Any]:
        """Sửa lời, chữ lớn, tranh. Video cũ không còn khớp nên quay về chờ dựng; lúc dựng chỉ cảnh
        đã đổi phải vẽ lại. `redraw`: mã các cảnh cần vẽ tranh khác."""
        async with self._lock:
            content = await self._records.get(CONTENTS, content_id)
            if content["state"] in ("PRODUCING", "SCHEDULED", "PUBLISHING", "PUBLISHED"):
                now = STATE_NAMES[content["state"]]
                raise ValueError(f"Nội dung này {now} nên chưa sửa được")
            body = dict(content["body"])
            if body.get("lesson"):
                raise ValueError("Bài học sửa ở màn “Bài học”, để câu Nhật luôn được kiểm")
            title = str(values.pop("title", "") or content["title"])
            redraw = values.pop("redraw", None) or []
            body |= values
            body.pop("hold", None)
            size = len(body["points"])
            if "points" in values and "keys" not in values:
                body["keys"] = [headline(p, 30) for p in body["points"]]
            if len(body.get("keys") or body["points"]) != size:
                raise ValueError("Mỗi ý cần đúng một chữ lớn đi kèm")
            body["redo"] = {
                **(body.get("redo") or {}),
                **{p: int((body.get("redo") or {}).get(p) or 0) + 1 for p in redraw},
            }
            fresh = {"title": title, "brief": body["hook"], "body": body, "attempts": 0}
            await self._records.change(
                CONTENTS, content_id, **fresh, state="PLANNED", error=None, process_id=None
            )
            channel = await self._directory.profile()
            for made in await self._records.find(VARIANTS, content_id=content_id):
                again = variant(
                    made["platform"],
                    {**body, "title": title},
                    _aspects(body),
                    str(body.get("youtube") or ""),
                    channel,
                )
                del again["platform"]
                await self._records.change(VARIANTS, made["variant_id"], **again)
            await self._next()
            return await self._records.get(CONTENTS, content_id)

    async def caption(self, variant_id: str, title: str, text: str) -> dict[str, Any]:
        """Chú thích của một nền tảng; không đụng tới video."""
        return await self._records.change(VARIANTS, variant_id, title=title, caption=text)

    async def set_campaign(self, campaign_id: str, state: str) -> dict[str, Any]:
        async with self._lock:
            changed = await self._records.change(CAMPAIGNS, campaign_id, state=state)
            await self._next()
        return changed

    # --- Báo cáo -----------------------------------------------------------

    async def report(self) -> str:
        """Chỉ nói điều đọc được từ dữ liệu, không hỏi mô hình."""
        contents = await self._records.find(CONTENTS, limit=5000)
        if not contents:
            return "Kênh này chưa có nội dung nào. Hãy giao tôi một chiến dịch."
        counts = Counter(c["state"] for c in contents)
        lines = [f"Có {len(contents)} nội dung:"]
        lines += [f"• {counts[s]} {name}" for s, name in STATE_NAMES.items() if counts[s]]
        for content in [c for c in contents if c["state"] == "NEEDS_ATTENTION"][:5]:
            lines.append(f"⚠ {content['title']}: {content['error'] or 'xem lại'}")
        now = clock.now()
        coming = [
            c
            for c in contents
            if c["planned_at"]
            and c["state"] not in ("CANCELLED", "PUBLISHED")
            and datetime.fromisoformat(c["planned_at"]) >= now
        ]
        if coming:
            first = min(coming, key=lambda c: datetime.fromisoformat(c["planned_at"]))
            when = datetime.fromisoformat(first["planned_at"]).astimezone(config.zone())
            lines.append(f"Dự kiến gần nhất: {first['title']}, {when:%H:%M %d/%m}.")
        lines.append(
            "Chưa có số liệu lượt xem, nên báo cáo này chỉ tính phần sản xuất và đăng bài."
        )
        return "\n".join(lines)
