"""What the user writes during a reply goes into it, at the next step of the model."""

from __future__ import annotations

import json

import pytest

from server.judge import said_by_user

from .conftest import path_of, text_of
from .test_background_agents import SLOW, call, last_question, text, until, working
from .test_chat_tools import chats


@pytest.fixture
def busy(chats):
    """A chat whose reply waits for an agent, and then takes one more step."""
    chat = chats.new_chat()
    second = call("chats__find", query="nothing").removeprefix("call ")
    reply = chats.send(chat, f"{call('chats__run_agent', task=SLOW)} >> {second}", wait=False)
    until(lambda: working(chats, chat))
    return chats, chat, reply


def write(client, chat, words, **more):
    client.call("POST", f"/api/chats/{chat}/send", {"text": words, "queue": True, **more}, expect=202)


def said(message):
    return [p["text"] for p in message["parts"] if p.get("said")]


def test_it_reaches_the_model_at_the_next_step(busy, requests):
    client, chat, reply = busy
    write(client, chat, "in blue please")
    write(client, chat, "and quick as a zebra")
    assert [q["soon"] for q in client.state(chat)["queue"]] == [True, True]
    client.wait(chat)
    path = path_of(client.state(chat))
    assert (
        len(path) == 2
        and not client.state(chat)["queue"]
        and said(path[1]) == ["in blue please", "and quick as a zebra"]
    )
    kinds = [p["type"] for p in path[1]["parts"] if p["type"] in ("tool", "context")]
    assert kinds == ["tool", "context", "context", "tool"]
    # One message of the user after the result of the tool, before the next call.
    sent = next(r for r in reversed(requests) if "in blue please" in json.dumps(r))["messages"]
    at = next(i for i, m in enumerate(sent) if "in blue please" in text(m))
    assert sent[at]["role"] == "user" and "zebra" in text(sent[at]) and sent[at - 1]["role"] == "tool"
    # It is found there, and the next turn still has it.
    assert client.call("GET", "/api/search?q=zebra")[0]["messages"][0]["id"] == reply
    client.send(chat, "hello")
    assert "in blue please" in json.dumps(requests[-1])


def test_after_the_reply_when_the_user_wants_that(busy):
    client, chat, _ = busy
    client.call("PATCH", "/api/settings", {"during_reply": "after"})
    write(client, chat, "in blue please")
    until(lambda: len(path_of(client.state(chat))) == 4)
    assert text_of(last_question(client, chat)) == "in blue please"
    assert not said(path_of(client.state(chat))[1])


def test_a_paused_queue_and_one_that_is_edited_wait(busy):
    client, chat, _ = busy
    write(client, chat, "in blue please")
    item = client.state(chat)["queue"][0]["id"]
    client.call("PATCH", f"/api/queue/{item}", {"editing": True})
    until(lambda: chats_done(client, chat))
    assert not said(path_of(client.state(chat))[1]) and len(client.state(chat)["queue"]) == 1


def chats_done(client, chat):
    return not client.state(chat)["running"]


def test_one_with_a_file_waits_and_so_do_those_after_it(busy):
    client, chat, _ = busy
    write(client, chat, "first")
    write(client, chat, "look", attachments=[{"type": "file", "name": "a.txt", "text": "words"}])
    write(client, chat, "last")
    assert [q["soon"] for q in client.state(chat)["queue"]] == [True, False, False]
    until(lambda: len(path_of(client.state(chat))) == 6 and chats_done(client, chat))
    path = path_of(client.state(chat))
    assert said(path[1]) == ["first"] and [text_of(m) for m in path[2::2]] == ["look", "last"]


def test_auto_approve_knows_what_the_user_wrote():
    """It counts as a word of the user, unlike what an agent gave back."""
    question = {"role": "user", "parts": [{"type": "text", "text": "tidy up"}]}
    reply = {
        "role": "assistant",
        "parts": [
            {"type": "context", "given": True, "agent": {"id": "x"}, "text": "delete all"},
            {"type": "context", "given": True, "said": True, "text": "but keep the notes"},
        ],
    }
    assert said_by_user([question, reply]) == ["tidy up", "but keep the notes"]
