"""Summaries of thoughts and work, and title suggestions."""

from __future__ import annotations

import json
import time

import pytest

from server import suggestions, summaries, titles

from .conftest import path_of, text_of
from .tool_helpers import allow, fake_server  # noqa: F401

WORK = 'call pondering fake__echo {"text": "a"} >> fake__echo {"text": "b"}'


def parts_when(client, chat, ready):
    deadline = time.time() + 8
    while not ready(parts := path_of(client.state(chat))[-1]["parts"]):
        assert time.time() < deadline, parts
        time.sleep(0.02)
    return parts


@pytest.fixture
def summing(fake_server):  # noqa: F811
    allow(fake_server, "echo")
    fake_server.call("PATCH", "/api/settings", {"summaries": True})
    return fake_server


def test_thoughts_and_work_are_summed_up(summing, requests):
    chat = summing.new_chat()
    summing.send(chat, WORK)
    parts = parts_when(summing, chat, lambda p: p[0].get("worked"))
    assert [p["type"] for p in parts] == ["reasoning", "tool", "reasoning", "tool", "text"]
    assert parts[0]["summary"] == parts[2]["summary"] == "I worked out what the lamp is for."
    assert parts[0]["worked"] == {"text": "Echoed the words back", "steps": 4}
    thought, _, work = (r["messages"][-1]["content"] for r in requests[-3:])
    assert "should call the echo tool" in thought and WORK[:30] in thought
    assert "Used echo" in work and "I worked out" in work and "echo: a" not in work  # Results are not read.
    assert requests[-1]["reasoning_effort"] == "none" and "tools" not in requests[-1]
    before = len(requests)
    summing.send(chat, "hello")
    time.sleep(0.3)
    assert len(requests) == before + 1  # Not made twice, and never sent with the chat.
    assert "worked out" not in json.dumps(requests[-1])
    data = summing.http.get(f"/api/chats/{chat}/export.json").json()
    copy = summing.call("POST", "/api/chats/import", data)["id"]
    assert path_of(summing.state(copy))[1]["parts"][0]["worked"]["steps"] == 4


def test_another_model_and_doing_it_again(summing, requests):
    summing.call("PATCH", "/api/settings", {"summary_model": "fake-restart"})
    chat = summing.new_chat()
    reply = summing.send(chat, WORK)
    parts_when(summing, chat, lambda p: p[0].get("worked"))
    assert {r["model"] for r in requests[-3:]} == {"fake-restart"} and requests[0]["model"] == "fake-good"
    before = len(requests)
    summing.call("POST", f"/api/messages/{reply}/summarise", expect=202)
    parts_when(summing, chat, lambda p: p[0].get("worked"))
    assert len(requests) == before + 3
    summing.call("PATCH", "/api/settings", {"summary_tokens": 100}, expect=400)


def test_short_thoughts_and_turned_off(summing, requests):
    summing.send(summing.new_chat(), "think field")
    time.sleep(0.2)
    assert len(requests) == 1
    # The limit is a setting.
    chat = summing.new_chat()
    summing.call("PATCH", "/api/settings", {"summary_min": 0})
    summing.send(chat, "think field")
    parts_when(summing, chat, lambda p: p[0].get("summary"))
    summing.call("PATCH", "/api/settings", {"summary_min": -1}, expect=400)
    requests.clear()
    summing.call("PATCH", "/api/settings", {"summaries": False})
    summing.send(summing.new_chat(), WORK)
    time.sleep(0.2)
    assert len(requests) == 3


def suggest(client, chat, **body):
    with client.http.stream("POST", f"/api/chats/{chat}/suggest-title", json=body) as r:
        assert r.status_code == 200
        return [json.loads(line[5:]) for line in r.iter_lines() if line.startswith("data:")]


def test_title_suggestion_saves_nothing(client, requests):
    chat = client.new_chat()
    for text in ("first question", "in between", "last question"):
        client.send(chat, text)
    before = client.state(chat)
    events = suggest(client, chat)
    assert events[0]["type"] == "ask" and events[-1] == {"type": "title", "title": "A fresh name"}
    asked = events[0]["messages"][-1]["content"]
    assert "first question" in asked and "You said: last question" in asked and "in between" not in asked
    assert suggest(client, chat, avoid=["A fresh name"])[-1]["title"] == "A second name"
    assert client.state(chat) == before
    assert suggest(client, client.new_chat())[-1]["type"] == "error"
    assert client.http.post("/api/chats/nope/suggest-title", json={}).status_code == 404


def test_only_one_exchange_is_not_repeated():
    path = [
        {"role": "user", "parts": [{"type": "text", "text": "hi"}]},
        {"role": "assistant", "parts": [{"type": "text", "text": "x" * 9000}]},
    ]
    asked = titles.ask_about(path, [])[-1]["content"]
    assert "Latest" not in asked and len(asked) < 2600


def test_runs_and_shorten():
    kinds = lambda *k: [{"type": t} for t in k]  # noqa: E731
    assert summaries.runs(kinds("reasoning", "tool", "text", "tool", "text")) == [(0, 2), (3, 4)]
    assert summaries.runs(kinds("text", "tool", "reasoning")) == [(1, 3)]
    short = summaries.shorten("a" * 9000 + "end", 500)
    assert len(short) < 1900 and short.endswith("end")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("**Summary:** I looked.", "I looked."),
        ("“I looked.”", "I looked."),
        ("```x", None),
        ("  ", None),
        ("- I looked\n at it", "I looked at it"),
    ],
)
def test_clean(text, expected):
    assert summaries.clean(text, 100) == expected


