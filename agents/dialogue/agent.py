"""Dialogue Agent — hội thoại tiếng Việt thành video hoạt hình (ADR-0051).

`write`: phân vai, cảm xúc, dịch, bối cảnh. `make`: viết (nếu chưa có) rồi vẽ nền, đọc giọng,
diễn và dựng. Kịch bản được lưu trước khi làm phần nặng, còn tranh, giọng và từng cảnh quay đều
có cache, nên chạy lại sau lỗi chỉ làm tiếp phần thiếu."""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from typing import Any

from agents.dialogue import casting, director, parse, writer
from agents.dialogue.themes import DEFAULT_STYLE, LANGUAGES, STYLES, theme_of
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
_MODES = ("write", "make")


class DialogueAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        ask = inputs.get("toon")
        if not isinstance(ask, dict) or ask.get("mode") not in _MODES:
            return ValidationResult(ok=False, reason="Thiếu yêu cầu làm hoạt hình")
        if not isinstance(ask.get("project"), dict):
            return ValidationResult(ok=False, reason="Thiếu dự án")
        return ValidationResult(ok=True)

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._mode: str = inputs["toon"]["mode"]
        self._project: dict[str, Any] = inputs["toon"]["project"]
        self._files: dict[str, str] = inputs.get("files") or {}
        self._settings: dict[str, Any] = self._project.get("settings") or {}
        self._artifacts: list[Artifact] = []
        self._notes: list[str] = []
        self._outside = self._settings.get("engine") == "chatgpt"
        return Plan(prompt=self._mode)

    async def execute(self, plan: Plan) -> ExecResult:
        script = self._project.get("script") or {}
        if self._mode == "write" or not script.get("lines"):
            script = await self._write()
        if self._mode == "write":
            return ExecResult(data=script)
        return ExecResult(data=await self._make(copy.deepcopy(script)))

    async def review(self, result: ExecResult) -> ReviewResult:
        return ReviewResult(passed=bool(result.data), reason="" if result.data else "EMPTY_RESULT")

    async def publish(self, result: ExecResult) -> list[Artifact]:
        return self._artifacts

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL, "DialogueAgent không hỗ trợ resume()", hint="Chạy lại bước này"
        )

    # --- kịch bản ---------------------------------------------------------------------------
    async def _ask(self, prompt: str, schema: dict[str, Any], tokens: int) -> dict[str, Any]:
        """Hỏi máy viết. Người dùng chọn dịch vụ ngoài mà nó không trả lời thì dùng máy tại chỗ."""
        payload = {
            "prompt": prompt,
            "system": writer.SYSTEM,
            "max_tokens": tokens,
            "temperature": 0.3,
            "json_schema": schema,
            "task_class": "dialogue_script",
        }
        if self._outside:
            try:
                return writer.loads((await self._ctx.call("text.assist@1", payload))["text"])
            except Exception as exc:  # hết lượt, chưa đăng nhập, mất mạng: ghi lại rồi làm tiếp
                self._outside = False
                reason = getattr(exc, "message", "") or str(exc)
                self._notes.append(f"Chuyển sang mô hình trên máy: {reason}")
        return writer.loads((await self._ctx.call("text.generate@1", payload))["text"])

    async def _write(self) -> dict[str, Any]:
        text = str(self._project.get("text") or "")
        lines = parse.dialogue(text)
        if not lines:
            raise AgentError(
                ErrorCode.INVALID_INPUT, "Chưa có hội thoại", hint="Nhập ít nhất một câu thoại"
            )
        if len(lines) > parse.MAX_LINES:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"Hội thoại có {len(lines)} lời, tối đa {parse.MAX_LINES}",
                hint="Chia thành nhiều video",
            )
        if len({x["speaker"] for x in lines if x["speaker"]}) > writer.MAX_CAST:
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                f"Tối đa {writer.MAX_CAST} nhân vật trong một video",
                hint="Bớt nhân vật hoặc chia thành nhiều video",
            )
        theme_key = str(self._settings.get("theme") or "")
        language = str(self._settings.get("language") or "vi")
        if language not in LANGUAGES:
            raise AgentError(
                ErrorCode.INVALID_INPUT, "Chưa có giọng cho ngôn ngữ này", hint="Chọn Việt hoặc Anh"
            )
        await self._ctx.progress(2.0, "Đang hiểu hội thoại và lập hồ sơ nhân vật")
        data = await self._ask(writer.cast_prompt(lines, theme_key), writer.CAST_SCHEMA, 1800)
        script = writer.build_cast(lines, data, theme_key)
        await self._fill_lines(lines, script, language, theme_key)
        if not self._outside:
            writer.second_guess(lines)
        casting.cast_voices(script["characters"], theme_of(theme_key).energy)
        for line in lines:
            line["subtitle"] = line["spoken"]
        script |= {
            "source": text,
            "language": language,
            "lines": lines,
            "notes": self._notes,
            "engine": "chatgpt" if self._outside else "local",
        }
        await self._save(script)
        return script

    async def _fill_lines(
        self, lines: list[dict[str, Any]], script: dict[str, Any], language: str, theme_key: str
    ) -> None:
        names = [c["name"] for c in script["characters"]]
        schema = writer.lines_schema(language != "vi")
        size = writer.LINES_PER_CALL if self._outside else 8
        for start in range(0, len(lines), size):
            batch = lines[start : start + size]
            await self._ctx.progress(
                5.0 + 10.0 * start / len(lines), f"Đang biên tập lời {start + 1}/{len(lines)}"
            )
            missing = batch
            for _attempt in range(3):
                prompt = writer.lines_prompt(missing, script, language, theme_key)
                data = await self._ask(prompt, schema, 130 * len(missing) + 200)
                missing = writer.apply_lines(missing, data, language, names)
                if not missing:
                    break
            if missing:
                raise AgentError(
                    ErrorCode.QUALITY_BELOW_THRESHOLD,
                    f"Chưa dịch được {len(missing)} câu, vd: {missing[0]['original'][:60]}",
                    hint="Dùng ChatGPT để dịch, hoặc chạy lại",
                )
            if language != "vi" and self._outside:
                fixes = await self._ask(
                    writer.check_prompt(batch, language), writer.CHECK_SCHEMA, 60 * len(batch) + 200
                )
                writer.apply_fixes(batch, fixes, language, names)

    async def _save(self, script: dict[str, Any]) -> None:
        self._artifacts.append(
            await self._ctx.write_artifact(
                "script",
                "kich-ban.json",
                json.dumps(script, ensure_ascii=False, indent=1),
                mime="application/json",
            )
        )

    # --- vẽ, đọc, dựng ----------------------------------------------------------------------
    async def _make(self, script: dict[str, Any]) -> dict[str, Any]:
        settings = self._settings
        style = str(settings.get("style") or DEFAULT_STYLE)
        style = style if style in STYLES else DEFAULT_STYLE
        aspect = str(settings.get("aspect") or "16:9")
        aspect = aspect if aspect in director.IMAGE_SIZES else "16:9"
        theme = theme_of(settings.get("theme"))
        lines = script["lines"]
        # nền dùng GPU, giọng dùng CPU: làm cùng lúc
        await asyncio.gather(
            self._draw_places(script["places"], style, aspect), self._read_lines(script)
        )
        spoken = sum(x["seconds"] for x in lines)
        pace = director.pace_for(spoken, len(lines), float(settings.get("seconds") or 0))
        for line in lines:  # nhịp của video đổi cả tốc độ nói lẫn quãng nghỉ
            line["rate"] = round(line["rate"] * pace, 3)
            line["seconds"] = round(line["seconds"] / pace, 3)
        for i, line in enumerate(lines):
            line["to"] = director.addressee(lines, i)
        scenes, total = director.timeline(lines, script["places"], pace * theme.pace)
        shots = director.plan_shots(lines, scenes, len(script["characters"]))
        await self._ctx.progress(55.0, f"Đang diễn và dựng {len(shots)} cảnh quay")
        out = await self._ctx.call(
            "video.toon@1",
            {
                "style": style,
                "aspect": aspect,
                "seconds": total,
                "energy": theme.energy,
                "mood": "minor" if settings.get("theme") in ("horror", "history") else "major",
                "music": self._music(settings),
                "subtitles": bool(settings.get("subtitles", True)),
                "preview": bool(settings.get("preview")),
                "characters": script["characters"],
                "places": script["places"],
                "scenes": scenes,
                "lines": lines,
                "shots": shots,
            },
        )
        return await self._publish_video(out["video"], len(shots))

    def _music(self, settings: dict[str, Any]) -> str:
        choice = str(settings.get("music") or "auto")
        return choice if choice in ("auto", "none") else self._files.get(choice, "auto")

    async def _publish_video(self, video: dict[str, Any], shots: int) -> dict[str, Any]:
        if not video.get("path"):
            raise AgentError(ErrorCode.PROVIDER_DOWN, "Chưa dựng được video", hint="Kiểm ffmpeg")
        if video.get("srt_path"):
            self._artifacts.append(
                await self._ctx.write_artifact_file(
                    "subtitle",
                    "hoat-hinh.srt",
                    Path(video["srt_path"]),
                    mime="application/x-subrip",
                )
            )
        self._artifacts.append(
            await self._ctx.write_artifact_file(
                "video", "hoat-hinh.mp4", Path(video["path"]), mime="video/mp4"
            )
        )
        return {"duration_sec": video["duration_sec"], "shots": shots, "notes": self._notes}

    async def _draw_places(self, places: list[dict[str, Any]], style: str, aspect: str) -> None:
        width, height = director.IMAGE_SIZES[aspect]
        await self._ctx.progress(16.0, f"Đang vẽ {len(places)} bối cảnh")
        try:
            out = await self._ctx.call(
                "image.illustrate@1",
                {
                    "checkpoint": "dreamshaper",
                    "fast": True,
                    "shots": [
                        {
                            "id": p["id"],
                            "prompt": director.place_prompt(
                                p, str(self._settings.get("theme")), style
                            ),
                            "seed": int(p.get("seed") or 7),
                            "width": width,
                            "height": height,
                        }
                        for p in places
                    ],
                },
            )
            drawn = {str(x["id"]): x.get("path") for x in out["images"]}
        except Exception as exc:  # không vẽ được nền thì dùng nền dựng sẵn, video vẫn ra
            self._notes.append(f"Dùng nền dựng sẵn: {getattr(exc, 'message', '') or exc}")
            drawn = {}
        for place in places:
            place["image"] = drawn.get(place["id"]) or ""

    async def _read_lines(self, script: dict[str, Any]) -> None:
        """Mỗi nhân vật một lượt đọc bằng giọng của mình."""
        cast = script["characters"]
        for i, person in enumerate(cast):
            mine = [x for x in script["lines"] if x["speaker"] == person["name"]]
            await self._ctx.progress(
                32.0 + 22.0 * i / len(cast), f"{person['name']} đang thu giọng ({len(mine)} câu)"
            )
            for start in range(0, len(mine), 12):
                await self._read_batch(person, mine[start : start + 12])

    async def _read_batch(self, person: dict[str, Any], batch: list[dict[str, Any]]) -> None:
        scenes = []
        for line in batch:
            parts = parse.sentences(line["spoken"])
            line["sentences"] = parts
            texts = [casting.voiced_text(s, line["emotion"], k == 0) for k, s in enumerate(parts)]
            scenes.append(
                {"id": f"l{line['n']}", "lines": [{"text": t, "pause": 0.12} for t in texts]}
            )
        out = await self._ctx.call(
            "audio.narrate@1",
            {
                "voice": person["voice"]["id"],
                "temperature": person["voice"]["expression"],
                "scenes": scenes,
            },
        )
        done = {x["id"]: x for x in out["scenes"]}
        for line in batch:
            made = done.get(f"l{line['n']}") or {}
            if not made.get("path"):
                raise AgentError(
                    ErrorCode.PROVIDER_DOWN,
                    "Giọng đọc chưa sẵn sàng",
                    hint="Chạy `python -m providers.local_voice.install`",
                )
            how = casting.delivery(person, line["emotion"])
            line |= {"audio": made["path"], **how}
            line["seconds"] = round(made["duration_sec"] / how["rate"], 3)
            line["cues"] = [c["duration_sec"] for c in made.get("cues") or []]
