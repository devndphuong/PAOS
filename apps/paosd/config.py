"""Cấu hình đường dẫn/nơi lưu dữ liệu của PAOS (ADR-0038).

Thứ tự ưu tiên cho mỗi khóa: biến môi trường `PAOS_*` > file cấu hình người dùng > mặc định.
File cấu hình: `~/.paos/config.json` (đổi bằng biến `PAOS_CONFIG`). Sửa được bằng
`paosctl config set` hoặc màn "Cài đặt" trên giao diện; đổi `data_dir`/`port` cần khởi động lại
paosd. Chỉ dùng thư viện chuẩn, không phụ thuộc kernel.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

REPO_ROOT = Path(__file__).resolve().parents[2]

# khóa -> (biến môi trường, mô tả tiếng Việt, cần khởi động lại?)
KEYS: dict[str, tuple[str, str, bool]] = {
    "data_dir": (
        "PAOS_DATA_DIR",
        "Thư mục gốc lưu TẤT CẢ dữ liệu: cơ sở dữ liệu, sản phẩm (video, kịch bản…), plugin.",
        True,
    ),
    "docs_dir": (
        "PAOS_DOCS_DIR",
        "Thư mục tài liệu riêng để PAOS tra cứu offline khi nghiên cứu chủ đề.",
        True,
    ),
    "port": ("PAOS_PORT", "Cổng của giao diện/API (chỉ nghe ở 127.0.0.1).", True),
    "searxng_url": (
        "PAOS_SEARXNG_URL",
        "Địa chỉ SearXNG chạy trên máy bạn (tùy chọn, để tìm web).",
        True,
    ),
    "backup_dir": (
        "PAOS_BACKUP_DIR",
        "Nơi để bản sao lưu hằng ngày. Nên chọn ổ khác với thư mục dữ liệu, phòng khi hỏng ổ.",
        True,
    ),
    "timezone": (
        "PAOS_TIMEZONE",
        "Múi giờ cho lịch chạy và cửa sổ thời gian, vd Asia/Tokyo. Trống = giờ của máy.",
        False,
    ),
}
DEFAULTS: dict[str, Any] = {
    "data_dir": str(REPO_ROOT / "workspace"),
    "docs_dir": "",
    "port": 8787,
    "searxng_url": "",
    "backup_dir": "",
    "timezone": "",
}


def zone(name: str = "") -> tzinfo:
    """Múi giờ theo tên; trống thì theo cấu hình, rồi tới giờ của máy."""
    name = name or str(resolve().values["timezone"])
    if not name:
        return datetime.now().astimezone().tzinfo or UTC
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Không có múi giờ '{name}' (vd đúng: Asia/Tokyo)") from exc


def config_path() -> Path:
    return Path(os.environ.get("PAOS_CONFIG") or Path.home() / ".paos" / "config.json")


def read_file() -> dict[str, Any]:
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if k in KEYS} if isinstance(data, dict) else {}


def write_file(values: dict[str, Any]) -> Path:
    unknown = set(values) - set(KEYS)
    if unknown:
        raise ValueError(f"Khóa không hợp lệ: {', '.join(sorted(unknown))}")
    merged = {**read_file(), **values}
    merged = {k: v for k, v in merged.items() if v not in ("", None)}  # rỗng = về mặc định
    if "port" in merged:
        merged["port"] = int(merged["port"])
        if not 1024 <= merged["port"] <= 65535:  # noqa: PLR2004
            raise ValueError("Cổng phải trong khoảng 1024-65535")
    if "timezone" in merged:
        zone(str(merged["timezone"]))
    for key in ("data_dir", "docs_dir", "backup_dir"):
        if key in merged:
            p = Path(str(merged[key])).expanduser()
            if not p.is_absolute():
                raise ValueError(f"'{key}' phải là đường dẫn tuyệt đối (vd D:\\Dl\\PAOS\\DB)")
            merged[key] = str(p)
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


@dataclass(frozen=True)
class Resolved:
    values: dict[str, Any]
    sources: dict[str, str]  # khóa -> "env" | "file" | "default"

    @property
    def data_dir(self) -> Path:
        return Path(str(self.values["data_dir"]))

    @property
    def db_path(self) -> Path:
        return self.data_dir / ".paos" / "state.db"

    @property
    def backup_dir(self) -> Path | None:
        raw = str(self.values["backup_dir"])
        return Path(raw) if raw else None

    @property
    def port(self) -> int:
        return int(self.values["port"])


def resolve() -> Resolved:
    from_file = read_file()
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    for key, (env, _desc, _restart) in KEYS.items():
        if os.environ.get(env):
            values[key], sources[key] = os.environ[env], "env"
        elif key in from_file:
            values[key], sources[key] = from_file[key], "file"
        else:
            values[key], sources[key] = DEFAULTS[key], "default"
    return Resolved(values, sources)


def apply_to_environment(cfg: Resolved) -> None:
    """Đẩy cấu hình xuống biến môi trường cho các provider đọc env (docsearch, searxng)."""
    for key in ("data_dir", "docs_dir", "searxng_url"):
        env = KEYS[key][0]
        if cfg.values[key] and not os.environ.get(env):
            os.environ[env] = str(cfg.values[key])


def describe(cfg: Resolved | None = None) -> dict[str, Any]:
    cfg = cfg or resolve()
    data = cfg.data_dir
    return {
        "config_file": str(config_path()),
        "items": [
            {
                "key": k,
                "value": cfg.values[k],
                "source": cfg.sources[k],
                "env": KEYS[k][0],
                "description": KEYS[k][1],
                "needs_restart": KEYS[k][2],
                "default": DEFAULTS[k],
            }
            for k in KEYS
        ],
        "derived": {
            "database": str(cfg.db_path),
            "artifacts": str(data / "artifacts"),
            "plugins": str(data / "plugins"),
            "exports": str(data),
        },
    }
