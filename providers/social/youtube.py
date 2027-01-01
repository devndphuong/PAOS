"""YouTube Data API v3, tải lên kiểu nối tiếp được (ADR-0072).

Đọc ngày 2027-01-01: từ 2026-11-02 video tải bằng app chưa xét duyệt không còn bị khóa riêng tư;
`publishAt` chỉ dùng được khi video đang riêng tư; mỗi ngày 100 lượt tải."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import httpx

from providers.social.base import Post, Seen, SocialError, Stats, body, call, kind_of, part, whole

API = "https://www.googleapis.com/youtube/v3"
REPORTS = "https://youtubeanalytics.googleapis.com/v2/reports"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
_CHUNK = 32 * 256 * 1024
_DONE, _MORE, _GONE = (200, 201), 308, (404, 410)
_LIMITS = {"quotaExceeded", "uploadLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"}
_MAX_TITLE, _MAX_TEXT = 100, 4900


class YouTube:
    def __init__(self, http: httpx.AsyncClient, token: str) -> None:
        self._http, self._head = http, {"Authorization": f"Bearer {token}"}

    async def start(self, post: Post) -> dict[str, Any]:
        status: dict[str, Any] = {
            "privacyStatus": post.privacy,
            "selfDeclaredMadeForKids": post.made_for_kids,
            "containsSyntheticMedia": post.synthetic,
        }
        if post.publish_at is not None:
            when = post.publish_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            status |= {"privacyStatus": "private", "publishAt": when}
        video = {
            "snippet": {
                "title": re.sub(r"[<>]", "", post.title)[:_MAX_TITLE],
                "description": re.sub(r"[<>]", "", post.caption)[:_MAX_TEXT],
                "tags": post.tags,
                "categoryId": "22",
            },
            "status": status,
        }
        size = post.path.stat().st_size
        reply = await call(
            self._http, "POST", UPLOAD,
            params={"uploadType": "resumable", "part": "snippet,status"},
            json=video,
            headers={**self._head, "X-Upload-Content-Length": str(size),
                     "X-Upload-Content-Type": "video/mp4"},
        )  # fmt: skip
        self._check(reply)
        where = reply.headers.get("location")
        if not where:
            raise SocialError("later", "YouTube không trả địa chỉ tải lên")
        return {"_upload": where}

    async def send(self, ticket: dict[str, Any], post: Post) -> dict[str, Any]:
        """Hỏi trước đã nhận tới đâu, nên gọi lại sau khi mất điện không tạo video thứ hai."""
        size, where = post.path.stat().st_size, ticket["_upload"]
        reply = await call(
            self._http, "PUT", where, headers={**self._head, "Content-Range": f"bytes */{size}"}
        )
        while reply.status_code == _MORE:
            seen = re.search(r"-(\d+)", reply.headers.get("range", ""))
            at = int(seen[1]) + 1 if seen else 0
            chunk = part(post.path, at, _CHUNK)
            reply = await call(
                self._http, "PUT", where, content=chunk,
                headers={**self._head, "Content-Type": "video/mp4",
                         "Content-Range": f"bytes {at}-{at + len(chunk) - 1}/{size}"},
            )  # fmt: skip
        if reply.status_code in _GONE:
            raise SocialError("never", "Phiên tải lên YouTube đã hết hạn, hãy đăng lại")
        self._check(reply)
        return {**ticket, "id": str(body(reply)["id"])}

    async def finish(self, ticket: dict[str, Any], post: Post) -> None:
        """YouTube tự cho lên theo `status` đã khai lúc `start`."""

    async def look(self, ticket: dict[str, Any], post: Post) -> Seen:
        if not ticket.get("id"):
            return Seen("uploading")
        reply = await call(
            self._http, "GET", f"{API}/videos", params={"part": "status", "id": ticket["id"]},
            headers=self._head,
        )  # fmt: skip
        self._check(reply)
        items = body(reply).get("items") or []
        if not items:
            return Seen("missing", detail="YouTube không còn video này")
        return self._read(items[0]["status"], str(ticket["id"]), post)

    @staticmethod
    def _read(status: dict[str, Any], video: str, post: Post) -> Seen:
        url = f"https://www.youtube.com/watch?v={video}"
        if status.get("uploadStatus") in ("failed", "rejected", "deleted"):
            why = status.get("failureReason") or status.get("rejectionReason") or "không rõ"
            return Seen("failed", url, f"YouTube từ chối video: {why}", status)
        if status.get("uploadStatus") != "processed":
            return Seen("processing", url, raw=status)
        if status.get("publishAt") and status.get("privacyStatus") == "private":
            return Seen("scheduled", url, raw=status)
        if status.get("privacyStatus") != post.privacy:
            shown = status.get("privacyStatus")
            return Seen("processing", url, f"Video đang ở chế độ {shown}", status)
        return Seen("published", url, raw=status)

    async def stats(self, ticket: dict[str, Any], evidence: dict[str, Any]) -> Stats:
        reply = await call(
            self._http, "GET", f"{API}/videos", params={"part": "statistics,status",
            "id": ticket["id"]}, headers=self._head,
        )  # fmt: skip
        self._check(reply)
        items = body(reply).get("items") or []
        if not items:
            return Stats(note="YouTube không còn video này")
        if (items[0].get("status") or {}).get("privacyStatus") != "public":
            return Stats(note="Video chưa công khai nên không tính vào đánh giá")
        found = items[0].get("statistics") or {}
        shares, watched, note = await self._watched(str(ticket["id"]))
        return Stats(
            views=whole(found.get("viewCount")), likes=whole(found.get("likeCount")),
            comments=whole(found.get("commentCount")), shares=shares, watched=watched, note=note,
        )  # fmt: skip

    async def _watched(self, video: str) -> tuple[int | None, float | None, str]:
        """Báo cáo chi tiết chậm một hai ngày và cần quyền riêng; thiếu thì vẫn có số cơ bản."""
        reply = await call(
            self._http, "GET", REPORTS, headers=self._head,
            params={"ids": "channel==MINE", "startDate": "2020-01-01",
                    "endDate": datetime.now(UTC).strftime("%Y-%m-%d"),
                    "metrics": "views,shares,averageViewPercentage", "filters": f"video=={video}"},
        )  # fmt: skip
        if reply.status_code not in _DONE:
            return None, None, "Chưa có quyền xem báo cáo chi tiết của YouTube"
        rows = body(reply).get("rows") or []
        if not rows:
            return None, None, ""
        return whole(rows[0][1]), round(float(rows[0][2]), 1), ""

    @staticmethod
    def _check(reply: httpx.Response) -> None:
        if reply.status_code in _DONE:
            return
        error = body(reply).get("error") or {}
        reasons = {str(e.get("reason")) for e in error.get("errors") or []}
        kind = "later" if reasons & _LIMITS else kind_of(reply.status_code)
        raise SocialError(kind, f"YouTube: {error.get('message') or reply.status_code}")
