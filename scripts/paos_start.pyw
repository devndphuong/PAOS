"""Windows gọi tệp này lúc đăng nhập (bật ở Cài đặt, ADR-0066): chạy PAOS ngầm, không mở cửa sổ."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from apps.paosctl.__main__ import start_in_background  # noqa: E402

start_in_background()
