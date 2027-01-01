"""Nối tài khoản mạng xã hội bằng đăng nhập chính thức (ADR-0072).

PAOS không bao giờ thấy mật khẩu: bạn đăng nhập trên trang của nền tảng, nền tảng trả token về máy
này. Token nằm trong kho mật khẩu của Windows, theo đúng kênh; cơ sở dữ liệu chỉ giữ tên."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from apps.paosd.records import ACCOUNTS, RecordRefused, Records
from apps.paosd.vault import Vault
from kernel import clock, scope
from kernel.scope import Scope
from providers.social import facebook
from providers.social.base import SocialError, body, call

_PENDING_SEC, _EARLY_SEC = 900, 300
_GOOGLE = "https://oauth2.googleapis.com/token"
_TIKTOK = "https://open.tiktokapis.com/v2/oauth/token/"
_YT_SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload "
    "https://www.googleapis.com/auth/youtube.readonly "
    "https://www.googleapis.com/auth/yt-analytics.readonly"
)
_TT_SCOPES = "user.info.basic,video.upload,video.list"
PLATFORMS = ("youtube", "facebook", "tiktok")


class ConnectError(ValueError):
    """Lời cho người dùng đọc."""


@dataclass(frozen=True)
class _Pending:
    platform: str
    owner: Scope
    verifier: str
    back: str
    until: float


def app_ref(platform: str) -> str:
    return f"secret://owner/app/{platform}"


class SocialAuth:
    def __init__(
        self, records: Records, vault: Vault, http: Callable[[], httpx.AsyncClient]
    ) -> None:
        self._records, self._vault, self._http = records, vault, http
        self._pending: dict[str, _Pending] = {}
        self._refreshing = asyncio.Lock()  # TikTok đổi cả refresh token: hai lượt cùng lúc là mất

    # --- mã ứng dụng của chủ hệ thống ------------------------------------------------------
    async def save_app(self, platform: str, app_id: str, secret: str) -> None:
        scope.require("admin")
        value = json.dumps({"id": app_id.strip(), "secret": secret.strip()})
        await self._vault.put(app_ref(platform), value)

    async def has_app(self, platform: str) -> bool:
        return app_ref(platform) in await self._vault.refs("secret://owner/app/")

    async def _app(self, platform: str) -> dict[str, str]:
        if not await self.has_app(platform):
            raise ConnectError("Chưa nhập mã ứng dụng của nền tảng này")
        return dict(json.loads(await self._vault.get(app_ref(platform))))

    # --- đăng nhập -------------------------------------------------------------------------
    async def begin(self, platform: str, base: str) -> str:
        """Địa chỉ trang đăng nhập của nền tảng. `state` gắn với đúng kênh đang làm việc."""
        owner, app = scope.require("admin"), await self._app(platform)
        now = time.monotonic()
        self._pending = {k: p for k, p in self._pending.items() if p.until > now}
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        back = f"{base}/oauth/{platform}/callback/"
        self._pending[state] = _Pending(platform, owner, verifier, back, now + _PENDING_SEC)
        digest = hashlib.sha256(verifier.encode()).digest()
        common = {"response_type": "code", "redirect_uri": back, "state": state,
                  "code_challenge_method": "S256"}  # fmt: skip
        if platform == "youtube":
            challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            ask = {**common, "client_id": app["id"], "scope": _YT_SCOPES, "access_type": "offline",
                   "prompt": "consent select_account", "code_challenge": challenge}  # fmt: skip
            return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(ask)
        if platform == "tiktok":  # TikTok yêu cầu hex, không phải base64
            ask = {**common, "client_key": app["id"], "scope": _TT_SCOPES,
                   "code_challenge": digest.hex()}  # fmt: skip
            return "https://www.tiktok.com/v2/auth/authorize/?" + urlencode(ask)
        raise ConnectError("Nền tảng này nối bằng cách dán token của Trang")

    async def complete(self, platform: str, state: str, code: str) -> dict[str, Any]:
        found = self._pending.pop(state, None)
        if found is None or found.platform != platform or found.until < time.monotonic():
            raise ConnectError("Lượt đăng nhập này không hợp lệ hoặc đã quá 15 phút, hãy nối lại")
        with scope.use(found.owner):
            app = await self._app(platform)
            async with self._http() as http:
                order = {"grant_type": "authorization_code", "code": code,
                         "redirect_uri": found.back, "code_verifier": found.verifier}  # fmt: skip
                token = await self._exchange(http, platform, app, order)
                if platform == "youtube":
                    who, name = await self._channel(http, token["access_token"])
                else:
                    who, name = await self._creator(http, token["access_token"])
            return await self._keep(platform, who, name, token)

    async def _exchange(
        self, http: httpx.AsyncClient, platform: str, app: dict[str, str], order: dict[str, str]
    ) -> dict[str, Any]:
        mine = "client_id" if platform == "youtube" else "client_key"
        url = _GOOGLE if platform == "youtube" else _TIKTOK
        data = {mine: app["id"], "client_secret": app["secret"], **order}
        reply = await call(http, "POST", url, data=data)
        found = body(reply)
        if "access_token" not in found:
            why = found.get("error_description") or found.get("error") or reply.status_code
            kind = "later" if reply.status_code >= 500 else "auth"  # noqa: PLR2004
            raise SocialError(kind, f"Nền tảng không cấp token: {why}")
        return {
            "access_token": found["access_token"],
            "refresh_token": found.get("refresh_token") or "",
            "until": time.time() + float(found.get("expires_in") or 3600),
        }

    @staticmethod
    async def _channel(http: httpx.AsyncClient, token: str) -> tuple[str, str]:
        reply = await call(
            http, "GET", "https://www.googleapis.com/youtube/v3/channels",
            params={"part": "snippet", "mine": "true"},
            headers={"Authorization": f"Bearer {token}"},
        )  # fmt: skip
        items = body(reply).get("items") or []
        if not items:
            raise ConnectError("Tài khoản Google này chưa có kênh YouTube")
        return str(items[0]["id"]), str(items[0]["snippet"]["title"])

    @staticmethod
    async def _creator(http: httpx.AsyncClient, token: str) -> tuple[str, str]:
        reply = await call(
            http, "GET", "https://open.tiktokapis.com/v2/user/info/",
            params={"fields": "open_id,display_name"}, headers={"Authorization": f"Bearer {token}"},
        )  # fmt: skip
        user = (body(reply).get("data") or {}).get("user") or {}
        if not user.get("open_id"):
            raise ConnectError("TikTok không cho biết tài khoản nào vừa đăng nhập")
        return str(user["open_id"]), str(user.get("display_name") or "TikTok")

    # --- Trang Facebook --------------------------------------------------------------------
    async def facebook_pages(self, token: str) -> list[dict[str, str]]:
        """Trang mà token dán vào quản lý. Chỉ trả mã và tên, không trả token ra giao diện."""
        scope.require("admin")
        async with self._http() as http:
            token = await self._lasting(http, token)
            return [{"id": p["id"], "name": p["name"]} for p in await facebook.pages(http, token)]

    async def facebook_connect(self, token: str, page_id: str) -> dict[str, Any]:
        scope.require("admin")
        async with self._http() as http:
            token = await self._lasting(http, token)
            found = [p for p in await facebook.pages(http, token) if p["id"] == page_id]
        if not found:
            raise ConnectError("Token này không quản lý Trang đã chọn, hoặc thiếu quyền đăng bài")
        page = found[0]
        kept = {"access_token": page["access_token"], "refresh_token": "", "until": 0}
        return await self._keep("facebook", page["id"], page["name"], kept)

    async def _lasting(self, http: httpx.AsyncClient, token: str) -> str:
        if not await self.has_app("facebook"):
            return token  # token của Trang sẽ hết hạn theo token này
        app = await self._app("facebook")
        return await facebook.lasting(http, app["id"], app["secret"], token)

    # --- tài khoản -------------------------------------------------------------------------
    async def _keep(
        self, platform: str, who: str, name: str, token: dict[str, Any]
    ) -> dict[str, Any]:
        owner = scope.require("admin")
        current = [
            a
            for a in await self._records.find(ACCOUNTS, platform=platform)
            if a["state"] != "ARCHIVED"
        ]
        ref = f"secret://{owner.brand_id.lower()}/social/{platform}"
        for account in current:
            if account["external_id"] != who:
                await self._records.change(ACCOUNTS, account["account_id"], state="ARCHIVED")
        same = [a for a in current if a["external_id"] == who]
        values = {"handle": name, "secret_ref": ref, "state": "CONNECTED"}
        try:
            if same:
                kept = await self._records.change(ACCOUNTS, same[0]["account_id"], **values)
            else:
                kept = await self._records.add(
                    ACCOUNTS, platform=platform, external_id=who, capabilities={}, **values
                )
        except RecordRefused as exc:
            raise ConnectError(
                f"{name} đang nối với một kênh khác của bạn. Ngắt ở kênh đó trước, để không đăng "
                "nhầm nội dung giữa hai kênh"
            ) from exc
        await self._vault.put(ref, json.dumps(token))
        return kept

    async def check(self, account_id: str) -> str:
        """Gọi thật một lượt đọc để biết nối còn sống. Trả tên tài khoản nền tảng báo về."""
        account = await self._records.get(ACCOUNTS, account_id)
        token, platform = await self.token(account), account["platform"]
        async with self._http() as http:
            if platform == "youtube":
                who, name = await self._channel(http, token)
            elif platform == "tiktok":
                who, name = await self._creator(http, token)
            else:
                who, name = await facebook.page(http, token)
        if who != account["external_id"]:
            raise ConnectError("Token đang trỏ tới tài khoản khác, hãy nối lại")
        return name

    async def disconnect(self, account_id: str) -> None:
        scope.require("admin")
        account = await self._records.get(ACCOUNTS, account_id)
        await self._records.change(ACCOUNTS, account_id, state="ARCHIVED", secret_ref=None)
        if account["secret_ref"]:
            await self._vault.delete(account["secret_ref"])

    async def token(self, account: dict[str, Any]) -> str:
        """Token còn dùng được; sắp hết hạn thì xin mới. Hỏng hẳn thì đánh dấu phải nối lại."""
        if account["state"] != "CONNECTED":
            raise SocialError("auth", "Tài khoản cần được nối lại")
        async with self._refreshing:
            kept = json.loads(await self._vault.get(account["secret_ref"]))
            if not kept["until"] or kept["until"] > clock.now().timestamp() + _EARLY_SEC:
                return str(kept["access_token"])
            app = await self._app(account["platform"])
            order = {"grant_type": "refresh_token", "refresh_token": kept["refresh_token"]}
            try:
                async with self._http() as http:
                    fresh = await self._exchange(http, account["platform"], app, order)
            except SocialError as exc:
                if exc.kind == "auth":
                    await self.expire(account)
                raise
            fresh["refresh_token"] = fresh["refresh_token"] or kept["refresh_token"]
            await self._vault.put(account["secret_ref"], json.dumps(fresh))
            return str(fresh["access_token"])

    async def expire(self, account: dict[str, Any]) -> None:
        await self._records.change(ACCOUNTS, account["account_id"], state="EXPIRED")
