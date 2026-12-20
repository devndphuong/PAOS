"""Book Review Agent — tư liệu sách/truyện -> phân tích, lời, phân cảnh, tranh, video (ADR-0049).

Ba chế độ, mỗi chế độ một việc riêng để người dùng duyệt giữa chừng và chạy lại phần hỏng:
`plan` (đọc + phân tích + viết + chia cảnh), `illustrate` (vẽ các cảnh chưa có tranh),
`render` (đọc giọng + dựng video)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agents.bookreview import director, source, writer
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
_MODES = ("plan", "illustrate", "render")
_PER_CALL = 2  # tranh mỗi lượt: đủ để thấy tiến độ, không nạp lại mô hình quá nhiều lần
_PORTRAIT, _LANDSCAPE = (512, 896), (896, 512)


class BookReviewAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        ask = inputs.get("review")
        if not isinstance(ask, dict) or ask.get("mode") not in _MODES:
            return ValidationResult(ok=False, reason="Thiếu yêu cầu review hoặc chế độ lạ")
        if not isinstance(ask.get("project"), dict):
            return ValidationResult(ok=False, reason="Thiếu dự án review")
        if ask["mode"] != "plan" and not ask["project"].get("scenes"):
            return ValidationResult(ok=False, reason="Chưa có phân cảnh")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._mode: str = inputs["review"]["mode"]
        self._project: dict[str, Any] = inputs["review"]["project"]
        self._files: dict[str, str] = inputs.get("files") or {}
        self._artifacts: list[Artifact] = []
        return Plan(prompt=self._mode)

    async def execute(self, plan: Plan) -> ExecResult:
        run = {"plan": self._write_plan, "illustrate": self._illustrate, "render": self._render}
        return ExecResult(data=await run[self._mode]())

    async def review(self, result: ExecResult) -> ReviewResult:
        return ReviewResult(passed=bool(result.data), reason="" if result.data else "EMPTY_RESULT")

    async def publish(self, result: ExecResult) -> list[Artifact]:
        return self._artifacts

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL, "BookReviewAgent không hỗ trợ resume()", hint="Chạy lại bước này"
        )

    # --- phân tích và viết -----------------------------------------------------------------
    async def _ask(
        self, prompt: str, schema: dict[str, Any], tokens: int, key: str
    ) -> dict[str, Any]:
        """Gọi mô hình chữ, đầu ra phải là JSON có trường `key`; hỏng thì thử lại một lần."""
        for attempt in (0, 1):
            out = await self._ctx.call(
                "text.generate@1",
                {
                    "prompt": prompt,
                    "system": writer.SYSTEM,
                    "max_tokens": tokens,
                    "temperature": 0.4 + 0.2 * attempt,
                    "json_schema": schema,
                    "task_class": "script_writing_vi",
                },
            )
            try:
                data = json.loads(out["text"])
            except (ValueError, KeyError):
                continue
            if isinstance(data, dict) and data.get(key):
                return data
        raise AgentError(
            ErrorCode.PROVIDER_DOWN,
            "Mô hình chữ không trả kết quả dùng được",
            hint="Kiểm Ollama đang chạy và đã có qwen2.5:3b (`ollama list`)",
        )

    async def _material(self) -> tuple[str, dict[str, str]]:
        """(tư liệu dạng chữ, tên/tác giả đọc được từ file)."""
        parts, found = [], {}
        name = str(self._project.get("source_file") or "")
        if name:
            await self._ctx.progress(5.0, "Đang đọc file tư liệu")
            doc = await self._ctx.call("document.read@1", {"path": self._files[name]})
            parts.append(doc["text"])
            found = {k: str(doc.get(k) or "") for k in ("title", "author")}
        parts.append(str(self._project.get("source_text") or "").strip())
        text = "\n\n".join(p for p in parts if p)
        if len(text) < source.MIN_CHARS:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"Thiếu tư liệu: mới có {len(text)} ký tự, cần ít nhất {source.MIN_CHARS}",
                hint="Chỉ có tên thì máy sẽ bịa. Hãy dán mô tả nội dung, nhận xét của bạn "
                "hoặc tải file",
            )
        return text, found

    async def _write_plan(self) -> dict[str, Any]:
        project = self._project
        settings = project.get("settings") or {}
        text, found = await self._material()
        project = {
            **project,
            "title": project.get("title") or found.get("title") or "Chưa đặt tên",
            "author": project.get("author") or found.get("author") or "",
        }
        total = len(text)
        spoiler = bool(settings.get("spoiler"))
        hidden = not spoiler and project.get("category") in source.STORY_CATEGORIES
        if hidden:
            text = source.hide_ending(text)
        pieces = source.chunks(text)
        read = sum(len(p) for p in pieces)
        if len(pieces) > 1:
            summaries = []
            for i, piece in enumerate(pieces):
                await self._ctx.progress(
                    10.0 + 20.0 * i / len(pieces), f"Đang đọc đoạn {i + 1}/{len(pieces)}"
                )
                got = await self._ask(
                    f"Tóm tắt trung thực đoạn sau bằng tiếng Việt (tối đa 120 chữ, giữ tên "
                    f"riêng), trả JSON.\n\n{piece}",
                    {
                        "type": "object",
                        "properties": {"summary": {"type": "string"}},
                        "required": ["summary"],
                    },
                    400,
                    "summary",
                )
                summaries.append(str(got["summary"]))
            notes = "\n".join(summaries)
        else:
            notes = text
        await self._ctx.progress(35.0, "Đang phân tích tác phẩm")
        analysis = await self._ask(
            writer.analysis_prompt(project, notes, spoiler),
            writer.analysis_schema(str(project.get("category"))),
            1400,
            "premise",
        )
        seconds = int(settings.get("duration") or 60)
        sections = director.plan_sections(str(settings.get("format")), seconds)
        words = director.words_per_scene(seconds, len(sections))
        await self._ctx.progress(65.0, f"Đang viết lời cho {len(sections)} cảnh")
        written = await self._ask(
            writer.script_prompt(project, analysis, notes, sections, words),
            writer.script_schema(len(sections)),
            200 * len(sections) + 200,
            "scenes",
        )
        lines = [
            {
                "section": section,
                "narration": str(line.get("narration") or ""),
                "visual": str(line.get("visual_en") or ""),
            }
            for section, line in zip(sections, written["scenes"], strict=False)
            if isinstance(line, dict) and line.get("narration")
        ]
        if not lines:
            raise AgentError(ErrorCode.PROVIDER_DOWN, "Kịch bản rỗng", hint="Bấm tạo lại")
        scenes = director.storyboard(project, lines, analysis)
        known = f"{project['title']} {project['author']} {text} {director.CTA}"
        for scene in scenes:
            scene["flags"] = source.check_narration(scene["narration"], known)
        result = {
            "title": project["title"],
            "author": project["author"],
            "analysis": analysis,
            "scenes": scenes,
            "coverage": {
                "chars": total,
                "read": read,
                "ending_hidden": hidden,
            },
        }
        await self._keep("plan", "ke-hoach.json", json.dumps(result, ensure_ascii=False, indent=2))
        return result

    # --- tranh -----------------------------------------------------------------------------
    async def _keep(self, kind: str, name: str, content: str) -> None:
        self._artifacts.append(
            await self._ctx.write_artifact(kind, name, content, mime="application/json")
        )

    async def _illustrate(self) -> dict[str, Any]:
        settings = self._project.get("settings") or {}
        width, height = _LANDSCAPE if settings.get("aspect") == "16:9" else _PORTRAIT
        wanted = [s for s in self._project["scenes"] if not s.get("image")]
        drawn: list[str] = []
        for start in range(0, len(wanted), _PER_CALL):
            batch = wanted[start : start + _PER_CALL]
            await self._ctx.progress(
                5.0 + 90.0 * start / len(wanted),
                f"Đang vẽ tranh {start + 1}-{start + len(batch)}/{len(wanted)}",
            )
            out = await self._ctx.call(
                "image.illustrate@1",
                {
                    "shots": [
                        {
                            "id": s["id"],
                            "prompt": s["prompt"],
                            "seed": int(s.get("seed") or 1),
                            "width": width,
                            "height": height,
                        }
                        for s in batch
                    ]
                },
            )
            for image in out["images"]:  # lưu ngay: lượt sau có lỗi thì tranh này vẫn còn
                if image.get("path"):
                    self._artifacts.append(
                        await self._ctx.write_artifact_file(
                            "image",
                            f"{image['id']}.png",
                            Path(image["path"]),
                            mime="image/png",
                        )
                    )
                    drawn.append(image["id"])
        return {"drawn": drawn, "asked": len(wanted)}

    # --- dựng video ------------------------------------------------------------------------
    async def _voice(self, scene: dict[str, Any]) -> dict[str, Any] | None:
        recorded = self._files.get(str(scene.get("voice_file") or ""))
        if recorded:
            return {"path": recorded, "duration_sec": 0}
        text = str(scene.get("narration") or "").strip()
        if not text:
            return None
        out = await self._ctx.call("audio.tts@1", {"text": text, "voice": "default"})
        return {k: out["audio"][k] for k in ("path", "duration_sec") if k in out["audio"]}

    async def _render(self) -> dict[str, Any]:
        project = self._project
        settings = project.get("settings") or {}
        style = settings.get("style") if settings.get("style") in director.STYLES else "cinematic"
        scenes = project["scenes"]
        voices = {}
        for i, scene in enumerate(scenes):
            await self._ctx.progress(
                5.0 + 35.0 * i / len(scenes), f"Đang đọc lời {i + 1}/{len(scenes)}"
            )
            voice = await self._voice(scene)
            if voice:
                voices[scene["id"]] = voice
        board: dict[str, Any] = {
            "template": f"rv-{style}",
            "aspect": settings.get("aspect") or "9:16",
            "brand": settings.get("brand") or "",
            "subtitles": True,
            "music": settings.get("music") or "auto",
            "seed": 7,
            "scenes": [
                {
                    "id": s["id"],
                    "media": s.get("image") or "",
                    "voice": s.get("narration") or "",
                    "duration": s.get("duration") or 0,
                    "role": "hook" if i == 0 else ("cta" if s.get("cta") else ""),
                    **{
                        k: s[k]
                        for k in ("title", "motion", "effects", "transition", "rating", "cta")
                        if s.get(k)
                    },
                }
                for i, s in enumerate(scenes)
            ],
        }
        if settings.get("logo"):
            board["logo"] = settings["logo"]
        await self._ctx.progress(45.0, f"Đang dựng {len(scenes)} cảnh")
        out = await self._ctx.call(
            "video.compose@1", {"storyboard": board, "files": self._files, "voices": voices}
        )
        video = out["video"]
        if not video.get("path"):
            raise AgentError(
                ErrorCode.PROVIDER_DOWN,
                "Chưa dựng được video thật",
                hint="Kiểm ffmpeg và thư viện dựng hình (`pip install -e .[media]`)",
            )
        if video.get("srt_path"):
            self._artifacts.append(
                await self._ctx.write_artifact_file(
                    "subtitle", "phu-de.srt", Path(video["srt_path"]), mime="application/x-subrip"
                )
            )
        await self._keep(
            "report", "kiem-tra.json", json.dumps(video.get("qc", {}), ensure_ascii=False, indent=2)
        )
        self._artifacts.append(
            await self._ctx.write_artifact_file(
                "video", "review.mp4", Path(video["path"]), mime="video/mp4"
            )
        )
        return {"duration_sec": video["duration_sec"]}
