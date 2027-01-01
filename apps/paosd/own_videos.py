"""Đăng thẳng video có sẵn, không qua AI Manager (ADR-0075).

Nhận tệp, đo khung hình và độ dài, rồi giao cho `Publisher`: hàng chờ, chống trùng, đọc lại bài dùng
chung với video do PAOS dựng. Mỗi kênh một kho, kênh này không thấy tệp của kênh kia."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import re
import shutil
import subprocess
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Any

import aiosqlite

from apps.paosd import post_words
from apps.paosd.production import TALL, WIDE
from apps.paosd.publisher import NAMES, Publisher, PublishRefused
from apps.paosd.records import CAMPAIGNS, CONTENTS, PROJECTS, VARIANTS, Records
from apps.paosd.tenancy import Directory, brand_dir
from kernel import clock, ids, scope
from kernel.state.db import StateStore
from providers import jobs
from providers import media_common as mc

_FOLDER = "video-dang"
_MAX_BYTES, _SPARE = 4 * 1024**3, 2 * 1024**3
_AS_IS, _REWRAP = {".mp4"}, {".mov", ".m4v", ".mkv"}  # điện thoại hay cho ra .mov
_SHORTS_SECONDS, _REELS = 180.0, (3.0, 90.0)
_TITLE = {"youtube": 100, "facebook": 255, "tiktok": 2200}
_CAPTION = {"youtube": 5000, "facebook": 5000, "tiktok": 2200}
_KEY = re.compile(r"(?:own-[0-9a-f]{24}|art_[0-9A-Z]{26})")
TARGETS = ("shorts", "video", "facebook", "tiktok")


class VideoRefused(ValueError):
    pass


def probe(path: Path) -> dict[str, Any]:
    """Khung hình theo cách người xem THẤY: clip quay dọc hay ghi ngang kèm góc xoay."""
    tool = mc.find_tool("ffprobe")
    if tool is None:
        raise VideoRefused("Máy chưa có ffprobe nên không đo được video")
    ask = [tool, "-v", "error", "-select_streams", "v:0", "-of", "json", "-show_entries",
           "stream=width,height:stream_side_data=rotation:format=duration", str(path)]  # fmt: skip
    try:
        found = json.loads(jobs.execute(ask, timeout=60).stdout)
        stream = found["streams"][0]
        width, height = int(stream["width"]), int(stream["height"])
        seconds = float(found["format"]["duration"])
    except (ValueError, KeyError, IndexError, OSError, subprocess.SubprocessError) as exc:
        raise VideoRefused("Tệp này không phải video, hoặc đã hỏng") from exc
    turns = [abs(int(float(x.get("rotation") or 0))) for x in stream.get("side_data_list") or []]
    if any(t % 180 == 90 for t in turns):  # noqa: PLR2004
        width, height = height, width
    return {"width": width, "height": height, "seconds": round(seconds, 2)}


def places(info: dict[str, Any]) -> dict[str, str]:
    """Nơi nào nhận được video này. Rỗng là được; có chữ là lý do không được."""
    tall, seconds = info["height"] >= info["width"], info["seconds"]
    short = tall and seconds <= _SHORTS_SECONDS
    reel = "" if tall else "Facebook Reels chỉ nhận khung dọc"
    if tall and not _REELS[0] <= seconds <= _REELS[1]:
        reel = "Facebook Reels chỉ nhận video từ 3 đến 90 giây"
    return {
        "shorts": "" if short else "Shorts cần khung dọc, dài tối đa 3 phút",
        "video": "YouTube tự xếp video dọc dưới 3 phút vào Shorts" if short else "",
        "facebook": reel,
        "tiktok": "",
    }


class OwnVideos:
    def __init__(
        self, store: StateStore, records: Records, publisher: Publisher, root: Path,
        directory: Directory,
    ) -> None:  # fmt: skip
        self._store, self._records, self._publisher = store, records, publisher
        self._root, self._directory = root, directory

    @property
    def folder(self) -> Path:
        return brand_dir(self._root) / _FOLDER

    # --- nhận tệp --------------------------------------------------------------------------
    async def save(self, name: str, chunks: AsyncIterator[bytes]) -> dict[str, Any]:
        suffix = Path(name).suffix.lower()
        if suffix not in _AS_IS | _REWRAP:
            raise VideoRefused("Chỉ nhận video .mp4, .mov, .m4v hoặc .mkv")
        folder = self.folder
        folder.mkdir(parents=True, exist_ok=True)
        room = min(_MAX_BYTES, shutil.disk_usage(folder).free - _SPARE)
        raw, size = folder / f"{ids.new_id('up')}{suffix}", 0
        ready = raw.with_suffix(".ready.mp4")
        try:
            with raw.open("wb") as out:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > room:
                        raise VideoRefused("Video quá lớn, hoặc ổ đĩa sắp đầy (tối đa 4 GB)")
                    await asyncio.to_thread(out.write, chunk)
            return await asyncio.to_thread(self._keep, name, raw, ready)
        finally:
            for left in (raw, ready):
                left.unlink(missing_ok=True)

    def _keep(self, name: str, raw: Path, ready: Path) -> dict[str, Any]:
        source = raw
        if raw.suffix in _REWRAP:  # đổi vỏ tệp, không nén lại nên không giảm chất lượng
            tool = mc.find_tool("ffmpeg")
            cmd = [str(tool), "-y", "-v", "error", "-i", str(raw), "-map", "0:v:0", "-map", "0:a?",
                   "-c", "copy", "-movflags", "+faststart", str(ready)]  # fmt: skip
            if tool is None or mc.run(cmd, timeout=1800)[0] != 0:
                raise VideoRefused("Không đổi được video này sang MP4, hãy xuất lại dạng MP4")
            source = ready
        info = probe(source)
        with source.open("rb") as handle:
            key = "own-" + hashlib.file_digest(handle, "sha256").hexdigest()[:24]
        target = self.folder / f"{key}.mp4"  # cùng nội dung thì cùng tên, không lưu hai lần
        if not target.exists():
            source.replace(target)
        note = {"name": Path(name).name[:200], "at": clock.now().isoformat(), **info}
        target.with_suffix(".json").write_text(json.dumps(note, ensure_ascii=False), "utf-8")
        return self._describe(key, note)

    @staticmethod
    def _describe(key: str, note: dict[str, Any]) -> dict[str, Any]:
        return {"id": key, **note, "places": places(note)}

    async def all(self) -> list[dict[str, Any]]:
        """Video bạn tải lên, rồi tới video PAOS đã dựng cho kênh này. Mới nhất trước."""
        mine = []
        for path in self.folder.glob("own-*.json"):
            with contextlib.suppress(OSError, ValueError):
                if path.with_suffix(".mp4").is_file():
                    mine.append(self._describe(path.stem, json.loads(path.read_text("utf-8"))))

        async def _select(conn: aiosqlite.Connection) -> list[Any]:
            cursor = await conn.execute(
                "SELECT a.artifact_id, a.created_at, p.name, a.path, a.process_id, c.content_id "
                "FROM artifacts a JOIN processes p USING (process_id) "
                "LEFT JOIN contents c ON c.process_id = a.process_id WHERE a.brand_id = ? "
                "AND a.mime = 'video/mp4' ORDER BY a.created_at DESC LIMIT 60",
                (scope.brand_id(),),
            )
            return list(await cursor.fetchall())

        made = []
        for key, at, name, path, run, content in await self._store.read(_select):
            if self._real(path).is_file():
                wide = " (ngang)" if Path(path).stem.endswith("-ngang") else ""
                made.append(
                    {
                        "id": key,
                        "name": f"{name or 'Video'}{wide}",
                        "at": at,
                        "made": True,
                        "run": run,
                        "content_id": content,
                    }
                )
        return [*sorted(mine, key=lambda x: str(x["at"]), reverse=True), *made]

    def _real(self, path: str) -> Path:
        return Path(path) if Path(path).is_absolute() else self._root / path

    async def path_of(self, key: str) -> Path:
        """Chỉ nhận mã trong kho của kênh hoặc video của kênh, không nhận đường dẫn."""
        path: Path | None = None
        if _KEY.fullmatch(key) and key.startswith("own-"):
            path = self.folder / f"{key}.mp4"
        elif _KEY.fullmatch(key):

            async def _select(conn: aiosqlite.Connection) -> Any:
                cursor = await conn.execute(
                    "SELECT path FROM artifacts WHERE artifact_id = ? AND brand_id = ? "
                    "AND mime = 'video/mp4'",
                    (key, scope.brand_id()),
                )
                return await cursor.fetchone()

            row = await self._store.read(_select)
            path = self._real(row[0]) if row else None
        if path is None or not path.is_file():
            raise KeyError(key)
        return path

    async def describe(self, key: str) -> dict[str, Any]:
        path = await self.path_of(key)
        return {"id": key, **(info := await asyncio.to_thread(probe, path)), "places": places(info)}

    async def words(self, key: str) -> dict[str, Any]:
        """Thông tin bài đăng tự viết từ nội dung đã dùng để dựng video này. Video tải từ ngoài vào
        thì PAOS không biết bên trong nói gì, nên để bạn tự điền."""
        await self.path_of(key)

        async def _select(conn: aiosqlite.Connection) -> tuple[Any, list[str]]:
            cursor = await conn.execute(
                "SELECT p.name, j.spec_json FROM artifacts a JOIN processes p USING (process_id) "
                "JOIN jobs j USING (job_id) WHERE a.artifact_id = ? AND a.brand_id = ?",
                (key, scope.brand_id()),
            )
            order = await cursor.fetchone()
            cursor = await conn.execute(
                "SELECT t.value, COUNT(*) FROM contents c, json_each(c.body_json, '$.tags') t "
                "WHERE c.brand_id = ? GROUP BY t.value ORDER BY COUNT(*) DESC LIMIT 3",
                (scope.brand_id(),),
            )
            return order, [str(r[0]) for r in await cursor.fetchall()]

        order, usual = await self._store.read(_select)
        if order is None:
            return {"known": False}
        item = post_words.from_order(str(order[0] or ""), json.loads(order[1] or "{}"), usual)
        if not item["title"]:
            return {"known": False}
        channel = await self._directory.profile()
        made = {p: post_words.compose(p, item, channel) for p in post_words.NAMES}
        return {
            "known": True,
            "title": made["youtube"]["title"],
            "description": made["youtube"]["text"],
            "tags": made["youtube"]["tags"],
            "each": {
                p: {"title": made[p]["title"], "description": made[p]["text"]}
                for p in ("facebook", "tiktok")
            },
        }

    # --- đăng ------------------------------------------------------------------------------
    async def post(
        self, videos: list[str], targets: list[str], words: dict[str, Any],
        publish_at: datetime | None, options: dict[str, Any], tiktok: str = "",
    ) -> list[dict[str, Any]]:  # fmt: skip
        """Bấm nút này chính là lời đồng ý đăng. Kiểm hết rồi mới xếp hàng, không đăng một nửa.
        `tiktok`: khung muốn gửi cho TikTok khi có cả hai bản."""
        scope.require("approve")
        files, allowed = await self._sort(videos)
        for target in targets:
            if target not in allowed:
                raise PublishRefused(await self._why_not(videos, target))
        shapes = {"shorts", "video"} & set(targets)
        youtube = "both" if len(shapes) > 1 else next(iter(shapes), "")
        platforms = list(dict.fromkeys("youtube" if t in shapes else t for t in targets))
        texts = {p: self._words(p, words) for p in platforms}
        if tiktok and tiktok not in files:
            raise PublishRefused("Chưa chọn bản video đó cho TikTok")
        pairs = {
            "youtube": [a for t, a in (("shorts", TALL), ("video", WIDE)) if t in shapes],
            "facebook": [TALL],
            "tiktok": [tiktok or (TALL if TALL in files else WIDE)],
        }
        pairs = {p: pairs[p] for p in platforms}
        content = await self._content(words["title"], files, youtube, publish_at)
        for platform in platforms:
            shape = pairs[platform][-1]
            await self._records.add(
                VARIANTS, content_id=content, platform=platform, **texts[platform],
                aspect=shape,
            )  # fmt: skip
        try:
            chosen = [(p, a) for p, shapes in pairs.items() for a in shapes]
            return await self._publisher.plan(
                content, platforms, publish_at, options, chosen=chosen
            )
        except PublishRefused:
            await self._records.change(CONTENTS, content, state="CANCELLED")
            raise

    async def _sort(self, videos: list[str]) -> tuple[dict[str, Path], set[str]]:
        """Bản dọc, bản ngang, và những nơi đăng được. Video dọc dài thì YouTube coi là video
        thường, nên nó đứng vào chỗ của bản ngang."""
        files: dict[str, Path] = {}
        allowed: set[str] = set()
        for key in dict.fromkeys(videos):
            path, info = await self.path_of(key), await self.describe(key)
            shape = TALL if info["height"] >= info["width"] else WIDE
            if shape in files:
                raise PublishRefused("Hai video phải là một bản dọc và một bản ngang")
            files[shape] = path
            allowed |= {t for t in TARGETS if not info["places"][t]}
        if "video" in allowed and WIDE not in files:
            files[WIDE] = files[TALL]
        return files, allowed

    async def _why_not(self, videos: list[str], target: str) -> str:
        return str((await self.describe(videos[0]))["places"][target])

    @staticmethod
    def _words(platform: str, words: dict[str, Any]) -> dict[str, Any]:
        own = (words.get("each") or {}).get(platform) or {}
        title = str(own.get("title") or words["title"]).strip()
        text = str(own.get("description") or words.get("description") or "").strip()
        tags = [t for t in (re.sub(r"[\s#,]+", "", x) for x in words.get("tags") or []) if t]
        caption = "\n\n".join(x for x in (text, " ".join(f"#{t}" for t in tags)) if x)
        for what, value, limit in (
            ("Tiêu đề", title, _TITLE[platform]),
            ("Mô tả kèm hashtag", caption, _CAPTION[platform]),
        ):
            if len(value) > limit:
                raise PublishRefused(
                    f"{what} cho {NAMES[platform]} dài {len(value)} ký tự, tối đa {limit}"
                )
        return {"title": title, "caption": caption, "hashtags": tags}

    async def _content(
        self, title: str, files: dict[str, Path], youtube: str, when: datetime | None
    ) -> str:
        owner = scope.current().brand_id
        project = await self._records.ensure(
            PROJECTS, f"proj_own_{owner}", name="Video tôi tự đăng"
        )
        campaign = await self._records.ensure(
            CAMPAIGNS, f"camp_own_{owner}", project_id=project["project_id"],
            name="Video tôi tự đăng", platforms=list(NAMES), state="DONE",
        )  # fmt: skip
        kept = {k: str(p) for k, p in files.items()}
        made = await self._records.add(
            CONTENTS, campaign_id=campaign["campaign_id"], title=title.strip()[:200],
            body={"own": True, "files": kept, "aspects": list(kept), "youtube": youtube},
            state="APPROVED", planned_at=(when or clock.now()).isoformat(),
        )  # fmt: skip
        return str(made["content_id"])
