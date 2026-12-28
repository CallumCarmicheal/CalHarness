"""Files that stand in a chat word for word, and stay there."""

from __future__ import annotations

import json

import pytest

from . import fake_lmstudio
from .conftest import path_of
from .test_compaction import LONG, settled, wait_for

WORDS = (
    "\n".join(
        f"Line {i}: the keeper wrote down the wind, the tide and the ships that passed at hour {i % 24}."
        for i in range(3400)
    )
    + "\nThe hidden word is pomegranate."
)
ABOUT = len(WORDS) / 3.7  # Tokens. About 80,000.


@pytest.fixture
def roomy(client, requests):
    """A model with room for it."""
    client.requests = requests
    kept = dict(fake_lmstudio.LOADED)
    for name in kept:
        fake_lmstudio.LOADED[name] = {"context_length": 120_000}
    client.call("PATCH", "/api/settings", {"default_model": "fake-good", "compact": True, "compact_at": 85})
    yield client
    fake_lmstudio.LOADED.clear()
    fake_lmstudio.LOADED.update(kept)


def book(text=WORDS, **more):
    return {"type": "file", "name": "log.txt", "text": text, **more}


def sent(client, at=-1):
    """All that the model got, as one text."""
    out = []
    for m in client.requests[at]["messages"]:
        out.append(
            m["content"] if isinstance(m["content"], str) else "\n".join(p.get("text", "") for p in m["content"])
        )
    return "\n".join(out)


def file_of(client, chat):
    return next((m, p) for m in path_of(client.state(chat)) for p in m["parts"] if p["type"] == "file")


def groups(client, chat):
    return {g["name"]: g for g in client.call("GET", f"/api/chats/{chat}/size")["groups"]}


def put(client, chat, **flags):
    message, part = file_of(client, chat)
    return client.call("PUT", f"/api/messages/{message['id']}/whole", {"file": part["id"], **flags})


def notes_in(client, chat):
    return [m for m in path_of(client.state(chat)) if m["compact"]]


def test_the_whole_file_goes_along_and_survives_two_compactions(roomy):
    assert 78_000 < ABOUT < 90_000
    chat = roomy.new_chat()
    roomy.send(chat, "Read this", attachments=[book()])
    settled(roomy, chat)
    assert WORDS not in sent(roomy) and "Only the start" in sent(roomy)  # As it always was, unless the user wants more.
    put(roomy, chat, keep=True)
    message, part = file_of(roomy, chat)
    assert part["whole"] and part["keep"] and part["text"] == WORDS and "size" not in part and "newer" not in part

    roomy.send(chat, "And now?")
    settled(roomy, chat)
    assert sent(roomy).count(WORDS) == 1
    group = groups(roomy, chat)["Whole files"]
    assert group["files"] == [
        {
            "id": part["id"],
            "message": message["id"],
            "name": "log.txt",
            "tokens": group["files"][0]["tokens"],
            "keep": True,
        }
    ]
    assert group["tokens"] >= group["files"][0]["tokens"] * 0.99

    asked = []
    for turn in range(40):
        roomy.send(chat, f"turn {turn} {LONG * 2}")
        settled(roomy, chat)
        asked += [
            i
            for i, r in enumerate(roomy.requests)
            if "too long for you" in json.dumps(r["messages"][-1]) and i not in asked
        ]
        if len(notes_in(roomy, chat)) == 2:
            break
    assert (
        len(notes_in(roomy, chat)) == 2 and turn > 6
    )  # Not after every reply, though the file fills most of the context.
    assert 'the whole file "log.txt"' in sent(roomy, asked[0])  # The model is told that it stays.
    roomy.send(chat, "What is the word?")
    text = sent(roomy)
    assert text.count(WORDS) == 1 and "turn 0 " not in text and "From message 1, kept whole" in text
    assert text.index(WORDS) < text.index("were replaced by notes")  # New notes do not change what is above them.
    assert "Attached text" not in text
    assert "Compaction" in groups(roomy, chat) and groups(roomy, chat)["Whole files"]["files"][0]["keep"]

    # Without the pin it goes the way of its message.
    put(roomy, chat, keep=False)
    roomy.send(chat, "Still there?")
    assert "pomegranate" not in sent(roomy) and "Attached text" in sent(roomy)
    assert "Whole files" not in groups(roomy, chat)


def test_from_the_message_box(roomy):
    chat = roomy.new_chat()
    roomy.send(chat, "Read this", attachments=[book(whole=True)])
    assert WORDS in sent(roomy)
    assert "keep" not in file_of(roomy, chat)[1]
    put(roomy, chat, whole=False)
    assert file_of(roomy, chat)[1]["size"] == len(WORDS)
    roomy.send(chat, "Again")
    assert "pomegranate" not in sent(roomy)


