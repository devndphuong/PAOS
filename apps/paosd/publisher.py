"""Đăng bài: hàng chờ bền, không đăng trùng, chỉ báo đã đăng khi đọc lại được bài (ADR-0072).

Mỗi bài là một dòng trong cơ sở dữ liệu với `stage` ghi TRƯỚC mỗi lần gọi ra ngoài. Mất điện, mất
mạng ở đâu thì lần sau đọc `stage`, hỏi nền tảng xem việc đã xảy ra chưa, rồi mới làm tiếp."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import subprocess
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import aiosqlite
import httpx

from apps.paosd.production import TALL, WIDE, shapes_of
from apps.paosd.records import ACCOUNTS, CONTENTS, PUBLICATIONS, VARIANTS, RecordRefused, Records
from apps.paosd.social_auth import SocialAuth
from apps.paosd.tenancy import Directory
from apps.paosd.vault import Vault, VaultError
from kernel import clock, scope
from kernel.redact import redact
from kernel.state.db import StateStore
from providers import jobs
from providers import media_common as mc
from providers.social.base import Platform, Post, Seen, SocialError
from providers.social.facebook import Facebook
from providers.social.tiktok import TikTok
from providers.social.youtube import YouTube

CLIENTS: dict[str, Callable[[httpx.AsyncClient, str], Platform]] = {
    "youtube": YouTube, "facebook": Facebook, "tiktok": TikTok,
}  # fmt: skip
NAMES = {"tiktok": "TikTok", "facebook": "Facebook", "youtube": "YouTube"}
# Nền tảng tự giữ giờ hẹn: gửi trước, rồi máy này tắt cũng vẫn lên đúng giờ. (sớm nhất, xa nhất)
_HOLDS = {
    "youtube": (timedelta(minutes=20), timedelta(days=180)),
    "facebook": (timedelta(minutes=20), timedelta(days=28)),
}
_OPEN = ("WAITING", "SENDING", "CHECKING", "SCHEDULED", "HANDED")
_BACKOFF = (1, 5, 15, 60, 180)  # phút
_LOOK_AGAIN = {"CHECKING": timedelta(seconds=30), "SCHEDULED": timedelta(minutes=15),
               "HANDED": timedelta(minutes=30)}  # fmt: skip
_GIVE_UP = timedelta(hours=24)
_TICK_SEC = 10
_REELS = (3.0, 90.0)
_log = logging.getLogger("paosd.publisher")


class PublishRefused(ValueError):
    pass


def _sha(path: Path) -> str:
    found = hashlib.sha256()
    with path.open("rb") as file:
        while block := file.read(1 << 20):
            found.update(block)
    return found.hexdigest()


def place(item: dict[str, Any]) -> str:
    """Tên nơi đăng cho người đọc: YouTube có hai loại bài."""
    name = NAMES[item["platform"]]
    if item["platform"] != "youtube":
        return name
    return f"{name} Shorts" if item["aspect"] == TALL else f"{name} video ngang"


def _shapes(content: dict[str, Any], variant: dict[str, Any], youtube: str) -> list[str]:
    """Khung cần đăng. Nội dung làm trước ADR-0074 không ghi lựa chọn: giữ đúng khung của bản."""
    choice = youtube or content["body"].get("youtube")
    if variant["platform"] != "youtube" or not choice:
        return [variant["aspect"]]
    made = content["body"].get("aspects") or [variant["aspect"]]
    missing = {"both": {TALL, WIDE}, "shorts": {TALL}, "video": {WIDE}}[choice] - set(made)
    if youtube and missing:
        raise PublishRefused("Video này chưa dựng khung đó. Chọn khung rồi bấm Dựng lại trước")
    return shapes_of("youtube", choice, made)


def _seconds(path: Path) -> float:
    """Độ dài video; 0 nếu máy chưa có công cụ đo."""
    probe = mc.find_tool("ffprobe")
    if probe is None:
        return 0.0
    ask = [probe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]
    try:
        return float(jobs.execute(ask, timeout=60).stdout.strip())
    except (ValueError, OSError, subprocess.SubprocessError):
        return 0.0


class Publisher:
    def __init__(
        self,
        *,
        store: StateStore,
        records: Records,
        auth: SocialAuth,
        vault: Vault,
        directory: Directory,
        workspace: Path,
        http: Callable[[], httpx.AsyncClient],
    ) -> None:
        self._store, self._records, self._auth = store, records, auth
        self._vault, self._directory, self._http = vault, directory, http
        self._root = workspace
        self._lock = asyncio.Lock()

    # --- người dùng ra lệnh ----------------------------------------------------------------
    async def plan(
        self, content_id: str, platforms: list[str], publish_at: datetime | None,
        options: dict[str, Any], youtube: str = "",
        chosen: list[tuple[str, str]] | None = None,
    ) -> list[dict[str, Any]]:  # fmt: skip
        """Xếp hàng đăng một nội dung ĐÃ DUYỆT. Người dùng bấm nút này chính là lời đồng ý đăng.
        `chosen`: từng cặp (nền tảng, khung) người dùng chọn, thay cho lựa chọn chung `youtube`."""
        scope.require("approve")
        content = await self._records.get(CONTENTS, content_id)
        if content["state"] not in ("APPROVED", "SCHEDULED", "PUBLISHED"):
            raise PublishRefused("Chỉ đăng được nội dung bạn đã xem và duyệt")
        when = publish_at or clock.now()
        variants = {v["platform"]: v for v in await self._records.find(
            VARIANTS, content_id=content_id)}  # fmt: skip
        accounts = {a["platform"]: a for a in await self._records.find(
            ACCOUNTS, state="CONNECTED")}  # fmt: skip
        ready = []
        for platform in platforms:  # kiểm hết rồi mới ghi, để không đăng được một nửa
            if platform not in accounts:
                raise PublishRefused(f"Kênh này chưa nối tài khoản {NAMES[platform]}")
            if platform not in variants:
                raise PublishRefused(f"Nội dung này không có bản cho {NAMES[platform]}")
            shapes = (
                [a for p, a in chosen if p == platform]
                if chosen
                else _shapes(content, variants[platform], youtube)
            )
            for aspect in shapes:
                path, seconds = await self._file(content, aspect)
                if platform == "facebook":
                    if aspect != TALL:
                        raise PublishRefused("Facebook Reels chỉ nhận khung dọc")
                    if seconds and not _REELS[0] <= seconds <= _REELS[1]:
                        raise PublishRefused("Facebook Reels chỉ nhận video từ 3 đến 90 giây")
                ready.append((platform, aspect, path, await asyncio.to_thread(_sha, path)))
        await self._never_twice(content_id, ready)
        made = []
        for platform, aspect, path, digest in ready:
            try:
                made.append(await self._records.add(
                    PUBLICATIONS, content_id=content_id, platform=platform, aspect=aspect,
                    variant_id=variants[platform]["variant_id"],
                    account_id=accounts[platform]["account_id"], path=str(path), sha256=digest,
                    options=options, publish_at=when.isoformat(),
                    next_at=self._first(platform, when).isoformat(),
                ))  # fmt: skip
            except RecordRefused as exc:
                raise PublishRefused(
                    f"Nội dung này đã có trong hàng đăng của {NAMES[platform]}, không đăng hai lần"
                ) from exc
        await self._mark(content_id)
        return made

    async def _never_twice(self, content_id: str, ready: list[tuple[str, str, Path, str]]) -> None:
        """Cùng nội dung, hoặc cùng đúng một tệp, không lên một nơi hai lần."""
        places = {(platform, aspect): digest for platform, aspect, _path, digest in ready}
        for old in await self._records.find(PUBLICATIONS, limit=5000):
            digest = places.get((old["platform"], old["aspect"]))
            if digest is None or old["state"] == "CANCELLED":
                continue
            if old["content_id"] == content_id:
                raise PublishRefused(
                    f"Nội dung này đã có trong hàng đăng của {place(old)}, không đăng hai lần"
                )
            if old["sha256"] == digest and old["state"] != "FAILED":
                raise PublishRefused(f"Đúng tệp video này đã đăng hoặc đang chờ ở {place(old)}")

    @staticmethod
    def _first(platform: str, when: datetime) -> datetime:
        """Khi nào bắt đầu gửi: nền tảng giữ được giờ hẹn thì gửi ngay, không thì đợi tới giờ."""
        now = clock.now()
        if platform in _HOLDS:
            near, far = _HOLDS[platform]
            if when - now > near:
                return max(now, when - far)
        return max(now, when)

    async def cancel(self, publication_id: str) -> dict[str, Any]:
        scope.require("approve")
        async with self._lock:
            found = await self._records.get(PUBLICATIONS, publication_id)
            if found["state"] == "SCHEDULED":
                raise PublishRefused(
                    f"{NAMES[found['platform']]} đang giữ bài này. Hãy hủy ngay trên "
                    f"{NAMES[found['platform']]}"
                )
            if found["state"] not in ("WAITING", "FAILED", "UNSURE"):
                raise PublishRefused("Bài này đã gửi đi nên không hủy ở đây được")
            if found["state"] == "WAITING" and found["stage"] not in ("", "started"):
                raise PublishRefused("Bài đang gửi dở, hãy đợi kết quả rồi quyết định")
            done = await self._records.change(PUBLICATIONS, publication_id, state="CANCELLED")
        await self._mark(found["content_id"])
        return done

    async def retry(self, publication_id: str) -> dict[str, Any]:
        """Thử tiếp từ chỗ dở, không gửi lại từ đầu nếu nền tảng đã nhận."""
        scope.require("approve")
        async with self._lock:
            found = await self._records.get(PUBLICATIONS, publication_id)
            if found["state"] not in ("FAILED", "UNSURE"):
                raise PublishRefused("Bài này không cần thử lại")
            stage = found["stage"]
            fresh: dict[str, Any] = {}
            if found["state"] == "FAILED" and stage in ("started", "sending"):
                stage, fresh = "", {"ticket": {}}  # chưa lên sóng, phiên cũ có thể đã hỏng
            done = await self._records.change(
                PUBLICATIONS, publication_id, state="WAITING", stage=stage, attempts=0, error=None,
                next_at=clock.now().isoformat(), **fresh,
            )  # fmt: skip
        await self._mark(found["content_id"])
        return done

    # --- nhịp nền --------------------------------------------------------------------------
    async def auto(self) -> None:
        """Tự lên lịch cho nội dung mà người dùng đã đồng ý tự đăng NGAY LÚC duyệt kế hoạch. Quyền
        này ghi trong từng nội dung, nên bật tự đăng không bao giờ kéo theo nội dung cũ."""

        async def _select(conn: aiosqlite.Connection) -> list[tuple[str, str]]:
            cursor = await conn.execute(
                "SELECT c.content_id, c.brand_id FROM contents c JOIN brands b USING (brand_id) "
                "WHERE b.state = 'ACTIVE' AND json_extract(c.body_json, '$.hold') IS NULL AND "
                "((c.state = 'READY' AND json_extract(c.body_json, '$.autopost') = 'plan') OR "
                "(c.state = 'APPROVED' AND "
                "json_extract(c.body_json, '$.autopost') IN ('approved', 'plan'))) "
                "ORDER BY julianday(c.planned_at)"
            )
            return [(r[0], r[1]) for r in await cursor.fetchall()]

        for key, brand in await self._store.read(_select):
            with scope.use(await self._directory.scope_of(brand)):
                try:
                    await self._auto_one(key)
                except PublishRefused as exc:  # nói một lần rồi để người dùng quyết
                    content = await self._records.get(CONTENTS, key)
                    body = {**content["body"], "hold": str(exc)}
                    await self._records.change(
                        CONTENTS, key, body=body, error=f"Chưa tự đăng được: {exc}"
                    )

    async def _auto_one(self, key: str) -> None:
        content = await self._records.get(CONTENTS, key)
        live = {a["platform"] for a in await self._records.find(ACCOUNTS, state="CONNECTED")}
        posts = await self._records.find(PUBLICATIONS, content_id=key)
        done = {p["platform"] for p in posts}  # kể cả bài bạn đã hủy: không tự đăng lại
        variants = await self._records.find(VARIANTS, content_id=key)
        wanted = [v["platform"] for v in variants if v["platform"] in live - done]
        if not wanted:
            return
        if content["state"] == "READY":
            await self._records.change(CONTENTS, key, state="APPROVED")
        profile = await self._directory.profile()
        options = {
            "privacy": "public",
            "made_for_kids": profile.get("kids") == "yes",
            "synthetic": profile.get("ai_label") == "yes",
        }
        when = await self._slot(datetime.fromisoformat(content["planned_at"]), wanted)
        await self.plan(key, wanted, when, options)

    async def _slot(self, planned: datetime, platforms: list[str]) -> datetime:
        """Giờ đã hẹn; lỡ rồi thì cùng giờ của ngày gần nhất chưa có bài, để không dồn cục."""
        now = clock.now()
        if planned > now:
            return planned
        taken = {
            datetime.fromisoformat(p["publish_at"]).astimezone(planned.tzinfo).date()
            for p in await self._records.find(PUBLICATIONS, platform=platforms, limit=5000)
            if p["state"] != "CANCELLED"
        }
        when = planned + timedelta(days=(now - planned).days)
        while when <= now or when.date() in taken:
            when += timedelta(days=1)
        return when

    async def beat(self) -> None:
        now = clock.now().isoformat()

        async def _due(conn: aiosqlite.Connection) -> list[tuple[str, str]]:
            marks = ", ".join("?" for _ in _OPEN)
            cursor = await conn.execute(
                "SELECT p.publication_id, p.brand_id FROM publications p "  # noqa: S608 — hằng số
                "JOIN brands b USING (brand_id) JOIN organizations o ON o.org_id = b.org_id "
                f"WHERE p.state IN ({marks}) AND julianday(p.next_at) <= julianday(?) "
                "AND b.state = 'ACTIVE' AND o.state = 'ACTIVE' ORDER BY p.next_at LIMIT 20",
                (*_OPEN, now),
            )
            return [(r[0], r[1]) for r in await cursor.fetchall()]

        for key, brand in await self._store.read(_due):
            with scope.use(await self._directory.scope_of(brand)):
                async with self._lock:
                    try:
                        await self._step(key)
                    except Exception as exc:  # một bài hỏng không được chặn các bài khác
                        _log.error("Đăng bài %s lỗi: %s", key, redact(type(exc).__name__))
                        await self._later(key, "Lỗi bên trong PAOS, sẽ thử lại")

    async def run_forever(self, *also: Callable[[], Awaitable[None]]) -> None:
        """Vòng riêng: tải một video mất vài phút không được giữ chân lịch chạy và sao lưu."""
        while True:
            try:
                await self.auto()
                await self.beat()
                for work in also:
                    await work()
            except Exception:
                _log.exception("Vòng đăng bài lỗi, thử lại ở nhịp sau")
            await asyncio.sleep(_TICK_SEC)

    async def due_within(self, span: timedelta) -> bool:
        """Sắp có bài phải gửi từ máy này, nên đừng để máy ngủ."""
        until = (clock.now() + span).isoformat()

        async def _select(conn: aiosqlite.Connection) -> Any:
            cursor = await conn.execute(
                "SELECT 1 FROM publications WHERE state IN ('WAITING','SENDING') "
                "AND julianday(next_at) <= julianday(?) LIMIT 1",
                (until,),
            )
            return await cursor.fetchone()

        return await self._store.read(_select) is not None

    async def _step(self, key: str) -> None:
        item = await self._records.get(PUBLICATIONS, key)
        if item["state"] not in _OPEN:
            return
        stop = await self._stale(item)
        if stop:
            await self._records.change(PUBLICATIONS, key, state="CANCELLED", error=stop)
            await self._mark(item["content_id"])
            return
        account = await self._records.get(ACCOUNTS, item["account_id"])
        try:
            token = await self._auth.token(account)
            async with self._http() as http:
                client = CLIENTS[item["platform"]](http, token)
                post = await self._post(item, account)
                if item["state"] in ("WAITING", "SENDING"):
                    await self._send(item, client, post)
                await self._check(key, client, post)
        except SocialError as exc:
            await self._failed(key, account, exc)
        except VaultError as exc:
            await self._failed(key, account, SocialError("auth", str(exc)))
        await self._mark(item["content_id"])

    async def _stale(self, item: dict[str, Any]) -> str:
        """Nội dung đổi sau khi xếp hàng thì bài cũ không còn là thứ bạn đã duyệt."""
        if item["stage"]:
            return ""  # đã gửi đi một phần: phải theo tới cùng, không được bỏ lửng
        content = await self._records.get(CONTENTS, item["content_id"])
        if content["state"] not in ("APPROVED", "SCHEDULED", "PUBLISHING", "PUBLISHED"):
            return "Nội dung đã đổi sau khi hẹn đăng, hãy duyệt rồi hẹn lại"
        path = Path(item["path"])
        if not await asyncio.to_thread(path.is_file):
            return "Tệp video không còn"
        if await asyncio.to_thread(_sha, path) != item["sha256"]:
            return "Tệp video đã đổi sau khi bạn duyệt"
        return ""

    async def _post(self, item: dict[str, Any], account: dict[str, Any]) -> Post:
        variant = await self._records.get(VARIANTS, item["variant_id"])
        when = datetime.fromisoformat(item["publish_at"])
        near = _HOLDS.get(item["platform"], (timedelta.max, None))[0]
        # giờ hẹn đã ghi vào vé lúc bắt đầu, để thử lại muộn vẫn hỏi đúng điều đã xin
        held = item["ticket"].get("hold")
        hold = when - clock.now() > near if held is None else bool(held)
        return Post(
            path=Path(item["path"]), title=variant["title"], caption=variant["caption"],
            tags=variant["hashtags"], external_id=account["external_id"],
            publish_at=when if hold else None, **item["options"],
        )  # fmt: skip

    async def _send(self, item: dict[str, Any], client: Platform, post: Post) -> None:
        key, stage, ticket = item["publication_id"], item["stage"], dict(item["ticket"])
        secret = f"secret://{item['brand_id'].lower()}/upload/{key.lower()}"
        if stage in ("sent", "finishing", "finished"):
            pass
        elif stage in ("started", "sending"):
            ticket["_upload"] = await self._upload(secret)
        else:
            made = await client.start(post)
            if made.get("_upload"):
                await self._vault.put(secret, made["_upload"])
            kept = {k: v for k, v in made.items() if k != "_upload"}
            kept["hold"] = post.publish_at is not None
            await self._note(key, "started", kept, state="SENDING")
            ticket, stage = {**made, "hold": kept["hold"]}, "started"
        if stage in ("started", "sending"):
            seen = Seen("uploading")
            if stage == "sending":  # từng gửi dở: hỏi xem nền tảng đã nhận đủ chưa
                seen = await client.look(ticket, post)
            await self._note(key, "sending")
            if seen.state == "uploading":
                ticket = await client.send(ticket, post)
            kept = {k: v for k, v in ticket.items() if k != "_upload"}
            await self._note(key, "sent", kept)
            stage = "sent"
        if stage in ("sent", "finishing"):
            began = stage == "finishing" and (await client.look(ticket, post)).state in (
                "scheduled", "published", "handed",
            )  # fmt: skip
            await self._note(key, "finishing")
            if not began:
                await client.finish(ticket, post)
            await self._note(key, "finished", state="CHECKING")
            await self._forget(secret)

    async def _upload(self, secret: str) -> str:
        """Địa chỉ tải lên đã cất; Facebook không có nên trả rỗng."""
        return await self._vault.get(secret) if secret in await self._vault.refs(secret) else ""

    async def _forget(self, secret: str) -> None:
        if secret in await self._vault.refs(secret):
            await self._vault.delete(secret)

    async def _note(
        self, key: str, stage: str, ticket: dict[str, Any] | None = None, **more: Any
    ) -> None:
        values = {"stage": stage, **more}
        if ticket is not None:
            values["ticket"] = ticket
        await self._records.change(PUBLICATIONS, key, **values)

    async def _check(self, key: str, client: Platform, post: Post) -> None:
        """Đọc lại từ nền tảng. Đây là nơi DUY NHẤT được ghi PUBLISHED."""
        item = await self._records.get(PUBLICATIONS, key)
        seen, now = await client.look(item["ticket"], post), clock.now()
        proof = {"seen_at": now.isoformat(), **json.loads(redact(json.dumps(seen.raw)))}
        values: dict[str, Any] = {"url": seen.url or None, "evidence": proof, "error": None}
        if seen.state == "published":
            values["state"] = "PUBLISHED"
            if item["platform"] == "tiktok":  # người dùng tự bấm đăng, nên giờ thật là bây giờ
                values["publish_at"] = now.isoformat()
        elif seen.state in ("failed", "missing"):
            values |= {"state": "FAILED", "error": seen.detail}
        else:
            late = now - max(
                datetime.fromisoformat(item["publish_at"]),
                datetime.fromisoformat(item["created_at"]),
            )
            state = {"scheduled": "SCHEDULED", "handed": "HANDED"}.get(seen.state, "CHECKING")
            if late > _GIVE_UP and state != "HANDED":
                state = "UNSURE"
                text = "Quá 24 giờ vẫn chưa thấy bài lên. Hãy mở nền tảng để xem"
                values["error"] = f"{text}. {seen.detail}".strip()
            else:
                values["error"] = seen.detail or None
                values["next_at"] = (now + _LOOK_AGAIN[state]).isoformat()
            values["state"] = state
        await self._records.change(PUBLICATIONS, key, attempts=0, **values)

    async def _failed(self, key: str, account: dict[str, Any], exc: SocialError) -> None:
        message = redact(exc.message)[:400]
        if exc.kind == "auth":
            await self._auth.expire(account)
            name = NAMES[account["platform"]]
            message = f"Cần nối lại tài khoản {name}, rồi bấm thử lại. {message}"
        if exc.kind == "later" and await self._later(key, message):
            return
        await self._records.change(PUBLICATIONS, key, state="FAILED", error=message)

    async def _later(self, key: str, message: str) -> bool:
        """Hẹn thử lại. False nếu đã thử đủ số lần."""
        item = await self._records.get(PUBLICATIONS, key)
        tries = item["attempts"]
        if tries >= len(_BACKOFF):
            return False
        again = clock.now() + timedelta(minutes=_BACKOFF[tries])
        await self._records.change(
            PUBLICATIONS, key, attempts=tries + 1, error=message, next_at=again.isoformat()
        )
        return True

    async def _mark(self, content_id: str) -> None:
        """Trạng thái nội dung suy ra từ các bài của nó."""
        content = await self._records.get(CONTENTS, content_id)
        if content["state"] not in ("APPROVED", "SCHEDULED", "PUBLISHING", "PUBLISHED"):
            return
        states = {p["state"] for p in await self._records.find(
            PUBLICATIONS, content_id=content_id)} - {"CANCELLED"}  # fmt: skip
        if states & set(_OPEN):
            state = "PUBLISHING" if states & {"SENDING", "CHECKING"} else "SCHEDULED"
        else:
            state = "PUBLISHED" if "PUBLISHED" in states else "APPROVED"
        if state != content["state"]:
            await self._records.change(CONTENTS, content_id, state=state)

    async def files(self, content: dict[str, Any]) -> dict[str, str]:
        """Khung hình -> đường xem video của nội dung, chỉ những tệp còn trên đĩa."""
        own = content["body"].get("files") or {}

        async def _select(conn: aiosqlite.Connection) -> list[tuple[str, str]]:
            marks = ", ".join("?" for _ in own)
            cursor = await conn.execute(
                "SELECT artifact_id, path FROM artifacts WHERE mime = 'video/mp4' AND brand_id = ? "  # noqa: S608 — chỉ ghép dấu hỏi
                f"AND (process_id = ? OR path IN ({marks})) ORDER BY created_at",
                (scope.brand_id(), content["process_id"], *own.values()),
            )
            return [(r[0], r[1]) for r in await cursor.fetchall()]

        rows = [(f"/v1/artifacts/{key}/raw", name) for key, name in await self._store.read(_select)]
        for path in own.values():  # video người dùng tải lên: tên tệp chính là mã của nó
            if Path(path).stem.startswith("own-"):
                rows.append((f"/v1/own-videos/{Path(path).stem}/raw", path))
        found = {}
        for url, name in rows:
            path = Path(name) if Path(name).is_absolute() else self._root / name
            if await asyncio.to_thread(path.is_file):
                shape = next((a for a, p in own.items() if p == name), None)
                found[shape or (WIDE if path.stem.endswith("-ngang") else TALL)] = url
        return found

    async def _file(self, content: dict[str, Any], aspect: str) -> tuple[Path, float]:
        """Đúng tệp video của bản đã duyệt, theo khung hình."""
        own = (content["body"].get("files") or {}).get(aspect)
        if own and await asyncio.to_thread(Path(own).is_file):  # video có sẵn (ADR-0075)
            return Path(own), await asyncio.to_thread(_seconds, Path(own))
        process_id = content["process_id"]

        async def _select(conn: aiosqlite.Connection) -> list[str]:
            cursor = await conn.execute(
                "SELECT path FROM artifacts WHERE process_id = ? AND mime = 'video/mp4' "
                "AND brand_id = ? ORDER BY created_at DESC",
                (process_id, scope.brand_id()),
            )
            return [r[0] for r in await cursor.fetchall()]

        wide = aspect == WIDE
        for name in await self._store.read(_select):
            path = Path(name) if Path(name).is_absolute() else self._root / name
            if path.stem.endswith("-ngang") == wide and await asyncio.to_thread(path.is_file):
                return path, await asyncio.to_thread(_seconds, path)
        raise PublishRefused("Không tìm thấy tệp video của nội dung này")
