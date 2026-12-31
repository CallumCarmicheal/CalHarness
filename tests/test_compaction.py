"""Notes in place of old messages, for a chat that gets too long."""

from __future__ import annotations

import base64
import json
import time

import pytest

from .conftest import path_of
from .test_context import on
from .tool_helpers import fake_server

LONG = (
    "The lamp turned slowly over the water. " * 112
)  # About 1,100 tokens, and the reply repeats it. The context is 8,192.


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
    assert given == before[: len(given)] and len(given) >= 3

    client.send(chat, "and now?")
    last = sent_text(requests[-1])
    assert "40 cm" in last and "turn 0" not in last and "turn 2" in last and "<context>" in last
    assert f"The first {notes['messages']} messages" in last
    assert path_of(client.state(chat))[-1]["usage"].get("left_out") is None
    size = client.call("GET", f"/api/chats/{chat}/size")
    assert "Compaction" in [g["name"] for g in size["groups"]] and size["left_out"] == 0
    assert "40 cm" in json.dumps(client.call("GET", f"/api/chats/{chat}/context")["messages"])


def test_every_export_has_the_notes(client):
    chat = client.new_chat()
    fill(client, chat)
    [holder] = noted(client, chat)
    text = client.http.get(f"/api/chats/{chat}/export.md").text
    first = holder["compact"]["text"].strip().split("\n")[0]
    assert "The chat was compacted here" in text and f"> {first}" in text

    def page(**options):
        return client.http.post(
            f"/api/chats/{chat}/copy.html", json={"options": options}, headers={"Origin": client.base}
        ).text

    assert first in page() and first not in page(notes=False)

    def link(**options):
        return client.call(
            "POST", "/api/links", {"kind": "chat", "target": chat, "access": "open", "options": options}
        )["token"]

    shown = lambda token: json.dumps(client.call("GET", f"/api/s/{token}"))  # noqa: E731
    assert "40 cm" in shown(link()) and "thought" not in (
        json.loads(shown(link()))["copy"]["messages"][-1]["compact"] or {}
    )
    hidden = link(notes=False)
    assert '"compact": {' not in shown(hidden)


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
    assert any(
        m["compact"] and m["compact"]["text"] == holder["compact"]["text"] for m in client.state(back)["messages"]
    )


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
    assert client.call("DELETE", f"/api/messages/{both[1]['id']}/compact") == {"ok": True}
    client.send(chat, "fifth question")
    assert "The lamp is blue." in sent_text(requests[-1]) and "third question" in sent_text(requests[-1])
    client.call("DELETE", f"/api/messages/{holder['id']}/compact")
    client.send(chat, "sixth question")
    assert "just one" in sent_text(requests[-1]) and "<context>" not in sent_text(requests[-1])
    client.call("DELETE", f"/api/messages/{holder['id']}/compact", expect=404)


def test_deleted_automatic_notes_come_back_when_it_is_too_full(client):
    chat = client.new_chat()
    fill(client, chat)
    client.call("DELETE", f"/api/messages/{noted(client, chat)[0]['id']}/compact")
    assert not noted(client, chat) and client.state(chat)["chat"]["overrides"] == {}
    client.send(chat, "and now?")
    settled(client, chat)
    assert noted(client, chat)


def compacted(client, chat):
    count = len(noted(client, chat))
    client.call("POST", f"/api/chats/{chat}/compact")
    wait_for(lambda: len(noted(client, chat)) > count)
    settled(client, chat)
    return noted(client, chat)


def test_edited_and_deleted_messages_make_notes_out_of_date(client, requests):
    client.call("PATCH", "/api/settings", {"compact": False})
    chat = client.new_chat()
    for text in ("first", "second", "third"):
        client.send(chat, text)
    compacted(client, chat)
    for text in ("fourth", "fifth"):
        client.send(chat, text)
    assert len(compacted(client, chat)) == 2
    path = path_of(client.state(chat))
    reply, newest = path[1], path[-1]
    client.call("PATCH", f"/api/messages/{newest['id']}", {"texts": {"0": "later"}})  # Below all notes.
    assert not any(m["compact"].get("changed") for m in noted(client, chat))
    client.call("PATCH", f"/api/messages/{reply['id']}", {"texts": {"0": "The lamp is 50 cm."}})
    assert [m["compact"]["changed"] for m in noted(client, chat)] == [[reply["id"]]] * 2
    client.send(chat, "how tall?")
    assert "- Message 2, by you: The lamp is 50 cm." in requests[-1]["messages"][1]["content"]
    copy = client.call("POST", f"/api/messages/{path_of(client.state(chat))[-1]['id']}/branch")["id"]
    assert noted(client, copy)[0]["compact"]["changed"] == [path_of(client.state(copy))[1]["id"]]
    client.call("DELETE", f"/api/messages/{path[2]['id']}")
    assert [m["compact"]["gone"] for m in noted(client, chat)] == [1, 1]
    # Anew: from the messages, not from the notes before, which were out of date as well.
    old, new = noted(client, chat)
    client.call("POST", f"/api/messages/{old['id']}/compact", expect=400)
    client.call("POST", f"/api/messages/{new['id']}/compact", expect=202)
    wait_for(lambda: noted(client, chat))
    settled(client, chat)
    [fresh] = noted(client, chat)
    assert "Kept from before" not in fresh["compact"]["text"] and not fresh["compact"].get("gone")


