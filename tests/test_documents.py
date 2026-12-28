"""PDF and Office files, and texts that are too long for a message."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from PIL import Image

from server import documents

from .conftest import path_of
from .test_asking import call
from .test_files import attach


def pdf(*pages: str) -> bytes:
    """As small as one can be."""
    n = len(pages)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {n} /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(n))}] >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, text in enumerate(pages):
        stream = f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET".encode()
        objects += [
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>".encode(),
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        ]
    out, places = b"%PDF-1.4\n", []
    for i, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, body)
    start = len(out)
    return (
        out
        + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        + b"".join(b"%010d 00000 n \n" % p for p in places)
        + b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start)
    )


def packed(**files: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name.replace("__", "/") + (".rels" if name.endswith("rels") else ".xml"), text)
    return out.getvalue()


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
WORD = packed(
    word__document=f"""<w:document {W}><w:body>
<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Report</w:t></w:r></w:p>
<w:p><w:r><w:t xml:space="preserve">All </w:t></w:r><w:r><w:t>good</w:t></w:r><w:del><w:r><w:delText>bad</w:delText></w:r></w:del></w:p>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>B|C</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>"""
)
EXCEL = packed(
    xl__workbook='<workbook xmlns:r="r"><sheets><sheet name="Costs" sheetId="1" r:id="rId1"/></sheets></workbook>',
    xl___rels__workbook_xmlrels="",
    xl__sharedStrings="<sst><si><t>Item</t></si><si><r><t>Lam</t></r><r><t>p</t></r></si></sst>",
    xl__worksheets__sheet1='<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1"><v>5</v></c></row><row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2" t="b"><v>1</v></c></row></sheetData></worksheet>',
)


def excel() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(EXCEL)) as old, zipfile.ZipFile(out, "w") as new:
        for name in old.namelist():
            if "workbook_xmlrels" not in name:
                new.writestr(name, old.read(name))
        new.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
        )
    return out.getvalue()


def test_reading():
    assert documents.read(pdf("Hello world")) == "Hello world"
    assert documents.read(pdf("one", "", "three")) == "[Page 1]\none\n\n[Page 3]\nthree"
    assert documents.read(WORD) == "# Report\n\nAll good\n\n| A | B\\|C |\n| --- | --- |"
    assert documents.read(excel()) == "## Costs\n\n| Item |  | 5 |\n| --- | --- | --- |\n| Lamp | TRUE |  |"
    slides = packed(
        ppt__presentation="<p/>",
        ppt__slides__slide2="<s><p><t>Two</t></p></s>",
        ppt__slides__slide10="<s><p><t>Ten</t></p></s>",
    )
    assert documents.read(slides) == "## Slide 2\n\nTwo\n\n## Slide 10\n\nTen"
    assert documents.read(b"plain") is None and documents.read(packed(other="x")) is None


def test_what_cannot_be_read(client):
    scan = io.BytesIO()
    Image.new("RGB", (20, 20)).save(scan, "PDF")
    for name, data, why in (
        ("scan.pdf", scan.getvalue(), "only pictures"),
        ("x.docx", WORD[:-30], "damaged"),
        ("x.docx", packed(word__document="<w>"), "damaged"),
        ("x.docx", packed(word__document="<w/>"), "no text"),
    ):
        assert why in attach(client, name, data, expect=400)["error"]


def test_a_document_is_attached_as_text(client, requests):
    part = attach(client, "manual.pdf", pdf("Turn the knob"))
    assert part["name"] == "manual.pdf.txt" and part["text"] == "Turn the knob"
    assert attach(client, "a.docx", WORD)["name"] == "a.docx.md"


@pytest.fixture
def long(client):
    client.call("PATCH", "/api/settings", {"ui_mode": "off"})
    text = "The beginning.\n" + "filler line\n" * 9000 + "The treasure is under the oak.\n"
    return client, attach(client, "story.txt", text.encode()), text


def test_a_long_text_is_read_in_parts(long, requests):
    client, part, text = long
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    chat = client.new_chat()
    client.send(chat, call("library__search_items", item=part["id"], text="treasure"), attachments=[part])
    shown = path_of(client.state(chat))
    kept = shown[0]["parts"][0]
    assert kept["size"] == len(text) and len(kept["text"]) <= 4000 and "under the oak" in shown[1]["parts"][0]["result"]
    assert f"the id {part['id']}" in json.dumps(requests[0]) and "treasure is" not in json.dumps(requests[0])
    # A file of the chat has all of it, and so does a chat made from that.
    data = client.call("GET", f"/api/chats/{chat}/export.json")
    assert data["messages"][0]["parts"][0]["text"] == text and "size" not in data["messages"][0]["parts"][0]
    again = client.call("POST", "/api/chats/import", data, expect=201)["id"]
    assert client.state(again)["messages"][0]["parts"][0]["size"] == len(text)


def test_without_the_library(long, requests):
    client, part, text = long
    chat = client.new_chat()
    client.send(chat, call("chat_files__read_attachment", id=part["id"], find="treasure"), attachments=[part])
    assert "under the oak" in path_of(client.state(chat))[1]["parts"][0]["result"]
    assert [t["function"]["name"] for t in requests[0]["tools"]] == ["chat_files__read_attachment"]


def test_the_limit_and_chats_that_are_not_saved(long, requests):
    client, part, text = long
    ghost = client.call("POST", "/api/chats", {"temporary": True})["id"]
    client.send(ghost, "hello", attachments=[part])
    assert "size" not in client.state(ghost)["messages"][0]["parts"][0]
    client.call("POST", f"/api/chats/{ghost}/keep")
    assert client.state(ghost)["messages"][0]["parts"][0]["size"] == len(text)
    chat = client.new_chat()
    client.call("PATCH", f"/api/chats/{chat}", {"overrides": {"attach_limit": 200_000}})
    client.send(chat, "hello", attachments=[attach(client, "b.txt", text.encode())])
    assert "size" not in client.state(chat)["messages"][0]["parts"][0]
