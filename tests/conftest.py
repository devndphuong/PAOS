"""Test luôn dùng provider stub tất định: tắt các provider dựng video/ảnh/giọng THẬT (ffmpeg,
Piper) dù máy dev có cài chúng — test không được phụ thuộc công cụ cài trên máy."""

from __future__ import annotations

import os

os.environ["PAOS_STUB_ONLY"] = "1"
os.environ["PAOS_ALLOWED_HOSTS"] = "test,testserver"  # tên máy giả của httpx/TestClient
os.environ["PAOS_TIMEZONE"] = "UTC"  # test không phụ thuộc giờ của máy chạy
