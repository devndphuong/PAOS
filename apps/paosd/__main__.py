"""Entrypoint thật của paosd (doc 19 P-M0-5, lát 5c). `paosd` (`[project.scripts]`
ở pyproject.toml) trỏ vào `main()` ở đây."""

from __future__ import annotations

import asyncio
import subprocess
import sys

import uvicorn

from apps.paosd import config
from apps.paosd.wiring import build_daemon

_GRACEFUL_SEC = 3
_HOST = "127.0.0.1"
_restart_requested = False


async def _run() -> None:
    cfg = config.resolve()  # ADR-0038: env > ~/.paos/config.json > mặc định
    config.apply_to_environment(cfg)
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    daemon = await build_daemon(
        cfg.db_path, workspace_root=cfg.data_dir, backup_dir=cfg.backup_dir, housekeeping=True
    )
    server = uvicorn.Server(
        uvicorn.Config(
            daemon.app,
            host=_HOST,
            port=cfg.port,
            log_level="info",
            # Trình duyệt đang giữ video (tạm dừng) không bao giờ tự đóng kết nối: quá hạn này
            # thì cắt, nếu không tiến trình đã đóng cổng mà vẫn sống mãi.
            timeout_graceful_shutdown=_GRACEFUL_SEC,
        )
    )

    def _request_exit(restart: bool) -> None:
        global _restart_requested  # noqa: PLW0603
        _restart_requested = restart
        server.should_exit = True  # dừng êm: uvicorn đóng xong mới tới daemon.stop()

    daemon.app.state.request_exit = _request_exit
    try:
        # uvicorn.Server tự cài signal handler cho SIGINT/SIGTERM (cả Windows) —
        # serve() chỉ trả về sau khi nhận tín hiệu dừng, không cần tự bắt riêng.
        await server.serve()
    finally:
        await daemon.stop()


def main() -> None:
    asyncio.run(_run())
    if _restart_requested:  # nút "Áp dụng & khởi động lại" ở màn Cài đặt
        flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0
        subprocess.Popen(
            [sys.executable, "-m", "apps.paosd"],
            creationflags=flags,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=sys.platform != "win32",  # đóng Terminal không kéo PAOS tắt theo
        )


if __name__ == "__main__":
    main()
