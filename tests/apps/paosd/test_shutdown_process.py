"""Tắt PAOS phải kết thúc TIẾN TRÌNH, kể cả khi trình duyệt còn đang tải dở video (ADR-0040)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

import httpx

_REPO_ROOT = Path(__file__).resolve().parents[3]


def _free_port() -> int:
    with closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_healthy(url: str) -> None:
    for _ in range(120):
        try:
            if httpx.get(f"{url}/v1/health", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.25)
    raise AssertionError("paosd không lên")


def test_stop_ends_the_process_while_a_download_is_stalled(tmp_path: Path) -> None:
    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    env = {
        **os.environ,
        "PAOS_PORT": str(port),
        "PAOS_DATA_DIR": str(tmp_path / "data"),
        "PAOS_CONFIG": str(tmp_path / "config.json"),
    }
    daemon = subprocess.Popen(
        [sys.executable, "-m", "apps.paosd"],
        cwd=_REPO_ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_healthy(url)
        httpx.put(f"{url}/v1/media/lon.mp4", content=b"0" * 20_000_000, timeout=30)
        with closing(socket.create_connection(("127.0.0.1", port))) as stalled:
            request = f"GET /v1/media/lon.mp4/raw HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n"
            stalled.sendall(request.encode())
            stalled.recv(100)  # tải dở rồi ngừng đọc, như video đang tạm dừng
            httpx.post(f"{url}/v1/restart", params={"stop_only": "true"}, timeout=10)
            daemon.wait(timeout=20)
    finally:
        daemon.kill()
