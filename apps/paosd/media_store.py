"""Kho ảnh/clip người dùng đưa vào để dựng video (ADR-0040): `<data_dir>/media/`.

Chỉ nhận TÊN FILE (không đường dẫn) từ bên ngoài — mọi đường dẫn tuyệt đối do paosd tự ghép,
nên một job không thể bắt agent đọc file tùy ý trên máy."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

MEDIA_SUBDIR = "media"
MAX_BYTES = 500 * 1024 * 1024
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
CLIP_SUFFIXES = {".mp4", ".mov", ".webm", ".m4v"}
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


class MediaError(ValueError):
    pass


def safe_name(name: str) -> str:
    """Bỏ mọi thành phần thư mục và ký tự cấm; từ chối định dạng không dựng được."""
    cleaned = _UNSAFE.sub("_", name.replace("\\", "/").rsplit("/", 1)[-1]).strip(" .")
    suffix = Path(cleaned).suffix.lower()
    if not cleaned or suffix not in IMAGE_SUFFIXES | CLIP_SUFFIXES:
        allowed = ", ".join(sorted(IMAGE_SUFFIXES | CLIP_SUFFIXES))
        raise MediaError(f"Không nhận file '{name}'. Định dạng dùng được: {allowed}")
    return cleaned[-120:]


class MediaStore:
    def __init__(self, workspace_root: Path) -> None:
        self.root = workspace_root.resolve() / MEDIA_SUBDIR

    def list(self) -> list[dict[str, Any]]:
        if not self.root.is_dir():
            return []
        files = [
            p for p in self.root.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES | CLIP_SUFFIXES
        ]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return [self._describe(p) for p in files]

    def path_of(self, name: str) -> Path:
        cleaned = safe_name(name)
        target = self.root / cleaned
        if cleaned != name or not target.is_file():
            raise MediaError(f"Không có file '{name}' trong kho ảnh/clip")
        return target

    async def save(self, name: str, chunks: AsyncIterator[bytes]) -> dict[str, Any]:
        cleaned = safe_name(name)
        self.root.mkdir(parents=True, exist_ok=True)
        target = self.root / cleaned
        stem, suffix, i = target.stem, target.suffix, 1
        while target.exists():  # không ghi đè file cũ
            i += 1
            target = self.root / f"{stem} ({i}){suffix}"
        partial = target.with_name(target.name + ".part")
        size = 0
        try:
            with partial.open("wb") as out:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise MediaError(f"File lớn hơn {MAX_BYTES // 1024 // 1024} MB")
                    out.write(chunk)
            if size == 0:
                raise MediaError("File rỗng")
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
        return self._describe(target)

    def delete(self, name: str) -> None:
        self.path_of(name).unlink()

    def resolve_spec(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Thay `spec["media"]` (tên file) bằng đường dẫn trong kho; giá trị lạ bị từ chối."""
        names = spec.get("media")
        if names is None:
            return spec
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise MediaError("`media` phải là danh sách tên file trong kho")
        return {**spec, "media": [str(self.path_of(n)) for n in names]}

    def _describe(self, path: Path) -> dict[str, Any]:
        kind = "clip" if path.suffix.lower() in CLIP_SUFFIXES else "photo"
        return {"name": path.name, "kind": kind, "bytes": path.stat().st_size, "path": str(path)}
