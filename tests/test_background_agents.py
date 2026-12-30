"""Agents that work while their chat goes on, and agents that get another task."""

from __future__ import annotations

import json
import time

from .conftest import path_of, text_of
from .test_asking import call as plain_call
from .test_chat_tools import agents, chats, said, working

SLOW = "slow work " + "and more of it " * 14  # About three seconds.


def call(name, **args):
    """Without the word that makes the fake slow, which is only meant for the agent."""
    return plain_call(name, **args).replace("slow", "sl\\u006fw")


def tool_of(client, where, name, **args):
    client.send(where, call(f"chats__{name}", **args))
    return next(p for p in path_of(client.state(where))[-1]["parts"] if p["type"] == "tool")


def until(ready, seconds=20):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if found := ready():
            return found
        time.sleep(0.05)
    raise AssertionError("It did not come")


def results(message):
    return [p for p in message["parts"] if p["type"] == "context" and p.get("agent")]


def last_question(client, chat):
    return path_of(client.state(chat))[-2]


def test_an_agent_gets_another_task(chats, requests):
    chat = chats.new_chat()
    part = tool_of(chats, chat, "run_agent", task="the submarine is yellow")
    agent = part["data"]["chat"]["id"]
    assert f"Its id is {agent[:8]}" in part["result"]
    again = tool_of(chats, chat, "run_agent", task="and now?", agent=agent[:8])
    assert again["data"]["chat"]["id"] == agent and "You said: and now?" in again["result"]
    assert len(agents(chats, chat)) == 1 and len(path_of(chats.state(agent))) == 4
    assert "submarine" in said(next(r for r in requests if "and now?" in text(r["messages"][-1])))
    for wrong in ("ffffffff", agent[:4], chat):
        assert "has no agent" in tool_of(chats, chat, "run_agent", task="x", agent=wrong)["result"]
    # Not an agent of another chat, and not a question to a chat.
    assert "has no agent" in tool_of(chats, chats.new_chat(), "run_agent", task="x", agent=agent)["result"]


def text(message):
    return json.dumps(message["content"], ensure_ascii=False)


def test_a_result_starts_a_turn_when_the_chat_is_idle(chats, requests):
    chat = chats.new_chat()
    part = tool_of(chats, chat, "run_agent", task=SLOW, background=True)
    assert "works in the background" in part["result"] and part["status"] == "done"
    assert not chats.state(chat)["running"] and len(working(chats, chat)) == 1
    until(lambda: len(path_of(chats.state(chat))) == 4 and not chats.state(chat)["running"])
    question = last_question(chats, chat)
    [given] = results(question)
    agent = part["data"]["chat"]
    assert given["agent"] == {"id": agent["id"], "title": agent["title"], "worked": True}
    assert next(p["from"] for p in question["parts"] if p.get("from"))["kind"] == "result"
    assert "This turn began by itself" in said(requests[-1]) and "has ended" in said(requests[-1])
    time.sleep(2.5)  # It is given once.
    assert len(path_of(chats.state(chat))) == 4


def test_two_results_come_together(chats):
    chat = chats.new_chat()
    calls = " ;; ".join(call("chats__run_agent", task=t, background=True).removeprefix("call ") for t in ("one", "two"))
    chats.send(chat, f"call {calls}")
    until(lambda: len(path_of(chats.state(chat))) == 4)
    assert [p["agent"]["title"] for p in results(last_question(chats, chat))] == ["one", "two"]


def test_the_message_of_the_user_takes_a_result_along(chats):
    chat = chats.new_chat()
    tool_of(chats, chat, "run_agent", task="quick work", background=True)
    until(lambda: not working(chats, chat))
    chats.send(chat, "hello there")  # Before the chat goes on by itself.
    question = last_question(chats, chat)
    assert text_of(question).endswith("hello there") and len(results(question)) == 1
    assert not any(p.get("from") for p in question["parts"])  # It is still what the user says.
    time.sleep(2.5)
    assert len(path_of(chats.state(chat))) == 4