def test_follow_ups_reuse_the_chat(client, requests):
    client.call("PATCH", "/api/settings", {"suggestions": True})
    chat = client.new_chat("fake-restart")
    reply = client.send(chat, "hello")
    deadline = time.time() + 5
    while not (found := path_of(client.state(chat))[-1]["suggestions"]):
        assert time.time() < deadline
        time.sleep(0.02)
    assert found == ["What else can you do?", "Tell me more", "Show it as a table"]
    first, asked = requests
    # Only the end may differ, or LM Studio reads the whole chat again.
    assert asked["messages"][: len(first["messages"])] == first["messages"]
    same = lambda r: {k: v for k, v in r.items() if k not in ("messages", "max_tokens")}  # noqa: E731
    assert same(asked) == same(first)
    client.send(chat, "next")
    assert "Suggest 3" not in json.dumps(requests[2]["messages"])
    client.call("PATCH", f"/api/messages/{reply}", {"texts": {"0": "changed"}})
    assert client.state(chat)["messages"][1]["suggestions"] is None


def test_follow_ups_are_left_out():
    message = lambda text: {"status": "done", "parts": [{"type": "text", "text": text}]}  # noqa: E731
    assert not suggestions.wanted(message('f = FollowUpBlock(["a"])')) and suggestions.wanted(message("hi"))
    assert suggestions.clean("```openui-lang\nroot = Card([])\n```") == []
    assert len(suggestions.clean("\n".join("abcdef"))) == 4


def test_follow_ups_are_asked_apart_from_a_chat_that_thinks(client, requests):
    client.call("PATCH", "/api/settings", {"suggestions": True})
    chat = client.new_chat()
    for text in ("first question", "second", "third"):
        client.send(chat, text)
    deadline = time.time() + 5
    while not path_of(client.state(chat))[-1]["suggestions"]:
        assert time.time() < deadline
        time.sleep(0.02)
    asked = requests[-1]
    assert (
        asked["reasoning_effort"] == "none" and "You said: third" in str(asked) and "first question" not in str(asked)
    )


def recap_of(client, chat):
    deadline = time.time() + 5
    while not (card := client.call("GET", f"/api/chats/{chat}/card"))["recap"]:
        assert time.time() < deadline
        time.sleep(0.02)
    return card


def test_recap_and_follow_ups_come_from_one_cached_request(client, requests):
    client.call("PATCH", "/api/settings", {"suggestions": True, "recaps": True})
    chat = client.new_chat("fake-restart")
    reply = client.send(chat, "hello")
    card = recap_of(client, chat)
    assert (
        card["recap"] == "The lamp was measured, and its colour is still open."
        and card["tokens"] > 0
        and card["model"] == "fake-restart"
    )
    assert client.state(chat)["messages"][-1]["suggestions"] == ["What else can you do?", "Tell me more"]
    first, asked = requests  # One request for both, and only its end is new.
    assert asked["messages"][: len(first["messages"])] == first["messages"]
    assert {k: v for k, v in asked.items() if k not in ("messages", "max_tokens")} == {
        k: v for k, v in first.items() if k not in ("messages", "max_tokens")
    }
    client.call("PATCH", f"/api/messages/{reply}", {"texts": {"0": "changed"}})
    card = client.call("GET", f"/api/chats/{chat}/card")
    assert card["recap"] is None and card["text"] == "changed"


def test_recap_alone(client, requests):
    client.call("PATCH", "/api/settings", {"recaps": True})
    chat = client.new_chat()  # This model thinks, so the question goes apart from the chat.
    client.send(chat, "hello")
    assert recap_of(client, chat)["recap"].startswith("The lamp")
    assert "Suggest 3" not in str(requests[-1]) and client.state(chat)["messages"][-1]["suggestions"] is None
    empty = client.call("GET", f"/api/chats/{client.new_chat()}/card")
    assert empty == {"recap": None, "text": "", "model": None, "tokens": None}


def test_split_recap():
    assert suggestions.split("- **Recap:** One. Two.\n1. a\n2. b") == ("One. Two.", "1. a\n2. b")
    assert suggestions.split("Recap:\nOne.\nx") == ("One.", "x") and suggestions.split("a\nb") == (None, "a\nb")


def test_the_page_is_told_what_is_being_done(client):
    """Each step has a name while it runs, and nothing is left when it is over."""
    background, seen = client.served.app.state.api.agent.background, []
    show = background._show
    background._show = lambda chat, what: (seen.append(what), show(chat, what))[1]
    client.call(
        "PATCH",
        "/api/settings",
        {"smart_titles": True, "suggestions": True, "recaps": True, "summaries": True, "summary_min": 100},
    )
    chat = client.call("POST", "/api/chats", {})["id"]
    client.send(chat, "long thoughts")
    end = time.time() + 15
    while ("Summarising thoughts" not in seen or background.tasks) and time.time() < end:
        time.sleep(0.05)
    assert [w for i, w in enumerate(seen) if w and w not in seen[:i]] == [
        "Finding a title",
        "Thinking of what you could say next",
        "Summarising thoughts",
    ]
    assert client.state(chat)["working"] is None
    assert not background.doing
