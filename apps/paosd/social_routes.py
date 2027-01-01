"""API nối tài khoản và đăng bài (ADR-0072)."""

from __future__ import annotations

import asyncio
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import FileResponse, HTMLResponse

from apps.paosd import config, social_files
from apps.paosd.insights import Insights
from apps.paosd.own_videos import OwnVideos, VideoRefused
from apps.paosd.publisher import NAMES, Publisher, PublishRefused
from apps.paosd.records import ACCOUNTS, CONTENTS, PUBLICATIONS, VARIANTS, Records
from apps.paosd.social_auth import PLATFORMS, ConnectError, SocialAuth
from apps.paosd.social_guide import guide
from kernel import clock
from providers.social.base import SocialError

Name = Literal["youtube", "facebook", "tiktok"]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppKey(_Body):
    app_id: str = Field(min_length=3, max_length=300)
    secret: str = Field(min_length=3, max_length=500)


class AppFile(_Body):
    file: str = Field(min_length=5, max_length=300)


class PageToken(_Body):
    token: str = Field(min_length=10, max_length=2000)
    page_id: str = Field(default="", max_length=60)


class Options(_Body):
    privacy: Literal["public", "unlisted", "private"] = "public"
    made_for_kids: bool = False
    synthetic: bool = False


class Words(_Body):
    title: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=6000)


class OwnPost(_Body):
    videos: list[str] = Field(min_length=1, max_length=2)
    targets: list[Literal["shorts", "video", "facebook", "tiktok"]] = Field(
        min_length=1, max_length=4
    )
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=6000)
    tags: list[str] = Field(default_factory=list, max_length=30)
    each: dict[Name, Words] = Field(default_factory=dict)  # viết riêng cho từng nơi
    tiktok: Literal["", "9:16", "16:9"] = ""  # có cả hai bản thì gửi TikTok bản nào
    publish_at: datetime | None = None
    options: Options = Field(default_factory=Options)


class Order(_Body):
    platforms: list[Name] = Field(min_length=1, max_length=3)
    youtube: Literal["", "both", "shorts", "video"] = ""  # rỗng: theo lựa chọn lúc duyệt
    publish_at: datetime | None = None
    options: Options = Field(default_factory=Options)


def _refused(exc: Exception) -> HTTPException:
    return HTTPException(status_code=409, detail=str(exc))


def when_of(at: datetime | None) -> datetime | None:
    """Giờ người dùng chọn, hiểu theo múi giờ của máy. Giờ đã qua thì từ chối."""
    if at is None:
        return None
    at = at if at.tzinfo else at.replace(tzinfo=config.zone())
    if at < clock.now():
        raise HTTPException(status_code=409, detail="Giờ đăng đã qua")
    return at


def register_social_routes(
    app: FastAPI,
    auth: SocialAuth,
    publisher: Publisher,
    insights: Insights,
    records: Records,
    *,
    workspace: Path,
    own: OwnVideos,
) -> None:
    _google_file(app, auth, workspace)
    _accounts(app, auth, records, workspace)
    _own_videos(app, own)
    _posts(app, publisher, insights, records)


def _google_file(app: FastAPI, auth: SocialAuth, workspace: Path) -> None:
    @app.post("/v1/social/youtube/file")
    async def use_file(choice: AppFile) -> dict[str, bool]:
        folders = social_files.places(workspace)
        found = await asyncio.to_thread(social_files.take, folders, choice.file)
        if found is None:
            raise HTTPException(status_code=404, detail="Không còn thấy tệp này, hãy chọn lại")
        await auth.save_app("youtube", found["app_id"], found["secret"])
        return {"ok": True}


