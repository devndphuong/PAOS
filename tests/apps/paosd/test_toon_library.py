"""Thư viện màn Hoạt hình: lưu nhân vật, và đường dẫn lạ không lọt vào hệ thống tệp."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.paosd import toon_library


@pytest.fixture
def web(tmp_path: Path) -> TestClient:
    app = FastAPI()
    toon_library.register_library_routes(app, tmp_path)
    return TestClient(app)


_ONE = {"id": "nv-abc-123", "name": "Bà Nội", "gender": "female", "age": "elder",
        "look": {"hair": "bun", "model": "grandmother"}}  # fmt: skip


def test_a_saved_character_comes_back_the_same(web: TestClient) -> None:
    assert web.put("/v1/toon/cast/nv-abc-123", json=_ONE).status_code == 200
    saved = web.get("/v1/toon/cast").json()
    assert [x["name"] for x in saved] == ["Bà Nội"]
    assert saved[0]["look"]["model"] == "grandmother"
    web.delete("/v1/toon/cast/nv-abc-123")
    assert web.get("/v1/toon/cast").json() == []


def test_bad_ids_and_bodies_are_refused(web: TestClient) -> None:
    assert web.put("/v1/toon/cast/nv-khac-999", json=_ONE).status_code == 400
    assert web.put("/v1/toon/cast/nv-abc-123", json={**_ONE, "age": "già"}).status_code == 422
    assert web.get("/v1/toon/progress/..%5Cx").status_code in (400, 404)
    assert web.get("/v1/toon/models/khong-co.png").status_code == 404


def test_a_pasted_translation_can_be_checked_before_use(web: TestClient) -> None:
    body = {"text": "An: Xin chào", "translation": "こんにちは", "language": "ja"}
    found = web.post("/v1/toon/bilingual", json=body).json()
    assert (found["ready"], found["done"]) == (True, 1)
    assert web.post("/v1/toon/bilingual", json={**body, "language": "vi"}).status_code == 422