def test_nothing_is_sent_when_it_does_not_fit(roomy):
    chat, before = roomy.new_chat(), len(roomy.requests)
    roomy.send(chat, "Read this", attachments=[book(WORDS * 2, whole=True)])
    reply = path_of(settled(roomy, chat) and roomy.state(chat))[-1]
    assert reply["status"] == "error" and len(roomy.requests) == before
    said = json.dumps(reply["error"], ensure_ascii=False)
    assert (
        "whole_too_large" in said
        and "“log.txt” takes about" in said
        and "more than is free" in said
        and "nothing was sent" in said
    )
    put(roomy, chat, whole=False)
    roomy.call("POST", f"/api/messages/{reply['id']}/regenerate", {})
    assert path_of(roomy.wait(chat) or roomy.state(chat))[-1]["status"] == "done"


def test_a_changed_file_is_offered_and_not_swapped(roomy):
    item = roomy.call("POST", "/api/library", {"name": "plan.md", "text": "The meeting is in May."})["id"]
    chat = roomy.new_chat()
    roomy.send(chat, f"See #lib:{item}", attachments=[{"type": "whole", "id": item, "name": "plan.md", "keep": True}])
    part = file_of(roomy, chat)[1]
    assert part["whole"] and part["keep"] and part["version"] and "newer" not in part
    roomy.call("PATCH", f"/api/library/{item}", {"text": "The meeting is in June."})
    assert file_of(roomy, chat)[1]["newer"] is True
    roomy.send(chat, "When?")
    assert "in May" in sent(roomy) and "in June" not in sent(roomy)
    put(roomy, chat, newest=True)
    roomy.send(chat, "And now?")
    assert "in June" in sent(roomy) and "in May" not in sent(roomy)
    part = file_of(roomy, chat)[1]
    assert part["keep"] and "newer" not in part
    roomy.call("PUT", f"/api/messages/{file_of(roomy, chat)[0]['id']}/whole", {"file": "nothing"}, expect=404)
    roomy.call("PUT", f"/api/messages/{file_of(roomy, chat)[0]['id']}/whole", {"file": item, "keep": "yes"}, expect=400)


def test_articles_that_every_chat_gets(roomy):
    roomy.call("PATCH", "/api/servers/knowledge", {"enabled": True, "by_default": True})
    item = roomy.call("POST", "/api/library", {"name": "rules.md", "folder": "House", "text": WORDS})["id"]
    assert roomy.call("PATCH", f"/api/library/{item}", {"always": True})["always"]
    chat = roomy.new_chat()
    roomy.send(chat, "Hello")
    assert "pomegranate" not in sent(roomy)  # It is in no Knowledge Base yet.
    roomy.call("PUT", "/api/library/knowledge", {"path": "House"})
    roomy.send(chat, "Hello again")
    assert (
        roomy.requests[-1]["messages"][0]["role"] == "system" and WORDS in roomy.requests[-1]["messages"][0]["content"]
    )
    assert groups(roomy, chat)["Whole files"]["files"][0] | {"tokens": 0} == {
        "id": item,
        "name": "rules.md",
        "always": True,
        "tokens": 0,
    }
    roomy.call("PATCH", f"/api/chats/{chat}", {"overrides": {"knowledge_off": ["House"]}})
    roomy.send(chat, "Without it")
    assert "pomegranate" not in sent(roomy)
    roomy.call("PATCH", f"/api/chats/{chat}", {"overrides": {"knowledge_off": None}})
    roomy.call("PATCH", f"/api/library/{item}", {"text": WORDS * 2})
    roomy.send(chat, "Too much")
    assert "whole_too_large" in json.dumps(path_of(roomy.state(chat))[-1]["error"])


def test_a_message_that_waits_keeps_the_choice(roomy):
    item = roomy.call("POST", "/api/library", {"name": "log.md", "text": WORDS})["id"]
    chat = roomy.new_chat("fake-slow")
    roomy.send(chat, "slow", wait=False)
    mark = {"type": "whole", "id": item, "name": "log.md", "keep": True}
    roomy.call(
        "POST",
        f"/api/chats/{chat}/send",
        {"text": f"See #lib:{item}", "attachments": [mark], "queue": True},
        expect=202,
    )
    [waiting] = roomy.state(chat)["queue"]
    assert waiting["attachments"] == [{**mark, "whole": True}]
    roomy.call("POST", f"/api/chats/{chat}/stop")
    roomy.call("POST", f"/api/queue/{waiting['id']}/send")
    wait_for(lambda: len(path_of(roomy.state(chat))) == 4, "the next message")
    settled(roomy, chat)
    assert file_of(roomy, chat)[1]["keep"] and WORDS in sent(roomy)


def test_exports_have_it_only_as_chosen(roomy):
    chat = roomy.new_chat()
    roomy.send(chat, "Read this", attachments=[book("A short text.", keep=True)])
    whole = roomy.call("GET", f"/api/chats/{chat}/export.json")
    part = next(p for m in whole["messages"] for p in m["parts"] if p["type"] == "file")
    assert part["whole"] and part["keep"] and part["text"] == "A short text."
