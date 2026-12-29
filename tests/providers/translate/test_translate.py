"""Máy dịch trên máy: đề bài, chọn mô hình, và luôn ép chữ trọn vẹn (ADR-0055)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from providers.local_translate import adapter, engine
from sdk.provider import ProviderError


def test_the_prompt_keeps_background_first_and_the_line_last() -> None:
    text = adapter.prompt(
        {
            "text": "Mai gặp nhé",
            "target": "ja",
            "background": "Characters: A.",
            "terms": [{"from": "Mai", "to": "明日"}],
        }
    )
    assert text.startswith("[Background Information]\nCharacters: A.")
    assert "Mai translates to 明日" in text
    assert text.endswith("[Source Text]\nMai gặp nhé")


def test_the_big_model_translates_and_the_small_one_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine.mc, "ai_dir", lambda: tmp_path)
    monkeypatch.setattr(engine, "folder", lambda: tmp_path)
    assert engine.installed() is None
    (tmp_path / "hy-mt3").mkdir()
    engine.LIGHT.path.touch()
    assert engine.installed() is engine.LIGHT
    engine.BEST.path.touch()
    assert engine.installed() is engine.BEST
    assert engine.installed(quick=True) is engine.LIGHT


def test_every_answer_must_be_whole_characters(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: dict[str, Any] = {}

    class _Reply:
        status_code = 200

        @staticmethod
        def json() -> dict[str, str]:
            return {"content": " 売上 "}

    def post(_url: str, **more: Any) -> _Reply:
        sent.update(more["json"])
        return _Reply()

    server = engine.Server(engine.BEST)
    monkeypatch.setattr(server, "_ensure", lambda: None)
    monkeypatch.setattr(engine.httpx, "post", post)
    assert server.say("x", 0) == "売上"
    assert sent["grammar"].startswith("root ::=")
    assert sent["temperature"] == 0


def test_a_missing_model_says_how_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine, "installed", lambda _quick=False: None)
    ask = adapter.LocalTranslateAdapter().invoke(
        "text.translate@1", {"text": "a", "target": "ja"}, None
    )  # type: ignore[arg-type]
    with pytest.raises(ProviderError) as caught:
        asyncio.run(ask)
    assert "install" in caught.value.hint


def test_the_graphics_card_is_never_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-0058: đưa mô hình ngôn ngữ lên card đã làm Windows sập màn hình xanh."""
    started: list[Any] = []

    class _Dead:
        def __init__(self, cmd: list[str], **more: Any) -> None:
            started.append((cmd, more["env"]))

        def poll(self) -> int:
            return 1

    monkeypatch.setenv("GGML_BACKEND_PATH", "x")
    monkeypatch.setattr(engine, "folder", lambda: tmp_path)
    monkeypatch.setattr(engine.subprocess, "Popen", _Dead)
    server = engine.Server(engine.LIGHT)
    monkeypatch.setattr(server, "_answers", lambda: False)
    with pytest.raises(RuntimeError):
        server._ensure()
    cmd, env = started[0]
    assert cmd[cmd.index("--device") + 1] == "none"
    assert "-ngl" not in cmd
    assert env["CUDA_VISIBLE_DEVICES"] == "-1"
    assert "GGML_BACKEND_PATH" not in env
