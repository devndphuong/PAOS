"""Theo dõi bài đã đăng: tự đọc số liệu đều đặn và đưa cho phần đánh giá (ADR-0073)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import aiosqlite
import httpx

from agents.strategist import library
from apps.paosd import config
from apps.paosd.evaluate import Post, evaluate, weights
from apps.paosd.publisher import CLIENTS, NAMES
from apps.paosd.records import ACCOUNTS, CONTENTS, METRICS, PUBLICATIONS, Records
from apps.paosd.social_auth import SocialAuth
from apps.paosd.tenancy import Directory
from apps.paosd.vault import VaultError
from kernel import clock, scope
from kernel.redact import redact
from kernel.state.db import StateStore
from providers.social.base import SocialError

# (bài non hơn bao nhiêu giờ, đọc lại sau bao nhiêu giờ). Quá mốc cuối thì thôi.
_PACE = ((36.0, 4.0), (24.0 * 8, 24.0), (24.0 * 90, 24.0 * 7))
_COLUMNS = ("views", "likes", "comments", "shares", "watched")
_log = logging.getLogger("paosd.insights")


class Insights:
    def __init__(
        self,
        *,
        store: StateStore,
        records: Records,
        auth: SocialAuth,
        directory: Directory,
        http: Callable[[], httpx.AsyncClient],
    ) -> None:
        self._store, self._records, self._auth = store, records, auth
        self._directory, self._http = directory, http
        self._rest: dict[str, datetime] = {}  # bài vừa hỏi lỗi: nghỉ một giờ rồi hỏi lại
        self._notes: dict[str, str] = {}

    async def beat(self) -> None:
        """Đọc số liệu những bài tới lượt, mỗi nhịp vài bài để không chạm giới hạn của nền tảng."""

        async def _select(conn: aiosqlite.Connection) -> list[tuple[str, str, str, str | None]]:
            cursor = await conn.execute(
                "SELECT p.publication_id, p.brand_id, p.publish_at, "
                "(SELECT MAX(m.seen_at) FROM metrics m WHERE m.publication_id = p.publication_id) "
                "FROM publications p JOIN brands b USING (brand_id) "
                "WHERE p.state = 'PUBLISHED' AND b.state = 'ACTIVE' ORDER BY 4"
            )
            return [(r[0], r[1], r[2], r[3]) for r in await cursor.fetchall()]

        now, done = clock.now(), 0
        for key, brand, posted, seen in await self._store.read(_select):
            if done >= 5 or not self._due(key, posted, seen, now):  # noqa: PLR2004
                continue
            done += 1
            with scope.use(await self._directory.scope_of(brand)):
                await self._read(key, now)

    def _due(self, key: str, posted: str, seen: str | None, now: datetime) -> bool:
        if self._rest.get(key, now) > now:
            return False
        age = (now - datetime.fromisoformat(posted)).total_seconds() / 3600
        gap = next((g for limit, g in _PACE if age < limit), None)
        if gap is None or age < 1:
            return False
        return seen is None or now - datetime.fromisoformat(seen) >= timedelta(hours=gap)

    async def _read(self, key: str, now: datetime) -> None:
        item = await self._records.get(PUBLICATIONS, key)
        account = await self._records.get(ACCOUNTS, item["account_id"])
        try:
            token = await self._auth.token(account)
            async with self._http() as http:
                client = CLIENTS[item["platform"]](http, token)
                found = await client.stats(item["ticket"], item["evidence"])
        except (SocialError, VaultError) as exc:
            self._rest[key] = now + timedelta(hours=1)
            self._notes[key] = redact(str(exc))[:200]
            _log.warning("Chưa đọc được số liệu %s: %s", key, self._notes[key])
            return
        self._notes[key] = found.note
        values = {k: getattr(found, k) for k in _COLUMNS}
        if all(v is None for v in values.values()):
            self._rest[key] = now + timedelta(hours=1)
            return
        age = (now - datetime.fromisoformat(item["publish_at"])).total_seconds() / 3600
        await self._records.add(
            METRICS, publication_id=key, seen_at=now.isoformat(), age_hours=round(age, 2), **values
        )

    async def posts(self) -> list[Post]:
        """Bài đã lên của kênh đang làm việc, kèm mọi lần đọc số liệu."""
        contents = {c["content_id"]: c for c in await self._records.find(CONTENTS, limit=5000)}
        shots: dict[str, list[dict[str, Any]]] = {}
        for row in await self._records.find(METRICS, limit=50_000):
            shots.setdefault(row["publication_id"], []).append(row)
        out = []
        for p in await self._records.find(PUBLICATIONS, state="PUBLISHED", limit=5000):
            content = contents[p["content_id"]]
            out.append(Post(
                publication_id=p["publication_id"], title=content["title"], platform=p["platform"],
                format=str(content["body"].get("format") or ""),
                category=str(content["body"].get("category") or ""),
                published=datetime.fromisoformat(p["publish_at"]), url=p["url"] or "",
                shots=shots.get(p["publication_id"], []),
            ))  # fmt: skip
        return out

    async def report(self) -> dict[str, Any]:
        names = {k: f["name"] for k, f in library.formats().items()}
        zone = config.zone()
        posts = await self.posts()
        found = evaluate(posts, names, lambda at: at.astimezone(zone).hour)
        for row in found["posts"]:
            row["platform"] = NAMES[row["platform"]]
            row["note"] = self._notes.get(row["publication_id"], "")
        totals = {k: sum(p.latest().get(k) or 0 for p in posts) for k in _COLUMNS[:4]}
        return {**found, "totals": totals, "count": len(posts)}

    async def weigh(self) -> dict[str, float]:
        return weights(await self.posts())
