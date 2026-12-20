"""Người mẫu trong video ngắn (ADR-0048): cử động được và có mặt trong mọi mẫu."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_LIBS = all(importlib.util.find_spec(m) for m in ("skia", "PIL", "cv2", "numpy"))
pytestmark = pytest.mark.skipif(not _LIBS, reason="máy chưa có thư viện dựng hình")


def _person() -> object:
    """Hình người giả: đầu tròn, thân và chân là khối, nền trong suốt."""
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415

    rgba = np.zeros((500, 200, 4), np.uint8)
    cv2.circle(rgba, (100, 50), 40, (220, 180, 150, 255), -1)
    cv2.rectangle(rgba, (50, 90), (150, 280), (40, 90, 160, 255), -1)
    cv2.rectangle(rgba, (65, 280), (135, 499), (60, 60, 70, 255), -1)
    return rgba


def test_puppet_moves_the_model_without_breaking_its_shape() -> None:
    import numpy as np  # noqa: PLC0415

    from providers.local_studio.puppet import Puppet  # noqa: PLC0415

    puppet = Puppet(_person())
    first, later = puppet.frame(0.0), puppet.frame(0.5)
    assert first.shape == later.shape
    assert np.abs(first.astype(int) - later.astype(int)).mean() > 0.5  # có cử động
    solid = [(f[..., 3] > 127).sum() for f in (first, later)]
    assert abs(solid[0] - solid[1]) < 0.05 * solid[0]  # người không phình hay mất mảng


@pytest.mark.parametrize("animate", [True, False])
def test_every_template_draws_with_a_model(tmp_path: Path, animate: bool) -> None:
    import skia  # noqa: PLC0415
    from PIL import Image  # noqa: PLC0415

    from providers.local_studio import promo  # noqa: PLC0415
    from providers.local_studio.gfx import Fonts, to_skia  # noqa: PLC0415
    from providers.local_studio.puppet import Puppet  # noqa: PLC0415

    shirt = tmp_path / "ao.png"
    Image.new("RGB", (300, 360), (200, 40, 40)).save(shirt)
    assets = promo.Assets({"photos": [str(shirt)], "person": str(shirt)})
    assets.figure = to_skia(_person())  # CI không có mô hình tách người: gắn sẵn người đã tách
    assets.puppet = Puppet(_person()) if animate else None
    surface = skia.Surface(270, 480)
    for template, (seconds, _music) in promo.TEMPLATES.items():
        job = {
            "template": template,
            "width": 270,
            "height": 480,
            "duration": seconds,
            "beats": [i * 0.5 for i in range(int(seconds * 2) + 1)],
            "info": {"name": "Áo mẫu", "price": "1đ"},
        }
        for t in (0.2, seconds * 0.3, seconds * 0.55, seconds * 0.7, seconds - 0.5):
            with surface as c:
                promo.Promo(job, assets, c, Fonts()).draw(t)


@pytest.mark.parametrize(
    ("name", "animate"),
    [("nguoi-mau-ai-1.png", True), ("mac-thu-1.png", False), ("anh-cua-toi.jpg", False)],
)
async def test_only_machine_drawn_models_are_animated(name: str, animate: bool) -> None:
    from typing import Any  # noqa: PLC0415

    from agents.promo.agent import PromoAgent  # noqa: PLC0415

    seen: dict[str, Any] = {}

    class _Ctx:
        async def progress(self, *_args: Any) -> None:
            return None

        async def call(self, _capability: str, payload: dict[str, Any]) -> dict[str, Any]:
            seen.update(payload)
            return {"videos": []}

    agent = PromoAgent()
    await agent.initialize(_Ctx())  # type: ignore[arg-type]
    ask = {"photos": ["ao.jpg"], "person": name, "items": [{"template": "ootd"}]}
    plan = await agent.think({"promo": ask, "files": {"ao.jpg": "ao.jpg", name: name}})
    await agent.execute(plan)
    assert seen["animate"] is animate
