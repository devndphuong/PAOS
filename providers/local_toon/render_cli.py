"""`python -m providers.local_toon.render_cli spec.json` — dựng cảnh quay trong tiến trình riêng."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from providers import media_common as mc
from providers.local_toon.produce import render_shots


def main() -> None:
    ffmpeg = mc.find_tool("ffmpeg")
    if ffmpeg is None:
        raise SystemExit("thiếu ffmpeg")
    render_shots(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), ffmpeg)


if __name__ == "__main__":
    main()
