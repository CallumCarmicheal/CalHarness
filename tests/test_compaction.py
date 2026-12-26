"""Notes in place of old messages, for a chat that gets too long."""

from __future__ import annotations

import base64
import json
import time

import pytest

from .conftest import path_of
from .test_context import on
from .tool_helpers import fake_server  # noqa: F401

LONG = "The lamp turned slowly over the water. " * 112  # About 1,100 tokens, and the reply repeats it. The context is 8,192.


@pytest.fixture(autouse=True)
def turned_on(client):
    client.call("PATCH", "/api/settings", {"compact": True})


def wait_for(check, what: str = "it"):
    deadline = time.time() + 15
    while not (found := check()):
        assert time.time() < deadline, f"waited for {what}"
        time.sleep(0.03)
    return found


def settled(client, chat):
    """After the reply, and after what comes behind it."""
    client.wait(chat)
    wait_for(lambda: chat not in client.served.app.state.api.agent.background.tasks, "the background work")
    return client.state(chat)


def noted(client, chat) -> list[dict]:
    return [m for m in path_of(client.state(chat)) if m["compact"]]


def sent_text(request) -> str:
    return json.dumps(request["messages"], ensure_ascii=False)


def fill(client, chat, turns=3):
    for i in range(turns):
        client.send(chat, f"turn {i} {LONG}")
        settled(client, chat)


def test_old_messages_become_notes_before_the_context_is_full(client, requests):
    on(client, ui_mode="off")
    chat = client.new_chat()
    fill(client, chat)
    [holder] = noted(client, chat)
    notes = holder["compact"]
    path = path_of(client.state(chat))
    assert len(path) == 6 and holder["id"] == path[notes["messages"] - 1]["id"] and holder["role"] == "assistant"
    assert notes["auto"] and notes["after"] < notes["before"] and "40 cm" in notes["text"]
    # It was asked at the end of the chat as it was sent, so the model did not read it again.
    asked = next(i for i, r in enumerate(requests) if "too long for you" in sent_text(r))
    before, given = requests[asked - 1]["messages"], requests[asked]["messages"][:-1]
    assert given == before[:len(given)] and len(given) >= 3

    client.send(chat, "and now?")
    last = sent_text(requests[-1])
    assert "40 cm" in last and "turn 0" not in last and "turn 2" in last and "<context>" in last
    assert f"The first {notes['messages']} messages" in last
    assert path_of(client.state(chat))[-1]["usage"].get("left_out") is None
    size = client.call("GET", f"/api/chats/{chat}/size")
    assert "Notes about earlier messages" in [g["name"] for g in size["groups"]] and size["left_out"] == 0
    assert "40 cm" in json.dumps(client.call("GET", f"/api/chats/{chat}/context")["messages"])


def test_other_versions_keep_their_own_past(client, requests):
    chat = client.new_chat()
    fill(client, chat)
    [holder] = noted(client, chat)
    first = path_of(client.state(chat))[0]
    client.call("PATCH", f"/api/messages/{first['id']}", {"texts": {"0": "another start"}, "regenerate": True})
    settled(client, chat)
    assert noted(client, chat) == [] and "40 cm" not in sent_text(requests[-1])
    client.call("POST", f"/api/messages/{first['id']}/activate")
    assert [m["id"] for m in noted(client, chat)] == [holder["id"]]
    copy = client.call("POST", f"/api/messages/{path_of(client.state(chat))[-1]['id']}/branch")["id"]
    assert noted(client, copy)[0]["compact"] == holder["compact"]
    exported = client.http.get(f"/api/chats/{chat}/export.json").json()
    back = client.call("POST", "/api/chats/import", exported)["id"]
    assert any(m["compact"] and m["compact"]["text"] == holder["compact"]["text"] for m in client.state(back)["messages"])


def test_by_hand_edit_and_take_away(client, requests):
    client.call("PATCH", "/api/settings", {"compact": False})
    chat = client.new_chat()
    client.send(chat, "just one")
    client.call("POST", f"/api/chats/{chat}/compact", expect=400)
    for text in ("second question", "third question"):
        client.send(chat, text)
    client.call("POST", f"/api/chats/{chat}/compact")
    holder = wait_for(lambda: noted(client, chat))[0]
    settled(client, chat)
    assert not holder["compact"]["auto"] and holder["compact"]["messages"] == 4
    client.call("PATCH", f"/api/messages/{holder['id']}/compact", {"text": "The lamp is blue."})
    client.send(chat, "fourth question")
    assert "The lamp is blue." in sent_text(requests[-1]) and "second question" not in sent_text(requests[-1])
    # Notes on top of notes take over what still matters.
    client.call("POST", f"/api/chats/{chat}/compact")
    both = wait_for(lambda: (found := noted(client, chat)) and len(found) == 2 and found)
    settled(client, chat)
    assert "Kept from before" in both[1]["compact"]["text"] and both[1]["compact"]["messages"] == 6
    assert client.call("DELETE", f"/api/messages/{both[1]['id']}/compact") == {"turned_off": False}
    client.send(chat, "fifth question")
    assert "The lamp is blue." in sent_text(requests[-1]) and "third question" in sent_text(requests[-1])
    client.call("DELETE", f"/api/messages/{holder['id']}/compact")
    client.send(chat, "sixth question")
    assert "just one" in sent_text(requests[-1]) and "<context>" not in sent_text(requests[-1])
    client.call("DELETE", f"/api/messages/{holder['id']}/compact", expect=404)


def test_taking_automatic_notes_away_turns_them_off_for_the_chat(client):
    chat = client.new_chat()
    fill(client, chat)
    assert client.call("DELETE", f"/api/messages/{noted(client, chat)[0]['id']}/compact") == {"turned_off": True}
    assert client.state(chat)["chat"]["overrides"] == {"compact": False}