def test_a_chat_that_is_not_changed_keeps_the_notes_before(client, requests):
    """A new version of a question has the notes that are above it, and no others."""
    client.call("PATCH", "/api/settings", {"compact": False})
    chat = client.new_chat()
    for text in ("first", "second", "third"):
        client.send(chat, text)
    [old] = compacted(client, chat)
    for text in ("fourth", "fifth"):
        client.send(chat, text)
    compacted(client, chat)
    asked = path_of(client.state(chat))[4]
    client.call("PATCH", f"/api/messages/{asked['id']}", {"texts": {"0": "another third"}, "regenerate": True})
    client.wait(chat)
    assert [m["id"] for m in noted(client, chat)] == [old["id"]] and "changed" not in old["compact"]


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
    part = client.call(
        "POST", "/api/attachments", {"name": "lamp.txt", "data": base64.b64encode(text.encode()).decode()}
    )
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
    assert (
        call["status"] == "done" and "marmalade" in call["result"] and len(call["result"]) < 1000
    )  # Without asking the user.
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
    assert (
        "Bring those up to date" in sent_text(asked[1])
        and "40 cm" in sent_text(asked[1])
        and "turn 0 " not in sent_text(asked[1])
    )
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
    assert "Message 1. The user: the ferry is called Marigold" in found and found.index("Message 2. You") < found.index(
        "Message 1."
    )
    assert look('{"message": 3}') == "Message 3. The user:\n\nit leaves at nine"
    assert (
        "No earlier message" in look('{"words": "submarine"}')
        and "from 1 to" in look('{"message": 99}')
        and "Give words" in look("{}")
    )
    tools = json.dumps(requests[-1]["tools"])
    assert "search_earlier_messages" in tools and "read_attachment" not in tools


def test_pinned_messages_stay_word_for_word_in_front_of_the_notes(client, requests):
    on(client, ui_mode="off", compact=False)
    chat = client.new_chat()
    for text in ("the secret colour is teal", "how are you", "a third thing", "a fourth thing"):
        client.send(chat, text)
    path = path_of(client.state(chat))
    pin = lambda m, pinned=True: client.call("PUT", f"/api/messages/{m['id']}/pin", {"pinned": pinned})  # noqa: E731
    pin(path[0])
    client.send(chat, "still in its place")
    assert (
        sent_text(requests[-1]).count("the secret colour is teal") == 2
    )  # The question and the reply that repeats it. Nothing is added.
    assert client.call("POST", f"/api/chats/{chat}/compact")
    wait_for(lambda: noted(client, chat))
    asked = next(r for r in requests if "getting too long" in sent_text(r))
    assert "do not copy them into the notes" in sent_text(asked) and '- \\"the secret colour is teal' in sent_text(
        asked
    )
    client.send(chat, "after the notes")
    first = str(
        requests[-1]["messages"][1]["content"]
        if requests[-1]["messages"][0]["role"] == "system"
        else requests[-1]["messages"][0]["content"]
    )
    assert (
        first.index("Message 1, pinned")
        < first.index("the secret colour is teal")
        < first.index("were replaced by notes")
    )
    assert sent_text(requests[-1]).count("the secret colour is teal") == 1
    # Pinned afterwards, from behind the notes, also a reply.
    pin(path[3])
    client.send(chat, "once more")
    sent = sent_text(requests[-1])
    assert "Message 4, pinned. In it you wrote" in sent and sent.index("Message 1, pinned") < sent.index(
        "Message 4, pinned"
    )
    assert "Pinned messages" in [g["name"] for g in client.call("GET", f"/api/chats/{chat}/size")["groups"]]
    fork = client.call("POST", f"/api/messages/{path_of(client.state(chat))[-1]['id']}/branch")["id"]
    assert [m["pinned"] for m in path_of(client.state(fork))][:4] == [True, False, False, True]
    back = client.http.post("/api/chats/import", json=client.http.get(f"/api/chats/{chat}/export.json").json()).json()[
        "id"
    ]
    assert [m["pinned"] for m in path_of(client.state(back))][:4] == [True, False, False, True]
    pin(path[0], False)
    client.send(chat, "and again")
    assert "the secret colour is teal" not in sent_text(requests[-1])
    client.call("PUT", f"/api/messages/{path[0]['id']}/pin", {"pinned": "yes"}, expect=400)


