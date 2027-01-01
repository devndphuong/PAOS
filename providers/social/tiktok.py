"""TikTok Content Posting API, đường gửi bản nháp (ADR-0072).

Đọc ngày 2027-01-01: đăng thẳng bằng app chưa xét duyệt chỉ ra bài riêng tư, và TikTok ghi rõ không
duyệt công cụ dùng để đăng lên tài khoản của chính mình. Nên ở đây chỉ gửi vào hộp thư; người dùng
mở TikTok, viết chú thích và bấm đăng. Tối đa 5 bản nháp chưa đăng trong 24 giờ."""

from __future__ import annotations

from typing import Any

import httpx

from providers.social.base import Post, Seen, SocialError, Stats, body, call, kind_of, part, whole

API = "https://open.tiktokapis.com/v2"
_MAX_ONE, _CHUNK = 64_000_000, 32_000_000
_LATER = {"rate_limit_exceeded", "internal_error", "spam_risk_too_many_pending_share"}
_AUTH = {"access_token_invalid", "scope_not_authorized"}
_SAID = {
    "spam_risk_too_many_pending_share": "Hộp thư TikTok đang có 5 bản nháp chưa đăng. Hãy đăng "
    "hoặc bỏ bớt, PAOS sẽ gửi tiếp",
}


class TikTok:
    def __init__(self, http: httpx.AsyncClient, token: str) -> None:
        self._http, self._head = http, {"Authorization": f"Bearer {token}"}

    async def start(self, post: Post) -> dict[str, Any]:
        size = post.path.stat().st_size
        chunk, count = (size, 1) if size <= _MAX_ONE else (_CHUNK, size // _CHUNK)
        source = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk,
                  "total_chunk_count": count}  # fmt: skip
        data = await self._ask("post/publish/inbox/video/init/", {"source_info": source})
        return {"id": data["publish_id"], "_upload": data["upload_url"]}

    async def send(self, ticket: dict[str, Any], post: Post) -> dict[str, Any]:
        size = post.path.stat().st_size
        count = 1 if size <= _MAX_ONE else size // _CHUNK
        for n in range(count):
            first = n * _CHUNK if count > 1 else 0
            last = size if n == count - 1 else first + _CHUNK
            reply = await call(
                self._http, "PUT", ticket["_upload"], content=part(post.path, first, last - first),
                headers={"Content-Type": "video/mp4",
                         "Content-Range": f"bytes {first}-{last - 1}/{size}"},
            )  # fmt: skip
            if reply.status_code not in (200, 201, 206):
                kind = (
                    "never" if reply.status_code in (403, 404, 416) else kind_of(reply.status_code)
                )
                raise SocialError(kind, f"TikTok không nhận tệp (mã {reply.status_code})")
        return ticket

    async def finish(self, ticket: dict[str, Any], post: Post) -> None:
        """Người dùng tự bấm đăng trong TikTok."""

    async def look(self, ticket: dict[str, Any], post: Post) -> Seen:
        data = await self._ask("post/publish/status/fetch/", {"publish_id": ticket["id"]})
        status = data.get("status")
        if status == "FAILED":
            return Seen("failed", detail=f"TikTok: {data.get('fail_reason')}", raw=data)
        if status == "PUBLISH_COMPLETE":
            return Seen("published", detail="Bạn đã đăng trong TikTok", raw=data)
        if status == "SEND_TO_USER_INBOX":
            return Seen("handed", detail="Mở TikTok, vào Hộp thư để đăng", raw=data)
        return Seen("uploading" if status == "PROCESSING_UPLOAD" else "processing", raw=data)

    async def stats(self, ticket: dict[str, Any], evidence: dict[str, Any]) -> Stats:
        """Mã bài chỉ có sau khi bài công khai và qua kiểm duyệt, nên hỏi lại nếu chưa có."""
        ids = evidence.get("publicaly_available_post_id") or []
        if not ids:
            data = await self._ask("post/publish/status/fetch/", {"publish_id": ticket["id"]})
            ids = data.get("publicaly_available_post_id") or []
        if not ids:
            return Stats(note="TikTok chưa cho biết mã bài: bài riêng tư hoặc đang kiểm duyệt")
        fields = "id,view_count,like_count,comment_count,share_count"
        try:
            order = {"filters": {"video_ids": [str(x) for x in ids][:20]}}
            data = await self._ask(f"video/query/?fields={fields}", order)
        except SocialError as exc:
            if exc.kind != "auth":
                raise
            return Stats(note="Cần nối lại TikTok để cho phép xem số liệu")
        videos = data.get("videos") or []

        def total(name: str) -> int | None:
            found = [n for v in videos if (n := whole(v.get(name))) is not None]
            return sum(found) if found else None

        return Stats(views=total("view_count"), likes=total("like_count"),
                     comments=total("comment_count"), shares=total("share_count"))  # fmt: skip

    async def _ask(self, path: str, order: dict[str, Any]) -> dict[str, Any]:
        reply = await call(self._http, "POST", f"{API}/{path}", json=order, headers=self._head)
        found = body(reply)
        error = found.get("error") or {}
        code = str(error.get("code") or reply.status_code)
        if code == "ok":
            return dict(found["data"])
        kind = "later" if code in _LATER else "auth" if code in _AUTH else ""
        raise SocialError(
            kind or kind_of(reply.status_code),
            _SAID.get(code) or f"TikTok: {error.get('message') or code}",
        )
