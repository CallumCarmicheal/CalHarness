"""Chats in memory: temporary ones and questions on the side."""

from __future__ import annotations

import asyncio
import base64
import json
import time

from server import db, temporary

from .conftest import path_of, text_of
from .fake_mcp import png


def raw(tmp_path) -> bytes:
    return b"".join(f.read_bytes() for f in tmp_path.glob("chat.db*"))


def test_every_table_is_shared_or_in_memory(tmp_path):
    """A new table has to be put on one side, or temporary chats would write to the disk or miss a setting."""

    def names(c):
        return {
            r["name"]
            for r in c.execute("SELECT name FROM main.sqlite_master WHERE type = 'table'")
            if not r["name"].startswith(("sqlite_", "message_search_", "knowledge_sections_"))
        }

    async def look():
        base = db.Database(tmp_path / "chat.db")
        await base.open()
        try:
            return await base.run_both(names)
        finally:
            await base.close()

    saved, memory = asyncio.run(look())
    assert saved - memory == set(db.SHARED) and memory == {
        "chats",
        "chat_work",
        "messages",
        "queue",
        "message_search",
        "file_changes",
        "project_notes",
        "picture_numbers",
        "background_agents",
        "commands",
        "chat_pages",
        "made_folders",
        "rewrite_items",
        "memories",
    }


def test_a_temporary_chat_leaves_nothing(client, tmp_path):
    chat = client.call("POST", "/api/chats", {"temporary": True})
    assert (chat["temporary"], chat["title"]) == ("chat", temporary.TITLE)
    image = client.call("POST", "/api/attachments", {"name": "a.png", "data": base64.b64encode(png()).decode()})
    client.call("PATCH", "/api/settings", {"smart_titles": True, "recaps": True, "delete_unused_files": False})
    client.send(chat["id"], "zebra crossing words", attachments=[image])
    client.send(chat["id"], "and more", queue=True)
    state = client.state(chat["id"])
    assert text_of(path_of(state)[1]).startswith("You said: zebra") and state["chat"]["title"] == temporary.TITLE
    assert [c["id"] for c in client.call("GET", "/api/chats")] == [chat["id"]]
    assert client.call("GET", "/api/search?q=zebra") == []
    message = path_of(state)[1]["id"]
    client.call("POST", f"/api/messages/{message}/regenerate", {})
    client.wait(chat["id"])
    assert len(client.state(chat["id"])["messages"]) == 5 and client.call("GET", f"/api/chats/{chat['id']}/context")
    assert path_of(client.state(chat["id"]))[-1]["recap"] is None
    fork = client.call("POST", f"/api/messages/{message}/branch", {})
    assert fork["temporary"] == "chat"
    assert b"zebra" not in raw(tmp_path)
    file = tmp_path / "media" / image["url"].rsplit("/", 1)[1]
    client.call("DELETE", f"/api/chats/{chat['id']}")
    assert file.exists()  # The fork has it too.
    client.call("DELETE", f"/api/chats/{fork['id']}")
    assert not file.exists() and client.call("GET", "/api/chats") == []


def test_it_is_gone_when_the_app_closes(client, start_app, tmp_path):
    chat = client.call("POST", "/api/chats", {"temporary": True})["id"]
    image = client.call("POST", "/api/attachments", {"name": "a.png", "data": base64.b64encode(png()).decode()})
    client.send(chat, "zebra", attachments=[image])
    client.served.stop()
    assert not list((tmp_path / "media").glob("*")) and b"zebra" not in raw(tmp_path)
    again = start_app()
    again.call("GET", f"/api/chats/{chat}", expect=404)
    assert again.call("GET", "/api/chats") == []


