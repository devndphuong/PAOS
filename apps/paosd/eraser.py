"""Xóa hẳn dữ liệu người dùng đã tạo, cả trong ứng dụng lẫn trên ổ đĩa (ADR-0076).

Một ngoại lệ duy nhất, theo lời chủ sở hữu: thứ đã gắn với mạng xã hội. Tài khoản đang nối, bài đã
lên, bài đang trên đường lên, cùng nội dung và video của chúng thì từ chối xóa và nói rõ vì sao."""

from __future__ import annotations

import asyncio
import contextlib
import shutil
from pathlib import Path
from typing import Any

import aiosqlite

from apps.paosd.ai_manager import MARKER, AiManager
from apps.paosd.own_videos import OwnVideos
from apps.paosd.process_admin import ProcessAdmin, ProcessBusy
from apps.paosd.publisher import place
from apps.paosd.records import (
    ACCOUNTS,
    CAMPAIGNS,
    CONTENTS,
    MESSAGES,
    PUBLICATIONS,
    Records,
)
from apps.paosd.runner import Runner
from apps.paosd.tenancy import Directory, brand_dir
from apps.paosd.vault import Vault
from kernel import scope
from kernel.process.manager import ProcessManager
from kernel.state.db import StateStore
from providers import clips

_LOOSE = ("CANCELLED", "FAILED")  # chưa từng lên nền tảng nào
_ENDED = {"SUCCEEDED", "FAILED", "FAILED_FINAL", "CANCELLED", "COMPENSATED"}
_WAIT_SEC = 15


class Linked(RuntimeError):
    """Đã gắn với mạng xã hội nên không xóa."""


