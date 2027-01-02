"""Màn Hoạt hình kể chuyện (ADR-0053): lựa chọn khớp agent, dự án lưu được, file an toàn."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.paosd.media_store import MediaError, MediaStore
from apps.paosd.review_routes import register_review_routes
from apps.paosd.toon_routes import register_toon_routes

_UI = Path(__file__).parents[2] / "apps" / "paosd" / "ui"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("PAOS_AI_DIR", str(tmp_path / "ai"))
    app = FastAPI()
    register_toon_routes(app)
    register_review_routes(app, tmp_path)
    return TestClient(app)


def test_the_screen_offers_what_the_agent_can_do(client: TestClient) -> None:
    out = client.get("/v1/toon/options").json()
    assert len(out["forms"]) == 10
    assert {x["id"] for x in out["languages"]} == {"vi", "en", "ja", "ko", "zh"}
    assert out["defaults"]["style"] == "anime3d"
    assert all(out["voices"][x["id"]] for x in out["languages"])
    assert not any(out["ready"].values())  # thư mục trống: nói thật là chưa cài gì
    for style in out["styles"]:
        assert (_UI / "toon" / f"{style['id']}.jpg").is_file()


def test_unknown_voices_are_refused(client: TestClient) -> None:
    assert client.get("/v1/toon/voices/ja/khong-co/sample").status_code == 404
    assert client.get("/v1/toon/voices/xx/st:F1/sample").status_code == 404


def test_a_project_survives_a_restart(client: TestClient) -> None:
    body = {"id": "tn-abc-123", "title": "T", "text": "x", "settings": {"form": "news"},
            "script": {"lines": []}, "confirmed": {}}  # fmt: skip
    assert client.put("/v1/toons/tn-abc-123", json=body).status_code == 200
    assert client.get("/v1/toons/tn-abc-123").json()["settings"]["form"] == "news"
    assert client.get("/v1/toons").json()[0]["form"] == "news"
    assert client.get("/v1/reviews").json() == []


def test_pictures_come_only_from_the_library(tmp_path: Path) -> None:
    media = MediaStore(tmp_path)
    media.root.mkdir(parents=True)
    (media.root / "binh.png").write_bytes(b"x")
    ask = {
        "toon": {"mode": "make", "project": {"settings": {"picture": "binh.png", "music": "auto"}}}
    }
    assert list(media.resolve_spec(ask)["files"]) == ["binh.png"]
    ask["toon"]["project"]["settings"]["picture"] = "../secret.png"  # type: ignore[index]
    with pytest.raises(MediaError):
        media.resolve_spec(ask)


def test_a_pasted_brief_is_understood_without_any_model(client: TestClient) -> None:
    text = "Làm hội thoại\nLan: こんにちは。\nXin chào.\nMinh: どうも。\nChào cậu."
    got = client.post("/v1/toon/understand", json={"text": text}).json()
    assert got["settings"]["language"] == "ja"
    assert got["text"] == "Lan: Xin chào\nMinh: Chào cậu"
    assert client.post("/v1/toon/understand", json={"text": ""}).status_code == 422
    ids = {x["id"] for x in client.get("/v1/toon/options").json()["styles"]}
    assert "puppet" not in ids  # chưa có bảng nhân vật trên máy thì không mời chọn
