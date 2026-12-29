"""Khung ChatGPT ở Cài đặt (ADR-0051): trang web lạ không bấm được, công tắc mặc định tắt."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.paosd.chatgpt_routes import register_chatgpt_routes

_ACTION = {"X-PAOS-Action": "chatgpt"}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("PAOS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PAOS_AI_DIR", str(tmp_path / "ai"))
    monkeypatch.delenv("PAOS_CODEX", raising=False)
    app = FastAPI()
    register_chatgpt_routes(app)
    return TestClient(app)


def test_every_action_needs_the_header(client: TestClient) -> None:
    for step in ("install", "login", "test"):
        assert client.post(f"/v1/chatgpt/{step}").status_code == 403
    assert client.put("/v1/chatgpt", json={"all_screens": True}).status_code == 403
    assert client.get("/v1/chatgpt").json()["all_screens"] is False


def test_the_switch_is_remembered(client: TestClient) -> None:
    start = client.get("/v1/chatgpt").json()
    assert (start["installed"], start["signed_in"], start["all_screens"]) == (False, False, False)
    client.put("/v1/chatgpt", json={"all_screens": True}, headers=_ACTION)
    assert client.get("/v1/chatgpt").json()["all_screens"] is True


def test_testing_without_the_tool_explains_what_is_missing(client: TestClient) -> None:
    answer = client.post("/v1/chatgpt/test", headers=_ACTION)
    assert answer.status_code == 502
    assert "Chưa cài" in answer.json()["detail"]
