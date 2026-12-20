"""Story Read Agent — đọc truyện nguyên văn thành video (ADR-0050).

`study`: đọc cả truyện, lập hồ sơ nhân vật và bối cảnh, chia cảnh. `illustrate`: vẽ các cảnh chưa
có tranh. `render`: đọc bằng giọng đã chọn rồi dựng video. Chữ của truyện không bị sửa hay cắt."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agents.storyread import director, split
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
_MODES = ("study", "illustrate", "render")
_DRAW_PER_CALL = 4
_READ_PER_CALL = 6
_LANDSCAPE, _PORTRAIT = (896, 512), (512, 896)
_PAUSE, _PARAGRAPH_PAUSE = 0.3, 0.75
_MIN_CHARS = 100


class StoryReadAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        ask = inputs.get("story")
        if not isinstance(ask, dict) or ask.get("mode") not in _MODES:
            return ValidationResult(ok=False, reason="Thiếu yêu cầu đọc truyện")
        if not isinstance(ask.get("project"), dict):
            return ValidationResult(ok=False, reason="Thiếu dự án")
        if ask["mode"] != "study" and not ask["project"].get("scenes"):
            return ValidationResult(ok=False, reason="Chưa chia cảnh")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._mode: str = inputs["story"]["mode"]
        self._story: dict[str, Any] = inputs["story"]["project"]
        self._files: dict[str, str] = inputs.get("files") or {}
        self._artifacts: list[Artifact] = []
        return Plan(prompt=self._mode)

    async def execute(self, plan: Plan) -> ExecResult:
        run = {"study": self._study, "illustrate": self._illustrate, "render": self._render}
        return ExecResult(data=await run[self._mode]())

    async def review(self, result: ExecResult) -> ReviewResult:
        return ReviewResult(passed=bool(result.data), reason="" if result.data else "EMPTY_RESULT")

    async def publish(self, result: ExecResult) -> list[Artifact]:
        return self._artifacts

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL, "StoryReadAgent không hỗ trợ resume()", hint="Chạy lại bước này"
        )

    # --- hiểu truyện ------------------------------------------------------------------------
    async def _ask(
        self, prompt: str, schema: dict[str, Any], tokens: int, system: str = director.SYSTEM
    ) -> dict[str, Any]:
        out = await self._ctx.call(
            "text.generate@1",
            {
                "prompt": prompt,
                "system": system,
                "max_tokens": tokens,
                "temperature": 0.3,
                "json_schema": schema,
                "task_class": "script_writing_vi",
            },
        )
        try:
            data = json.loads(out["text"])
        except (ValueError, KeyError):
            return {}  # một lượt hỏng không được làm hỏng cả tập: phần đó để người dùng bổ sung
        return data if isinstance(data, dict) else {}

    async def _study(self) -> dict[str, Any]:
        story = self._story
        text = str(story.get("text") or "")
        if len(text.strip()) < _MIN_CHARS:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                "Chưa có nội dung truyện",
                hint="Dán toàn văn tập truyện vào ô nội dung",
            )
        found = []
        pieces = director.chunks(text)
        for i, piece in enumerate(pieces):
            await self._ctx.progress(
                2.0 + 45.0 * i / len(pieces), f"Đang đọc hiểu truyện {i + 1}/{len(pieces)}"
            )
            found.append(
                await self._ask(director.bible_prompt(story, piece), director.BIBLE_SCHEMA, 700)
            )
        bible = director.merge_bible(story.get("bible") or {}, found)
        density = str((story.get("settings") or {}).get("density") or "vua")
        groups = ["".join(g).strip() for g in split.passages(text, density)]
        visuals: list[str] = []
        size = director.PROMPTS_PER_CALL
        for start in range(0, len(groups), size):
            batch = groups[start : start + size]
            await self._ctx.progress(
                50.0 + 45.0 * start / len(groups), f"Đang nghĩ tranh {start + 1}/{len(groups)}"
            )
            got = await self._ask(
                director.shots_prompt(bible, batch),
                director.shots_schema(len(batch)),
                90 * len(batch) + 100,
                director.SHOTS_SYSTEM,
            )
            lines = [str(s.get("visual_en") or "") for s in got.get("shots") or []]
            visuals += [*lines, *[""] * len(batch)][: len(batch)]
        seed = 100 + sum(ord(c) for c in str(story.get("series") or "")) % 9000
        result = {"bible": bible, "scenes": director.scenes(text, density, visuals, seed)}
        self._artifacts.append(
            await self._ctx.write_artifact(
                "plan",
                "ke-hoach.json",
                json.dumps(result, ensure_ascii=False, indent=1),
                mime="application/json",
            )
        )
        return result

    # --- tranh -----------------------------------------------------------------------------
    async def _illustrate(self) -> dict[str, Any]:
        settings = self._story.get("settings") or {}
        bible = self._story.get("bible") or {}
        width, height = _PORTRAIT if settings.get("aspect") == "9:16" else _LANDSCAPE
        style = str(settings.get("style") or "donghua3d")
        wanted = [s for s in self._story["scenes"] if not s.get("image")]
        drawn = 0
        for start in range(0, len(wanted), _DRAW_PER_CALL):
            batch = wanted[start : start + _DRAW_PER_CALL]
            await self._ctx.progress(
                3.0 + 94.0 * start / len(wanted),
                f"Đang vẽ tranh {start + 1}-{start + len(batch)}/{len(wanted)}",
            )
            out = await self._ctx.call(
                "image.illustrate@1",
                {
                    "checkpoint": "dreamshaper",
                    "shots": [
                        {
                            "id": s["id"],
                            "prompt": director.prompt_for(s, bible, style),
                            "seed": int(s.get("seed") or 1),
                            "width": width,
                            "height": height,
                        }
                        for s in batch
                    ],
                },
            )
            for image in out["images"]:  # lưu ngay: lượt sau lỗi thì tranh này vẫn còn
                if image.get("path"):
                    self._artifacts.append(
                        await self._ctx.write_artifact_file(
                            "image", f"{image['id']}.png", Path(image["path"]), mime="image/png"
                        )
                    )
                    drawn += 1
        return {"drawn": drawn, "asked": len(wanted)}

    # --- đọc và dựng -----------------------------------------------------------------------
    def _spoken(self) -> list[dict[str, Any]]:
        """Cảnh cần đọc: câu giới thiệu (nếu bật) rồi nguyên văn từng đoạn."""
        settings = self._story.get("settings") or {}
        out = []
        if settings.get("intro", True):
            line = director.intro_line(self._story)
            out.append({"id": "mo0", "lines": [{"text": line, "pause": 1.0}]})
        for scene in self._story["scenes"]:
            lines = [
                {
                    "text": line["text"],
                    "pause": _PARAGRAPH_PAUSE if line.get("break") else _PAUSE,
                }
                for line in scene.get("lines") or []
                if line.get("text")
            ]
            out.append({"id": scene["id"], "lines": lines})
        return [s for s in out if s["lines"]]

    async def _render(self) -> dict[str, Any]:
        story = self._story
        settings = story.get("settings") or {}
        spoken = self._spoken()
        voices: dict[str, dict[str, Any]] = {}
        for start in range(0, len(spoken), _READ_PER_CALL):
            await self._ctx.progress(
                2.0 + 55.0 * start / len(spoken), f"Đang đọc đoạn {start + 1}/{len(spoken)}"
            )
            out = await self._ctx.call(
                "audio.narrate@1",
                {
                    "voice": str(settings.get("voice") or ""),
                    "temperature": float(settings.get("expression") or 0.8),
                    "scenes": spoken[start : start + _READ_PER_CALL],
                },
            )
            for item in out["scenes"]:
                if not item.get("path"):
                    raise AgentError(
                        ErrorCode.PROVIDER_DOWN,
                        "Giọng đọc chưa sẵn sàng",
                        hint="Chạy `python -m providers.local_voice.install`",
                    )
                voices[item["id"]] = item
        scenes = story["scenes"]
        board_scenes: list[dict[str, Any]] = []
        for item in spoken:
            source = next((s for s in scenes if s["id"] == item["id"]), None)
            text = " ".join(line["text"] for line in item["lines"])
            scene: dict[str, Any] = {
                "id": item["id"],
                "media": (source or scenes[0]).get("image") or "",
                "voice": text,
                "cues": voices[item["id"]].get("cues") or [],
                "motion": director.MOTIONS[len(board_scenes) % len(director.MOTIONS)],
                "effects": director.effects(text),
                "transition": "fade",
            }
            if not board_scenes:  # cảnh đầu mang tên truyện và số tập
                scene["title"] = str(story.get("series") or "")[:60]
                if story.get("volume"):
                    name = str(story.get("volume_title") or "")[:40]
                    scene["label"] = f"Tập {story['volume']}" + (f": {name}" if name else "")
            board_scenes.append(scene)
        board = {
            "template": "rv-fantasy",
            "aspect": settings.get("aspect") or "16:9",
            "brand": settings.get("brand") or "",
            "subtitles": bool(settings.get("subtitles", True)),
            "music": settings.get("music") or "none",
            "sfx": False,
            "seed": 3,
            "scenes": board_scenes,
        }
        await self._ctx.progress(60.0, f"Đang dựng {len(board_scenes)} cảnh")
        out = await self._ctx.call(
            "video.compose@1",
            {
                "storyboard": board,
                "files": self._files,
                "voices": {
                    k: {"path": v["path"], "duration_sec": v["duration_sec"]}
                    for k, v in voices.items()
                },
            },
        )
        video = out["video"]
        if not video.get("path"):
            raise AgentError(ErrorCode.PROVIDER_DOWN, "Chưa dựng được video", hint="Kiểm ffmpeg")
        name = f"tap-{int(story.get('volume') or 1):02d}"
        if video.get("srt_path"):
            self._artifacts.append(
                await self._ctx.write_artifact_file(
                    "subtitle", f"{name}.srt", Path(video["srt_path"]), mime="application/x-subrip"
                )
            )
        self._artifacts.append(
            await self._ctx.write_artifact_file(
                "video", f"{name}.mp4", Path(video["path"]), mime="video/mp4"
            )
        )
        return {"duration_sec": video["duration_sec"]}
