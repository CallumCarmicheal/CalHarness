"""The text of PDF, Word, Excel and PowerPoint files. How they look is lost, and so are their images."""

from __future__ import annotations

import io
import logging
import re
import zipfile
from xml.etree import ElementTree

UNPACKED = 200_000_000  # A small file can unpack to more than there is memory.
PAGES = 3000

logging.getLogger("pypdf").setLevel(logging.ERROR)  # It has an opinion on nearly every file.


class Unreadable(Exception):
    """The text says why."""


def read(data: bytes) -> str | None:
    """None when it is none of these."""
    if data[:1024].lstrip().startswith(b"%PDF-"):
        return _pdf(data)
    if not data.startswith(b"PK\x03\x04"):
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as file:
            names = set(file.namelist())
            for has, work in (
                ("word/document.xml", _word),
                ("xl/workbook.xml", _excel),
                ("ppt/presentation.xml", _slides),
            ):
                if has in names:
                    if sum(i.file_size for i in file.infolist()) > UNPACKED:
                        raise Unreadable("is too large when unpacked")
                    return _tidy(work(file, names))
    except (
        zipfile.BadZipFile,
        ElementTree.ParseError,
        KeyError,
        ValueError,
        IndexError,
        NotImplementedError,
        RuntimeError,
    ) as error:
        raise Unreadable("is damaged or protected, so its text cannot be read") from error
    return None


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", text)).strip()
    if not text:
        raise Unreadable("holds no text")
    return text


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader  # Not needed by most, and slow to load.
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise Unreadable("is protected by a password")
        pages = [(n, (page.extract_text() or "").strip()) for n, page in enumerate(reader.pages[:PAGES], 1)]
    except Unreadable:
        raise
    except (
        PyPdfError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        RecursionError,
        NotImplementedError,
        ImportError,
    ) as error:
        raise Unreadable("is damaged or of a kind that cannot be read") from error
    if not any(text for _, text in pages):
        raise Unreadable("holds no text, only pictures of its pages. Add those pages as images")
    return "\n\n".join(f"[Page {n}]\n{text}" for n, text in pages if text) if len(pages) > 1 else pages[0][1]


def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _attribute(element: ElementTree.Element, name: str) -> str:
    return next((v for k, v in element.attrib.items() if _name(k) == name), "")


def _run(element: ElementTree.Element) -> str:
    """The text of a paragraph. Deleted text of tracked changes has another name and is left out."""
    out = []
    for e in element.iter():
        kind = _name(e.tag)
        out.append(
            (e.text or "")
            if kind == "t"
            else "\t"
            if kind == "tab" and not e.attrib
            else "\n"
            if kind in ("br", "cr")
            else ""
        )
    return "".join(out)


def _table(rows: list[list[str]]) -> str:
    cells = [[" ".join(cell.split()).replace("|", "\\|") for cell in row] for row in rows]
    width = max(map(len, cells), default=0)
    lines = ["| " + " | ".join(row + [""] * (width - len(row))) + " |" for row in cells]
    return "\n".join([*lines[:1], "|" + " --- |" * width, *lines[1:]]) if width else ""


def _word(file: zipfile.ZipFile, names: set[str]) -> str:
    out: list[str] = []

    def walk(parent: ElementTree.Element) -> None:
        for e in parent:
            kind = _name(e.tag)
            if kind == "p":
                style = next((_attribute(s, "val") for s in e.iter() if _name(s.tag) == "pStyle"), "")
                text, heading = _run(e), re.fullmatch(r"(?i)heading\s*(\d)", style)
                out.append(f"{'#' * min(6, int(heading[1]) or 1)} {text}" if heading and text.strip() else text)
            elif kind == "tbl":
                out.append(
                    _table(
                        [[_run(cell) for cell in row if _name(cell.tag) == "tc"] for row in e if _name(row.tag) == "tr"]
                    )
                )
            elif kind in ("sdt", "sdtContent", "body", "ins"):
                walk(e)

    walk(ElementTree.fromstring(file.read("word/document.xml")))
    return "\n\n".join(out)


def _excel(file: zipfile.ZipFile, names: set[str]) -> str:
    shared = (
        [_run(e) for e in ElementTree.fromstring(file.read("xl/sharedStrings.xml"))]
        if "xl/sharedStrings.xml" in names
        else []
    )
    places = {
        _attribute(r, "Id"): _attribute(r, "Target").removeprefix("/xl/")
        for r in ElementTree.fromstring(file.read("xl/_rels/workbook.xml.rels"))
    }
    out = []
    for sheet in (e for e in ElementTree.fromstring(file.read("xl/workbook.xml")).iter() if _name(e.tag) == "sheet"):
        path = "xl/" + places.get(next((v for k, v in sheet.attrib.items() if k.endswith("}id")), ""), "")
        if path not in names:
            continue
        rows = []
        for row in (e for e in ElementTree.fromstring(file.read(path)).iter() if _name(e.tag) == "row"):
            cells: list[str] = []
            for cell in row:
                value = next((e.text or "" for e in cell if _name(e.tag) == "v"), "")
                kind, column = _attribute(cell, "t"), 0
                for letter in re.match(r"[A-Z]*", _attribute(cell, "r"))[0]:
                    column = column * 26 + ord(letter) - 64
                cells += [""] * (min(column, 16_384) - 1 - len(cells))  # Empty cells are not in the file.
                cells.append(
                    shared[int(value)]
                    if kind == "s" and value
                    else _run(cell)
                    if kind == "inlineStr"
                    else {"1": "TRUE", "0": "FALSE"}.get(value, value)
                    if kind == "b"
                    else value
                )
            if any(cells):
                rows.append(cells)
        out.append(f"## {_attribute(sheet, 'name')}\n\n{_table(rows) or '(empty)'}")
    return "\n\n".join(out)


def _slides(file: zipfile.ZipFile, names: set[str]) -> str:
    found = sorted((int(m[1]), n) for n in names if (m := re.fullmatch(r"ppt/slides/slide(\d+)\.xml", n)))
    out = []
    for number, name in found:
        lines = [_run(p) for p in ElementTree.fromstring(file.read(name)).iter() if _name(p.tag) == "p"]
        out.append(f"## Slide {number}\n\n" + "\n".join(line for line in lines if line.strip()))
    return "\n\n".join(out) if any("\n\n" in o and o.split("\n\n", 1)[1] for o in out) else ""
