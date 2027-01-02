"""Dialogue Agent — nội dung tiếng Việt thành video hoạt hình theo 10 hình thức (ADR-0051, 0053).

`write`: hiểu, viết kịch bản, dịch, chọn giọng rồi DỪNG chờ người dùng xem. `translate`: dịch lại
những lời người dùng vừa sửa. `make`: vẽ, đọc, dựng, và chỉ chạy khi đúng bản kịch bản đó đã được
người dùng xác nhận. Tranh, giọng, từng cảnh quay đều có cache nên chạy lại chỉ làm phần thiếu."""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from typing import Any

from agents.dialogue import casting, director, intake, parse, puppets, things, writer
from agents.dialogue.forms import DEFAULT_FORM, form_of
from agents.dialogue.scribe import Scribe, settle_acts
from agents.dialogue.themes import DEFAULT_STYLE, PUPPET, STYLES, theme_of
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
_MODES = ("write", "translate", "make")
_CAPTIONS = {
    "look": ("karaoke", "outline", "box", "pop", "full"),
    "size": ("small", "medium", "large"),
    "place": ("bottom", "lower", "top"),
    "font": ("BeVietnamPro", "Rounded", "Serif"),
}


def fingerprint(script: dict[str, Any]) -> dict[str, Any]:
    """Thứ người dùng đã xem và đồng ý: từng chữ và từng hành động. Đổi là phải xác nhận lại."""

    def doing(line: dict[str, Any]) -> list[str] | None:
        act = line.get("act")
        keys = ("character", "action", "target", "prop")
        return [str(act.get(k) or "") for k in keys] if act else None

    def shown(line: dict[str, Any]) -> list[Any]:
        thing = line.get("thing")  # kịch bản cũ không có mục này thì dấu vân tay giữ nguyên
        return [[str(thing.get(k) or "") for k in ("key", "picture", "place")]] if thing else []

    return {
        "language": script.get("language") or "vi",
        "lines": [
            [x["speaker"], x["original"], x["spoken"], doing(x), *shown(x)]
            for x in script.get("lines") or []
        ],
    }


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
        script = copy.deepcopy(self._project.get("script") or {})
        if self._mode == "make":
            return ExecResult(data=await self._make(self._approved(script)))
        scribe = Scribe(
            self._ask, self._ctx.progress, lambda: self._outside, self._settings, self._translate
        )
        if self._mode == "translate" and script.get("lines"):
            scribe.notes += script.get("notes") or []  # cảnh báo cũ vẫn còn giá trị
            script = await scribe.retranslate(script)
        else:
            script = await scribe.write(str(self._project.get("text") or ""))
            brief = self._settings.get("brief") or {}
            script["title"] = str(brief.get("title") or script.get("title") or "")
            if self._settings.get("style") == PUPPET:
                puppets.dress(script, brief.get("people") or {}, str(self._project.get("id") or ""))
                await self._set_scene(script, str(brief.get("scene") or ""))
        await self._ctx.progress(92.0, "Đang thêm nghĩa cho từng lời")
        await intake.gloss(script, self._english(), self._translate, self._notes)
        script |= {
            "notes": [*self._notes, *scribe.notes],
            "engine": "chatgpt" if self._outside else "local",
        }
        await self._save(script)
        return ExecResult(data=script)

    async def _set_scene(self, script: dict[str, Any], scene: str) -> None:
        try:
            ask = {"text": scene, "source": "vi", "target": "en"}
            described = (await self._translate(ask)).strip(" .") if scene else ""
        except Exception:  # chưa cài bộ dịch: còn kho nơi chốn có sẵn
            described = ""
        puppets.set_scene(script, scene, described)

    def _english(self) -> bool:
        return bool(self._settings.get("english"))

    def _approved(self, script: dict[str, Any]) -> dict[str, Any]:
        """Không có đường nào dựng video từ kịch bản người dùng chưa xác nhận."""
        if not script.get("lines"):
            raise AgentError(
                ErrorCode.INVALID_INPUT, "Chưa có kịch bản", hint="Viết kịch bản và xem lại trước"
            )
        if self._project.get("confirmed") != fingerprint(script):
            raise AgentError(
                ErrorCode.INVALID_INPUT,
                "Kịch bản chưa được bạn xác nhận",
                hint="Xem lại từng lời rồi bấm Xác nhận",
            )
        if any(not str(x["spoken"]).strip() for x in script["lines"]):
            raise AgentError(
                ErrorCode.INVALID_INPUT, "Có lời thoại đang để trống", hint="Điền hoặc xóa lời đó"
            )
        for line in script["lines"]:
            line["subtitle"] = line["spoken"]  # phụ đề luôn đúng từng chữ với tiếng nói
        director.renumber(script)
        return script

    async def review(self, result: ExecResult) -> ReviewResult:
        return ReviewResult(passed=bool(result.data), reason="" if result.data else "EMPTY_RESULT")

    async def publish(self, result: ExecResult) -> list[Artifact]:
        return self._artifacts

    async def resume(self, checkpoint: dict[str, Any]) -> ExecResult:
        raise AgentError(
            ErrorCode.INTERNAL, "DialogueAgent không hỗ trợ resume()", hint="Chạy lại bước này"
        )

    # --- kịch bản ---------------------------------------------------------------------------
    async def _ask(
        self, prompt: str, schema: dict[str, Any], tokens: int, system: str
    ) -> dict[str, Any]:
        """Hỏi máy viết. Người dùng chọn dịch vụ ngoài mà nó không trả lời thì dùng máy tại chỗ."""
        form = str(self._settings.get("form") or "")
        payload = {
            "prompt": prompt,
            "system": system,
            "max_tokens": tokens,
            "temperature": 0.3,
            "json_schema": schema,
            "task_class": "dialogue_script" if form in ("", DEFAULT_FORM) else "story_script",
        }
        if self._outside:
            try:
                return writer.loads((await self._ctx.call("text.assist@1", payload))["text"])
            except Exception as exc:  # hết lượt, chưa đăng nhập, mất mạng: ghi lại rồi làm tiếp
                self._outside = False
                reason = getattr(exc, "message", "") or str(exc)
                self._notes.append(f"Chuyển sang mô hình trên máy: {reason}")
        return writer.loads((await self._ctx.call("text.generate@1", payload))["text"])

    async def _translate(self, payload: dict[str, Any]) -> str:
        return str((await self._ctx.call("text.translate@1", payload))["text"])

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
        form = form_of(script.get("form"))
        theme = theme_of(settings.get("theme") or form.theme)
        for i, line in enumerate(script["lines"]):
            line["to"] = director.addressee(script["lines"], i)
        self._notes += settle_acts(script, style)  # phong cách có thể đã đổi sau khi viết
        self._show_things(script)
        await intake.gloss(script, self._english(), self._translate, self._notes)
        only = settings.get("only")
        if only:  # xem nhanh đúng một lời; kịch bản đầy đủ đã được xác nhận ở trên
            script["lines"] = [x for x in script["lines"] if x["n"] == only] or script["lines"][:1]
            kept = script["lines"][0]["n"]
            script["cards"] = [c for c in script["cards"] if c["from_line"] <= kept <= c["to_line"]]
            before = [p for p in script["places"] if p["from_line"] <= kept]
            script["places"] = [{**(before or script["places"])[-1], "from_line": kept}]
        lines = script["lines"]
        outputs = self._outputs()[: 1 if only else None]
        if style == PUPPET:
            return await self._make_puppets(script, outputs)
        # nền dùng GPU, giọng dùng CPU: làm cùng lúc
        await asyncio.gather(
            self._draw_places(script, style, outputs[0]["aspect"]), self._read_lines(script)
        )
        spoken = sum(x["seconds"] for x in lines)
        pace = director.pace_for(spoken, len(lines), float(settings.get("seconds") or 0))
        for line in lines:  # nhịp của video đổi cả tốc độ nói lẫn quãng nghỉ
            line["rate"] = round(line["rate"] * pace, 3)
            line["seconds"] = round(line["seconds"] / pace, 3)
        cards = director.with_picture(script.get("cards") or [], lines, self._picture(script))
        scenes, total = director.timeline(lines, script["places"], pace * theme.pace / form.gap)
        cards = director.time_cards(cards, lines)
        shots = director.plan_shots(lines, scenes, len(script["characters"]))
        job = {
            "style": style,
            "seconds": total,
            "energy": round(max(0.3, min(2.0, theme.energy * form.energy)), 3),
            "mood": "minor" if theme.minor else "major",
            "music": self._music(settings),
            "language": script.get("language") or "vi",
            "cards": cards,
            "preview": bool(settings.get("preview")),
            "quality": 720 if str(settings.get("quality")) == "720" else 1080,
            "sounds": settings.get("sounds") is not False,
            "characters": script["characters"],
            "scenes": scenes,
            "lines": lines,
            "shots": shots,
        }
        return await self._film(script, job, outputs)

    async def _make_puppets(
        self, script: dict[str, Any], outputs: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Nhân vật tranh gốc: dựng bằng bộ hội thoại cắt cảnh, cùng bộ với Giao việc (ADR-0080)."""
        shown = {o["aspect"]: o for o in outputs if o["aspect"] in puppets.ASPECTS}
        wanted = list(shown)
        hidden = {a for a, o in shown.items() if o.get("subtitles") in (False, "none")}
        captions = {a: self._captions(script, o) for a, o in shown.items() if a not in hidden}
        # bảng lời thoại chiếm phần dưới nên phần hình của khung dọc cũng nằm ngang
        shape = {a: "16:9" if captions.get(a, {}).get("look") == "full" else a for a in wanted}
        if len(wanted) < len(outputs):
            self._notes.append("Phong cách này chưa có khung vuông, tôi bỏ qua khung đó")
        if not wanted:
            raise AgentError(
                ErrorCode.INVALID_INPUT, "Phong cách này chỉ có khung dọc và khung ngang",
                hint="Chọn khung 9:16 hoặc 16:9 ở bước 7",
            )  # fmt: skip
        if script.get("cards"):
            self._notes.append("Phong cách này chưa hiện bảng minh họa, chỉ có nhân vật nói")
        places, _ = await asyncio.gather(
            self._puppet_places(script, list(dict.fromkeys(shape.values()))),
            self._read_lines(script),
        )
        title = str(script.get("title_translated") or script.get("title") or "")
        lesson, voices = puppets.lesson(script, title, self._english())
        made: dict[str, Any] = {}
        failure: Exception | None = None
        for i, aspect in enumerate(wanted):
            await self._ctx.progress(
                55.0 + 44.0 * i / len(wanted), f"Đang dựng khung {aspect} ({i + 1}/{len(wanted)})"
            )
            ask = {
                "lesson": {
                    **lesson, "bare": aspect in hidden,
                    "places": places[shape[aspect]] if aspect == "9:16" else {},
                },
                "captions": {aspect: captions.get(aspect, {})},
                "voices": voices, "aspects": [aspect],
                "wide_places": places["16:9"] if aspect == "16:9" else {},
            }  # fmt: skip
            try:
                video = (await self._ctx.call("video.lesson@1", ask))["video"]
                film = {**video, "path": (video.get("videos") or [{}])[0].get("path")}
                made[aspect] = await self._publish_video(film, len(script["lines"]), aspect)
            except Exception as exc:  # một khung hỏng không kéo theo khung khác
                failure = exc
                reason = getattr(exc, "message", "") or str(exc)
                self._notes.append(f"Khung {aspect} chưa dựng được: {reason}")
        if not made and failure:
            raise failure
        first = next(iter(made.values()))
        return {**first, "outputs": list(made), "notes": self._notes}

    async def _puppet_places(
        self, script: dict[str, Any], aspects: list[str]
    ) -> dict[str, dict[str, str]]:
        """Khung hình -> góc máy -> tranh. Tranh người dùng chọn từ thư viện thì giữ nguyên."""
        shots, found = [], {a: {} for a in ("9:16", "16:9")}  # type: ignore[var-annotated]
        for aspect in aspects:
            for key, place, prompt in puppets.views(script["places"]):
                own = self._files.get(str(place.get("picture") or ""), "")
                if own:
                    found[aspect][key] = own
                    continue
                width, height = director.IMAGE_SIZES[aspect]
                shots.append({"id": f"{aspect} {key}", "prompt": prompt, "width": width,
                              "height": height, "seed": int(place.get("seed") or 7)})  # fmt: skip
        if shots:
            await self._ctx.progress(16.0, f"Đang vẽ {len(shots)} bối cảnh")
            ask = {"checkpoint": "dreamshaper", "fast": True, "shots": shots}
            for image in (await self._ctx.call("image.illustrate@1", ask))["images"]:
                aspect, _, key = str(image["id"]).partition(" ")
                found[aspect][key] = str(image.get("path") or "")
        return found

    def _outputs(self) -> list[dict[str, Any]]:
        """Các khung hình phải làm, mỗi khung một kiểu phụ đề riêng. Dự án cũ chỉ có một khung."""
        asked = self._settings.get("outputs")
        rows = [x for x in asked if isinstance(x, dict)] if isinstance(asked, list) else []
        out = {str(x["aspect"]): x for x in rows if x.get("aspect") in director.IMAGE_SIZES}
        if out:
            return list(out.values())
        aspect = str(self._settings.get("aspect") or "16:9")
        aspect = aspect if aspect in director.IMAGE_SIZES else "16:9"
        same = {k: self._settings.get(k) for k in ("subtitles", "captions")}
        return [{"aspect": aspect, **same}]

    async def _film(
        self, script: dict[str, Any], job: dict[str, Any], outputs: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Dựng từng khung hình. Xong cái nào lưu ngay cái đó; một khung hỏng không kéo theo khung
        khác."""
        made: dict[str, Any] = {}
        failure: Exception | None = None
        for i, output in enumerate(outputs):
            aspect = output["aspect"]
            if i:
                await self._draw_places(script, job["style"], aspect)
            count = f" ({i + 1}/{len(outputs)})" if len(outputs) > 1 else ""
            await self._ctx.progress(
                55.0 + 44.0 * i / len(outputs), f"Đang dựng khung {aspect}{count}"
            )
            subtitles = output.get("subtitles")
            shown = {
                "aspect": aspect,
                "places": script["places"],
                "subtitles": subtitles not in (False, "none"),
                "captions": self._captions(script, output),
            }
            try:
                done = await self._ctx.call("video.toon@1", {**job, **shown})
                made[aspect] = await self._publish_video(done["video"], len(job["shots"]), aspect)
            except Exception as exc:
                failure = exc
                if len(outputs) > 1:
                    reason = getattr(exc, "message", "") or str(exc)
                    self._notes.append(f"Khung {aspect} chưa dựng được: {reason}")
        if not made and failure:
            raise failure
        first = next(iter(made.values()))
        return {**first, "outputs": list(made), "notes": self._notes}

    def _show_things(self, script: dict[str, Any]) -> None:
        """Vật được nhắc tới: kịch bản cũ thì tra lại, rồi gắn tên gọi và ảnh của người dùng."""
        lines, language = script["lines"], str(script.get("language") or "vi")
        if script.get("script_language", "vi") == "vi" and not any("thing" in x for x in lines):
            things.fill(lines)
        for line in lines:
            thing = things.clean(line.get("thing"))
            if thing:
                key = thing["key"]
                thing["image"] = self._files.get(thing.pop("picture"), "")
                thing["language"] = language
                thing["word"] = thing["name"] or (things.label(key, language) if key else "")
                thing["meaning"] = things.label(key, "vi") if key and language != "vi" else ""
                if not key and not thing["image"]:
                    thing = None
            line["thing"] = thing
        director.stage_things(lines)

    def _captions(self, script: dict[str, Any], output: dict[str, Any]) -> dict[str, Any]:
        """Cách hiện phụ đề. `second` là dòng tiếng gốc bên dưới, chỉ có khi đã dịch."""
        asked = output.get("captions") or {}
        chosen = {k: asked[k] if asked.get(k) in v else v[0] for k, v in _CAPTIONS.items()}
        chosen["size"] = asked.get("size") if asked.get("size") in _CAPTIONS["size"] else "medium"
        both = output.get("subtitles") == "both" and bool(script.get("translated"))
        return {
            **chosen,
            "english": self._english(),
            "second": both,
            "reading": asked.get("reading") is not False,
        }

    def _picture(self, script: dict[str, Any]) -> str:
        """Ảnh sản phẩm người dùng đưa, chỉ dùng ở hình thức có loại bảng `image`."""
        name = str(self._settings.get("picture") or "")
        allowed = "image" in form_of(script.get("form")).cards
        return self._files.get(name, "") if allowed else ""

    def _music(self, settings: dict[str, Any]) -> str:
        choice = str(settings.get("music") or "auto")
        return choice if choice in ("auto", "none") else self._files.get(choice, "auto")

    async def _publish_video(
        self, video: dict[str, Any], shots: int, aspect: str
    ) -> dict[str, Any]:
        name = f"hoat-hinh-{aspect.replace(':', 'x')}"
        if not video.get("path"):
            raise AgentError(ErrorCode.PROVIDER_DOWN, "Chưa dựng được video", hint="Kiểm ffmpeg")
        if video.get("srt_path"):
            self._artifacts.append(
                await self._ctx.write_artifact_file(
                    "subtitle",
                    f"{name}.srt",
                    Path(video["srt_path"]),
                    mime="application/x-subrip",
                )
            )
        cut = (video.get("qc") or {}).get("simplified") or []
        if cut:
            numbers = ", ".join(map(str, cut))
            self._notes.append(f"Cảnh quay {numbers} dựng lỗi nên đã bỏ bớt hành động")
        self._artifacts.append(
            await self._ctx.write_artifact_file(
                "video", f"{name}.mp4", Path(video["path"]), mime="video/mp4"
            )
        )
        return {"duration_sec": video["duration_sec"], "shots": shots}

    async def _draw_places(self, script: dict[str, Any], style: str, aspect: str) -> None:
        places = script["places"]
        for place in places:  # bối cảnh người dùng chọn từ thư viện thì không vẽ
            place["image"] = self._files.get(str(place.get("picture") or ""), "")
        places = [p for p in places if not p["image"]]
        if not places:
            return
        form_theme = form_of(script.get("form")).theme
        width, height = director.IMAGE_SIZES[aspect]
        await self._ctx.progress(
            16.0 if not self._artifacts else 60.0, f"Đang vẽ {len(places)} bối cảnh"
        )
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
                                p, self._settings.get("theme") or form_theme, style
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
            if place["image"]:
                self._artifacts.append(
                    await self._ctx.write_artifact_file(
                        "image",
                        f"canh-{place['id']}-{aspect.replace(':', 'x')}.png",
                        Path(place["image"]),
                        mime="image/png",
                    )
                )

    async def _read_lines(self, script: dict[str, Any]) -> None:
        """Mỗi nhân vật một lượt đọc bằng giọng của mình."""
        cast = script["characters"]
        language = str(script.get("language") or "vi")
        for i, person in enumerate(cast):
            mine = [x for x in script["lines"] if x["speaker"] == person["name"]]
            if not mine:
                continue
            await self._ctx.progress(
                32.0 + 22.0 * i / len(cast), f"{person['name']} đang thu giọng ({len(mine)} câu)"
            )
            for start in range(0, len(mine), 12):
                await self._read_batch(person, mine[start : start + 12], language)

    async def _read_batch(
        self, person: dict[str, Any], batch: list[dict[str, Any]], language: str
    ) -> None:
        scenes = []
        for line in batch:
            parts = parse.sentences(line["spoken"])
            line["sentences"] = parts
            texts = [
                casting.voiced_text(s, line["emotion"], k == 0, language)
                for k, s in enumerate(parts)
            ]
            scenes.append(
                {"id": f"l{line['n']}", "lines": [{"text": t, "pause": 0.12} for t in texts]}
            )
        out = await self._ctx.call(
            "audio.narrate@1",
            {
                "voice": person["voice"]["id"],
                "language": language,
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
                    hint="Cài giọng đọc ở màn Cài đặt",
                )
            how = casting.delivery(person, line["emotion"])
            line |= {"audio": made["path"], **how}
            line["seconds"] = round(made["duration_sec"] / how["rate"], 3)
            cues = made.get("cues") or []
            line["cues"] = [c["duration_sec"] for c in cues]
            if cues and all(c.get("sounds") for c in cues):
                line["sounds"] = [c["sounds"] for c in cues]
            if cues and all(c.get("words") for c in cues):
                line["words"] = [c["words"] for c in cues]  # furigana, romaji, pinyin
