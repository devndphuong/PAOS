"""`text.assist@1` — nhờ ChatGPT (tài khoản của người dùng, gói Free cũng được) qua Codex CLI.

Codex là tác tử biết chạy lệnh, còn ở đây chỉ cần chữ: tắt công cụ, thư mục rỗng,
sandbox chỉ đọc."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from providers import media_common as mc
from providers.chatgpt import codex
from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_TIMEOUT_S = 420
_TOOLS_OFF = (
    "shell_tool",
    "unified_exec",
    "apps",
    "plugins",
    "multi_agent",
    "browser_use",
    "computer_use",
    "image_generation",
    "hooks",
)
_LIMIT_WORDS = ("usage limit", "rate limit", "limit reached", "quota", "out of credits", "429")
_LOGIN_WORDS = ("not logged in", "401", "unauthorized", "log in", "login", "sign in")


def strict_schema(schema: Any) -> Any:
    """Khuôn trả lời của OpenAI đòi mọi khóa đều bắt buộc và không nhận khóa lạ."""
    if isinstance(schema, list):
        return [strict_schema(x) for x in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: strict_schema(v) for k, v in schema.items()}
    if out.get("type") == "object" and isinstance(out.get("properties"), dict):
        out["additionalProperties"] = False
        out["required"] = list(out["properties"])
    return out


def explain(text: str) -> tuple[ErrorCode, str, str]:
    low = text.lower()
    if any(w in low for w in _LIMIT_WORDS):
        return (
            ErrorCode.RESOURCE_EXHAUSTED,
            "ChatGPT đã hết lượt miễn phí lúc này",
            "Đợi hạn mức được làm mới, hoặc dùng mô hình trên máy",
        )
    if any(w in low for w in _LOGIN_WORDS):
        return (
            ErrorCode.PROVIDER_DOWN,
            "Chưa đăng nhập ChatGPT hoặc phiên đăng nhập đã hết",
            "Vào Cài đặt, bấm Đăng nhập ChatGPT",
        )
    return ErrorCode.PROVIDER_DOWN, f"ChatGPT không trả lời: {text.strip()[-300:]}", "Thử lại sau"


def command(exe: Path, work: Path, with_schema: bool) -> list[str]:
    cmd = [str(exe), "exec", *codex.CHATGPT_ONLY, "--ephemeral", "--ignore-user-config"]
    cmd += ["--ignore-rules", "--skip-git-repo-check", "--sandbox", "read-only"]
    cmd += ["--web-search", "disabled", "--effort", "low", "--color", "never", "--json"]
    for name in _TOOLS_OFF:
        cmd += ["--disable", name]
    if with_schema:
        cmd += ["--output-schema", str(work / "schema.json")]
    return [*cmd, "-C", str(work / "empty"), "-o", str(work / "answer.txt"), "-"]


def _usage(stdout: str) -> dict[str, int]:
    for line in reversed(stdout.splitlines()):
        try:
            used = json.loads(line).get("usage")
        except (ValueError, AttributeError):
            continue
        if isinstance(used, dict):
            return {
                "in_tokens": int(used.get("input_tokens") or 0),
                "out_tokens": int(used.get("output_tokens") or 0),
            }
    return {}


def _ask(payload: dict[str, Any]) -> dict[str, Any]:
    exe = codex.binary()
    if exe is None:
        raise ProviderError(
            ErrorCode.PROVIDER_DOWN,
            "Chưa cài Codex CLI",
            retryable=True,
            hint="Vào Cài đặt, bấm Cài",
        )
    work = mc.new_work_dir()
    (work / "empty").mkdir()
    schema = payload.get("json_schema")
    if schema:
        (work / "schema.json").write_text(json.dumps(strict_schema(schema)), encoding="utf-8")
    rule = "Trả lời trực tiếp bằng chữ. Không chạy lệnh, không đọc file, không tìm web."
    prompt = "\n\n".join(x for x in (rule, payload.get("system"), payload["prompt"]) if x)
    try:
        done = subprocess.run(  # noqa: S603 — lệnh cố định, nội dung đi qua stdin
            command(exe, work, bool(schema)),
            input=prompt,
            env=codex.environment(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_TIMEOUT_S,
            creationflags=0x08000000 if sys.platform == "win32" else 0,
            check=False,
        )
        answer = work / "answer.txt"
        text = answer.read_text(encoding="utf-8").strip() if answer.is_file() else ""
    except subprocess.TimeoutExpired as exc:
        codex.note_result("quá lâu không trả lời")
        raise ProviderError(
            ErrorCode.PROVIDER_TIMEOUT,
            "ChatGPT quá lâu không trả lời",
            retryable=True,
            hint="Thử lại sau",
        ) from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)  # nội dung của người dùng không để lại trên đĩa
    if done.returncode != 0 or not text:
        code, message, hint = explain(done.stdout[-3000:] + "\n" + done.stderr[-1500:])
        codex.note_result(message)
        raise ProviderError(code, message, retryable=True, hint=hint)
    codex.note_result(None)
    return {"text": text, "usage": _usage(done.stdout), "meta": {"engine": "chatgpt"}}


class ChatGptAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        if mc.stub_only():
            return Health(healthy=False, detail="PAOS_STUB_ONLY")
        if codex.binary() is None:
            return Health(healthy=False, detail="Chưa cài Codex CLI (providers.chatgpt.codex)")
        if not await asyncio.to_thread(codex.signed_in):
            return Health(healthy=False, detail="Chưa đăng nhập ChatGPT (màn Cài đặt)")
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=25_000, confidence=0.5)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        return await asyncio.to_thread(_ask, payload)

    async def cancel(self, call_id: str) -> None:
        return None
