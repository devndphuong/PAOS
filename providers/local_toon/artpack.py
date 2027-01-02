"""Gói tranh nhân vật của người dùng để mang sang máy khác (ADR-0081).

Tranh là của riêng người dùng nên không nằm trong kho mã công khai: gói lại thành một tệp zip, chép
sang máy mới, bộ cài tự tìm và nhận."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path, PurePosixPath

from providers import media_common as mc
from providers.local_lesson import cast

NAME = "PAOS-nhan-vat"
_FOLDERS = ("puppet", "drawn")
_KINDS = (".png", ".json")


def _home() -> Path:
    return mc.ai_dir() / "avatars"


def pack(out: Path) -> int:
    """Gói mọi tranh đang có, trả số tệp."""
    files = [p for f in _FOLDERS for p in sorted((_home() / f).glob("*")) if p.suffix in _KINDS]
    if not files:
        raise ValueError(f"Chưa có tranh nhân vật ở {_home()}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in files:
            bundle.write(path, f"{NAME}/{path.parent.name}/{path.name}")
    return len(files)


def _wanted(name: str) -> tuple[str, str] | None:
    """(thư mục, tên tệp) nếu đúng là tranh nhân vật; mọi thứ khác trong gói đều bỏ qua."""
    parts = PurePosixPath(name.replace("\\", "/")).parts
    if len(parts) < 2 or parts[-2] not in _FOLDERS:  # noqa: PLR2004
        return None
    return (parts[-2], parts[-1]) if Path(parts[-1]).suffix in _KINDS else None


def add(source: Path) -> int:
    """Nhận tranh từ tệp zip, từ thư mục đã giải nén (Safari tự giải nén), hoặc một bảng tranh."""
    if source.suffix.lower() == ".png":
        cast.install(source)
        return 1
    count = 0
    if source.is_dir():
        for path in sorted(source.rglob("*")):
            at = _wanted(path.relative_to(source.parent).as_posix()) if path.is_file() else None
            if at:
                target = _home() / at[0] / at[1]
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
                count += 1
    else:
        with zipfile.ZipFile(source) as bundle:
            for name in bundle.namelist():
                at = _wanted(name)
                if at:
                    target = _home() / at[0] / at[1]
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(bundle.read(name))
                    count += 1
    if not count:
        raise ValueError(f"Không thấy tranh nhân vật nào trong {source}")
    return count


def find(places: list[Path]) -> Path | None:
    """Gói tranh người dùng để sẵn: tệp zip hoặc thư mục, kể cả tên có thêm số do tải nhiều lần."""
    hits = []
    for place in places:
        try:
            hits += [p for p in place.glob(f"{NAME}*") if p.is_dir() or p.suffix.lower() == ".zip"]
        except OSError:  # macOS chưa cho Terminal xem thư mục này
            continue
    return max(hits, key=lambda p: p.stat().st_mtime, default=None)
