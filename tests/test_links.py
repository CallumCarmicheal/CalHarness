"""Shared links, and chats exported as HTML and PDF: who gets in, and that what is hidden is not in there."""

from __future__ import annotations

import base64
import json
import re
import sqlite3

import pytest

from server import copies, pdf

from .fake_mcp import png
from .test_users import visitor

TOOL = {"type": "tool", "call_id": "c1", "name": "files__read", "server": "files", "tool": "read", "args": {"path": "SECRET-ARGS"}, "input": {"path": "SECRET-ARGS"}, "step": 1, "status": "done", "result": "SECRET-RESULT", "seconds": 1.5,
        "data": {"item": {"id": "x", "path": "SECRET-ITEM"}, "chat": {"id": "y", "title": "SECRET-CHAT"}}}
PARTS = [{"type": "reasoning", "text": "SECRET-THOUGHT", "seconds": 2, "summary": "SECRET-GIST", "worked": {"text": "Looked at the plan.", "steps": 2}}, TOOL, {"type": "text", "text": "The answer."}]


def change(tmp_path, message: str, parts: list) -> None:
    db = sqlite3.connect(tmp_path / "chat.db")
    db.execute("UPDATE messages SET parts = ? WHERE id = ?", (json.dumps(parts), message))
    db.commit()
    db.close()


@pytest.fixture
def chat(client, tmp_path):
    id = client.new_chat()
    client.send(id, "OTHER-VERSION")
    client.call("PATCH", f"/api/chats/{id}", {"title": "A plan"})
    client.send(id, "the question", parent_id=None, attachments=[client.call("POST", "/api/attachments", {"name": "note.txt", "data": base64.b64encode(b"SECRET-FILE").decode()})])
    change(tmp_path, client.state(id)["chat"]["active_leaf_id"], PARTS)
    return id


def link(client, target, expect=201, kind="chat", **more):
    return client.call("POST", "/api/links", {"kind": kind, "target": target, **more}, expect=expect).get("token")


def opened(who, token, expect=200):
    return who.call("GET", f"/api/s/{token}", expect=expect)


@pytest.mark.parametrize(("options", "there", "gone"), [
    ({}, ["SECRET-THOUGHT", "SECRET-ARGS", "SECRET-RESULT"], ["SECRET-FILE", "OTHER-VERSION"]),
    ({"tools": "none"}, ["SECRET-THOUGHT"], ["SECRET-ARGS", "SECRET-RESULT", "files__read"]),
    ({"tools": "summaries"}, ["SECRET-THOUGHT", "files__read"], ["SECRET-ARGS", "SECRET-RESULT"]),
    ({"thinking": False}, ["SECRET-ARGS", "SECRET-RESULT"], ["SECRET-THOUGHT", "SECRET-GIST"]),
    ({"thinking": False, "tools": "summaries"}, ["files__read", "Looked at the plan."], ["SECRET-THOUGHT", "SECRET-ARGS", "SECRET-RESULT"]),
    ({"thinking": False, "tools": "summary"}, ["Looked at the plan."], ["SECRET-THOUGHT", "SECRET-ARGS", "files__read"]),
    ({"thinking": False, "tools": "none", "raw": True, "versions": True}, ["SECRET-FILE", "OTHER-VERSION"], ["SECRET-THOUGHT", "SECRET-ARGS", "SECRET-RESULT"]),
])
def test_what_is_hidden_is_not_in_there(client, chat, options, there, gone):
    client.call("PATCH", f"/api/chats/{chat}", {"system_prompt": "SECRET-PROMPT"})
    text = json.dumps(opened(visitor(client), link(client, chat, options=options)))
    assert "The answer." in text and "the question" in text and "note.txt" in text
    page = client.http.post(f"/api/chats/{chat}/copy.html", json={"options": options}).text
    for what in (text, page):
        assert all(t in what for t in there)
        assert not [g for g in (*gone, "SECRET-PROMPT", "SECRET-ITEM", "SECRET-CHAT") if g in what]


def test_who_gets_in(client, chat, tmp_path):
    bob, stranger = visitor(client, "Bob"), visitor(client)
    assert opened(stranger, link(client, chat))["copy"]["messages"]
    signed = link(client, chat, access="login")
    assert opened(stranger, signed) == {"wants": "login"}
    assert opened(bob, signed)["copy"]["title"]
    link(client, chat, access="password", expect=400)
    link(client, chat, access="password", password="abc", expect=400)
    locked = link(client, chat, access="password", password="tell nobody")
    assert opened(bob, locked) == {"wants": "password"} and opened(client, locked)["copy"]  # The owner needs none.
    assert "not the password" in stranger.call("POST", f"/api/s/{locked}", {"password": "wrong"}, expect=403)["error"]
    stranger.call("POST", f"/api/s/{locked}", {"password": "tell nobody"})
    assert opened(stranger, locked)["copy"] and opened(bob, locked) == {"wants": "password"}
    kept = sqlite3.connect(tmp_path / "chat.db").execute("SELECT password FROM links WHERE password IS NOT NULL").fetchall()
    assert len(kept) == 1 and kept[0][0].startswith("$2b$")
    # A new password counts for those who were in as well.
    client.call("PATCH", f"/api/links/{locked}", {"password": "another one"})
    assert opened(stranger, locked) == {"wants": "password"}
    said = [stranger.call("POST", f"/api/s/{locked}", {"password": "no"}, expect=403)["error"] for _ in range(6)]
    assert "Too many" in said[-1]