def test_a_long_message_makes_room_before_the_reply(client, requests):
    chat = client.new_chat()
    fill(client, chat, 2)
    assert not noted(client, chat)
    client.send(chat, "a last one " + LONG * 3)
    assert noted(client, chat)[0]["compact"]["messages"] in (2, 4)
    reply = path_of(client.state(chat))[-1]
    assert reply["status"] == "done" and not reply["usage"].get("left_out")
    answered = next(r for r in reversed(requests) if "too long for you" not in sent_text(r))
    assert "40 cm" in sent_text(answered) and "a last one" in sent_text(answered)


def test_when_no_notes_come_the_oldest_messages_are_left_out(client, requests):
    chat = client.new_chat()
    client.send(chat, "no notes please " + LONG)
    fill(client, chat, 4)
    assert not noted(client, chat) and path_of(client.state(chat))[-1]["usage"]["left_out"] > 0
    # It is not tried again after every reply.
    assert sum("too long for you" in sent_text(r) for r in requests) == 1


def test_a_new_message_comes_first(client):
    client.call("PATCH", "/api/settings", {"compact": False})
    chat = client.new_chat()
    for text in ("slow notes", "second question"):
        client.send(chat, text)
    client.call("POST", f"/api/chats/{chat}/compact")
    wait_for(lambda: client.state(chat)["compacting"])
    client.send(chat, "never mind")
    assert not client.state(chat)["compacting"] and not noted(client, chat)
    client.call("POST", f"/api/chats/{chat}/compact")
    wait_for(lambda: client.state(chat)["compacting"])
    client.call("DELETE", f"/api/chats/{chat}/compact")
    wait_for(lambda: not client.state(chat)["compacting"])
    assert not noted(client, chat)


def test_attached_text_can_still_be_read(client, requests):
    client.call("PATCH", "/api/settings", {"compact": False})
    chat = client.new_chat()
    text = "Height of the lamp. " + "x" * 15_000 + " The secret word is marmalade."
    part = client.call("POST", "/api/attachments", {"name": "lamp.txt", "data": base64.b64encode(text.encode()).decode()})
    client.send(chat, "here is a file", attachments=[part])
    assert "tools" not in requests[-1]
    client.send(chat, "second question")
    client.call("POST", f"/api/chats/{chat}/compact")
    wait_for(lambda: noted(client, chat))
    settled(client, chat)

    client.send(chat, f'call chat_files__read_attachment {{"id": "{part["id"]}", "find": "secret word"}}')
    first = next(r for r in requests if "chat_files__read_attachment" in json.dumps(r.get("tools", [])))
    assert f"Attached text {part['id']}: lamp.txt" in sent_text(first) and "x" * 500 not in sent_text(first)
    [call] = [p for p in path_of(client.state(chat))[-1]["parts"] if p["type"] == "tool"]
    assert call["status"] == "done" and "marmalade" in call["result"] and len(call["result"]) < 1000  # Without asking the user.
    client.send(chat, 'call chat_files__read_attachment {"id": "nothing"}')
    assert "There is no attached text" in path_of(client.state(chat))[-1]["parts"][0]["result"]


def test_settings_and_other_rules(client):
    for bad in (29, 96, "80", 50.5):
        client.call("PATCH", "/api/settings", {"compact_at": bad}, expect=400)
    chat = client.new_chat(overrides={"compact_at": 60})
    assert client.state(chat)["chat"]["overrides"] == {"compact_at": 60}
    message = client.send(chat, "hello")
    client.call("PATCH", f"/api/messages/{message}/compact", {"text": "x"}, expect=404)


def test_a_chat_far_too_long_gets_notes_in_pieces(client, requests):
    """Such as one from before this was turned on: no single request can hold it."""
    client.call("PATCH", "/api/settings", {"compact": False})
    chat = client.new_chat()
    fill(client, chat, 6)
    client.call("PATCH", "/api/settings", {"compact": True})
    client.send(chat, "and now")
    asked = [r for r in requests if "too long for you" in sent_text(r)]
    held = noted(client, chat)
    assert len(asked) == len(held) >= 2 and held[-1]["compact"]["messages"] >= 8
    # Each piece starts from the notes before it, not from the messages those stand for.
    assert "Bring those up to date" not in sent_text(asked[0]) and "turn 0 " in sent_text(asked[0])
    assert "Bring those up to date" in sent_text(asked[1]) and "40 cm" in sent_text(asked[1]) and "turn 0 " not in sent_text(asked[1])
    reply = path_of(client.state(chat))[-1]
    assert reply["status"] == "done" and not reply["usage"].get("left_out")


def test_old_messages_can_be_searched(client, requests):
    client.call("PATCH", "/api/settings", {"compact": False})
    chat = client.new_chat()
    for text in ("the ferry is called Marigold", "it leaves at nine", "what else"):
        client.send(chat, text)
    client.call("POST", f"/api/chats/{chat}/compact")
    wait_for(lambda: noted(client, chat))
    settled(client, chat)

    def look(args: str) -> str:
        client.send(chat, f"call chat_files__search_earlier_messages {args}")
        return next(p for p in path_of(client.state(chat))[-1]["parts"] if p["type"] == "tool")["result"]

    found = look('{"words": "marigold FERRY"}')
    assert "Message 1. The user: the ferry is called Marigold" in found and found.index("Message 2. You") < found.index("Message 1.")
    assert look('{"message": 3}') == "Message 3. The user:\n\nit leaves at nine"
    assert "No earlier message" in look('{"words": "submarine"}') and "from 1 to" in look('{"message": 99}') and "Give words" in look("{}")
    tools = json.dumps(requests[-1]["tools"])
    assert "search_earlier_messages" in tools and "read_attachment" not in tools
