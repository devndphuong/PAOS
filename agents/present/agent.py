"""Present Agent — một nội dung đã duyệt thành video theo định dạng, bằng nhân vật, giọng, màu và
phong cách tranh của đúng kênh đó (ADR-0071)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from agents.strategist import ideas
from sdk.agent import (
    AgentContext,
    AgentError,
    AgentManifest,
    Artifact,
    ExecResult,
    Plan,
    ReviewResult,
    ValidationResult,
    load_agent_manifest,
)
from sdk.provider import ErrorCode

_MANIFEST_PATH = Path(__file__).parent / "manifest.yaml"
# (tên, mô hình vẽ, lời tả). Bộ vẽ nhanh không đọc lời phủ định: viết "no text" thì nó vẽ ra chữ.
STYLES = {
    "photo": ("Như ảnh chụp, vẽ đồ vật đúng nhất", "realistic",
              "professional photograph, {x}, natural light, sharp focus"),
    "anime": ("Hoạt hình Nhật, hợp phong cảnh", "dreamshaper",
              "anime background art, {x}, vibrant colors, clean lines"),
    "paint": ("Màu nước", "dreamshaper",
              "soft watercolor illustration, {x}, gentle colors, paper texture"),
}  # fmt: skip
_PLAIN = "cozy desk by a window with a notebook, warm light"
_STILLS = {".jpg", ".jpeg", ".png", ".webp"}
_SHAPES = {"9:16": "doc", "16:9": "ngang"}


class PresentAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        item, look = inputs.get("item") or {}, inputs.get("look") or {}
        lacking = [
            k for k in ("title", "hook", "points", "cta", "keys", "kinds") if not item.get(k)
        ]
        lacking += [k for k in ("palette", "voice") if not look.get(k)]
        if not inputs.get("aspects"):
            lacking.append("aspects")
        if lacking:
            return ValidationResult(ok=False, reason=f"Thiếu {', '.join(lacking)}")
        if not len(item["points"]) == len(item["keys"]) == len(item["kinds"]) == len(item["tags"]):
            return ValidationResult(ok=False, reason="Số ý, chữ lớn và cách bày cảnh không khớp")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._artifacts: list[Artifact] = []
        self._notes: list[str] = []
        return Plan(prompt=str(inputs["item"]["title"]), context=dict(inputs))

    async def execute(self, plan: Plan) -> ExecResult:
        item, look = plan.context["item"], plan.context["look"]
        scenes = script(item)
        await self._ctx.progress(5.0, "Đang thu giọng và vẽ tranh cho từng cảnh")
        voices, pictures = await asyncio.gather(
            self._read(scenes, look["voice"]),
            self._draw(scenes, item, look, plan.context.get("photos") or []),
        )
        await self._ctx.progress(35.0, "Đang dựng các cảnh")
        payload = {
            "scenes": [{k: v for k, v in s.items() if k != "say"} for s in scenes],
            "voices": voices, "pictures": pictures, "aspects": plan.context["aspects"],
            "look": {k: look.get(k) or "" for k in ("palette", "host", "music")}
            | {"seed": int(item.get("seed") or 1)},
        }  # fmt: skip
        video = (await self._ctx.call("video.present@1", payload))["video"]
        if video.get("videos"):
            await self._keep(video)
        elif video.get("placeholder_text"):  # bản giả lập của kiểm thử
            self._artifacts.append(
                await self._ctx.write_artifact("video", "video.txt", video["placeholder_text"])
            )
        else:
            raise AgentError(ErrorCode.PROVIDER_DOWN, "Chưa dựng được video", hint="Kiểm ffmpeg")
        return ExecResult(
            data={
                "title": item["title"],
                "duration_sec": video["duration_sec"],
                "qc": {v["aspect"]: v["qc"] for v in video.get("videos") or []},
                "notes": self._notes,
            }
        )

    async def _keep(self, video: dict[str, Any]) -> None:
        if video.get("srt_path"):
            await self._file("subtitle", "phu-de.srt", video["srt_path"], "application/x-subrip")
        for made in video["videos"]:
            shape = _SHAPES[made["aspect"]]
            await self._file("image", f"bia-{shape}.png", made["cover_path"], "image/png")
            for n, still in enumerate(made["stills"], 1):
                await self._file("image", f"bo-anh-{shape}-{n}.png", still, "image/png")
        for made in reversed(video["videos"]):  # khung chính ghi sau cùng nên đứng đầu danh sách
            await self._file(
                "video", f"video-{_SHAPES[made['aspect']]}.mp4", made["path"], "video/mp4"
            )

    async def _file(self, kind: str, name: str, path: str, mime: str) -> None:
        self._artifacts.append(
            await self._ctx.write_artifact_file(kind, name, Path(path), mime=mime)
        )

    async def _read(self, scenes: list[dict[str, Any]], voice: str) -> dict[str, dict[str, Any]]:
        lines = [{"id": s["id"], "lines": [{"text": s["say"], "pause": 0.05}]} for s in scenes]
        ask = {"voice": voice, "language": "vi", "scenes": lines}
        made = {s["id"]: s for s in (await self._ctx.call("audio.narrate@1", ask))["scenes"]}
        out = {}
        for scene in scenes:
            found = made.get(scene["id"]) or {}
            if not found.get("path"):
                raise AgentError(
                    ErrorCode.PROVIDER_DOWN, "Giọng đọc chưa sẵn sàng",
                    hint="Cài giọng đọc ở màn Cài đặt",
                )  # fmt: skip
            out[scene["id"]] = {
                "path": found["path"], "text": scene["say"], "cues": found.get("cues") or [],
            }  # fmt: skip
        return out

    async def _draw(
        self, scenes: list[dict[str, Any]], item: dict[str, Any], look: dict[str, Any],
        photos: list[str],
    ) -> dict[str, str]:  # fmt: skip
        """Ảnh của người dùng trước, còn lại vẽ. Không vẽ được thì vẫn ra video, và nói rõ."""
        places = [s["id"] for s in scenes if s["id"] != "cta"]
        given = [p for p in photos if Path(p).suffix.lower() in _STILLS]
        if given:
            return {place: given[n % len(given)] for n, place in enumerate(places)}
        _, brush, style = STYLES.get(str(look.get("art") or ""), STYLES["photo"])
        wanted, redo = item.get("pictures") or [], item.get("redo") or {}
        if not any(wanted):  # nội dung làm từ trước, hoặc lúc lập kế hoạch chưa tả được
            wanted = await self._describe(item)
        shots = [
            {
                "id": place,
                "prompt": style.format(x=(wanted[n] if n < len(wanted) else "") or _PLAIN)
                + ", empty scene, simple composition",
                "seed": 21 + int(redo.get(place) or 0), "width": 640, "height": 512,
            }
            for n, place in enumerate(places)
        ]  # fmt: skip
        try:
            out = await self._ctx.call(
                "image.illustrate@1", {"checkpoint": brush, "fast": True, "shots": shots}
            )
        except Exception as exc:
            self._notes.append(f"Dùng nền màu vì chưa vẽ được tranh: {exc}")
            return {}
        return {str(x["id"]): str(x["path"]) for x in out["images"] if x.get("path")}

    async def _describe(self, item: dict[str, Any]) -> list[str]:
        try:
            out = await self._ctx.call(
                "text.generate@1",
                {
                    "prompt": ideas.picture_prompt(item),
                    "json_schema": ideas.picture_schema(len(item["points"]) + 1),
                    "max_tokens": 220,
                    "temperature": 0.3,
                    "task_class": "campaign_ideas",
                },
            )
            return ideas.pictures(json.loads(out["text"])["pictures"])
        except Exception as exc:
            self._notes.append(f"Chưa tả được tranh riêng cho từng cảnh: {exc}")
            return []

    async def review(self, result: ExecResult) -> ReviewResult:
        return ReviewResult(passed=bool(self._artifacts), reason="" if self._artifacts else "EMPTY")

    async def publish(self, result: ExecResult) -> list[Artifact]:
        note = json.dumps(result.data, ensure_ascii=False, indent=1)
        self._artifacts.append(
            await self._ctx.write_artifact("report", "tu-cham.json", note, mime="application/json")
        )
        return self._artifacts

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL, "PresentAgent không hỗ trợ resume()",
            hint="Chạy lại: cảnh đã dựng được dùng lại",
        )  # fmt: skip


def _call(cta: str) -> str:
    """Chữ lớn của cảnh cuối, theo đúng điều câu kêu gọi đang mời."""
    text = cta.lower()
    for word, shown in (("bình luận", "Bình luận nhé!"), ("comment", "Bình luận nhé!"),
                        ("lưu", "Lưu lại nhé!"), ("chia sẻ", "Chia sẻ nhé!")):  # fmt: skip
        if word in text:
            return shown
    return "Theo dõi nhé!"


def script(item: dict[str, Any]) -> list[dict[str, Any]]:
    """Nội dung -> các cảnh: mở màn, từng ý, lời kêu gọi."""
    scenes = [
        {"id": "hook", "kind": "hook", "tag": "", "key": item.get("punch") or item["title"],
         "say": item["hook"]}
    ]  # fmt: skip
    rows = zip(item["kinds"], item["tags"], item["keys"], item["points"], strict=True)
    scenes += [
        {"id": f"p{n}", "kind": kind, "tag": tag, "key": key, "say": point}
        for n, (kind, tag, key, point) in enumerate(rows, 1)
    ]
    scenes.append(
        {"id": "cta", "kind": "cta", "tag": "", "key": _call(item["cta"]), "say": item["cta"]}
    )
    return scenes
