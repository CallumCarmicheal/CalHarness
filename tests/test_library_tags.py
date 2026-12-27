"""#lib: and #kb: in a message: what is named keeps its id, and goes with the message."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from server import library, library_tags, prompt

from .test_users import visitor


def note(client, name="plan.md", text="The meeting is in May.", folder=""):
    return client.call("POST", "/api/library", {"name": name, "folder": folder, "text": text})["id"]


def names(client):
    return {i["path"]: i for i in client.call("GET", "/api/library/names?workspace=default")["items"]}


def sent(client):
    """What the model got for the last message."""
    return json.dumps(client.requests[-1]["messages"], ensure_ascii=False)


@pytest.fixture
def ready(client, requests):
    client.requests = requests
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    return client


def test_ids_stay(client):
    item = note(client, folder="work/2027")
    client.call("PUT", "/api/library/knowledge?workspace=default", {"path": "work", "about": "Our work"})
    first = names(client)
    assert set(first) == {"work", "work/2027", "work/2027/plan.md"} and all(i["base"] for i in first.values())
    client.call("PATCH", "/api/library/folders?workspace=default", {"path": "work", "to": "old/jobs"})
    second = names(client)
    for before, after in (("work", "old/jobs"), ("work/2027", "old/jobs/2027"), ("work/2027/plan.md", "old/jobs/2027/plan.md")):
        assert first[before]["id"] == second[after]["id"]
    assert second["old"]["id"] not in {i["id"] for i in first.values()} and second["old/jobs/2027/plan.md"]["id"] == item
    # Deleted and restored it is the same folder.
    client.call("DELETE", "/api/library/folders?workspace=default", {"path": "old/jobs"})
    assert "old/jobs" not in names(client)
    client.call("POST", "/api/library/restore?workspace=default", {})
    assert names(client)["old/jobs"]["id"] == first["work"]["id"]
    # In another workspace too.
    other = client.call("POST", "/api/workspaces", {"name": "Other"})["id"]
    client.call("POST", "/api/library/move?workspace=default", {"folder": "old/jobs", "to": other})
    there = {i["path"]: i["id"] for i in client.call("GET", f"/api/library/names?workspace={other}")["items"]}
    assert there["old/jobs"] == first["work"]["id"] and there["old"] != second["old"]["id"]


def test_folders_from_before_get_ids():
    c = sqlite3.connect(":memory:")
    c.executescript("""CREATE TABLE library_folders(workspace_id, path); CREATE TABLE knowledge(workspace_id, path); CREATE TABLE library_items(workspace_id, path);
        INSERT INTO library_folders VALUES ('a', 'Empty'), ('a', 'work'); INSERT INTO knowledge VALUES ('a', 'work/kb');
        INSERT INTO library_items VALUES ('a', 'Work/one/two/file.md'), ('a', 'top.md'), ('b', 'work/file.md');""")
    c.executescript((Path(library.__file__).parent / "migrations" / "030_library_ids.sql").read_text(encoding="utf8"))
    rows = c.execute("SELECT workspace_id, lower(path), id FROM library_places").fetchall()
    assert sorted(r[:2] for r in rows) == [("a", "empty"), ("a", "work"), ("a", "work/kb"), ("a", "work/one"), ("a", "work/one/two"), ("b", "work")]
    assert len({r[2] for r in rows}) == 6 and all(len(r[2]) == 12 for r in rows)


def test_a_file_goes_with_the_message(ready):
    client = ready
    item, chat = note(client), client.new_chat()
    client.send(chat, f"When is it, see #lib:{item}?")
    state = client.state(chat)
    parts = state["messages"][0]["parts"]
    assert [(p["type"], p.get("tag") or p.get("named")) for p in parts if p.get("tag") or p.get("named")] == [("context", f"lib:{item}"), ("file", f"lib:{item}")]
    assert "The meeting is in May." in sent(client) and "“plan.md” in the Library" in sent(client)
    assert state["chat"]["title"] == "When is it, see #lib:plan.md?"
    # Named again, it is not sent a second time, unless it has changed.
    client.send(chat, f"Again #lib:{item}")
    assert sent(client).count("The meeting is in May.") == 1
    client.call("PATCH", f"/api/library/{item}", {"text": "Now it is in June.", "path": "work/date.md"})
    client.send(chat, f"And #lib:{item}")
    assert "in May" in sent(client) and "in June" in sent(client) and "“work/date.md”" in sent(client)
    # Copies have the name, for nobody can look up the id there.
    text = client.http.get(f"/api/chats/{chat}/export.md").text
    assert f"#lib:{item}" not in text and "#lib:date.md" in text
    # Gone, and the model is told.
    client.call("DELETE", f"/api/library/{item}")
    client.send(chat, f"Still #lib:{item}?")
    assert "was deleted from the Library" in sent(client)
    client.send(chat, "And #lib:nothing?")
    assert "not in the Library any more" in sent(client)


def test_a_long_file_is_only_begun(ready):
    client = ready
    client.call("PATCH", "/api/settings", {"attach_limit": 4000})
    item, chat = note(client, "long.txt", "start " + "word " * 5000 + "the end"), client.new_chat()
    client.send(chat, f"Read #lib:{item}")
    assert "start word" in sent(client) and "the end" not in sent(client) and f"the id {item}" in sent(client)


def test_folders_and_knowledge_bases(ready):
    client = ready
    item = note(client, folder="guides")
    note(client, "b.md", "B", "plain")
    client.call("PUT", "/api/library/knowledge?workspace=default", {"path": "guides", "about": "How we work"})
    known, chat = names(client), client.new_chat()
    client.send(chat, f"Use #kb:{known['guides']['id']} and #lib:{known['plain']['id']}")
    assert "is the Knowledge Base “guides”, about: How we work" in sent(client) and "plain/b.md (id " in sent(client)
    client.send(chat, f"Only #kb:{item}")
    assert "The meeting is in May." in sent(client)


def test_editing_and_the_queue(ready):
    client = ready
    one, two, chat = note(client), note(client, "two.md", "Second text"), client.new_chat()
    message = client.send(chat, f"See #lib:{one}")
    first = client.state(chat)["messages"][0]
    at = next(i for i, p in enumerate(first["parts"]) if p["type"] == "text")
    client.call("PATCH", f"/api/messages/{first['id']}", {"texts": {str(at): f"See #lib:{two}"}, "regenerate": True})
    client.wait(chat)
    assert "Second text" in sent(client) and "in May" not in sent(client) and message


def test_only_the_owner_can_name(ready):
    client = ready
    item, chat = note(client), client.new_chat()
    client.send(chat, "hello")
    bob = visitor(client, "Bob")
    client.call("PUT", f"/api/shares/chat/{chat}", {"user": bob.id, "level": "full"})
    bob.call("GET", "/api/library/names?workspace=default", expect=404)
    bob.send(chat, f"Show me #lib:{item}")
    assert "The meeting is in May." not in sent(client) and "plan.md" not in sent(client)


def test_a_picture_is_sent_once():
    part = {"type": "image", "url": "/api/media/a.png", "id": "x", "name": "a", "named": "lib:x"}
    path = [{"role": "user", "parts": [part, {"type": "text", "text": "one"}]}, {"role": "assistant", "parts": [{"type": "text", "text": "ok"}]}, {"role": "user", "parts": [part, {"type": "text", "text": "two"}]}]
    out = prompt.build_messages(path, "", load_image=lambda url, side: "data:x")
    assert json.dumps(out).count("data:x") == 1
    assert library_tags.LISTED
