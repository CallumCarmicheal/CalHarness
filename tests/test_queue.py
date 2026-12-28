"""Queued messages: order, pausing, editing, and that the server sends them by itself."""

from __future__ import annotations

import base64
import time

from .conftest import path_of, text_of


def queue_of(client, chat: str) -> list[str]:
    return [q["text"] for q in client.state(chat)["queue"]]


def later(client, chat: str, text: str, **extra) -> str:
    """Queues a message and returns its id."""
    assert client.call("POST", f"/api/chats/{chat}/send", {"text": text, "queue": True, **extra})["queued"]
    return client.state(chat)["queue"][-1]["id"]


def settled(client, chat: str) -> list[str]:
    """Waits until nothing runs or is queued, and returns what the user wrote."""
    deadline = time.time() + 20
    while (state := client.state(chat))["running"] or state["queue"]:
        assert time.time() < deadline
        time.sleep(0.03)
    return [text_of(m) for m in path_of(state) if m["role"] == "user"]


def test_messages_are_sent_one_by_one(client, requests):
    chat = client.new_chat()
    client.send(chat, "slow story", wait=False)
    first, second, third = (later(client, chat, t) for t in ("one", "two", "three"))
    client.call("PATCH", f"/api/queue/{third}", {"before": first})
    assert queue_of(client, chat) == ["three", "one", "two"]
    client.call("PATCH", f"/api/queue/{third}", {"before": None})
    client.call("PATCH", f"/api/queue/{second}", {"text": "two, but better"})
    client.call("DELETE", f"/api/queue/{first}")
    client.call("DELETE", f"/api/queue/{first}", expect=404)
    client.call("PATCH", f"/api/queue/{second}", {"text": "  "}, expect=400)
    assert settled(client, chat) == ["slow story", "two, but better", "three"]
    assert [m["status"] for m in path_of(client.state(chat)) if m["role"] == "assistant"] == ["done"] * 3
    # With nothing before it, a message is sent at once.
    assert "message_id" in client.call("POST", f"/api/chats/{chat}/send", {"text": "now", "queue": True})
    client.wait(chat)


def test_pause_and_stop(client):
    chat = client.new_chat()
    client.send(chat, "slow story", wait=False)
    later(client, chat, "one")
    later(client, chat, "two")
    client.call("PATCH", f"/api/chats/{chat}/queue", {"paused": True})
    client.wait(chat)
    time.sleep(0.2)
    assert queue_of(client, chat) == ["one", "two"] and client.state(chat)["chat"]["queue_paused"] == "user"
    # One of them can go first, and the queue stays paused.
    client.call("POST", f"/api/queue/{client.state(chat)['queue'][1]['id']}/send")
    client.wait(chat)
    assert queue_of(client, chat) == ["one"]
    client.call("PATCH", f"/api/chats/{chat}/queue", {"paused": False})
    assert settled(client, chat) == ["slow story", "two", "one"]
    # Stopping a reply holds back what comes after it.
    client.send(chat, "slow story", wait=False)
    later(client, chat, "after")
    client.call("POST", f"/api/chats/{chat}/stop")
    state = client.state(chat)
    assert state["chat"]["queue_paused"] == "stopped" and not state["running"] and queue_of(client, chat) == ["after"]
    client.call("DELETE", f"/api/queue/{state['queue'][0]['id']}")
    assert client.state(chat)["chat"]["queue_paused"] == ""


def test_send_now_stops_the_reply(client):
    chat = client.new_chat()
    client.send(chat, "slow story", wait=False)
    later(client, chat, "one")
    urgent = later(client, chat, "urgent")
    deadline = time.time() + 10
    while not text_of(client.state(chat)["messages"][-1]) and time.time() < deadline:
        time.sleep(0.02)
    client.call("POST", f"/api/queue/{urgent}/send")
    # What was written stays, and the rest of the queue goes on by itself.
    assert settled(client, chat) == ["slow story", "urgent", "one"]
    replies = [m for m in path_of(client.state(chat)) if m["role"] == "assistant"]
    assert [m["status"] for m in replies] == ["stopped", "done", "done"] and text_of(replies[0])
    client.call("POST", f"/api/queue/{urgent}/send", expect=404)
    # A queue that the user paused stays paused.
    client.send(chat, "slow story", wait=False)
    later(client, chat, "waits")
    urgent = later(client, chat, "again urgent")
    client.call("PATCH", f"/api/chats/{chat}/queue", {"paused": True})
    client.call("POST", f"/api/queue/{urgent}/send")
    client.wait(chat)
    assert queue_of(client, chat) == ["waits"] and client.state(chat)["chat"]["queue_paused"] == "user"


def test_a_failed_reply_pauses(client):
    chat = client.new_chat()
    client.send(chat, "slow drop story", wait=False)
    later(client, chat, "after")
    client.wait(chat)
    time.sleep(0.1)
    assert client.state(chat)["chat"]["queue_paused"] == "error" and queue_of(client, chat) == ["after"]


def test_not_sent_while_it_is_edited(client):
    chat = client.new_chat()
    client.send(chat, "slow story", wait=False)
    item = later(client, chat, "draft")
    client.call("PATCH", f"/api/queue/{item}", {"editing": True})
    client.wait(chat)
    time.sleep(0.2)
    assert queue_of(client, chat) == ["draft"]
    client.call("PATCH", f"/api/queue/{item}", {"text": "final", "editing": False})
    assert settled(client, chat) == ["slow story", "final"]


def test_files_and_restart(client, start_app, requests):
    chat = client.new_chat()
    client.send(chat, "slow story", wait=False)
    note = client.call(
        "POST", "/api/attachments", {"name": "note.txt", "data": base64.b64encode(b"The code is 7431.").decode()}
    )
    assert len(note["id"]) == 12
    item = later(client, chat, "", attachments=[note])
    assert client.state(chat)["queue"][0]["attachments"] == [note]
    client.served.stop()
    again = start_app()
    state = again.state(chat)
    # It waits for the user, since the reply before it was cut off.
    assert (
        state["chat"]["queue_paused"] == "restart"
        and [q["id"] for q in state["queue"]] == [item]
        and not state["running"]
    )
    requests.clear()
    again.call("PATCH", f"/api/chats/{chat}/queue", {"paused": False})
    settled(again, chat)
    assert "The code is 7431." in str(requests) and note["id"] not in str(requests)
    [file] = [p for m in again.state(chat)["messages"] for p in m["parts"] if p["type"] == "file"]
    assert file["id"] == note["id"]
