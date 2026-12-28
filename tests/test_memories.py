"""What the model remembers in one chat."""

from __future__ import annotations

import json

import pytest

from .conftest import path_of
from .test_asking import call as asks
from .test_browser import SHOTS, browser, expect, page  # noqa: F401
from .test_compaction import fill, noted
from .test_users import visitor


@pytest.fixture
def chat(client):
    client.call("PATCH", "/api/servers/memory", {"enabled": True})
    return client.new_chat()


def call(client, chat, name, **args):
    client.send(chat, asks(name, **args))
    return next(p for p in path_of(client.state(chat))[-1]["parts"] if p["type"] == "tool")


def sent(requests):
    return json.dumps(requests[-1]["messages"], ensure_ascii=False)


def kept(client, chat):
    return {m["number"]: m["text"] for m in client.state(chat)["memories"]}


def test_saved_changed_and_forgotten_without_asking(client, chat):
    call(client, chat, "memory__save_memory", text="The lamp is red.")
    call(client, chat, "memory__save_memory", text="The user likes tea.")
    assert kept(client, chat) == {1: "The lamp is red.", 2: "The user likes tea."}
    call(client, chat, "memory__change_memory", number=1, text="The lamp is blue.")
    call(client, chat, "memory__forget_memory", number=2)
    assert kept(client, chat) == {1: "The lamp is blue."}
    call(client, chat, "memory__save_memory", text="A third.")
    assert list(kept(client, chat)) == [1, 3]  # A number is not used twice.
    part = call(client, chat, "memory__forget_memory", number=9)
    assert part["status"] == "error" and "no memory 9" in part["result"]
    assert call(client, chat, "memory__save_memory", text="x" * 1001)["status"] == "error"


def test_told_only_where_the_chat_does_not_say_it(client, chat, requests):
    call(client, chat, "memory__save_memory", text="The lamp is red.")
    client.send(chat, "next")
    assert "Your memories" not in sent(requests)  # The call stands in the chat, so nothing is read again.
    # What the user does is told, for the model cannot know it.
    client.call("POST", f"/api/chats/{chat}/memories", {"text": "Water the plants."}, expect=201)
    client.call("DELETE", f"/api/chats/{chat}/memories/1")
    client.send(chat, "next")
    assert "2. Water the plants." in sent(requests) and "taken away since, so do not go by them any more: 1." in sent(
        requests
    )
    client.call("PATCH", f"/api/chats/{chat}/memories/2", {"text": "Water the roses."})
    client.send(chat, "next")
    assert "2. Water the roses." in sent(requests) and "plants" not in sent(requests)
    client.call("PATCH", f"/api/chats/{chat}/memories/1", {"text": "x"}, expect=404)
    client.call("PATCH", f"/api/chats/{chat}/memories/two", {"text": "x"}, expect=404)
    client.call("PATCH", f"/api/chats/{chat}/memories/2", {"text": " "}, expect=400)


def test_it_survives_compaction_and_goes_with_a_branch(client, chat, requests):
    call(client, chat, "memory__save_memory", text="The lamp is red.")
    client.call("PATCH", "/api/settings", {"compact": True})
    fill(client, chat, 5)
    assert noted(client, chat)
    client.send(chat, "next")
    assert "1. The lamp is red." in sent(requests)
    branch = client.call("POST", f"/api/messages/{path_of(client.state(chat))[-1]['id']}/branch")["id"]
    assert kept(client, branch) == {1: "The lamp is red."}
    client.call("DELETE", f"/api/chats/{branch}/memories/1")
    assert kept(client, branch) == {} and kept(client, chat) == {1: "The lamp is red."}
    assert kept(client, client.new_chat()) == {}


def test_chats_that_are_not_saved(client, chat, tmp_path):
    client.send(chat, "hello")
    client.call("POST", f"/api/chats/{chat}/memories", {"text": "The lamp is red."}, expect=201)
    aside = client.call("POST", f"/api/chats/{chat}/aside", {"text": "x"})["id"]
    client.wait(aside)
    assert kept(client, aside) == {1: "The lamp is red."}
    loose = client.call("POST", "/api/chats", {"temporary": True})["id"]
    client.send(loose, "hello")
    client.call("POST", f"/api/chats/{loose}/memories", {"text": "zebra crossing"}, expect=201)

    def saved() -> bytes:
        try:
            return b"".join(f.read_bytes() for f in tmp_path.glob("chat.db*"))
        except PermissionError:  # Windows, while SQLite has it.
            return b""

    from .test_compaction import wait_for

    assert b"zebra crossing" not in wait_for(saved, "the database")
    client.call("POST", f"/api/chats/{loose}/keep", {})
    assert kept(client, loose) == {1: "zebra crossing"}


def test_only_who_may_write(client, chat):
    bob = visitor(client, "Bob")
    client.call("POST", f"/api/chats/{chat}/memories", {"text": "one"}, expect=201)
    bob.call("POST", f"/api/chats/{chat}/memories", {"text": "two"}, expect=404)
    client.call("PUT", f"/api/shares/chat/{chat}", {"user": bob.id, "level": "read"})
    bob.call("DELETE", f"/api/chats/{chat}/memories/1", expect=403)
    assert kept(client, chat) == {1: "one"}


def test_in_the_page(page, client):  # noqa: F811
    client.call("PATCH", "/api/servers/memory", {"enabled": True})
    chat = client.new_chat()
    call(client, chat, "memory__save_memory", text="The lamp is red.")
    page.goto(f"{client.base}/#/chat/{chat}")
    if not page.get_by_role("complementary", name="Session").is_visible():
        page.get_by_role("button", name="Session", exact=True).click()
    here = page.get_by_role("complementary", name="Session").get_by_role("list", name="Memories")
    expect(here.get_by_role("listitem")).to_have_text(["The lamp is red."])
    here.get_by_role("button", name="Change this memory").click()
    here.get_by_role("textbox", name="Memory").fill("The lamp is blue.")
    page.keyboard.press("Enter")
    page.get_by_role("button", name="Add a memory").click()
    here.get_by_role("textbox", name="Memory").fill("Tea at five.")
    here.get_by_role("button", name="Save").click()
    expect(here.get_by_role("listitem")).to_have_text(["The lamp is blue.", "Tea at five."])
    page.screenshot(path=SHOTS / "memories.png")
    here.get_by_role("button", name="Forget this memory").first.click()
    expect(here.get_by_role("listitem")).to_have_text(["Tea at five."])
