"""Nối ChatGPT (ADR-0051): không đường nào tốn tiền, lỗi nói rõ, công tắc mọi màn mặc định tắt."""

from __future__ import annotations

from pathlib import Path

import pytest

from providers.chatgpt import adapter, codex
from providers.chatgpt.adapter import ChatGptAdapter
from providers.chatgpt_all.adapter import ChatGptAllAdapter
from sdk.provider import ErrorCode


@pytest.fixture(autouse=True)
def _own_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAOS_AI_DIR", str(tmp_path / "ai"))
    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("PAOS_CODEX", raising=False)
    monkeypatch.delenv("PAOS_STUB_ONLY", raising=False)


def test_paid_keys_never_reach_the_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN"):
        monkeypatch.setenv(name, "khoa-tra-tien")
    assert "khoa-tra-tien" not in codex.environment().values()
    line = " ".join(adapter.command(Path("codex"), Path("w"), True))
    assert 'forced_login_method="chatgpt"' in line
    assert "--sandbox read-only" in line
    assert "--disable shell_tool" in line


def test_answers_are_forced_into_the_whole_shape() -> None:
    inner = {"type": "object", "properties": {"n": {"type": "integer"}}}
    strict = adapter.strict_schema(
        {"type": "object", "properties": {"rows": {"type": "array", "items": inner}}}
    )
    assert strict["required"] == ["rows"]
    assert strict["properties"]["rows"]["items"]["additionalProperties"] is False


def test_errors_are_explained() -> None:
    code, message, _ = adapter.explain("You've hit your usage limit.")
    assert code == ErrorCode.RESOURCE_EXHAUSTED
    assert "hết lượt" in message
    assert "đăng nhập" in adapter.explain("Error: Not logged in.")[1]


async def test_it_is_off_until_installed_signed_in_and_allowed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert "Chưa cài" in (await ChatGptAdapter().health()).detail
    exe = tmp_path / "codex.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("PAOS_CODEX", str(exe))
    monkeypatch.setattr(codex, "signed_in", lambda: False)
    assert "Chưa đăng nhập" in (await ChatGptAdapter().health()).detail
    monkeypatch.setattr(codex, "signed_in", lambda: True)
    assert (await ChatGptAdapter().health()).healthy
    assert not (await ChatGptAllAdapter().health()).healthy
    codex.remember(all_screens=True)
    assert (await ChatGptAllAdapter().health()).healthy