def test_only_the_owner_makes_and_takes_back(client, chat, tmp_path):
    bob = visitor(client, "Bob")
    link(bob, chat, expect=404)
    client.call("PUT", f"/api/shares/chat/{chat}", {"user": bob.id, "level": "full"})
    link(bob, chat, expect=403)
    token = link(client, chat)
    bob.call("DELETE", f"/api/links/{token}", expect=404)
    bob.call("PATCH", f"/api/links/{token}", {"access": "open"}, expect=404)
    assert bob.call("GET", "/api/links")["links"] == [] and [x["token"] for x in client.call("GET", "/api/links")["links"]] == [token]
    # What is written later is not in it before an update.
    client.send(chat, "written later")
    assert "written later" not in json.dumps(opened(bob, token))
    client.call("PATCH", f"/api/links/{token}", {"update": True})
    assert "written later" in json.dumps(opened(bob, token))
    # Over.
    db = sqlite3.connect(tmp_path / "chat.db")
    db.execute("UPDATE links SET expires_at = 5")
    db.commit()
    gone = opened(bob, token, expect=404)
    assert gone == opened(bob, "never-was", expect=404) and client.call("GET", "/api/links")["links"][0]["over"]
    client.call("PATCH", f"/api/links/{token}", {"days": 7})
    assert opened(bob, token)
    client.call("DELETE", f"/api/links/{token}")
    opened(bob, token, expect=404)
    again = link(client, chat)
    client.call("DELETE", f"/api/chats/{chat}")
    opened(bob, again, expect=404)


def test_pictures_come_with_the_link_and_no_others(client, tmp_path):
    folder = tmp_path / "pictures"
    folder.mkdir()
    (folder / "red one.png").write_bytes(png())
    (tmp_path / "hidden.png").write_bytes(png((1, 2, 3)))
    client.call("PATCH", "/api/settings", {"image_folders": [str(folder)], "load_remote_images": False})
    bob, stranger = visitor(client, "Bob"), visitor(client)
    theirs = bob.call("POST", "/api/attachments", {"name": "b.png", "data": base64.b64encode(png((9, 9, 9))).decode()})["url"]
    chat = client.new_chat()
    mine = client.call("POST", "/api/attachments", {"name": "a.png", "data": base64.b64encode(png((5, 6, 7))).decode()})
    client.send(chat, "look", attachments=[mine])
    here, hidden = (folder / "red one.png").as_posix(), (tmp_path / "hidden.png").as_posix()
    change(tmp_path, client.state(chat)["chat"]["active_leaf_id"], [{"type": "text", "text": f"![x](<{here}>) ![y]({hidden}) ![z]({theirs})"}])
    token = link(client, chat)
    copy = opened(stranger, token)["copy"]
    assert set(copy["given"]) == {mine["url"], here.lower()}
    for url in copy["given"].values():
        assert stranger.http.get(url).headers["content-type"] == "image/png"

    assert stranger.http.get(mine["url"]).status_code == 401  # The address of the original stays closed.
    assert stranger.http.get(f"/api/s/{token}/media/{theirs.rsplit('/', 1)[1]}").status_code == 404
    assert stranger.http.get(f"/api/s/{token}/picture/1").status_code == 404
    closed = link(client, chat, access="password", password="tell nobody")
    assert stranger.http.get(f"/api/s/{closed}/picture/0").status_code == 404
    page = client.http.post(f"/api/chats/{chat}/copy.html", json={}).text
    assert page.count("data:image/png;base64,") == 2 and "connect-src data: blob:;" in page and "https: http:" not in page.split("<title>")[0]


def test_a_file_of_the_library(client):
    bob, stranger = visitor(client, "Bob"), visitor(client)
    item = client.call("POST", "/api/library", {"name": "plan.md", "text": "# One"})
    assert stranger.http.get(f"/api/library/{item['id']}").status_code == 401
    bob.call("GET", f"/api/library/{item['id']}", expect=404)
    link(bob, item["id"], kind="file", expect=404)
    token = link(client, item["id"], kind="file")
    shown = opened(stranger, token)["copy"]
    assert (shown["title"], shown["text"]) == ("plan.md", "# One") and "id" not in shown
    client.call("PATCH", f"/api/library/{item['id']}", {"text": "# Two"})
    r = stranger.http.get(f"/api/s/{token}/file")
    assert r.text == "# Two" and r.headers["content-disposition"].startswith("attachment")
    client.call("DELETE", f"/api/library/{item['id']}")
    opened(stranger, token, expect=404)


def test_paths_are_found_as_they_are_written():
    text = r'''![a](<C:/My pictures/a b.png>) Image("D:\\x\\y.JPG") <img src='file:///C:/z%20z.webp'> https://example.com/a.png'''
    found = [copies.plain(m[0]) for m in copies.PICTURE.finditer(text)]
    assert found == ["c:/my pictures/a b.png", "d:/x/y.jpg", "c:/z z.webp"]


@pytest.mark.skipif(not pdf.browser(), reason="needs Edge or Chrome")
def test_pdf(client, chat):
    from io import BytesIO

    from pypdf import PdfReader

    r = client.http.post(f"/api/chats/{chat}/copy.pdf", json={"options": {"tools": "full"}}, timeout=120)
    assert r.status_code == 200, r.text
    text = " ".join(" ".join(p.extract_text() for p in PdfReader(BytesIO(r.content)).pages).split())
    for part in ("the question", "The answer.", "SECRET-THOUGHT", "SECRET-RESULT"):  # Unfolded.
        assert part in text
    assert not re.search("SECRET-FILE", text)


def test_without_a_browser_it_says_so(client, chat, monkeypatch):
    monkeypatch.setattr(pdf, "browser", lambda: None)
    assert "Export the chat as HTML" in client.call("POST", f"/api/chats/{chat}/copy.pdf", {}, expect=501)["error"]


def test_nobody_reads_a_chat_through_its_export(client, chat):
    bob = visitor(client, "Bob")
    bob.call("POST", f"/api/chats/{chat}/copy.html", {}, expect=404)