class Eraser:
    def __init__(
        self, *, store: StateStore, records: Records, processes: ProcessManager, runner: Runner,
        admin: ProcessAdmin, manager: AiManager, own: OwnVideos, directory: Directory,
        vault: Vault, root: Path,
    ) -> None:  # fmt: skip
        self._store, self._records, self._processes = store, records, processes
        self._runner, self._admin, self._manager = runner, admin, manager
        self._own, self._directory, self._vault = own, directory, vault
        self._root = root

    # --- cái gì đã gắn với mạng xã hội -----------------------------------------------------
    async def _require_loose(self, content: dict[str, Any]) -> None:
        for post in await self._records.find(PUBLICATIONS, content_id=content["content_id"]):
            if post["state"] == "WAITING":
                raise Linked(
                    f"“{content['title']}” đang chờ đăng lên {place(post)}. Hủy bài đó ở màn "
                    "Tài khoản và hàng đăng rồi xóa"
                )
            if post["state"] not in _LOOSE:
                raise Linked(f"“{content['title']}” đã gắn với {place(post)} nên được giữ lại")

    async def _owners(self, process_id: str = "", path: Path | None = None) -> list[dict[str, Any]]:
        """Nội dung đang dùng video của việc này, hoặc dùng đúng tệp này."""
        return [
            c
            for c in await self._records.find(CONTENTS, limit=5000)
            if (process_id and c["process_id"] == process_id)
            or (path and str(path) in (c["body"].get("files") or {}).values())
        ]

    # --- việc và tệp -----------------------------------------------------------------------
    async def _stop(self, process_id: str) -> None:
        """Dừng việc và đợi nó buông tệp ra; Windows không xóa được tệp đang mở."""
        process = await self._processes.get(process_id)
        if process is None:
            return
        if process.state.value not in _ENDED:
            await self._runner.cancel(process_id, reason="erased")
        for _ in range(_WAIT_SEC * 5):
            if not self._runner.is_active(process_id):
                return
            await asyncio.sleep(0.2)
        raise ProcessBusy("Việc này chưa dừng hẳn, đợi vài giây rồi xóa lại")

    async def _erase_process(self, process_id: str) -> None:
        process = await self._processes.get(process_id)
        if process is None:
            return
        await self._stop(process_id)
        await self._admin.delete(process.pid)
        await self._rows(("notifications.target", process_id))

    async def _runs(self, content: dict[str, Any]) -> list[str]:
        """Mọi lần dựng của một nội dung, kể cả các lần hỏng."""

        async def _select(conn: aiosqlite.Connection) -> list[str]:
            cursor = await conn.execute(
                "SELECT p.process_id FROM processes p JOIN jobs j USING (job_id) "
                "WHERE p.brand_id = ? "
                "AND (json_extract(j.spec_json, ?) LIKE ? OR p.process_id = ?)",
                (
                    scope.brand_id(), f"$.{MARKER}", f"{content['content_id']}|%",
                    content["process_id"] or "",
                ),
            )  # fmt: skip
            return [str(r[0]) for r in await cursor.fetchall()]

        return await self._store.read(_select)

    async def _rows(self, *orders: tuple[str, str]) -> None:
        """Xóa các dòng trong một lượt: hoặc hết, hoặc không dòng nào."""
        owner = scope.require("write")

        async def _run(conn: aiosqlite.Connection) -> None:
            for where, key in orders:
                table, column = where.split(".")
                await conn.execute(
                    f"DELETE FROM {table} WHERE {column} = ? AND brand_id = ?",  # noqa: S608 — tên cố định trong tệp này
                    (key, owner.brand_id),
                )
                await conn.execute(  # thông báo nói về thứ vừa xóa thì đi theo
                    "DELETE FROM notifications WHERE target = ? AND brand_id = ?",
                    (key, owner.brand_id),
                )

        await self._store.write(_run)

    async def _sweep(self) -> None:
        """Đoạn hình lưu tạm để dựng lại cho nhanh cũng là dữ liệu của video vừa xóa."""
        if not self._runner.busy:
            await asyncio.to_thread(_clear, clips.folder())

    # --- nội dung, chiến dịch, lượt giao việc ----------------------------------------------
    async def content(self, content_id: str) -> dict[str, Any]:
        scope.require("write")
        async with self._manager.editing():
            content = await self._records.get(CONTENTS, content_id)
            await self._require_loose(content)
            await self._content(content)
        await self._sweep()
        return {"deleted": 1, "kept": []}

    async def _content(self, content: dict[str, Any]) -> None:
        key = content["content_id"]
        for process_id in await self._runs(content):
            await self._erase_process(process_id)
        await self._rows(
            ("publications.content_id", key), ("content_variants.content_id", key),
            ("contents.content_id", key),
        )  # fmt: skip

    async def campaign(self, campaign_id: str) -> dict[str, Any]:
        """Xóa mọi video xóa được. Còn video đã lên mạng xã hội thì giữ chiến dịch để chứa chúng."""
        scope.require("write")
        async with self._manager.editing():
            found = await self._campaign(campaign_id)
        await self._sweep()
        return found

    async def _campaign(self, campaign_id: str) -> dict[str, Any]:
        await self._records.get(CAMPAIGNS, campaign_id)
        kept, gone = [], 0
        for content in await self._records.find(CONTENTS, campaign_id=campaign_id, limit=5000):
            try:
                await self._require_loose(content)
            except Linked as exc:
                kept.append(str(exc))
                continue
            await self._content(content)
            gone += 1
        if kept:
            await self._records.change(CAMPAIGNS, campaign_id, state="DONE")
        else:
            await self._rows(("campaigns.campaign_id", campaign_id))
        return {"deleted": gone, "kept": kept}

    async def message(self, message_id: str) -> dict[str, Any]:
        """Một lượt giao việc: kế hoạch, chiến dịch sinh ra từ nó và các video chưa đăng."""
        scope.require("write")
        async with self._manager.editing():
            message = await self._records.get(MESSAGES, message_id)
            found: dict[str, Any] = {"deleted": 0, "kept": []}
            process_id = message["process_id"]
            if process_id:
                await self._stop(process_id)
                campaign_id = f"camp_{process_id.removeprefix('proc_')}"
                if await self._records.find(CAMPAIGNS, campaign_id=campaign_id):
                    found = await self._campaign(campaign_id)
                await self._erase_process(process_id)
            await self._rows(("manager_messages.message_id", message_id))
        await self._sweep()
        return found

    async def publication(self, publication_id: str) -> dict[str, Any]:
        post = await self._records.get(PUBLICATIONS, publication_id)
        if post["state"] not in _LOOSE:
            raise Linked(f"Bài này đã gắn với {place(post)} nên được giữ lại")
        await self._rows(("publications.publication_id", publication_id))
        return {"deleted": 1, "kept": []}

    # --- việc, sản phẩm, video tải lên -----------------------------------------------------
    async def process(self, pid: int) -> dict[str, Any]:
        """Việc của một nội dung thì xóa cả nội dung: giữ lại một nội dung mất video là vô nghĩa."""
        process_id = await self._admin.id_of(pid)
        owners = await self._owners(process_id)
        for content in owners:
            await self._require_loose(content)
        for path in await self._admin.videos_of(pid):
            for content in await self._owners(path=path):
                await self._require_loose(content)
        if owners:
            return await self.content(owners[0]["content_id"])
        await self._erase_process(process_id)
        await self._sweep()
        return {"deleted": 1, "kept": []}

    async def artifact(self, artifact_id: str) -> dict[str, Any]:
        process_id, path, mime = await self._admin.artifact_of(artifact_id)
        owners = await self._owners(process_id) if mime.startswith("video/") else []
        for content in [*owners, *await self._owners(path=path)]:
            await self._require_loose(content)
        await self._admin.delete_artifact(artifact_id)
        for content in owners:
            if content["state"] in ("READY", "APPROVED"):
                await self._records.change(
                    CONTENTS, content["content_id"], state="NEEDS_ATTENTION",
                    error="Bạn đã xóa tệp video, bấm Dựng lại nếu cần",
                )  # fmt: skip
        return {"deleted": 1, "kept": []}

    async def own_video(self, video_id: str) -> dict[str, Any]:
        path = await self._own.path_of(video_id)
        if not video_id.startswith("own-"):
            return await self.artifact(video_id)
        users = await self._owners(path=path)
        for content in users:
            await self._require_loose(content)
        for content in users:
            await self._content(content)
        for file in (path, path.with_suffix(".json")):
            try:
                file.unlink(missing_ok=True)
            except OSError as exc:
                raise ProcessBusy("Video đang mở ở đâu đó, đóng lại rồi xóa") from exc
        return {"deleted": 1, "kept": []}

    async def project_runs(self, project_id: str) -> list[str]:
        """Xóa video, ảnh, tiếng mà một dự án truyện, review hoặc hoạt hình đã dựng ra. Trả lý do
        của từng video phải giữ vì đã gắn với mạng xã hội."""

        async def _select(conn: aiosqlite.Connection) -> list[tuple[int, str]]:
            cursor = await conn.execute(
                "SELECT p.pid, p.state FROM processes p JOIN jobs j USING (job_id) "
                "WHERE p.brand_id = ? AND j.spec_json LIKE ?",
                (scope.brand_id(), f'%"{project_id}"%'),
            )
            return [(int(r[0]), str(r[1])) for r in await cursor.fetchall()]

        found = await self._store.read(_select)
        if any(state not in _ENDED for _pid, state in found):
            raise ProcessBusy("Dự án này đang có việc chạy. Dừng việc đó rồi xóa")
        kept = []
        for pid, _state in found:
            try:
                await self.process(pid)
            except Linked as exc:
                kept.append(str(exc))
        return kept

    async def knowledge(self, node_id: str) -> dict[str, Any]:
        """Một điều PAOS đã ghi nhớ trong mạng tri thức, cùng các mối nối của nó."""
        owner = scope.require("write")

        async def _run(conn: aiosqlite.Connection) -> int:
            mine = "(SELECT node_id FROM kg_nodes WHERE node_id = ? AND brand_id = ?)"
            keys = (node_id, owner.brand_id)
            await conn.execute(
                f"DELETE FROM kg_edges WHERE src IN {mine} OR dst IN {mine}",  # noqa: S608 — chuỗi cố định
                keys * 2,
            )
            gone = await conn.execute(
                "DELETE FROM kg_nodes WHERE node_id = ? AND brand_id = ?", keys
            )
            return gone.rowcount

        if not await self._store.write(_run):
            raise KeyError(node_id)
        return {"deleted": 1, "kept": []}

    # --- kênh, khách hàng ------------------------------------------------------------------
    async def brand(self, brand_id: str, name: str) -> dict[str, Any]:
        """Xóa cả kênh. Người dùng phải gõ đúng tên, vì không lấy lại được gì."""
        scope.require("admin")
        found = next(
            (b for o in await self._directory.tree() for b in o["brands"]
             if b["brand_id"] == brand_id), None,
        )  # fmt: skip
        if found is None:
            raise KeyError(brand_id)
        if name.strip() != found["name"]:
            raise Linked("Tên gõ vào chưa khớp nên chưa xóa gì")
        if brand_id == scope.DEFAULT_BRAND:
            raise Linked("Kênh mặc định không xóa được. Bạn vẫn xóa được từng nội dung bên trong")
        with scope.use(await self._directory.scope_of(brand_id)):
            for account in await self._records.find(ACCOUNTS):
                if account["state"] != "ARCHIVED":
                    raise Linked(
                        f"Kênh “{found['name']}” đang nối với {account['handle']}. Ngắt tài khoản "
                        "ở màn Tài khoản và hàng đăng trước"
                    )
            for post in await self._records.find(PUBLICATIONS, limit=5000):
                if post["state"] not in _LOOSE:
                    raise Linked(f"Kênh “{found['name']}” đã có bài trên {place(post)}")
            async with self._manager.editing():
                runs = [p for p in await self._processes.list() if await self._belongs(p, brand_id)]
                for process in runs:
                    await self._erase_process(process.process_id)
                folder = brand_dir(self._root)
                secrets = await self._vault.refs(f"secret://{brand_id.lower()}/")
                await self._directory.remove(brand_id)
        for ref in secrets:
            await self._vault.delete(ref)
        if folder.parent.name == "brands":  # chốt chặn: không bao giờ là thư mục gốc
            await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)
        await self._sweep()
        return {"deleted": len(runs), "kept": []}

    async def _belongs(self, process: Any, brand_id: str) -> bool:
        owner = await self._directory.scope_of_process(process.process_id)
        return owner is not None and owner.brand_id == brand_id

    async def organization(self, org_id: str, name: str) -> dict[str, Any]:
        tree = await self._directory.tree()
        found = next((o for o in tree if o["org_id"] == org_id and o["kind"] == "client"), None)
        if found is None:
            raise KeyError(org_id)
        if name.strip() != found["name"]:
            raise Linked("Tên gõ vào chưa khớp nên chưa xóa gì")
        for brand in found["brands"]:
            await self.brand(brand["brand_id"], brand["name"])
        await self._directory.remove_org(org_id)
        return {"deleted": len(found["brands"]), "kept": []}


def _clear(folder: Path) -> None:
    for path in folder.iterdir():
        with contextlib.suppress(OSError):
            path.unlink()