def test_a_result_comes_between_two_steps(chats, requests):
    chat = chats.new_chat()
    first = call("chats__run_agent", task="quick work", background=True)
    second = call("chats__run_agent", task=SLOW).removeprefix("call ")
    third = call("chats__find", query="nothing").removeprefix("call ")
    message = chats.message(chat, chats.send(chat, f"{first} >> {second} >> {third}"))
    kinds = [p["type"] for p in message["parts"] if p["type"] in ("tool", "context")]
    assert kinds == ["tool", "tool", "context", "tool"]
    assert results(message)[0]["given"] and len(path_of(chats.state(chat))) == 2
    # The model reads it after the results of its tools, as something that is not from the user.
    sent = next(r for r in reversed(requests) if "This is not a message of the user" in said(r))["messages"]
    at = next(i for i, m in enumerate(sent) if "This is not a message of the user" in text(m))
    assert sent[at]["role"] == "user" and sent[at - 1]["role"] == "tool"


def test_stopping_the_chat_leaves_agents_in_the_background_alone(chats):
    chat = chats.new_chat()
    first = call("chats__run_agent", task=SLOW, background=True)
    second = call("chats__run_agent", task=SLOW).removeprefix("call ")
    chats.send(chat, f"{first} >> {second}", wait=False)
    until(lambda: len(working(chats, chat)) == 2)
    chats.call("POST", f"/api/chats/{chat}/stop")
    assert len(working(chats, chat)) == 1
    until(lambda: not working(chats, chat))
    time.sleep(2.5)
    assert len(path_of(chats.state(chat))) == 2  # The user stopped it, so they speak first.
    chats.send(chat, "go on")
    assert len(results(last_question(chats, chat))) == 1


def test_an_agent_that_was_stopped_is_told(chats):
    chat = chats.new_chat()
    agent = tool_of(chats, chat, "run_agent", task=SLOW, background=True)["data"]["chat"]["id"]
    listed = tool_of(chats, chat, "agents")["result"]
    assert f"(id {agent[:8]}): at work" in listed
    assert "still at work" in tool_of(chats, chat, "run_agent", task="more", agent=agent)["result"]
    assert "was stopped" in tool_of(chats, chat, "agents", stop=agent[:8])["result"]
    until(lambda: any(results(m) for m in path_of(chats.state(chat))))
    [given] = [p for m in path_of(chats.state(chat)) for p in results(m)]
    assert not given["agent"]["worked"] and "stopped the agent" in given["text"]


def test_others_wait_for_a_place(chats):
    chats.call("PATCH", "/api/settings", {"agents_at_once": 1})
    chat = chats.new_chat()
    calls = " ;; ".join(
        call("chats__run_agent", task=t, background=True).removeprefix("call ")
        for t in (f"first {SLOW}", f"second {SLOW}")
    )
    chats.send(chat, f"call {calls}")
    first, second = [a["id"] for a in sorted(agents(chats, chat), key=lambda a: a["title"])]
    phase = lambda id: path_of(chats.state(id))[-1].get("phase")  # noqa: E731
    assert phase(second) == "queued" and phase(first) != "queued"
    chats.call("POST", f"/api/chats/{first}/stop")
    until(lambda: phase(second) not in ("queued", None))


def test_a_result_belongs_to_its_branch(chats):
    chat = chats.new_chat()
    tool_of(chats, chat, "run_agent", task=SLOW, background=True)
    question = path_of(chats.state(chat))[0]
    chats.send(chat, "something else", parent_id=question["parent_id"])
    until(lambda: not working(chats, chat))
    time.sleep(2.5)
    assert not any(results(m) for m in chats.state(chat)["messages"])


def test_a_restart_is_told(start_app):
    client = start_app()
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    chat = client.new_chat()
    tool_of(client, chat, "run_agent", task=SLOW, background=True)
    client.served.stop()
    client = start_app()
    time.sleep(2.5)
    assert len(path_of(client.state(chat))) == 2
    client.send(chat, "hello")
    [given] = results(last_question(client, chat))
    assert "CalHarness closed" in given["text"]


def test_a_chat_that_is_not_saved(chats):
    chat = chats.call("POST", "/api/chats", {"temporary": True})["id"]
    tool_of(chats, chat, "run_agent", task="quick work", background=True)
    until(lambda: len(path_of(chats.state(chat))) == 4)
    assert results(last_question(chats, chat))