def test_a_temporary_chat_can_be_kept(client):
    client.call("PATCH", "/api/settings", {"smart_titles": True})
    chat = client.call("POST", "/api/chats", {"temporary": True})["id"]
    client.send(chat, "zebra crossing")
    before = client.state(chat)
    client.call("POST", f"/api/chats/{chat}/keep", {})
    after = client.state(chat)
    assert [m["id"] for m in after["messages"]] == [m["id"] for m in before["messages"]] and after["messages"][0][
        "parts"
    ] == before["messages"][0]["parts"]
    assert (after["chat"]["title"], after["chat"]["temporary"]) == ("zebra crossing", "")
    assert client.call("GET", "/api/search?q=zebra")
    client.call("POST", f"/api/chats/{chat}/keep", {}, expect=400)
    client.send(chat, "go on")
    end = time.time() + 10
    while client.state(chat)["chat"]["title"] != "A fresh name" and time.time() < end:
        time.sleep(0.05)
    assert client.state(chat)["chat"]["title"] == "A fresh name" and len(client.state(chat)["messages"]) == 4


def test_a_question_on_the_side(client, tmp_path):
    chat = client.call("POST", "/api/chats", {})["id"]
    client.call("POST", f"/api/chats/{chat}/aside", {"text": "x"}, expect=400)
    client.send(chat, "hello")
    before = client.state(chat)
    aside = client.call("POST", f"/api/chats/{chat}/aside", {"text": "zebra?"})
    client.wait(aside["id"])
    state = client.state(aside["id"])
    path = path_of(state)
    assert (state["chat"]["temporary"], state["chat"]["origin"]) == ("aside", chat) and state["chat"][
        "starts_after"
    ] == path[1]["id"]
    assert [text_of(m) for m in path] == ["hello", "You said: hello", "zebra?", "You said: zebra?"]
    assert path[2]["parts"][0] == {"type": "context", "text": temporary.NOTE, "quiet": True}
    client.send(aside["id"], "and this?")
    assert [p["type"] for p in path_of(client.state(aside["id"]))[-2]["parts"]] == ["text"]  # The note is said once.
    client.call(
        "DELETE", f"/api/messages/{client.state(aside['id'])['chat']['starts_after']}"
    )  # The copy in the aside. It begins after the one before now.
    assert (
        client.state(aside["id"])["chat"]["starts_after"] == path_of(client.state(aside["id"]))[0]["id"]
        and len(path_of(client.state(chat))) == 2
    )
    assert client.state(chat)["messages"] == before["messages"]
    assert [c["id"] for c in client.call("GET", "/api/chats")] == [chat] and b"zebra" not in raw(tmp_path)
    client.call("DELETE", f"/api/chats/{chat}")
    client.call("GET", f"/api/chats/{aside['id']}", expect=404)


def test_asking_on_the_side_while_a_reply_is_written(client):
    chat = client.call("POST", "/api/chats", {})["id"]
    client.send(chat, "slow story", wait=False)
    end = time.time() + 10
    while len(text_of(path_of(client.state(chat))[-1])) < 20:
        assert time.time() < end
        time.sleep(0.02)
    aside = client.call("POST", f"/api/chats/{chat}/aside", {"text": "what is it about?"})["id"]
    client.wait(aside)
    path = path_of(client.state(aside))
    assert (
        len(text_of(path[1])) >= 20
        and path[1]["status"] == "stopped"
        and text_of(path[3]) == "You said: what is it about?"
    )
    assert client.state(chat)["running"]
    client.call("POST", f"/api/chats/{chat}/stop", {})


def test_only_a_few_asides_are_kept(client, monkeypatch):
    monkeypatch.setattr(temporary, "ASIDES", 2)
    chat = client.call("POST", "/api/chats", {})["id"]
    client.send(chat, "hello")
    ids = []
    for i in range(4):
        ids.append(client.call("POST", f"/api/chats/{chat}/aside", {"text": f"q{i}"})["id"])
        client.wait(ids[-1])
    for id in ids[:2]:
        client.call("GET", f"/api/chats/{id}", expect=404)
    assert client.state(ids[-1]) and json.dumps(client.call("GET", "/api/chats")).count('"id"') == 1