def _own_videos(app: FastAPI, own: OwnVideos) -> None:
    @app.get("/v1/own-videos")
    async def every() -> list[dict[str, Any]]:
        return await own.all()

    @app.put("/v1/own-videos/{name}")
    async def upload(name: str, request: Request) -> dict[str, Any]:
        try:
            return await own.save(name, request.stream())
        except VideoRefused as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/v1/own-videos/{video_id}")
    async def describe(video_id: str) -> dict[str, Any]:
        try:
            return await own.describe(video_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Không có video này") from exc
        except VideoRefused as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/v1/own-videos/{video_id}/words")
    async def words(video_id: str) -> dict[str, Any]:
        try:
            return await own.words(video_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Không có video này") from exc

    @app.get("/v1/own-videos/{video_id}/raw")
    async def raw(video_id: str) -> FileResponse:
        try:
            return FileResponse(await own.path_of(video_id), media_type="video/mp4")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Không có video này") from exc

    @app.post("/v1/own-posts")
    async def post(body: OwnPost) -> list[dict[str, Any]]:
        when = when_of(body.publish_at)
        words = body.model_dump(include={"title", "description", "tags", "each"})
        try:
            return await own.post(
                body.videos, list(dict.fromkeys(body.targets)), words, when,
                body.options.model_dump(), body.tiktok,
            )  # fmt: skip
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Không có video này") from exc
        except (PublishRefused, VideoRefused) as exc:
            raise _refused(exc) from exc


def _accounts(app: FastAPI, auth: SocialAuth, records: Records, workspace: Path) -> None:
    @app.get("/v1/social")
    async def accounts() -> dict[str, Any]:
        hidden = ("secret_ref", "capabilities", "org_id", "brand_id")
        found = [a for a in await records.find(ACCOUNTS) if a["state"] != "ARCHIVED"]
        apps = {p: await auth.has_app(p) for p in PLATFORMS}
        folders = [] if apps["youtube"] else social_files.places(workspace)
        return {
            "apps": apps,
            "found": await asyncio.to_thread(social_files.found, folders),
            "guide": guide(),
            "accounts": [{k: v for k, v in a.items() if k not in hidden} for a in found],
        }

    @app.post("/v1/social/{platform}/app")
    async def save_app(platform: Name, body: AppKey) -> dict[str, str]:
        await auth.save_app(platform, body.app_id, body.secret)
        return {"platform": platform}

    @app.post("/v1/social/{platform}/connect")
    async def connect(platform: Name, request: Request) -> dict[str, str]:
        port = request.url.port or 80
        try:
            return {"url": await auth.begin(platform, f"http://127.0.0.1:{port}")}
        except ConnectError as exc:
            raise _refused(exc) from exc

    @app.post("/v1/social/facebook/pages")
    async def pages(body: PageToken) -> Any:
        """Chưa chọn Trang thì trả danh sách; đã chọn thì nối."""
        try:
            if body.page_id:
                made = await auth.facebook_connect(body.token.strip(), body.page_id)
                return {"connected": made["handle"]}
            return {"pages": await auth.facebook_pages(body.token.strip())}
        except (ConnectError, SocialError) as exc:
            raise _refused(exc) from exc

    @app.post("/v1/social/accounts/{account_id}/check")
    async def check(account_id: str) -> dict[str, str]:
        try:
            return {"name": await auth.check(account_id)}
        except (ConnectError, SocialError) as exc:
            raise _refused(exc) from exc

    @app.delete("/v1/social/accounts/{account_id}")
    async def disconnect(account_id: str) -> dict[str, str]:
        await auth.disconnect(account_id)
        return {"account_id": account_id}

    @app.get("/oauth/{platform}/callback/")
    async def callback(
        platform: Name, state: str = "", code: str = "", error: str = ""
    ) -> HTMLResponse:
        """Nền tảng đưa trình duyệt về đây. `state` dùng một lần, gắn với kênh đã bấm nối."""
        title, text = "Chưa nối được", "Bạn chưa cho phép, hoặc nền tảng từ chối"
        if code and not error:
            try:
                made = await auth.complete(platform, state, code)
                title = "Đã nối"
                text = f"{NAMES[platform]}: {made['handle']}. Bạn có thể đóng trang này."
            except (ConnectError, SocialError) as exc:
                text = str(exc)
        page = f"<!doctype html><meta charset=utf-8><title>PAOS</title><h1>{escape(title)}</h1>"
        headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
        return HTMLResponse(f"{page}<p>{escape(text)}</p>", headers=headers)


def _posts(app: FastAPI, publisher: Publisher, insights: Insights, records: Records) -> None:
    @app.get("/v1/insights")
    async def report() -> dict[str, Any]:
        return await insights.report()

    @app.get("/v1/publications")
    async def publications() -> list[dict[str, Any]]:
        hidden = ("path", "sha256", "ticket", "org_id", "brand_id")
        titles = {c["content_id"]: c["title"] for c in await records.find(CONTENTS, limit=5000)}
        texts = {v["variant_id"]: v["caption"] for v in await records.find(VARIANTS, limit=9000)}
        return [
            {
                **{k: v for k, v in p.items() if k not in hidden},
                "title": titles[p["content_id"]],
                "caption": texts.get(p["variant_id"], ""),
            }
            for p in await records.find(PUBLICATIONS, limit=1000)
        ]

    @app.post("/v1/contents/{content_id}/publish")
    async def publish(content_id: str, body: Order) -> list[dict[str, Any]]:
        when = when_of(body.publish_at)
        names = list(dict.fromkeys(body.platforms))
        try:
            return await publisher.plan(
                content_id, names, when, body.options.model_dump(), body.youtube
            )
        except PublishRefused as exc:
            raise _refused(exc) from exc

    @app.post("/v1/publications/{publication_id}/{action}")
    async def act(publication_id: str, action: Literal["cancel", "retry"]) -> dict[str, Any]:
        try:
            if action == "cancel":
                return await publisher.cancel(publication_id)
            return await publisher.retry(publication_id)
        except PublishRefused as exc:
            raise _refused(exc) from exc
