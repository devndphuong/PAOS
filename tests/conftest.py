"""Test luôn dùng provider stub tất định: tắt các provider dựng video/ảnh/giọng THẬT (ffmpeg,
Piper) dù máy dev có cài chúng — test không được phụ thuộc công cụ cài trên máy."""

from __future__ import annotations

import os

os.environ["PAOS_STUB_ONLY"] = "1"
