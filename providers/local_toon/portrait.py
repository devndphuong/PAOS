"""Ảnh xem trước nhân vật và hành động cho thư viện (ADR-0054).

`python -m providers.local_toon.portrait job.json`: {"items": [{"person", "out", "act", "emotion",
"action"}], "width", "height"}. Chạy trong tiến trình riêng vì cần ngữ cảnh đồ họa của mình."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from providers.local_studio.gfx import Canvas
from providers.local_toon.blocking import State
from providers.local_toon.gl3d import camera
from providers.local_toon.stage3d import Stage3D


def _job(item: dict[str, Any], width: int, height: int) -> dict[str, Any]:
    count = 240
    line = {
        "n": 1, "speaker": item["person"]["name"], "to": "", "start": 0.0, "end": 3.0,
        "emotion": item.get("emotion") or "happy", "listener": "neutral",
        "action": item.get("action") or "none", "open": [0.0] * count, "wide": [0.0] * count,
        "stress": [0.4] * count, "chunks": [], "spoken": "", "original": "",
    }  # fmt: skip
    return {
        "style": "anime3d", "energy": 1.0, "subtitles": False, "captions": {}, "cards": [],
        "language": "vi", "characters": [item["person"]], "places": [{"id": "p"}], "lines": [line],
        "scenes": [{"place": "p", "start": 0.0, "end": 3.0, "people": [item["person"]["name"]]}],
        "width": width, "height": height, "fps": 30,
    }  # fmt: skip


def render(items: list[dict[str, Any]], width: int, height: int) -> None:
    surface = Canvas(width, height)
    for item in items:
        stage = Stage3D(_job(item, width, height), surface)
        scene = stage.scenes[0]
        name = item["person"]["name"]
        body, wig = scene["bodies"][name], scene["wigs"].get(name)
        now = State(**(item.get("act") or {}))
        for i in range(36):
            pose = scene["actors"][name].pose(0.2 + i / 30)
            pose.lids = 1.0
            for part in (wig, body):
                if part is not None:
                    part.pose(pose, 1 / 30, math.radians(24), now)
        if wig is not None:
            wig.wear_on(body)
        whole = bool(item.get("whole"))
        tall = 2.05 if whole else 0.62 * body.size
        look = np.array([0.0, tall * 0.48 if whole else stage._top(body, now) - 0.02, 0.0])
        cam = camera(look, 0.1, 0.03, tall, width / height)
        paint = {**stage.paint[name], **({"wig_on": (wig, stage.wigs[name])} if wig else {})}
        light = stage._light({"id": "p"})
        things = stage._things(scene, [name], 0.5)
        things += [(s, np.eye(4) if s != "chair" else _seat(body)) for s in item.get("sets") or []]
        surface._gr.flushAndSubmit()
        layer = stage.painter
        layer.draw(0, [(body, stage.meshes[name], paint)], cam, light, things)
        raw = np.frombuffer(layer.layers[0].read(components=4), np.uint8)
        image = raw.reshape(height, width, 4)[::-1]
        surface._gr.resetContext()
        Image.fromarray(image).save(item["out"])


def _seat(body: Any) -> Any:
    place = np.eye(4)
    place[:3, :3] = body._root_turn
    place[:3, 3] = -body._root_turn @ np.array([0.0, 0.0, 0.34])
    return place


def main() -> None:
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    render(spec["items"], int(spec.get("width") or 360), int(spec.get("height") or 440))


if __name__ == "__main__":
    main()
