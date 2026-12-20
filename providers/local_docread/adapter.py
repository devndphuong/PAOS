"""Đọc chữ từ tư liệu người dùng đưa vào (TXT, MD, DOCX, EPUB, PDF), hoàn toàn trên máy.

EPUB và DOCX là file zip chứa XML nên đọc bằng thư viện chuẩn; PDF cần `pypdf`. File ảnh quét
(PDF không có lớp chữ) không đọc được — báo rõ thay vì đoán nội dung."""

from __future__ import annotations

import asyncio
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from sdk.provider import (
    CallContext,
    ErrorCode,
    Estimate,
    Health,
    ProviderError,
    load_provider_manifest,
)

_MANIFEST_PATH = Path(__file__).parent / "provider.yaml"
_MAX_CHARS = 600_000
_MAX_MEMBER = 20 * 1024 * 1024  # chặn file nén "nở" bất thường
_DC = "{http://purl.org/dc/elements/1.1/}"
_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_BLOCKS = {"p", "div", "br", "h1", "h2", "h3", "h4", "li", "tr", "blockquote"}


def _member(archive: zipfile.ZipFile, name: str) -> bytes:
    if archive.getinfo(name).file_size > _MAX_MEMBER:
        raise ValueError(f"mục '{name}' quá lớn")
    return archive.read(name)


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.skip += tag in ("script", "style", "head")
        if tag in _BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        self.skip -= tag in ("script", "style", "head")
        if tag in _BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.parts.append(data)


def read_epub(path: Path) -> tuple[str, str, str]:
    with zipfile.ZipFile(path) as z:
        container = ElementTree.fromstring(_member(z, "META-INF/container.xml"))  # noqa: S314
        root = next(e for e in container.iter() if e.tag.endswith("rootfile"))
        opf_name = root.attrib["full-path"]
        opf = ElementTree.fromstring(_member(z, opf_name))  # noqa: S314
        title = next((e.text or "" for e in opf.iter(f"{_DC}title")), "")
        author = next((e.text or "" for e in opf.iter(f"{_DC}creator")), "")
        items = {e.get("id"): e.get("href", "") for e in opf.iter() if e.tag.endswith("}item")}
        parser, total = _Text(), 0
        for ref in (e for e in opf.iter() if e.tag.endswith("}itemref")):
            href = items.get(ref.get("idref"), "")
            name = posixpath.normpath(posixpath.join(posixpath.dirname(opf_name), href))
            if href and name in z.namelist():
                page = _member(z, name).decode("utf-8", "replace")
                parser.feed(page)
                total += len(page)
            if total > _MAX_CHARS * 4:
                break
    return title, author, "".join(parser.parts)


def read_docx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        body = ElementTree.fromstring(_member(z, "word/document.xml"))  # noqa: S314
    lines = ["".join(t.text or "" for t in p.iter(f"{_WORD}t")) for p in body.iter(f"{_WORD}p")]
    return "\n".join(lines)


def read_pdf(path: Path) -> tuple[str, str, str]:
    import pypdf  # noqa: PLC0415 — chỉ cần khi có file PDF

    reader = pypdf.PdfReader(str(path))
    meta = reader.metadata or {}
    pages, total = [], 0
    for page in reader.pages:
        pages.append(page.extract_text() or "")
        total += len(pages[-1])
        if total > _MAX_CHARS:
            break
    return str(meta.get("/Title") or ""), str(meta.get("/Author") or ""), "\n".join(pages)


def read_plain(path: Path) -> str:
    raw = path.read_bytes()[: _MAX_CHARS * 4]
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1258", "replace")


def read_document(path: Path) -> dict[str, Any]:
    suffix, title, author = path.suffix.lower(), "", ""
    if suffix == ".epub":
        title, author, text = read_epub(path)
    elif suffix == ".pdf":
        title, author, text = read_pdf(path)
    elif suffix == ".docx":
        text = read_docx(path)
    elif suffix in (".txt", ".md"):
        text = read_plain(path)
    else:
        raise ValueError(f"không đọc được loại file '{suffix}'")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\s*\n\s*(\n\s*)+", "\n\n", text).strip()[:_MAX_CHARS]
    return {"title": title.strip()[:200], "author": author.strip()[:200], "text": text}


class LocalDocReadAdapter:
    manifest = load_provider_manifest(_MANIFEST_PATH)

    async def health(self) -> Health:
        return Health(healthy=True)

    async def estimate(self, capability: str, payload: dict[str, Any]) -> Estimate:
        return Estimate(cost=0.0, latency_ms=2000, confidence=0.9)

    async def invoke(
        self, capability: str, payload: dict[str, Any], ctx: CallContext
    ) -> dict[str, Any]:
        path = Path(str(payload["path"]))
        try:
            out = await asyncio.to_thread(read_document, path)
        except ImportError as exc:
            raise ProviderError(
                ErrorCode.PROVIDER_DOWN, "Chưa cài thư viện đọc PDF", hint="pip install pypdf"
            ) from exc
        except Exception as exc:  # file hỏng, mã hóa, định dạng lạ
            raise ProviderError(
                ErrorCode.INVALID_INPUT,
                f"Không đọc được file: {exc}",
                hint="Dùng TXT, DOCX, EPUB hoặc PDF có chữ (không phải ảnh quét)",
            ) from exc
        if not out["text"]:
            raise ProviderError(
                ErrorCode.INVALID_INPUT,
                "File không có chữ đọc được (có thể là ảnh quét)",
                hint="Dán nội dung dạng chữ vào ô tư liệu",
            )
        return {**out, "chars": len(out["text"])}

    async def cancel(self, call_id: str) -> None:
        return None