def test_a_pinned_message_is_sent_when_the_oldest_are_left_out(client, requests):
    on(client, ui_mode="off", compact=False)
    chat = client.new_chat()
    client.send(chat, "remember the word marzipan")
    first = path_of(client.state(chat))[0]
    fill(client, chat, 4)
    assert "remember the word marzipan" not in sent_text(requests[-1])
    client.call("PUT", f"/api/messages/{first['id']}/pin", {"pinned": True})
    client.send(chat, "what was the word")
    assert "remember the word marzipan" in sent_text(requests[-1])


def test_the_notes_can_be_watched_while_they_are_written(client):
    on(client, ui_mode="off", compact=False)
    chat = client.new_chat()
    for text in ("slow notes for the lamp", "how tall is it", "and which colour"):
        client.send(chat, text)
    client.call("POST", f"/api/chats/{chat}/compact")
    live = wait_for(
        lambda: (
            (now := client.state(chat)["compacting"]) and now["phase"] == "writing" and len(now["text"]) > 10 and now
        )
    )
    assert (
        live["thought"].startswith("The lamp matters")
        and live["messages"] == 4
        and live["seconds"] >= 0
        and "started" not in live
    )
    # A page that opens now gets all of it, and then the rest in order.
    text = ""
    for event in client.events(chat, lambda e: e["type"] == "state" and not e["compacting"]):
        if event["type"] == "state" and event["compacting"]:
            text = event["compacting"]["text"]
        elif event["type"] == "notes" and event["kind"] == "text":
            text += event["text"]
    [holder] = noted(client, chat)
    assert text.strip() == holder["compact"]["text"] and holder["compact"]["thought"].startswith("The lamp matters")


def test_large_pinned_messages_do_not_cause_new_notes_every_time(client, requests):
    on(client, ui_mode="off")
    chat = client.new_chat()
    client.send(chat, f"first {LONG}")
    settled(client, chat)
    for m in path_of(client.state(chat)):
        client.call("PUT", f"/api/messages/{m['id']}/pin", {"pinned": True})
    fill(client, chat, 3)
    before = len(noted(client, chat))
    asked = sum("getting too long" in sent_text(r) for r in requests)
    for i in range(3):
        client.send(chat, f"short {i}")
        settled(client, chat)
    assert (
        sum("getting too long" in sent_text(r) for r in requests) <= asked + 1
        and len(noted(client, chat)) <= before + 1
    )


def test_too_much_pinned_is_said_clearly(client):
    on(client, ui_mode="off", compact=False)
    chat = client.new_chat()
    for i in range(5):
        client.send(chat, f"part {i} {LONG}")
        for m in path_of(client.state(chat)):
            client.call("PUT", f"/api/messages/{m['id']}/pin", {"pinned": True})
    last = path_of(client.state(chat))[-1]
    assert last["status"] == "error" and "Unpin some of them" in last["error"]


def test_pins_from_two_rounds_of_notes_and_the_same_start_each_time(client, requests):
    on(client, ui_mode="off", compact=False)
    chat = client.new_chat()
    pin = lambda n: client.call("PUT", f"/api/messages/{path_of(client.state(chat))[n]['id']}/pin", {"pinned": True})  # noqa: E731
    for text in ("alpha one", "alpha two", "alpha three"):
        client.send(chat, text)
    pin(0)
    client.call("POST", f"/api/chats/{chat}/compact")
    wait_for(lambda: len(noted(client, chat)) == 1)
    for text in ("beta one", "beta two", "beta three"):
        client.send(chat, text)
    pin(6)
    client.call("POST", f"/api/chats/{chat}/compact")
    wait_for(lambda: len(noted(client, chat)) == 2)
    client.send(chat, "gamma one")
    first = requests[-1]["messages"]
    said = sent_text(requests[-1])
    assert (
        said.index("alpha one") < said.index("beta one") < said.index("were replaced by notes")
        and "Those the user pinned stand above in full" in said
    )
    client.send(chat, "gamma two")
    assert requests[-1]["messages"][: len(first)] == first


def test_a_pinned_reply_keeps_its_tool_calls(client, requests, fake_server):
    from server.compaction import pin_parts

    parts = [
        {"type": "tool", "name": "echo", "args": {"text": "hi"}, "result": "echo: hi"},
        {"type": "text", "text": "Done."},
    ]
    text = pin_parts([(4, {"role": "assistant", "parts": parts})])[1]["text"]
    assert text.index('echo with {"text": "hi"}') < text.index("echo: hi") < text.index("Done.")


def test_an_error_while_showing_the_notes_does_not_stop_them(client, monkeypatch):
    on(client, ui_mode="off", compact=False)
    chat = client.new_chat()
    for text in ("one", "two", "three"):
        client.send(chat, text)
    monkeypatch.setattr(client.served.app.state.api.agent.compactor, "_watch", lambda *_: 1 / 0)
    client.call("POST", f"/api/chats/{chat}/compact")
    assert wait_for(lambda: noted(client, chat))
