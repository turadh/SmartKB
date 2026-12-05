"""Turn an uploaded file into plain text.

Office files are zip packages, so those readers use the standard library.
PDF uses pypdf. A file we cannot read becomes an error and is not marked ready.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree


class ExtractError(Exception):
    """The file has no usable text."""


_W_TEXT = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
_A_TEXT = "{http://schemas.openxmlformats.org/drawingml/2006/main}t"


def extract_pages(path: Path, suffix: str) -> list[tuple[int | None, str]]:
    """Return (page number, text) pairs. Page is set only for PDF."""
    if suffix.lower() == ".pdf":
        return _pdf_pages(path)
    return [(None, extract_text(path, suffix))]


def extract_text(path: Path, suffix: str) -> str:
    kind = suffix.lower()
    if kind in {".txt", ".md", ".csv"}:
        try:
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ExtractError("文件不是 UTF-8 文本") from exc
    if kind == ".docx":
        return _docx(path)
    if kind == ".xlsx":
        return _xlsx(path)
    if kind == ".pptx":
        return _pptx(path)
    if kind == ".pdf":
        return _pdf(path)
    raise ExtractError("不支持这个文件格式")


def _docx(path: Path) -> str:
    xml = _zip_xml(path, "word/document.xml")
    parts = [node.text or "" for node in xml.iter(_W_TEXT)]
    return "\n".join(part for part in parts if part.strip())


def _pptx(path: Path) -> str:
    lines: list[str] = []
    with zipfile.ZipFile(path) as package:
        names = sorted(name for name in package.namelist() if name.startswith("ppt/slides/slide"))
        for name in names:
            xml = ElementTree.fromstring(package.read(name))
            parts = [node.text or "" for node in xml.iter(_A_TEXT)]
            text = "\n".join(part for part in parts if part.strip())
            if text:
                lines.append(text)
    return "\n\n".join(lines)


def _xlsx(path: Path) -> str:
    cell = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    try:
        with zipfile.ZipFile(path) as package:
            names = package.namelist()
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                root = ElementTree.fromstring(package.read("xl/sharedStrings.xml"))
                for item in root.iter(f"{cell}si"):
                    shared.append("".join(node.text or "" for node in item.iter(f"{cell}t")))
            sheets = sorted(name for name in names if name.startswith("xl/worksheets/sheet"))
            rows: list[str] = []
            for name in sheets:
                root = ElementTree.fromstring(package.read(name))
                for node in root.iter(f"{cell}c"):
                    value = node.find(f"{cell}v")
                    if value is None or value.text is None:
                        continue
                    if node.attrib.get("t") == "s":
                        index = int(value.text)
                        rows.append(shared[index] if 0 <= index < len(shared) else "")
                    else:
                        rows.append(value.text)
    except zipfile.BadZipFile as exc:
        raise ExtractError("Office 文件无法打开") from exc
    return "\n".join(rows)


def _pdf(path: Path) -> str:
    pages = _pdf_pages(path)
    return "\n\n".join(text for _page, text in pages)


def _pdf_pages(path: Path) -> list[tuple[int | None, str]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ExtractError("PDF 解析组件没有安装") from exc
    reader = PdfReader(str(path))
    pages: list[tuple[int | None, str]] = []
    for index, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append((index, text))
    return pages


def _zip_xml(path: Path, name: str) -> ElementTree.Element:
    try:
        with zipfile.ZipFile(path) as package:
            raw = package.read(name)
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ExtractError("Office 文件无法打开") from exc
    return ElementTree.fromstring(raw)
