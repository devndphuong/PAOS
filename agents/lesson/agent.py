"""Lesson Agent — một bài trong bộ bài học thành video có nhân vật (ADR-0069).

Đọc giọng, vẽ hai bối cảnh, rồi giao dựng. Không viết hay sửa câu tiếng Nhật nào."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

from agents.lesson import bank, phrases, talk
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
_NARRATOR = "Trúc Ly"
VOICES = {
    "office_man": "st:M1", "blond_man": "st:M2", "glasses_man": "st:M5", "grandfather": "st:M4",
    "kind_woman": "st:F1", "bright_woman": "st:F2", "office_woman": "st:F3",
    "grandmother": "st:F4",
}  # fmt: skip
_STYLE = "anime background art, {place}, no people, vibrant colors, clean lines"
_SPEAKERS = {"wrong": "you", "right": "you", "swap": "you", "turn": "you", "huh": "other",
             "reply": "other"}  # fmt: skip


Spoken = dict[str, tuple[str, str]]  # khóa câu -> (ai nói, câu Nhật)


def _dialogue(lesson: dict[str, Any]) -> tuple[Spoken, dict[str, list[str]]]:
    told = {
        "why": bank.sentences(lesson["why"]), "fix": [lesson["fix"]["say"]],
        "swap_say": bank.sentences(lesson["swap"]["say"]),
        "turn_say": bank.sentences(lesson["turn"]["say"]),
        "next": bank.sentences(lesson["next"]["say"]),
    }  # fmt: skip
    return {k: (who, lesson[k]["ja"]) for k, who in _SPEAKERS.items()}, told


def _phrases(lesson: dict[str, Any]) -> tuple[Spoken, dict[str, list[str]]]:
    """Người Nhật nói câu, giọng dẫn đọc nghĩa, người học đáp lại hoặc nói theo."""
    spoken: Spoken = {}
    told = {"say": [lesson["say"]], "ask": bank.sentences(lesson["ask"])}
    for n, phrase in enumerate(lesson["phrases"]):
        spoken[f"ja{n}"] = ("other", phrase["ja"])
        spoken[f"back{n}"] = ("you", (phrase.get("reply") or phrase)["ja"])
        if phrase.get(
            "why"
        ):  # giọng Việt đọc, nên bỏ chữ Nhật người dùng viết trong lời giải thích
            told[f"why{n}"] = bank.sentences(re.sub(r"[぀-ヿ一-鿿々]+", "", phrase["why"]["note"]))
        if lesson.get("practice") and phrase.get("reply"):
            spoken[f"me{n}"] = ("you", phrase["ja"])
        told[f"vi{n}"] = [re.sub(r"\s*\(.*?\)", "", phrase["vi"]).strip() + "."]
    return spoken, told


def _kanas(lesson: dict[str, Any]) -> dict[str, str]:
    """Khóa câu -> cách đọc bằng kana người dùng ghi, để kiểm giọng đọc có đúng như vậy không."""
    if lesson.get("kind") == talk.KIND:
        rows = [(f"{k}{n}", t) for k, rows in (("t", lesson["turns"]), ("r", lesson["recap"]))
                for n, t in enumerate(rows)]  # fmt: skip
        return {key: t["kana"] for key, t in rows if t.get("kana")}
    return {f"{k}{n}": p["kana"] for n, p in enumerate(lesson.get("phrases") or [])
            for k in ("ja", "back", "me") if p.get("kana") and not p.get("reply")}  # fmt: skip


def _hira(text: str) -> str:
    plain = re.sub(r"[^぀-ヿ一-鿿々]", "", text)
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in plain)


def _misread(scene: dict[str, Any] | None, kana: str) -> bool:
    words = [w for c in (scene or {}).get("cues") or [] for w in c.get("words") or []]
    heard = "".join(over or base for w in words for base, over in w.get("parts") or [])
    return bool(heard) and _hira(heard) != _hira(kana)


def _talk(lesson: dict[str, Any]) -> tuple[Spoken, dict[str, list[str]]]:
    """Mỗi người đọc đúng lời của mình một lần. Người nói rỗng là lời dẫn, giọng dẫn đọc."""
    spoken: Spoken = {}
    told = {"say": [lesson["say"]]}
    language = lesson["language"]
    people = list(lesson["cast"])
    for n, turn in enumerate(lesson["turns"]):
        if turn["who"] or language != "vi":
            spoken[f"t{n}"] = (turn["who"] or people[0], turn["text"])
        else:
            told[f"t{n}"] = bank.sentences(turn["text"])
    for n, row in enumerate(lesson["recap"]):
        spoken[f"r{n}"] = (people[n % len(people)], row["text"])
        if row["vi"] and row["vi"] != row["text"]:
            told[f"m{n}"] = bank.sentences(row["vi"])
    if lesson.get("ask"):
        told["ask"] = bank.sentences(lesson["ask"])
    return spoken, told


_SCRIPTS = {phrases.KIND: _phrases, talk.KIND: _talk}


class LessonAgent:
    manifest: AgentManifest = load_agent_manifest(_MANIFEST_PATH)

    async def initialize(self, ctx: AgentContext) -> None:
        self._ctx = ctx

    async def validate(self, inputs: dict[str, Any]) -> ValidationResult:
        lesson = inputs.get("lesson")
        if not isinstance(lesson, dict):
            return ValidationResult(ok=False, reason="Thiếu bài học")
        wrong = bank.problems(lesson)
        cast = lesson.get("cast") or {}
        for who in cast if lesson.get("kind") == talk.KIND else ("you", "other"):
            if cast.get(who) not in VOICES:
                wrong.append(f"chưa có giọng cho {cast.get(who)}")
        return ValidationResult(ok=not wrong, reason="; ".join(wrong))

    async def think(self, inputs: dict[str, Any]) -> Plan:
        self._artifacts: list[Artifact] = []
        self._notes: list[str] = []
        aspects = inputs.get("aspects") or ["9:16"]
        return Plan(
            prompt=inputs["lesson"]["title"],
            context={"lesson": inputs["lesson"], "aspects": aspects},
        )

    async def execute(self, plan: Plan) -> ExecResult:
        lesson: dict[str, Any] = plan.context["lesson"]
        await self._ctx.progress(5.0, "Đang thu giọng và vẽ bối cảnh")
        aspects = plan.context["aspects"]
        voices, drawn = await asyncio.gather(
            self._read(lesson), self._draw(lesson, aspects), return_exceptions=True
        )
        if isinstance(voices, BaseException):
            raise voices
        if isinstance(drawn, BaseException):
            # Giọng đọc và bộ vẽ cùng nạp một lúc dễ thiếu bộ nhớ: đọc xong thì vẽ lại một mình.
            drawn = await self._draw_again(lesson, aspects)
        minutes = "4 đến 6" if len(aspects) > 1 else "2 đến 3"
        await self._ctx.progress(35.0, f"Đang dựng nhân vật, khoảng {minutes} phút")
        out = await self._ctx.call("video.lesson@1", {
            "lesson": {**lesson, "told": sorted(voices), "places": drawn.get("9:16") or {}},
            "voices": voices,
            "aspects": aspects, "wide_places": drawn.get("16:9") or {},
        })  # fmt: skip
        video = out["video"]
        if not video.get("videos"):
            raise AgentError(ErrorCode.PROVIDER_DOWN, "Chưa dựng được video", hint="Kiểm ffmpeg")
        files = [("subtitle", "bai-hoc.srt", video.get("srt_path"), "application/x-subrip")]
        for made in video["videos"]:
            tail = "-ngang" if made["aspect"] == "16:9" else ""
            files += [
                ("image", f"bia{tail}.jpg", made.get("cover_path"), "image/jpeg"),
                ("video", f"bai-hoc{tail}.mp4", made["path"], "video/mp4"),
            ]
        for kind, name, path, mime in files:
            if path:
                self._artifacts.append(
                    await self._ctx.write_artifact_file(kind, name, Path(path), mime=mime)
                )
        return ExecResult(
            data={
                "title": lesson["title"],
                "duration_sec": video["duration_sec"],
                "qc": {v["aspect"]: v.get("qc") or {} for v in video["videos"]},
                "notes": self._notes,
            }
        )

    async def _read(self, lesson: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """Mỗi giọng đọc một lượt. Trả tệp tiếng và mốc từng từ theo khóa câu."""
        spoken, told = _SCRIPTS.get(str(lesson.get("kind") or ""), _dialogue)(lesson)
        language = str(lesson.get("language") or "ja")
        voices = lesson.get("voices") or {}
        narrator = (lesson.get("narrator") or _NARRATOR, "vi")
        jobs: dict[tuple[str, str], dict[str, list[str]]] = {narrator: told}
        for key, (who, text) in spoken.items():
            voice = voices.get(who) or VOICES[lesson["cast"][who]]
            jobs.setdefault((voice, language), {})[key] = (
                bank.sentences(text) if language in ("vi", "en", "ko") else [text]
            )
        kanas = _kanas(lesson)
        out: dict[str, dict[str, Any]] = {}
        for (voice, tongue), texts in jobs.items():
            scenes = [
                {"id": k, "lines": [{"text": t, "pause": 0.05} for t in parts]}
                for k, parts in texts.items()
            ]
            ask = {"voice": voice, "language": tongue, "scenes": scenes}
            made = {s["id"]: s for s in (await self._ctx.call("audio.narrate@1", ask))["scenes"]}
            # Máy đọc khác furigana bạn ghi thì đọc lại bằng kana: chữ và tiếng phải khớp nhau.
            other = {k: kanas[k] for k in texts if k in kanas and _misread(made.get(k), kanas[k])}
            if other:
                again = [{"id": k, "lines": [{"text": t, "pause": 0.05}]} for k, t in other.items()]
                fixed = await self._ctx.call("audio.narrate@1", {**ask, "scenes": again})
                made |= {s["id"]: s for s in fixed["scenes"]}
                texts |= {k: [t] for k, t in other.items()}
            for key, parts in texts.items():
                scene = made.get(key) or {}
                if not scene.get("path"):
                    raise AgentError(
                        ErrorCode.PROVIDER_DOWN, "Giọng đọc chưa sẵn sàng",
                        hint="Cài giọng đọc ở màn Cài đặt",
                    )  # fmt: skip
                out[key] = {
                    "path": scene["path"], "text": " ".join(parts), "language": tongue,
                    "cues": scene.get("cues") or [],
                }  # fmt: skip
        return out

    async def _draw_again(
        self, lesson: dict[str, Any], aspects: list[str]
    ) -> dict[str, dict[str, str]]:
        try:
            return await self._draw(lesson, aspects)
        except Exception as exc:
            if lesson.get("kind") in _SCRIPTS:  # bối cảnh từng câu là một phần của bài
                raise
            self._notes.append(f"Dùng nền màu vì chưa vẽ được tranh: {exc}")
            return {}

    async def _draw(self, lesson: dict[str, Any], aspects: list[str]) -> dict[str, dict[str, str]]:
        """Tranh nền cho từng khung: khung hình -> tên bối cảnh -> tệp."""
        shots = [
            {"id": f"{aspect} {who}", "prompt": _STYLE.format(place=place), "seed": 21,
             "width": 896 if aspect == "16:9" else 512,
             "height": 512 if aspect == "16:9" else 896}
            for aspect in aspects
            for who, place in (lesson.get("places") or {}).items()
        ]  # fmt: skip
        if not shots:
            return {}
        out = await self._ctx.call(
            "image.illustrate@1", {"checkpoint": "dreamshaper", "fast": True, "shots": shots}
        )
        drawn: dict[str, dict[str, str]] = {}
        for image in out["images"]:
            aspect, _, who = str(image["id"]).partition(" ")
            drawn.setdefault(aspect, {})[who] = str(image.get("path") or "")
        return drawn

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
            ErrorCode.INTERNAL, "LessonAgent không hỗ trợ resume()", hint="Chạy lại bước này"
        )
