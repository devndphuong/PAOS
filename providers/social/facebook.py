"""Facebook Reels API cho Trang (ADR-0072).

Đọc ngày 2027-01-01: chỉ đăng lên Trang; khung 9:16, 3 đến 90 giây; 30 bài mỗi 24 giờ; hẹn giờ từ 10
phút tới 29 ngày. Gọi `finish` hai lần cho cùng một video không tạo hai bài."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from providers.social.base import Post, Seen, SocialError, Stats, body, call, kind_of, part, whole

VERSION = "v27.0"
GRAPH = f"https://graph.facebook.com/{VERSION}"
RUPLOAD = f"https://rupload.facebook.com/video-upload/{VERSION}"
_METRICS = ("fb_reels_total_plays", "post_video_avg_time_watched",
            "post_video_likes_by_reaction_type", "post_video_social_actions")  # fmt: skip
_OK, _SOONEST = 200, timedelta(minutes=11)
# Mã lỗi của Graph API: token hỏng; quá nhiều lượt; lỗi tạm thời.
_AUTH_CODES, _LATER_CODES = {102, 190}, {1, 2, 4, 17, 32, 341, 613}


class Facebook:
    def __init__(self, http: httpx.AsyncClient, token: str) -> None:
        self._http, self._token = http, token
        self._head = {"Authorization": f"Bearer {token}"}

    async def start(self, post: Post) -> dict[str, Any]:
        reply = await call(
            self._http, "POST", f"{GRAPH}/{post.external_id}/video_reels",
            json={"upload_phase": "start"}, headers=self._head,
        )  # fmt: skip
        return {"id": str(self._check(reply)["video_id"])}

    async def send(self, ticket: dict[str, Any], post: Post) -> dict[str, Any]:
        size = post.path.stat().st_size
        phase = (await self._status(ticket)).get("uploading_phase") or {}
        if phase.get("status") == "complete":
            return ticket
        at = int(phase.get("bytes_transfered") or phase.get("bytes_transferred") or 0)
        reply = await call(
            self._http, "POST", f"{RUPLOAD}/{ticket['id']}", content=part(post.path, at, size - at),
            headers={"Authorization": f"OAuth {self._token}", "offset": str(at),
                     "file_size": str(size), "Content-Type": "application/octet-stream"},
        )  # fmt: skip
        self._check(reply)
        return ticket

    async def finish(self, ticket: dict[str, Any], post: Post) -> None:
        order: dict[str, Any] = {
            "upload_phase": "finish", "video_id": ticket["id"], "video_state": "PUBLISHED",
            "title": post.title[:250], "description": post.caption,
        }  # fmt: skip
        # Gửi muộn hơn giờ hẹn (máy tắt, mất mạng) thì lên ngay: Facebook cần ít nhất 10 phút.
        if post.publish_at is not None and post.publish_at > datetime.now(UTC) + _SOONEST:
            when = int(post.publish_at.timestamp())
            order |= {"video_state": "SCHEDULED", "scheduled_publish_time": when}
        reply = await call(
            self._http, "POST", f"{GRAPH}/{post.external_id}/video_reels", json=order,
            headers=self._head,
        )  # fmt: skip
        self._check(reply)

    async def look(self, ticket: dict[str, Any], post: Post) -> Seen:
        status = await self._status(ticket, "status,permalink_url")
        url = str(status.pop("permalink_url", "") or "")
        url = f"https://www.facebook.com{url}" if url.startswith("/") else url
        for phase in ("uploading_phase", "processing_phase", "publishing_phase"):
            fault = (status.get(phase) or {}).get("error")
            if fault:
                return Seen("failed", url, f"Facebook: {fault.get('message') or 'lỗi'}", status)
        if status.get("video_status") == "error":
            return Seen("failed", url, "Facebook không xử lý được video", status)
        if (status.get("uploading_phase") or {}).get("status") != "complete":
            return Seen("uploading", url, raw=status)
        live = status.get("publishing_phase") or {}
        if live.get("status") != "complete":
            return Seen("processing", url, raw=status)
        if live.get("publish_status") == "scheduled":
            return Seen("scheduled", url, raw=status)
        return Seen("published", url, raw=status)

    async def stats(self, ticket: dict[str, Any], evidence: dict[str, Any]) -> Stats:
        reply = await call(
            self._http, "GET", f"{GRAPH}/{ticket['id']}/video_insights",
            params={"metric": ",".join(_METRICS), "period": "lifetime"}, headers=self._head,
        )  # fmt: skip
        error = body(reply).get("error") or {}
        if error.get("code") in (10, 200, 283):
            return Stats(note="Token Facebook thiếu quyền read_insights nên chưa đọc được số liệu")
        rows = {
            r["name"]: (r.get("values") or [{}])[0].get("value")
            for r in self._check(reply).get("data") or []
        }
        likes, acts = rows.get(_METRICS[2]), rows.get(_METRICS[3])
        length = await call(
            self._http, "GET", f"{GRAPH}/{ticket['id']}", params={"fields": "length"},
            headers=self._head,
        )  # fmt: skip
        seconds = float(body(length).get("length") or 0)
        shown = whole(rows.get(_METRICS[1]))  # mili giây, tính cả xem lại nên có thể quá 100%
        acts = acts if isinstance(acts, dict) else {}
        return Stats(
            views=whole(rows.get(_METRICS[0])),
            likes=sum(likes.values()) if isinstance(likes, dict) else whole(likes),
            comments=whole(acts.get("COMMENT")), shares=whole(acts.get("SHARE")),
            watched=round(shown / 10 / seconds, 1) if shown is not None and seconds else None,
        )  # fmt: skip

    async def _status(self, ticket: dict[str, Any], fields: str = "status") -> dict[str, Any]:
        reply = await call(
            self._http, "GET", f"{GRAPH}/{ticket['id']}", params={"fields": fields},
            headers=self._head,
        )  # fmt: skip
        found = self._check(reply)
        return {**(found.get("status") or {}), "permalink_url": found.get("permalink_url")}

    @staticmethod
    def _check(reply: httpx.Response) -> dict[str, Any]:
        found = body(reply)
        error = found.get("error")
        if reply.status_code == _OK and not error and found.get("success") is not False:
            return found
        error = error if isinstance(error, dict) else {}
        code = error.get("code")
        kind = "auth" if code in _AUTH_CODES else "later" if code in _LATER_CODES else ""
        kind = kind or kind_of(reply.status_code)
        raise SocialError(kind, f"Facebook: {error.get('message') or reply.status_code}")


async def pages(http: httpx.AsyncClient, token: str) -> list[dict[str, Any]]:
    """Các Trang mà token người dùng được phép đăng bài."""
    reply = await call(
        http, "GET", f"{GRAPH}/me/accounts",
        params={"fields": "id,name,access_token,tasks", "limit": 100},
        headers={"Authorization": f"Bearer {token}"},
    )  # fmt: skip
    return [p for p in Facebook._check(reply).get("data") or [] if "CREATE_CONTENT" in p["tasks"]]


async def lasting(http: httpx.AsyncClient, app_id: str, secret: str, token: str) -> str:
    """Đổi token ngắn hạn lấy token dài hạn. Gửi trong thân yêu cầu, không để lộ trên địa chỉ."""
    order = {"grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": secret,
             "fb_exchange_token": token}  # fmt: skip
    reply = await call(http, "POST", f"{GRAPH}/oauth/access_token", data=order)
    return str(Facebook._check(reply)["access_token"])


async def page(http: httpx.AsyncClient, token: str) -> tuple[str, str]:
    reply = await call(
        http, "GET", f"{GRAPH}/me", params={"fields": "id,name"},
        headers={"Authorization": f"Bearer {token}"},
    )  # fmt: skip
    found = Facebook._check(reply)
    return str(found["id"]), str(found["name"])
