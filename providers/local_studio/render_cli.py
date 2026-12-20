"""`python -m providers.local_studio.render_cli job.json` — dựng trong tiến trình riêng.

Ngữ cảnh GPU không dính vào paosd, sập cũng không kéo theo."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from providers import media_common as mc
from providers.local_studio.gfx import render_scene


def main() -> None:
    spec_path = Path(sys.argv[1])
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    ffmpeg = mc.find_tool("ffmpeg")
    if ffmpeg is None:
        raise SystemExit("thiếu ffmpeg")
    kind = spec.get("kind") or "scene"
    result: dict[str, Any]
    if kind == "promo":
        from providers.local_studio import promo  # noqa: PLC0415

        promo.render_promos(spec["job"], ffmpeg)
        result = {}
    elif kind == "film":
        from providers.local_studio import film  # noqa: PLC0415

        film.render_segments(spec["job"], ffmpeg)
        result = {}
    elif kind == "scene":
        result = {"warnings": render_scene(spec["job"], ffmpeg, Path(spec["out"]))}
    else:
        from providers.local_studio import lookbook  # noqa: PLC0415

        if kind == "lookbook":
            result = lookbook.render_video(spec["job"], ffmpeg, Path(spec["out"]))
        else:
            result = lookbook.render_boards(spec["job"], Path(spec["out"]))
    spec_path.with_suffix(".result.json").write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main()
