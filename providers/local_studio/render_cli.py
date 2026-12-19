"""`python -m providers.local_studio.render_cli job.json` — dựng một cảnh trong tiến trình riêng."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from providers import media_common as mc
from providers.local_studio.gfx import render_scene


def main() -> None:
    spec_path = Path(sys.argv[1])
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    ffmpeg = mc.find_tool("ffmpeg")
    if ffmpeg is None:
        raise SystemExit("thiếu ffmpeg")
    warnings = render_scene(spec["job"], ffmpeg, Path(spec["out"]))
    spec_path.with_suffix(".result.json").write_text(
        json.dumps({"warnings": warnings}), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
