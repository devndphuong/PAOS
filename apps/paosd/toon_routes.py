# ruff: noqa: RUF001 — câu đọc thử tiếng Trung dùng dấu câu toàn hình
"""Màn Hoạt hình kể chuyện (ADR-0053): các lựa chọn, tình trạng cài đặt và nghe thử giọng.

Danh sách hình thức, ngôn ngữ, phong cách đọc thẳng từ agent nên giao diện không bao giờ lệch với
thứ thật sự làm được."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from agents.dialogue.casting import VOICES
from agents.dialogue.forms import DEFAULT_FORM, FORMS, LENGTHS
from agents.dialogue.intake import understand
from agents.dialogue.language import LANGUAGES
from agents.dialogue.themes import DEFAULT_STYLE, PUPPET, STYLES, THEMES
from agents.lesson.troupe import PEOPLE
from apps.paosd import toon_library
from providers import media_common as mc
from providers.chatgpt import codex
from providers.local_illustrate.adapter import LocalIllustrateAdapter
from providers.local_lesson import cast as puppet
from providers.local_toon import cast3d, drawn
from providers.local_translate import engine as translator
from providers.local_voice import install as vietnamese
from providers.local_voice import polyglot
from providers.local_voice.adapter import LocalVoiceAdapter
from sdk.provider import CallContext, ProviderError

_SAY = {
    "vi": "Chào bạn, mình sẽ đồng hành cùng bạn trong câu chuyện này.",
    "en": "Hi there, I'll be with you through this whole story.",
    "ja": "こんにちは。この物語をご一緒します。",
    "ko": "안녕하세요. 이 이야기를 함께할게요.",
    "zh": "你好，我会陪你走完这个故事。",
}
_STYLE_NAMES = {
    "puppet": "Nhân vật truyền thống (như Giao việc)",
    "anime3d": "3D anime", "drawn": "Nhân vật vẽ sẵn", "classic": "Hoạt hình truyền thống",
    "anime": "2D anime", "cinematic": "2D điện ảnh", "comic": "Truyện tranh",
    "chibi": "Chibi", "watercolor": "Màu nước", "vector": "Vector phẳng",
}  # fmt: skip


def voice_list(language: str) -> list[dict[str, Any]]:
    out = []
    for gender in ("female", "male"):
        for i, (code, pitch) in enumerate(VOICES[language][gender], 1):
            own = f"{'Nữ' if gender == 'female' else 'Nam'} {i}"
            name = own if polyglot.engine_of(code) else code
            out.append({"id": code, "name": name, "gender": gender, "pitch": pitch})
    return out


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=60000)


def register_toon_routes(app: FastAPI) -> None:
    @app.post("/v1/toon/understand")
    async def read(body: Request) -> dict[str, Any]:
        """Đọc đề bài, trả lựa chọn cho từng bước. Không lưu gì, không hỏi mô hình."""
        return understand(body.text)

    @app.get("/v1/toon/options")
    async def options() -> dict[str, Any]:
        root, off = mc.ai_dir(), mc.stub_only()
        return {
            "forms": [
                {
                    "id": key, "name": f.name, "about": f.about,
                    "beats": [duty for _key, duty in f.beats], "theme": f.theme,
                    "facts_only": f.facts_only, "picture": "image" in f.cards,
                }
                for key, f in FORMS.items()
            ],
            "languages": [
                {"id": k, "name": x.name.removeprefix("tiếng ").capitalize(), "native": x.native}
                for k, x in LANGUAGES.items()
            ],
            "styles": [
                {
                    "id": k, "name": _STYLE_NAMES.get(k, k),
                    "image": "/v1/toon/models/group.png"
                    if k in ("drawn", PUPPET)
                    else f"toon/{k}.jpg",
                }
                for k in STYLES
                if (k != "drawn" or drawn.ready()) and (k != PUPPET or puppet.ready())
            ],
            "themes": [{"id": k, "name": t.name} for k, t in THEMES.items()],
            "lengths": list(LENGTHS),
            "library": toon_library.choices(),
            "voices": {k: voice_list(k) for k in LANGUAGES},
            "puppets": list(PEOPLE),
            "defaults": {
                "form": DEFAULT_FORM, "style": PUPPET if puppet.ready() else DEFAULT_STYLE,
            },
            "ready": {
                "voice_vi": not off and vietnamese.installed(root),
                "voice_other": not off and polyglot.installed(root),
                "cast3d": not off and cast3d.ready(),
                "art": (await LocalIllustrateAdapter().health()).healthy,
                "translator": not off and translator.installed() is not None,
                "chatgpt": not off and await asyncio.to_thread(codex.signed_in),
            },
        }  # fmt: skip

    @app.get("/v1/toon/voices/{language}/{voice}/sample")
    async def sample(language: str, voice: str) -> FileResponse:
        if language not in VOICES or voice not in {x["id"] for x in voice_list(language)}:
            raise HTTPException(status_code=404, detail="Không có giọng này")
        ask = {
            "voice": voice,
            "language": language,
            "scenes": [{"id": "s", "lines": [{"text": _SAY[language], "pause": 0.1}]}],
        }
        ctx = CallContext("voice-sample", "toon", None, None, None, "private", asyncio.Event())
        try:
            if mc.stub_only():
                raise HTTPException(status_code=409, detail="Đang chạy chế độ thử")
            out = await LocalVoiceAdapter().invoke("audio.narrate@1", ask, ctx)
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail=f"{exc.message}. {exc.hint}") from exc
        return FileResponse(out["scenes"][0]["path"], media_type="audio/wav")
