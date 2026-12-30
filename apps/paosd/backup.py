"""Sao lưu và khôi phục (doc 03 §5, ADR-0061).

Mỗi bản = một thư mục `<ngày-giờ>/` gồm `state.db` (chép nóng bằng SQLite backup API, đã kiểm toàn
vẹn) và `projects.zip` (dự án, nhân vật, quy trình đã lưu). Video, ảnh, cache KHÔNG nằm trong bản
sao: quá nặng và dựng lại được. Mặc định nằm cùng ổ với dữ liệu; đặt `backup_dir` sang ổ khác để
chống hỏng ổ."""

from __future__ import annotations

import re
import shutil
import sqlite3
import time
import zipfile
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from apps.paosd.tenancy import all_brand_dirs
from kernel import clock

KEEP = 14
EVERY = timedelta(hours=24)
PROJECT_DIRS = ("toons", "stories", "reviews", "toon-cast", "flows")
_STAMP = "%Y%m%d-%H%M%S"
_RENAME_TRIES = 10
_RENAME_WAIT_S = 0.3
_NAME = re.compile(r"\d{8}-\d{6}")


class BackupError(RuntimeError):
    pass


def _check(path: Path) -> None:
    with closing(sqlite3.connect(path)) as conn:
        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
    if result != "ok":
        raise BackupError(f"Bản sao cơ sở dữ liệu không toàn vẹn: {result}")


def _copy_db(source: Path, target: Path) -> None:
    uri = f"{source.resolve().as_uri()}?mode=ro"
    with (
        closing(sqlite3.connect(uri, uri=True)) as src,
        closing(sqlite3.connect(target)) as dst,
    ):
        src.backup(dst)
    _check(target)


def _set_aside(path: Path, target: Path) -> None:
    """Windows từ chối đổi tên file đang mở — đó cũng là thứ chặn việc khôi phục khi paosd còn chạy.
    Thử lại vài nhịp vì trình diệt virus hay giữ file thêm một lát sau khi paosd vừa tắt."""
    for left in reversed(range(_RENAME_TRIES)):
        try:
            path.rename(target)
        except PermissionError:
            if left == 0:
                raise
            time.sleep(_RENAME_WAIT_S)
        else:
            return


def _ours(name: str) -> bool:
    """`toons/a.json` hoặc `brands/<mã>/toons/a.json`; mọi thứ khác trong tệp nén đều bỏ qua."""
    parts = name.split("/")
    if parts[0] == "brands":
        parts = parts[2:]
    return len(parts) == 2 and parts[0] in PROJECT_DIRS and ".." not in name  # noqa: PLR2004


class BackupStore:
    """Hàm đồng bộ, gọi qua `asyncio.to_thread`."""

    def __init__(self, db_path: Path, data_dir: Path, backup_dir: Path | None = None) -> None:
        self._db = db_path
        self._data = data_dir
        self.root = backup_dir or db_path.parent / "backups"

    def list(self) -> list[dict[str, Any]]:
        if not self.root.is_dir():
            return []
        done = [d for d in self.root.iterdir() if _NAME.fullmatch(d.name)]
        return [
            {"name": d.name, "bytes": sum(f.stat().st_size for f in d.iterdir()), "path": str(d)}
            for d in sorted(done, reverse=True)
        ]

    def due(self) -> bool:
        newest = next(iter(self.list()), None)
        if newest is None:
            return True
        made = datetime.strptime(newest["name"], _STAMP).replace(tzinfo=clock.now().tzinfo)
        return clock.now() - made >= EVERY

    def create(self) -> dict[str, Any]:
        name = clock.now().strftime(_STAMP)
        partial = self.root / f"{name}.part"
        shutil.rmtree(partial, ignore_errors=True)
        partial.mkdir(parents=True)
        try:
            _copy_db(self._db, partial / "state.db")
            with zipfile.ZipFile(partial / "projects.zip", "w", zipfile.ZIP_DEFLATED) as out:
                for root in all_brand_dirs(self._data):
                    for folder in PROJECT_DIRS:
                        for path in sorted((root / folder).glob("*.json")):
                            out.write(path, path.relative_to(self._data).as_posix())
            shutil.rmtree(self.root / name, ignore_errors=True)  # gọi hai lần trong một giây
            partial.rename(self.root / name)
        except (OSError, sqlite3.Error) as exc:
            raise BackupError(f"Không sao lưu được: {exc}") from exc
        finally:
            shutil.rmtree(partial, ignore_errors=True)
        for old in self.list()[KEEP:]:
            shutil.rmtree(old["path"], ignore_errors=True)
        return self.list()[0]

    def restore(self, name: str) -> Path:
        """CHỈ gọi khi paosd đã tắt. Dữ liệu hiện tại được chuyển sang một bên, không bị ghi đè.
        Trả thư mục giữ dữ liệu trước khi khôi phục."""
        source = self.root / name
        if not _NAME.fullmatch(name) or not (source / "state.db").is_file():
            raise BackupError(f"Không có bản sao lưu '{name}'")
        _check(source / "state.db")
        aside = self.root / f"before-restore-{clock.now().strftime(_STAMP)}"
        aside.mkdir(parents=True)
        current = [self._db.with_name(self._db.name + s) for s in ("", "-wal", "-shm")]
        current += [root / f for root in all_brand_dirs(self._data) for f in PROJECT_DIRS]
        moved: list[tuple[Path, Path]] = []
        try:
            for path in current:
                if path.exists():
                    kept = aside / path.relative_to(self._data)
                    kept.parent.mkdir(parents=True, exist_ok=True)
                    _set_aside(path, kept)
                    moved.append((kept, path))
            self._db.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / "state.db", self._db)
            with zipfile.ZipFile(source / "projects.zip") as packed:
                names = [n for n in packed.namelist() if _ours(n)]
                packed.extractall(self._data, names)
        except (OSError, zipfile.BadZipFile) as exc:
            for kept, original in reversed(moved):
                if original.is_dir():
                    shutil.rmtree(original)
                else:
                    original.unlink(missing_ok=True)
                kept.rename(original)
            raise BackupError(f"Không khôi phục được (đã tắt paosd chưa?): {exc}") from exc
        return aside
