"""LocalTryOnAdapter — `image.tryon@1`: (người mẫu AI hoặc ảnh người thật) mặc thử món đồ.

Chạy `worker.py` bằng Python của venv riêng (có PyTorch); paosd không nạp torch. Kết quả nhớ theo
(ảnh đồ, người mẫu, loại, seed) nên bấm lại không phải chờ lần nữa."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from providers import keepwarm
from providers import media_common as mc
from providers.local_studio import classify
from providers.local_tryon import install
from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_WORKER = Path(__file__).parent / "worker.py"
_TIMEOUT = 3600
_SCENE = (
    "standing straight facing the camera, arms relaxed slightly away from the body, {outfit}, "
    "light grey seamless studio backdrop, soft studio lighting, fashion lookbook photograph, "
    "full body from head to shoes, sharp focus, photorealistic"
)
# người mẫu vẽ sẵn: mô tả cố định — người lớn, mặc đồ đơn giản để dễ thay
PEOPLE: dict[str, str] = {
    "female": "a 25 year old vietnamese woman fashion model, "
    + _SCENE.format(outfit="plain white t-shirt, straight blue jeans, white sneakers"),
    "male": "a 27 year old vietnamese man fashion model, "
    + _SCENE.format(outfit="plain white t-shirt, straight dark trousers, white sneakers"),
}
CATEGORIES = {"ao": "tops", "quan": "bottoms", "vay": "one-pieces"}


def cache_dir() -> Path:
    base = os.environ.get("PAOS_DATA_DIR")
    path = Path(base) / "cache" / "tryon" if base else Path(tempfile.gettempdir()) / "paos-tryon"
    path.mkdir(parents=True, exist_ok=True)
    return path


def plan(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], Path, Path]:
    """(việc cần chạy, ảnh người, ảnh mặc thử). Phần đã có trong cache thì không chạy lại."""
    garment = Path(str(payload["garment"]))
    category = CATEGORIES.get(str(payload.get("category") or "ao"))
    if category is None:
        raise ProviderError(
            ErrorCode.INVALID_INPUT,
            "Mặc thử chỉ hỗ trợ áo, quần và váy",
            hint="Chọn loại Áo, Quần hoặc Váy",
        )
    seed = int(payload.get("seed") or 1)
    tasks: list[dict[str, Any]] = []
    if payload.get("person"):
        person = Path(str(payload["person"]))
        # không bao giờ thay quần áo trên ảnh người có thể dưới 18; không kiểm được thì cũng không
        if classify.looks_underage(person) is not False:
            raise ProviderError(
                ErrorCode.CONTENT_BLOCKED,
                "Không mặc thử trên ảnh này: người trong ảnh có vẻ dưới 18 tuổi",
                hint="Dùng ảnh người lớn đã đồng ý, hoặc chọn người mẫu AI",
            )
        identity = person.read_bytes()
    else:
        who = str(payload.get("model") or "female")
        prompt = PEOPLE.get(who, PEOPLE["female"])
        identity = f"{who}|{seed}|{prompt}".encode()
        person = cache_dir() / f"nguoi-{hashlib.sha256(identity).hexdigest()[:20]}.png"
        if not person.is_file():
            tasks.append({"kind": "person", "prompt": prompt, "seed": seed, "out": str(person)})
    key = hashlib.sha256(garment.read_bytes() + identity + f"|{category}|{seed}".encode())
    dressed = cache_dir() / f"mac-{key.hexdigest()[:20]}.png"
    if not dressed.is_file():
        tasks.append(
            {
                "kind": "tryon",
                "person": str(person),
                "garment": str(garment),
                "category": category,
                "garment_type": str(
                    payload.get("garment_type")
                    or ("model" if classify.is_worn(garment) else "flat-lay")
                ),
                "seed": seed,
                "out": str(dressed),
            }
        )
    return tasks, person, dressed


def _run(tasks: list[dict[str, Any]]) -> None:
    root = mc.ai_dir()
    work = mc.new_work_dir()
    spec = work / "tryon.json"
    spec.write_text(json.dumps({"root": str(root), "tasks": tasks}), encoding="utf-8")
    keepwarm.ARTIST.stop()  # mặc thử cần gần hết 4 GB VRAM
    code, err = mc.run(
        [str(install.venv_python(root)), str(_WORKER), str(spec)], cwd=work, timeout=_TIMEOUT
    )
    shutil.copyfile(spec, cache_dir() / "lan-chay-cuoi.json")
    if code != 0 or not all(Path(t["out"]).is_file() for t in tasks):
        raise RuntimeError(f"mã {code}: {err[-900:]}")


class LocalTryOnAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        if mc.stub_only() or not install.installed(mc.ai_dir()):
            return Health(healthy=False, detail="Chưa cài người mẫu AI (paosctl ai setup)")
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=300_000, confidence=0.3)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        try:
            tasks, person, dressed = await asyncio.to_thread(plan, payload)
            if tasks:
                await asyncio.to_thread(_run, tasks)
        except (OSError, RuntimeError) as exc:
            raise ProviderError(
                ErrorCode.INTERNAL,
                f"Mặc thử lỗi: {exc}",
                hint="Đóng bớt ứng dụng nặng rồi thử lại; ảnh sản phẩm nên trải phẳng, nền trơn",
            ) from exc
        return {
            "image": {"path": str(dressed)},
            "person": {"path": str(person)},
            "meta": {"cached": not tasks},
        }

    async def cancel(self, call_id: str) -> None:
        pass
