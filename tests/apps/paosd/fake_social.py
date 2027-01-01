"""Ba nền tảng giả CÓ TRẠNG THÁI, nói đúng giao thức trong tài liệu chính thức (ADR-0072).

`cut` rút điện ở một lượt gọi: trước khi nền tảng nhận, hoặc sau khi nhận mà chưa kịp trả lời."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx


class PowerCut(BaseException):
    """Máy tắt ngang: không `except Exception` nào bắt được."""


class FakeSocial:
    def __init__(self) -> None:
        self.videos: dict[str, dict[str, Any]] = {}  # video đã có trên nền tảng
        self.sessions: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, str]] = []
        self.cut: tuple[int, str] | None = None
        self.fail: list[httpx.Response] = []
        self.auth: list[str] = []
        self.refreshed = 0
        self.views: dict[str, int] = {}  # lượt xem từng video; thiếu thì 100
        self.watched = 55.0

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self._serve))

    def _serve(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.calls.append((request.method, request.url.host + request.url.path))
        self.auth.append(request.headers.get("authorization", ""))
        here = self.cut is not None and self.cut[0] == len(self.calls)
        if here and self.cut and self.cut[1] == "before":
            raise PowerCut
        reply = self.fail.pop(0) if self.fail else self._answer(request)
        if here:
            raise PowerCut
        return reply

    def _answer(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        if "oauth2.googleapis.com" in host or path.endswith("/oauth/token/"):
            self.refreshed += 1
            token = {"access_token": f"moi-{self.refreshed}", "refresh_token": "r2",
                     "expires_in": 3600}  # fmt: skip
            return httpx.Response(200, json=token)
        if "youtubeanalytics" in host:
            return httpx.Response(200, json={"rows": [[1, 4, self.watched]]})
        if "googleapis.com" in host:
            return self._youtube(request, path)
        return self._tiktok(request, path) if "tiktok" in host else self._facebook(request, path)

    # --- YouTube ---
    def _youtube(self, request: httpx.Request, path: str) -> httpx.Response:
        if path.endswith("/channels"):
            item = {"id": "UC1", "snippet": {"title": "Kênh YouTube"}}
            return httpx.Response(200, json={"items": [item]})
        if path.endswith("/youtube/v3/videos") and "/upload/" not in path:
            found = self.videos.get(request.url.params["id"])
            key = request.url.params["id"]
            seen = {"viewCount": str(self.views.get(key, 100)), "likeCount": "9"}
            items = [{"id": key, "status": self._status(found), "statistics": seen}]
            return httpx.Response(200, json={"items": items if found else []})
        if request.method == "POST":
            key = f"s{len(self.sessions)}"
            size = int(request.headers["x-upload-content-length"])
            self.sessions[key] = {"got": 0, "size": size, "video": json.loads(request.content)}
            where = f"https://www.googleapis.com/upload/youtube/v3/videos?upload_id={key}"
            return httpx.Response(200, headers={"location": where})
        session = self.sessions[request.url.params["upload_id"]]
        session["got"] += len(request.content)
        if session["got"] < session["size"]:
            seen = {"range": f"bytes=0-{session['got'] - 1}"} if session["got"] else {}
            return httpx.Response(308, headers=seen)
        if "id" not in session:
            session["id"] = f"yt{len(self.videos)}"
            self.videos[session["id"]] = {"platform": "youtube", **session["video"]}
        return httpx.Response(200, json={"id": session["id"]})

    @staticmethod
    def _status(video: dict[str, Any] | None) -> dict[str, Any]:
        return {"uploadStatus": "processed", **video["status"]} if video else {}

    # --- Facebook ---
    def _facebook(  # noqa: PLR0911 — mỗi đường API một nhánh
        self, request: httpx.Request, path: str
    ) -> httpx.Response:
        if path.endswith("/me/accounts"):
            page = {"id": "111", "name": "Trang A", "access_token": "EAApage123456789",
                    "tasks": ["CREATE_CONTENT"]}  # fmt: skip
            return httpx.Response(200, json={"data": [page]})
        if path.endswith("/access_token"):
            return httpx.Response(200, json={"access_token": "EAAlong123456789"})
        if "rupload" in request.url.host:
            session = self.sessions[path.rsplit("/", 1)[1]]
            session["got"] = int(request.headers["offset"]) + len(request.content)
            session["size"] = int(request.headers["file_size"])
            return httpx.Response(200, json={"success": True})
        if path.endswith("/video_reels"):
            order = json.loads(request.content)
            if order["upload_phase"] == "start":
                key = f"fb{len(self.sessions)}"
                self.sessions[key] = {"got": 0, "size": 1}
                return httpx.Response(200, json={"video_id": key})
            self.videos[order["video_id"]] = {"platform": "facebook", **order}
            return httpx.Response(200, json={"success": True})
        if path.endswith("/video_insights"):
            key = path.split("/")[-2]
            rows = {"fb_reels_total_plays": self.views.get(key, 100),
                    "post_video_avg_time_watched": 10_000,
                    "post_video_likes_by_reaction_type": {"like": 3, "love": 2},
                    "post_video_social_actions": {"COMMENT": 1, "SHARE": 2}}  # fmt: skip
            data = [{"name": k, "values": [{"value": v}]} for k, v in rows.items()]
            return httpx.Response(200, json={"data": data})
        if request.url.params.get("fields") == "length":
            return httpx.Response(200, json={"length": 20.0})
        if path.endswith("/me"):
            return httpx.Response(200, json={"id": "111", "name": "Trang A"})
        key = path.rsplit("/", 1)[1]
        session, video = self.sessions[key], self.videos.get(key)
        full = session["got"] >= session["size"]
        status: dict[str, Any] = {
            "video_status": "ready" if video else "processing",
            "uploading_phase": {
                "status": "complete" if full else "in_progress", "bytes_transfered": session["got"],
            },
            "processing_phase": {"status": "complete" if video else "not_started"},
            "publishing_phase": {"status": "complete" if video else "not_started"},
        }  # fmt: skip
        if video:
            status["publishing_phase"]["publish_status"] = video["video_state"].lower()
        return httpx.Response(200, json={"status": status, "permalink_url": f"/reel/{key}"})

    # --- TikTok ---
    def _tiktok(  # noqa: PLR0911 — mỗi đường API một nhánh
        self, request: httpx.Request, path: str
    ) -> httpx.Response:
        def ok(data: dict[str, Any]) -> httpx.Response:
            return httpx.Response(200, json={"data": data, "error": {"code": "ok"}})

        if path.endswith("/user/info/"):
            return ok({"user": {"open_id": "tt1", "display_name": "Bạn TikTok"}})
        if path.endswith("/inbox/video/init/"):
            key = f"tt{len(self.sessions)}"
            size = json.loads(request.content)["source_info"]["video_size"]
            self.sessions[key] = {"got": 0, "size": size}
            where = f"https://open-upload.tiktokapis.com/video/?upload_id={key}"
            return ok({"publish_id": key, "upload_url": where})
        if request.method == "PUT":
            key = request.url.params["upload_id"]
            last = re.search(r"-(\d+)/", request.headers["content-range"])
            assert last is not None
            self.sessions[key]["got"] = int(last[1]) + 1
            if self.sessions[key]["got"] >= self.sessions[key]["size"]:
                self.videos[key] = {"platform": "tiktok", "posted": False, "at": time.time()}
            return httpx.Response(201)
        if path.endswith("/video/query/"):
            [key] = json.loads(request.content)["filters"]["video_ids"]
            return ok({"videos": [{"view_count": self.views.get(key, 100), "like_count": 1,
                                   "comment_count": 0, "share_count": 0}]})  # fmt: skip
        key = json.loads(request.content)["publish_id"]
        video = self.videos.get(key)
        if video is None:
            return ok({"status": "PROCESSING_UPLOAD", "uploaded_bytes": self.sessions[key]["got"]})
        if not video["posted"]:
            return ok({"status": "SEND_TO_USER_INBOX"})
        return ok({"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [key]})
