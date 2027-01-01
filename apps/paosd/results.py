"""Màn kết quả của một video: xem, duyệt, chọn bản cho từng nơi rồi đăng (ADR-0078)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from apps.paosd.ai_manager import STATE_NAMES, AiManager
from apps.paosd.post_words import LIMITS
from apps.paosd.production import TALL, WIDE, old_caption, variant
from apps.paosd.publisher import NAMES, Publisher, PublishRefused, place
from apps.paosd.records import ACCOUNTS, CONTENTS, PUBLICATIONS, VARIANTS, Records
from apps.paosd.social_routes import Options, when_of
from apps.paosd.tenancy import Directory
from kernel import scope

# Nơi đăng -> (nền tảng, các bản nhận được). Bản đứng đầu là bản nên dùng.
PLACES: dict[str, tuple[str, tuple[str, ...]]] = {
    "shorts": ("youtube", (TALL,)),
    "video": ("youtube", (WIDE,)),
    "facebook": ("facebook", (TALL,)),
    "tiktok": ("tiktok", (TALL, WIDE)),
}
_SEEN = ("READY", "APPROVED", "SCHEDULED", "PUBLISHING", "PUBLISHED")
_HELD = "Bạn đã tự chọn nơi đăng"


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Target(_Body):
    place: Literal["shorts", "video", "facebook", "tiktok"]
    aspect: Literal["9:16", "16:9"]


class Text(_Body):
    title: str = Field(min_length=1, max_length=300)
    caption: str = Field(default="", max_length=5000)


class Release(_Body):
    checked: list[str] = Field(default_factory=list, max_length=60)
    targets: list[Target] = Field(default_factory=list, max_length=4)  # rỗng: chỉ duyệt
    texts: dict[Literal["youtube", "facebook", "tiktok"], Text] = Field(default_factory=dict)
    publish_at: datetime | None = None
    options: Options = Field(default_factory=Options)


class Results:
    def __init__(
        self, records: Records, publisher: Publisher, manager: AiManager, directory: Directory
    ) -> None:
        self._records, self._publisher = records, publisher
        self._manager, self._directory = manager, directory

    async def show(self, content_id: str) -> dict[str, Any]:
        content = await self._records.get(CONTENTS, content_id)
        body, files = content["body"], await self._publisher.files(content)
        kept = {v["platform"]: v for v in await self._records.find(
            VARIANTS, content_id=content_id)}  # fmt: skip
        live = {a["platform"]: a["handle"] for a in await self._records.find(
            ACCOUNTS, state="CONNECTED")}  # fmt: skip
        posts = await self._records.find(PUBLICATIONS, content_id=content_id)
        profile = await self._directory.profile()
        places = {
            key: {
                "platform": platform,
                "aspects": [a for a in shapes if a in files],
                "account": live.get(platform, ""),
                "why": self._why(key, platform, shapes, files, live, posts),
                "planned": platform in kept,
            }
            for key, (platform, shapes) in PLACES.items()
        }
        auto = {p: self._text(content, p, profile) for p in NAMES}
        return {
            **{k: content[k] for k in ("content_id", "title", "state", "error", "planned_at")},
            "label": STATE_NAMES.get(content["state"], content["state"]),
            "files": files,
            "own": bool(body.get("own")),
            "places": places,
            "checks": body.get("checks") or [] if content["state"] == "READY" else [],
            "lesson": bool(body.get("lesson")),
            "youtube": body.get("youtube") or "both",
            "texts": {p: self._shown(content, kept.get(p), auto[p]) for p in NAMES},
            "auto": {p: {k: auto[p][k] for k in ("title", "caption")} for p in NAMES},
            "limits": LIMITS,
            "posts": [
                {
                    **{k: p[k] for k in ("publication_id", "state", "url", "error", "publish_at")},
                    "place": place(p),
                }
                for p in posts
            ],
            "options": {
                "made_for_kids": profile.get("kids") == "yes",
                "synthetic": profile.get("ai_label") == "yes",
            },
        }

    @staticmethod
    def _why(
        key: str, platform: str, shapes: tuple[str, ...], files: dict[str, Any],
        live: dict[str, str], posts: list[dict[str, Any]],
    ) -> str:  # fmt: skip
        """Lý do chưa đăng được tới nơi này; rỗng là được."""
        if platform not in live:
            return "chưa nối tài khoản"
        if not any(a in files for a in shapes):
            return f"chưa dựng bản {'dọc' if shapes[0] == TALL else 'ngang'}"
        old = [p for p in posts if p["state"] != "CANCELLED" and p["platform"] == platform]
        if key in ("shorts", "video"):
            old = [p for p in old if p["aspect"] in shapes]
        return "đã có trong hàng đăng" if old else ""

    @staticmethod
    def _shown(
        content: dict[str, Any], kept: dict[str, Any] | None, auto: dict[str, Any]
    ) -> dict[str, Any]:
        """Bản bạn đã sửa thì giữ. Chưa có, hoặc còn là bản máy viết kiểu cũ, thì dùng bản mới."""
        item = {"hook": "", **content["body"]}
        stale = kept is None or kept["caption"] == old_caption(item)
        return {k: (auto if stale or kept is None else kept)[k] for k in ("title", "caption")}

    @staticmethod
    def _text(content: dict[str, Any], platform: str, channel: dict[str, Any]) -> dict[str, Any]:
        """Thông tin bài đăng tự viết từ nội dung của chính video này."""
        body = content["body"]
        item = {
            "title": content["title"], "hook": body.get("hook") or content["title"],
            "points": body.get("points") or [], "cta": body.get("cta") or "",
            "tags": body.get("tags") or [], "lesson": body.get("lesson"),
        }  # fmt: skip
        return variant(
            platform, item, body.get("aspects") or [TALL], str(body.get("youtube") or ""), channel
        )

    async def release(self, content_id: str, order: Release) -> dict[str, Any]:
        """Duyệt rồi xếp hàng đăng. Có một nơi không đăng được thì không nơi nào được đăng, và video
        trở lại trạng thái chờ xem."""
        scope.require("approve")
        content = await self._records.get(CONTENTS, content_id)
        if content["state"] not in _SEEN:
            now = STATE_NAMES.get(content["state"], content["state"])
            raise PublishRefused(f"Video này {now} nên chưa đăng được")
        pairs = self._pairs(order.targets)
        platforms = list(dict.fromkeys(p for p, _ in pairs))
        for platform in platforms:
            await self._write(content, platform, order.texts.get(platform))  # type: ignore[call-overload]
        fresh = content["state"] == "READY"
        if fresh:
            content = await self._manager.decide(content_id, "approve", order.checked)
        if pairs:
            try:
                await self._publisher.plan(
                    content_id, platforms, order.publish_at, order.options.model_dump(),
                    chosen=pairs,
                )  # fmt: skip
            except PublishRefused:
                if fresh:
                    await self._records.change(CONTENTS, content_id, state="READY")
                raise
            # Nơi bạn không chọn thì chế độ tự đăng cũng không được đăng thêm vào.
            latest = await self._records.get(CONTENTS, content_id)
            await self._records.change(CONTENTS, content_id, body={**latest["body"], "hold": _HELD})
        return await self.show(content_id)

    @staticmethod
    def _pairs(targets: list[Target]) -> list[tuple[str, str]]:
        found = []
        for target in targets:
            platform, shapes = PLACES[target.place]
            if target.aspect not in shapes:
                shape = "dọc" if target.aspect == TALL else "ngang"
                raise PublishRefused(f"{NAMES[platform]} không nhận bản {shape} ở mục này")
            found.append((platform, target.aspect))
        return list(dict.fromkeys(found))

    async def _write(self, content: dict[str, Any], platform: str, text: Text | None) -> None:
        most = LIMITS[platform]
        for what, value, limit in zip(
            ("Tiêu đề", "Chú thích"), (text.title, text.caption) if text else ("", ""), most,
            strict=True,
        ):  # fmt: skip
            if len(value) > limit:
                raise PublishRefused(f"{what} cho {NAMES[platform]} dài quá {limit} ký tự")
        words = {"title": text.title.strip(), "caption": text.caption.strip()} if text else {}
        kept = await self._records.find(
            VARIANTS, content_id=content["content_id"], platform=platform
        )
        if not kept:
            profile = await self._directory.profile()
            made = {**self._text(content, platform, profile), **words}
            await self._records.add(VARIANTS, content_id=content["content_id"], **made)
        elif words:
            await self._records.change(VARIANTS, kept[0]["variant_id"], **words)


def register_result_routes(app: FastAPI, results: Results) -> None:
    @app.get("/v1/contents/{content_id}/result")
    async def show(content_id: str) -> dict[str, Any]:
        return await results.show(content_id)

    @app.post("/v1/contents/{content_id}/release")
    async def release(content_id: str, body: Release) -> dict[str, Any]:
        order = body.model_copy(update={"publish_at": when_of(body.publish_at)})
        try:
            return await results.release(content_id, order)
        except ValueError as exc:  # gồm cả PublishRefused
            raise HTTPException(status_code=409, detail=str(exc)) from exc
