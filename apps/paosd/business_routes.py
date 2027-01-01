"""API tổ chức, thương hiệu, dự án, chiến dịch, nội dung (ADR-0067)."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any, Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

from agents.strategist import library
from apps.paosd import channels
from apps.paosd.media_store import MediaStore
from apps.paosd.records import CAMPAIGNS, CONTENTS, PROJECTS, VARIANTS, Records
from apps.paosd.tenancy import Directory
from kernel import scope
from kernel.process.manager import ProcessManager
from kernel.scope import Scope
from kernel.state.db import StateStore

Text = Annotated[str, Field(max_length=4000)]
Name = Field(min_length=1, max_length=120)
Day = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewOrg(_Body):
    name: str = Name
    kind: Literal["own", "client"] = "client"
    note: str = Field(default="", max_length=1000)


class OrgChange(_Body):
    name: str = Field(default="", max_length=120)
    note: str | None = Field(default=None, max_length=1000)
    state: Literal["ACTIVE", "ARCHIVED"] | None = None


class NewBrand(_Body):
    name: str = Name
    profile: dict[str, Text | list[Text]] = Field(default_factory=dict)


class BrandChange(_Body):
    name: str = Field(default="", max_length=120)
    profile: dict[str, Text | list[Text]] | None = None
    cloud_ai: bool | None = None
    state: Literal["ACTIVE", "ARCHIVED"] | None = None


class NewProject(_Body):
    name: str = Name
    goal: str = Field(default="", max_length=2000)


class NewCampaign(_Body):
    project_id: str
    name: str = Name
    goal: str = Field(default="", max_length=2000)
    platforms: list[Literal["facebook", "youtube", "tiktok"]] = Field(default_factory=list)
    starts_on: str | None = Day
    ends_on: str | None = Day


class ContentChange(_Body):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    brief: str | None = Field(default=None, max_length=4000)
    planned_at: str | None = Field(default=None, max_length=40)


def _given(body: BaseModel) -> dict[str, Any]:
    return {k: v for k, v in body.model_dump().items() if v not in (None, "")}


def register_business_routes(
    app: FastAPI,
    directory: Directory,
    records: Records,
    processes: ProcessManager,
    store: StateStore,
    media: MediaStore,
) -> None:
    @app.get("/v1/directory")
    async def tree() -> dict[str, Any]:
        return {
            "current": scope.brand_id(),
            "profile_fields": {k: asdict(f) for k, f in channels.profile_fields().items()},
            "organizations": await directory.tree(),
        }

    @app.get("/v1/channels")
    async def owned() -> list[dict[str, Any]]:
        found = await channels.overview(store, await directory.tree())
        for channel in found:
            with scope.use(Scope(channel["org_id"], channel["brand_id"])):
                channel["assets"] = len(media.list())
        return found

    @app.get("/v1/formats")
    async def formats() -> dict[str, Any]:
        hidden = ("words", "write")
        return {
            "formats": [
                {k: v for k, v in f.items() if k not in hidden} for f in library.formats().values()
            ],
            "engines": library.engines(),
        }

    @app.post("/v1/organizations")
    async def add_org(body: NewOrg) -> dict[str, str]:
        return {"org_id": await directory.add_org(body.name, body.kind, body.note)}

    @app.patch("/v1/organizations/{org_id}")
    async def change_org(org_id: str, body: OrgChange) -> dict[str, str]:
        await directory.change("organizations", org_id, _given(body))
        return {"org_id": org_id}

    @app.post("/v1/organizations/{org_id}/brands")
    async def add_brand(org_id: str, body: NewBrand) -> dict[str, str]:
        return {"brand_id": await directory.add_brand(org_id, body.name, body.profile)}

    @app.patch("/v1/brands/{brand_id}")
    async def change_brand(brand_id: str, body: BrandChange) -> dict[str, str]:
        await directory.change("brands", brand_id, _given(body))
        return {"brand_id": brand_id}

    @app.get("/v1/projects")
    async def projects() -> list[dict[str, Any]]:
        return await records.find(PROJECTS)

    @app.post("/v1/projects")
    async def add_project(body: NewProject) -> dict[str, Any]:
        return await records.add(PROJECTS, **body.model_dump())

    @app.get("/v1/campaigns")
    async def campaigns() -> list[dict[str, Any]]:
        return await records.find(CAMPAIGNS)

    @app.post("/v1/campaigns")
    async def add_campaign(body: NewCampaign) -> dict[str, Any]:
        return await records.add(CAMPAIGNS, **body.model_dump())

    @app.get("/v1/contents")
    async def contents(campaign_id: str | None = None) -> list[dict[str, Any]]:
        where = {"campaign_id": campaign_id} if campaign_id else {}
        found = await records.find(CONTENTS, **where)
        variants = await records.find(VARIANTS, limit=5000)
        pids = {p.process_id: p.pid for p in await processes.list()}
        for content in found:
            content["pid"] = pids.get(content["process_id"])
            content["variants"] = [v for v in variants if v["content_id"] == content["content_id"]]
        return found

    @app.patch("/v1/contents/{content_id}")
    async def change_content(content_id: str, body: ContentChange) -> dict[str, Any]:
        return await records.change(CONTENTS, content_id, **_given(body))
