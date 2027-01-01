"""Thông báo: việc cần bạn quyết, việc xong, việc hỏng (ADR-0076).

Suy ra từ dữ liệu thật ở mỗi nhịp nền, không phụ thuộc một event nào có tới hay không, nên tắt máy
giữa chừng cũng không sót. Mỗi việc ở mỗi trạng thái chỉ báo một lần, kể cả khi bạn đã xóa."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import aiosqlite

from apps.paosd.ai_manager import MARKER, PLAN_REF
from apps.paosd.publisher import place
from kernel import clock, ids, scope
from kernel.state.db import StateStore

KEEP = (1, 3, 7, 30, 0)  # ngày; 0 là không tự xóa
_OVERLAP = timedelta(minutes=2)  # dòng ghi trễ vài giây vẫn được thấy; `subject` chặn báo hai lần
_TOMB = timedelta(days=90)
_LIMIT = 100


@dataclass(frozen=True)
class Note:
    brand_id: str
    kind: str  # ask: cần bạn quyết · done · problem · info
    title: str
    body: str
    link: str
    target: str
    subject: str


class NoteMissing(LookupError):
    pass


async def _rows(
    conn: aiosqlite.Connection, sql: str, params: tuple[Any, ...]
) -> list[dict[str, Any]]:
    cursor = await conn.execute(sql, params)
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, r, strict=True)) for r in await cursor.fetchall()]


_ASKED = (
    "SELECT a.approval_id, a.title, a.process_id, p.brand_id, p.pid, m.message_id "
    "FROM approvals a JOIN processes p USING (process_id) "
    "LEFT JOIN manager_messages m ON m.process_id = a.process_id "
    "WHERE a.state = 'PENDING' AND a.requested_at > ?"
)
_CONTENTS = (
    "SELECT c.content_id, c.title, c.state, c.error, c.process_id, c.brand_id, m.message_id "
    "FROM contents c LEFT JOIN manager_messages m "
    "ON m.process_id = 'proc_' || substr(c.campaign_id, 6) "
    "WHERE c.state IN ('READY','NEEDS_ATTENTION') AND c.updated_at > ?"
)
_POSTS = (
    "SELECT p.publication_id, p.platform, p.aspect, p.state, p.error, p.brand_id, p.attempts, "
    "c.title FROM publications p JOIN contents c USING (content_id) "
    "WHERE p.state IN ('PUBLISHED','HANDED','FAILED','UNSURE') AND p.updated_at > ?"
)
_ENDED = (
    "SELECT p.process_id, p.pid, p.name, p.state, p.error_json, p.brand_id, p.workflow_ref, "  # noqa: S608 — hằng số trong mã
    "m.message_id FROM processes p JOIN jobs j USING (job_id) "
    "LEFT JOIN manager_messages m ON m.process_id = p.process_id "
    "WHERE p.state IN ('SUCCEEDED','FAILED','FAILED_FINAL') AND p.ended_at > ? "
    f"AND json_extract(j.spec_json, '$.{MARKER}') IS NULL"
)
_ACCOUNTS = (
    "SELECT account_id, handle, brand_id, updated_at FROM social_accounts "
    "WHERE state = 'EXPIRED' AND updated_at > ?"
)
_POSTED = {
    "PUBLISHED": ("done", "Đã lên {where}", "{title}"),
    "HANDED": ("ask", "{where} chờ bạn bấm đăng", "{title}. Mở ứng dụng TikTok, vào Hộp thư"),
    "FAILED": ("problem", "Không đăng được lên {where}", "{title}: {error}"),
    "UNSURE": ("problem", "Chưa chắc đã lên {where}", "{title}: {error}"),
}


def _asked(r: dict[str, Any]) -> Note:
    link = f"manager/{r['message_id']}" if r["message_id"] else "processes"
    return Note(r["brand_id"], "ask", "Chờ bạn duyệt", r["title"], link, r["process_id"],
                f"ask:{r['approval_id']}")  # fmt: skip


def _content(r: dict[str, Any]) -> Note:
    link = f"manager/{r['message_id']}" if r["message_id"] else "manager"
    subject = f"content:{r['content_id']}:{r['state']}:{r['process_id'] or ''}"
    if r["state"] == "READY":
        return Note(r["brand_id"], "ask", "Video dựng xong, bấm để xem và đăng", r["title"],
                    f"result/{r['content_id']}",
                    r["content_id"], subject)  # fmt: skip
    return Note(r["brand_id"], "problem", "Video cần bạn xử lý",
                f"{r['title']}: {r['error'] or 'xem lại'}", link, r["content_id"],
                subject)  # fmt: skip


def _posted(r: dict[str, Any]) -> Note:
    kind, title, body = _POSTED[r["state"]]
    words = {"where": place(r), "title": r["title"], "error": r["error"] or "xem lại"}
    return Note(r["brand_id"], kind, title.format(**words), body.format(**words), "publish",
                r["publication_id"],
                f"post:{r['publication_id']}:{r['state']}:{r['attempts']}")  # fmt: skip


def _ended(r: dict[str, Any]) -> Note | None:
    planning, done = r["workflow_ref"] == PLAN_REF, r["state"] == "SUCCEEDED"
    message = json.loads(r["error_json"] or "{}").get("message") or "lỗi không rõ"
    if planning and (done or message.startswith("Bạn đã từ chối")):
        return None  # bạn vừa tự bấm duyệt hoặc từ chối, khỏi báo
    screen = "projects" if done else "processes"
    link = f"manager/{r['message_id']}" if r["message_id"] else f"{screen}/{r['pid']}"
    title = "Đã làm xong" if done else "Không lập được kế hoạch" if planning else "Việc bị lỗi"
    return Note(r["brand_id"], "done" if done else "problem", title,
                r["name"] if done else f"{r['name']}: {message}", link, r["process_id"],
                f"process:{r['process_id']}:{r['state']}")  # fmt: skip


def _account(r: dict[str, Any]) -> Note:
    return Note(r["brand_id"], "problem", "Tài khoản cần nối lại",
                f"{r['handle']}: PAOS không đăng được cho tới khi bạn nối lại", "publish",
                r["account_id"], f"account:{r['account_id']}:{r['updated_at']}")  # fmt: skip


class Notifier:
    def __init__(self, store: StateStore) -> None:
        self._store = store

    async def beat(self) -> None:
        now = clock.now()

        async def _run(conn: aiosqlite.Connection) -> None:
            state = await _rows(conn, "SELECT seen_at, keep_days FROM notify_state", ())
            if not state:  # lần đầu: bắt đầu từ bây giờ, không dội lại chuyện cũ
                await conn.execute("INSERT INTO notify_state VALUES (1, ?, 7)", (now.isoformat(),))
                return
            seen, keep = datetime.fromisoformat(state[0]["seen_at"]), int(state[0]["keep_days"])
            since = ((seen - _OVERLAP).isoformat(),)
            notes: list[Note | None] = [_asked(r) for r in await _rows(conn, _ASKED, since)]
            notes += [_content(r) for r in await _rows(conn, _CONTENTS, since)]
            notes += [_posted(r) for r in await _rows(conn, _POSTS, since)]
            notes += [_ended(r) for r in await _rows(conn, _ENDED, since)]
            notes += [_account(r) for r in await _rows(conn, _ACCOUNTS, since)]
            for note in notes:
                if note is not None:
                    await _add(conn, note, now)
            if keep:
                await _forget(conn, "created_at < ?", ((now - timedelta(days=keep)).isoformat(),))
            await conn.execute(
                "DELETE FROM notifications WHERE gone = 1 AND created_at < ?",
                ((now - _TOMB).isoformat(),),
            )
            await conn.execute("UPDATE notify_state SET seen_at = ?", (now.isoformat(),))

        await self._store.write(_run)

    # --- người dùng xem --------------------------------------------------------------------
    @staticmethod
    def _mine() -> tuple[str, tuple[str, str]]:
        """Kênh của chủ máy thì gom mọi kênh vào một chỗ. Khách hàng chỉ thấy của chính mình."""
        owner = scope.require("read")
        where = (
            "gone = 0 AND (brand_id = ? OR (? = (SELECT org_id FROM organizations o "
            "WHERE o.kind = 'own' AND o.org_id = notifications.org_id)))"
        )
        return where, (owner.brand_id, owner.org_id)

    async def all(self) -> dict[str, Any]:
        where, who = self._mine()

        async def _select(conn: aiosqlite.Connection) -> dict[str, Any]:
            items = await _rows(
                conn,
                "SELECT notification_id, n.brand_id, b.name AS channel, n.kind, title, body, link, "  # noqa: S608 — điều kiện cố định
                "read_at, n.created_at FROM notifications n JOIN brands b USING (brand_id) WHERE "
                "notification_id IN (SELECT notification_id FROM notifications WHERE "
                f"{where}) ORDER BY n.created_at DESC LIMIT {_LIMIT}",
                who,
            )
            kept = await _rows(conn, "SELECT keep_days FROM notify_state", ())
            return {"items": items, "keep_days": kept[0]["keep_days"] if kept else 7}

        found = await self._store.read(_select)
        return {**found, "unread": sum(x["read_at"] is None for x in found["items"])}

    async def read(self, key: str = "") -> None:
        where, who = self._mine()
        now = clock.now().isoformat()
        extra = " AND notification_id = ?" if key else ""

        async def _run(conn: aiosqlite.Connection) -> int:
            done = await conn.execute(
                f"UPDATE notifications SET read_at = COALESCE(read_at, ?) WHERE {where}{extra}",  # noqa: S608 — điều kiện cố định
                (now, *who, *([key] if key else [])),
            )
            return done.rowcount

        if not await self._store.write(_run) and key:
            raise NoteMissing("Không có thông báo này")

    async def remove(self, key: str = "") -> int:
        """Xóa một hoặc tất cả. Dòng còn lại chỉ là mã, không còn chữ nào của nội dung."""
        where, who = self._mine()
        extra = " AND notification_id = ?" if key else ""

        async def _run(conn: aiosqlite.Connection) -> int:
            return await _forget(conn, where + extra, (*who, *([key] if key else [])))

        gone = await self._store.write(_run)
        if key and not gone:
            raise NoteMissing("Không có thông báo này")
        return gone

    async def keep(self, days: int) -> None:
        scope.require("admin")
        now = clock.now().isoformat()

        async def _run(conn: aiosqlite.Connection) -> None:
            await conn.execute(
                "INSERT INTO notify_state VALUES (1, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET keep_days = excluded.keep_days",
                (now, days),
            )

        await self._store.write(_run)


async def _add(conn: aiosqlite.Connection, note: Note, now: datetime) -> None:
    at = now.isoformat()
    await conn.execute(
        "INSERT OR IGNORE INTO notifications(notification_id, org_id, brand_id, kind, title, body, "
        "link, target, subject, created_at, updated_at) "
        "SELECT ?, org_id, brand_id, ?, ?, ?, ?, ?, ?, ?, ? FROM brands WHERE brand_id = ?",
        (
            ids.new_id("note"), note.kind, note.title[:200], note.body[:500], note.link,
            note.target, note.subject, at, at, note.brand_id,
        ),
    )  # fmt: skip


async def _forget(conn: aiosqlite.Connection, where: str, params: tuple[Any, ...]) -> int:
    done = await conn.execute(
        f"UPDATE notifications SET gone = 1, title = '', body = '', link = '' "  # noqa: S608 — điều kiện cố định
        f"WHERE gone = 0 AND {where}",
        params,
    )
    return done.rowcount
