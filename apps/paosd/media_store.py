"""Kho ảnh/clip người dùng đưa vào để dựng video (ADR-0040): `<data_dir>/media/`.

Chỉ nhận TÊN FILE (không đường dẫn) từ bên ngoài — mọi đường dẫn tuyệt đối do paosd tự ghép,
nên một job không thể bắt agent đọc file tùy ý trên máy."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from apps.paosd.tenancy import brand_dir

MEDIA_SUBDIR = "media"
MAX_BYTES = 500 * 1024 * 1024
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
CLIP_SUFFIXES = {".mp4", ".mov", ".webm", ".m4v"}
AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".ogg", ".weba"}  # nhạc, giọng tự thu
DOC_SUFFIXES = {".txt", ".md", ".docx", ".epub", ".pdf"}  # tư liệu review sách (ADR-0049)
ALLOWED_SUFFIXES = IMAGE_SUFFIXES | CLIP_SUFFIXES | AUDIO_SUFFIXES | DOC_SUFFIXES
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


class MediaError(ValueError):
    pass


def safe_name(name: str) -> str:
    """Bỏ mọi thành phần thư mục và ký tự cấm; từ chối định dạng không dựng được."""
    cleaned = _UNSAFE.sub("_", name.replace("\\", "/").rsplit("/", 1)[-1]).strip(" .")
    suffix = Path(cleaned).suffix.lower()
    if not cleaned or suffix not in ALLOWED_SUFFIXES:
        allowed = ", ".join(sorted(ALLOWED_SUFFIXES))
        raise MediaError(f"Không nhận file '{name}'. Định dạng dùng được: {allowed}")
    return cleaned[-120:]


def _graph_refs(graph: Any) -> list[str]:
    """Tên ảnh mà các khối "Ảnh" của một quy trình trỏ tới."""
    if not isinstance(graph, dict):
        return []
    refs: list[str] = []
    for node in graph.get("nodes") or []:
        if isinstance(node, dict) and node.get("type") == "image":
            refs += [str(n) for n in (node.get("data") or {}).get("images") or [] if n]
    return refs


def _tryon_refs(ask: Any) -> list[str]:
    if not isinstance(ask, dict):
        return []
    return [str(ask[k]) for k in ("garment", "person") if ask.get(k)]


def _promo_refs(promo: Any) -> list[str]:
    """Ảnh sản phẩm, ảnh người mặc và file nhạc của một yêu cầu tạo video ngắn."""
    if not isinstance(promo, dict):
        return []
    refs = [*(promo.get("photos") or []), promo.get("person"), promo.get("music_file")]
    return [str(r) for r in refs if r]


def _film_refs(film: Any) -> list[str]:
    """Ảnh sản phẩm, ảnh người mẫu và đoạn quay mà một phim bán hàng trỏ tới."""
    if not isinstance(film, dict):
        return []
    refs = [*(film.get("photos") or []), film.get("model_photo")]
    refs += list((film.get("clips") or {}).values())
    return [str(r) for r in refs if r]


def _storyboard_refs(storyboard: Any) -> list[str]:
    if not isinstance(storyboard, dict):
        return []
    refs = []
    for scene in storyboard.get("scenes") or []:
        refs += [scene.get("media"), scene.get("voice_file")]
    music = storyboard.get("music")
    if music not in (None, "", "auto", "none"):
        refs.append(music)
    return [str(r) for r in refs if r]


def _review_refs(ask: Any) -> list[str]:
    """Mọi file mà một dự án review trỏ tới: tư liệu, bìa, tranh, giọng, logo, nhạc."""
    project = ask.get("project") if isinstance(ask, dict) else None
    if not isinstance(project, dict):
        return []
    settings = project.get("settings") or {}
    refs = [project.get("source_file"), project.get("cover"), settings.get("logo")]
    if settings.get("music") not in (None, "", "auto", "none"):
        refs.append(settings.get("music"))
    for scene in project.get("scenes") or []:
        if isinstance(scene, dict):
            refs += [scene.get("image"), scene.get("voice_file")]
    return list(dict.fromkeys(str(r) for r in refs if r))


def _story_refs(ask: Any) -> list[str]:
    """Tranh và nhạc mà một dự án đọc truyện trỏ tới."""
    project = ask.get("project") if isinstance(ask, dict) else None
    if not isinstance(project, dict):
        return []
    music = (project.get("settings") or {}).get("music")
    refs = [s.get("image") for s in project.get("scenes") or [] if isinstance(s, dict)]
    if music not in (None, "", "auto", "none"):
        refs.append(music)
    return list(dict.fromkeys(str(r) for r in refs if r))


def _toon_refs(ask: Any) -> list[str]:
    """Nhạc và ảnh sản phẩm mà một dự án hoạt hình trỏ tới."""
    project = ask.get("project") if isinstance(ask, dict) else None
    settings = project.get("settings") if isinstance(project, dict) else None
    if not isinstance(settings, dict):
        return []
    music, picture = settings.get("music"), settings.get("picture")
    places = (project.get("script") or {}).get("places") or []
    refs = [picture, None if music in ("auto", "none") else music]
    refs += [p.get("picture") for p in places if isinstance(p, dict)]
    return list(dict.fromkeys(str(r) for r in refs if r))


class MediaStore:
    def __init__(self, workspace_root: Path) -> None:
        self._data = workspace_root.resolve()

    @property
    def root(self) -> Path:
        """Kho riêng của thương hiệu hiện tại."""
        return brand_dir(self._data) / MEDIA_SUBDIR

    def list(self) -> list[dict[str, Any]]:
        if not self.root.is_dir():
            return []
        files = [p for p in self.root.iterdir() if p.suffix.lower() in ALLOWED_SUFFIXES]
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

    def resolve_spec(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Đổi TÊN file thành đường dẫn trong kho. `media` (danh sách) được thay bằng đường dẫn;
        `files` = tên -> đường dẫn cho mọi file storyboard nhắc tới. Client không tự đặt được."""
        spec = {k: v for k, v in spec.items() if k != "files"}
        names = spec.get("media")
        if names is not None and (
            not isinstance(names, list) or not all(isinstance(n, str) for n in names)
        ):
            raise MediaError("`media` phải là danh sách tên file trong kho")
        wanted = [
            *(names or []),
            *_storyboard_refs(spec.get("storyboard")),
            *_graph_refs(spec.get("graph")),
            *_film_refs(spec.get("film")),
            *_promo_refs(spec.get("promo")),
            *_tryon_refs(spec.get("tryon")),
            *_review_refs(spec.get("review")),
            *_story_refs(spec.get("story")),
            *_toon_refs(spec.get("toon")),
        ]
        if not wanted:
            return spec
        files = {n: str(self.path_of(n)) for n in wanted}
        if names is not None:
            spec["media"] = [files[n] for n in names]
        return {**spec, "files": files}

    def _describe(self, path: Path) -> dict[str, Any]:
        suffix = path.suffix.lower()
        kind = "clip" if suffix in CLIP_SUFFIXES else "photo"
        if suffix in AUDIO_SUFFIXES:
            kind = "audio"
        elif suffix in DOC_SUFFIXES:
            kind = "doc"
        return {"name": path.name, "kind": kind, "bytes": path.stat().st_size, "path": str(path)}
