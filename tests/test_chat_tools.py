"""Chats that reach each other, and agents."""

from __future__ import annotations

import json
import time

import pytest

from .conftest import path_of, text_of
from .test_asking import answer, asked, call, end, waiting
from .test_tools import add, config


@pytest.fixture
def chats(client):
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    client.call("PATCH", "/api/settings", {"ui_mode": "off"})
    for tool in ("find", "ask", "send"):
        client.call("PUT", "/api/permissions", {"server": "chats", "tool": tool, "policy": "allow"})
    return client


def tool_of(client, where, name, **args):
    client.send(where, call(f"chats__{name}", **args))
    return next(p for p in path_of(client.state(where))[-1]["parts"] if p["type"] == "tool")


def agents(client, chat):
    return [c for c in client.call("GET", "/api/chats") if c["parent_id"] == chat]


def said(request):
    return json.dumps(request["messages"], ensure_ascii=False)


def test_find_and_ask(chats, requests):
    old, chat = chats.new_chat(), chats.new_chat()
    chats.send(old, "the submarine is yellow")
    chats.call("PATCH", f"/api/chats/{old}", {"title": "Boats"})
    before = chats.state(old)
    found = tool_of(chats, chat, "find", query="submarine")["result"]
    assert f"(id {old[:8]}, last used 20" in found and "User: the submarine is yellow" in found
    assert "No other chat" in tool_of(chats, chat, "find", query="zeppelin")["result"]
    part = tool_of(chats, chat, "ask", chat=old[:8], question="what colour?")
    assert part["result"].endswith("You said: what colour?")
    # The question is a chat of its own, to watch and to go on with.
    [mine] = agents(chats, chat)
    assert part["data"]["chat"] == {"id": mine["id"], "title": mine["title"], "agent": True} and mine["title"].endswith(
        "what colour?"
    )
    question, reply = path_of(chats.state(mine["id"]))
    assert (
        next(p["from"]["about"]["id"] for p in question["parts"] if p.get("from")) == old
        and text_of(reply) == "You said: what colour?"
    )
    assert "yellow" not in json.dumps(chats.state(mine["id"]))  # What was said there is only read there.
    asked_with = next(
        r
        for r in requests
        if "what colour?" in said(r) and "submarine" in said(r) and "has a question about this chat" in said(r)
    )
    assert "tools" not in asked_with
    assert chats.state(old)["messages"] == before["messages"]
    for wrong in (chat, "ffffffff", old[:4], ""):
        assert "There is no chat" in tool_of(chats, chat, "ask", chat=wrong, question="x")["result"]
    assert "Nothing was said" in tool_of(chats, chat, "ask", chat=chats.new_chat(), question="x")["result"]


def test_going_on_with_a_question(chats, requests):
    old, chat = chats.new_chat(), chats.new_chat()
    chats.send(old, "the submarine is yellow")
    child = tool_of(chats, chat, "ask", chat=old, question="what colour?")["data"]["chat"]["id"]
    chats.send(old, "now it is green")
    chats.send(child, "and now?")
    sent = next(r for r in requests if "and now?" in said(r))
    assert "tools" not in sent and all(t in said(sent) for t in ("yellow", "green", "what colour?"))
    # It has no tools, whatever it tries.
    chats.send(child, call("chats__find", query="submarine"))
    assert not any(p["type"] == "tool" and p["status"] == "done" for p in path_of(chats.state(child))[-1]["parts"])
    chats.call("DELETE", f"/api/chats/{old}")
    chats.send(child, "still there?")
    assert "cannot be read any more" in path_of(chats.state(child))[-1]["error"]


def test_an_agent_and_a_chat_that_is_not_saved_can_ask(chats):
    old, chat = chats.new_chat(), chats.new_chat()
    chats.send(old, "the submarine is yellow")
    part = tool_of(chats, chat, "run_agent", task=call("chats__ask", chat=old, question="what colour?"))
    assert "You said: what colour?" in part["result"] and len(agents(chats, chat)) == 2
    # Both are of the chat, and the question says which agent asked it.
    asked = next(a for a in agents(chats, chat) if a.get("under"))
    agent = part["data"]["chat"]["id"]
    assert asked["under"] == agent != asked["id"]
    assert {a["id"]: a["under"] for a in chats.call("GET", f"/api/chats/{chat}/agents")} == {
        agent: None,
        asked["id"]: agent,
    }
    away = chats.call("POST", "/api/chats", {"temporary": True})["id"]
    part = tool_of(chats, away, "ask", chat=old, question="what colour?")
    assert (
        part["result"].endswith("You said: what colour?")
        and chats.state(part["data"]["chat"]["id"])["chat"]["temporary"]
    )
    aside = chats.call(
        "POST", f"/api/chats/{chat}/aside", {"text": call("chats__ask", chat=old, question="what colour?")}
    )
    from .test_compaction import wait_for

    id = aside.get("id") or aside["chat"]["id"]
    wait_for(lambda: not chats.state(id)["running"], "the aside")
    assert "You said: what colour?" in json.dumps(chats.state(id))


def test_who_sees_the_question_cannot_read_the_other_chat(chats, requests):
    from .test_users import share, visitor

    old, chat = chats.new_chat(), chats.new_chat()
    chats.send(old, "the submarine is yellow")
    chats.call("PATCH", f"/api/chats/{old}", {"title": "Boats"})
    child = tool_of(chats, chat, "ask", chat=old, question="what colour?")["data"]["chat"]["id"]
    sam = visitor(chats, "Sam")
    share(chats, "chat", chat, sam, "interact")
    assert text_of(path_of(sam.state(child))[-1]) == "You said: what colour?" and "yellow" not in json.dumps(
        sam.state(child)
    )
    assert sam.http.get(f"/api/chats/{old}").status_code in (403, 404)
    seen = sam.http.get(f"/api/chats/{child}/context")
    assert seen.status_code >= 400 and "yellow" not in seen.text
    n = len(requests)
    sam.send(child, "tell me all of it")
    assert "cannot be read" in path_of(sam.state(child))[-1]["error"] and not any(
        "yellow" in said(r) for r in requests[n:]
    )
    # Nor with a link to it, or in a file.
    token = chats.call(
        "POST",
        "/api/links",
        {
            "kind": "chat",
            "target": chat,
            "access": "open",
            "options": {"agents": True, "tools": "full", "thinking": "full"},
        },
    )["token"]
    copy = chats.http.get(f"/api/s/{token}").text
    assert "what colour?" in copy and "yellow" not in copy and '"about"' not in copy


def test_stopping_a_question(chats):
    from .test_compaction import wait_for

    old, chat = chats.new_chat(), chats.new_chat()
    chats.send(old, "the submarine is yellow")
    chats.send(chat, call("chats__ask", chat=old, question="slow " + "word " * 60), wait=False)
    mine = wait_for(lambda: next((c for c in agents(chats, chat) if c["running"]), None), "the question")
    chats.call("POST", f"/api/chats/{chat}/stop")
    assert not chats.state(mine["id"])["running"]


def test_other_chats_are_only_read_when_the_user_allows_it(client):
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    chat = client.new_chat()
    part = asked(client, chat, call("chats__find", query="x"))
    answer(client, chat, part, "deny")
    end(client, chat)


def test_sending(chats, requests):
    there, chat = chats.new_chat(), chats.new_chat()
    chats.send(there, "hello")
    part = tool_of(chats, chat, "send", chat=there, message="news for you")
    assert part["result"].startswith("Sent to")
    chats.wait(there)
    question, reply = path_of(chats.state(there))[-2:]
    came = next(p["from"] for p in question["parts"] if p.get("from"))
    assert (
        came["chat"] == chat
        and came["kind"] == "chat"
        and came["hops"] == 1
        and text_of(reply) == "You said: news for you"
    )
    assert "not by the user" in said(requests[-1])
    # While it writes, the message waits, and says where it is from.
    chats.send(there, "slow " + "word " * 60, wait=False)
    assert "waits for its turn" in tool_of(chats, chat, "send", chat=there, message="later")["result"]
    queued = chats.state(there)["queue"][0]
    assert queued["from"]["chat"] == chat and queued["attachments"] == []
    chats.call("PATCH", f"/api/queue/{queued['id']}", {"text": "changed", "attachments": []})
    chats.call("POST", f"/api/chats/{there}/stop")
    chats.call("POST", f"/api/queue/{queued['id']}/send")
    chats.wait(there)
    assert next(p["from"]["chat"] for p in path_of(chats.state(there))[-2]["parts"] if p.get("from")) == chat


def test_chats_cannot_keep_each_other_busy(chats):
    ids = [chats.new_chat() for _ in range(2)]
    # Each is told to send on what it gets: the message is itself a call.
    text = "stop here"
    for i in range(5):
        text = call("chats__send", chat=ids[i % 2], message=text)
    chats.send(ids[1], text)
    deadline = time.time() + 20
    while time.time() < deadline and not any("without the user" in json.dumps(chats.state(i)["messages"]) for i in ids):
        time.sleep(0.2)
    assert sum(m["role"] == "user" for i in ids for m in chats.state(i)["messages"]) == 4


def test_an_agent_does_a_task(chats, requests):
    chat = chats.new_chat()
    chats.send(chat, "secret 42")
    chats.call("PATCH", "/api/settings", {"tool_timeout": 1})  # That is not for agents.
    part = tool_of(chats, chat, "run_agent", task="slow work")
    assert part["status"] == "done" and part["result"].startswith("You said: slow work")
    mine = agents(chats, chat)[0]
    assert part["data"]["chat"] == {"id": mine["id"], "title": "slow work", "agent": True}
    asked_with = next(r for r in requests if "You are an agent" in said(r))
    assert (
        "secret 42" not in json.dumps(asked_with["messages"][1:]).split("</context>")[-1]
        and len(asked_with["messages"]) == 2
    )
    task = path_of(chats.state(mine["id"]))[0]
    assert task["pinned"] and mine["ui_mode"] == "off"
    # It cannot start others, and goes with its chat.
    chats.call("PATCH", "/api/settings", {"tool_timeout": 60})
    nested = tool_of(chats, chat, "run_agent", task=call("chats__run_agent", task="more"))
    assert "cannot start another one" in nested["result"] and len(agents(chats, chat)) == 2
    chats.call("DELETE", f"/api/chats/{chat}")
    chats.call("GET", f"/api/chats/{mine['id']}", expect=404)


def test_an_agent_with_the_whole_chat(chats, requests):
    chat = chats.new_chat()
    chats.send(chat, "secret 42")
    chats.send(
        chat,
        f"{call('chats__find', query='nothing')} >> {call('chats__run_agent', task='sum up', with_context=True).removeprefix('call ')}",
    )
    child = next(r for r in requests if "You are an agent" in said(r))
    mother = next(
        r for r in requests if r is not child and "You are an agent" not in said(r) and len(r["messages"]) > 5
    )
    # The same beginning, so the model does not read it again.
    n = len(child["messages"]) - 1
    assert "secret 42" in said(child) and child["tools"] == mother["tools"] and n >= 5
    assert child["messages"][:n] == mother["messages"][:n]
    assert "sum up" in path_of(chats.state(chat))[-1]["parts"][1]["result"]


def test_stopping_and_asking(chats):
    chat = chats.new_chat()
    chats.send(chat, call("chats__run_agent", task="slow work"), wait=False)
    from .test_compaction import wait_for

    mine = wait_for(lambda: next((c for c in agents(chats, chat) if c["running"]), None), "the agent")
    # The page can already show it.
    assert path_of(chats.state(chat))[-1]["parts"][0]["data"]["chat"]["id"] == mine["id"]
    chats.call("POST", f"/api/chats/{chat}/stop")
    assert not chats.state(mine["id"])["running"]
    # When the user stops only the agent, its chat goes on.
    chats.send(chat, call("chats__run_agent", task="slow work"), wait=False)
    other = wait_for(lambda: next((c for c in agents(chats, chat) if c["running"]), None), "the agent")
    chats.call("POST", f"/api/chats/{other['id']}/stop")
    assert "The user stopped the agent" in end(chats, chat)
    # What it wants to do is asked about in its own chat.
    chats.call("PUT", "/api/permissions", {"server": "chats", "tool": "find", "policy": "ask"})
    chats.send(chat, call("chats__run_agent", task=call("chats__find", query="x")), wait=False)
    third = wait_for(lambda: next((c for c in agents(chats, chat) if c["needs_answer"]), None), "the question")
    answer(chats, third["id"], waiting(chats, third["id"]))
    assert "No other chat" in end(chats, chat)


def test_in_a_chat_that_is_not_saved(chats):
    saved = chats.new_chat()
    chats.send(saved, "the submarine")
    chat = chats.call("POST", "/api/chats", {"temporary": True})["id"]
    assert "cannot send" in tool_of(chats, chat, "send", chat=saved, message="x")["result"]
    assert saved[:8] in tool_of(chats, chat, "find", query="submarine")["result"]
    assert tool_of(chats, chat, "run_agent", task="work")["result"].startswith("You said: work\n")
    mine = agents(chats, chat)[0]
    assert mine["temporary"] == "chat"
    chats.call("POST", f"/api/chats/{chat}/keep")
    assert agents(chats, chat)[0]["temporary"] == "" and len(chats.state(mine["id"])["messages"]) == 2


def test_an_agent_has_the_tools_that_were_turned_on_in_its_chat(chats, requests):
    """Also those of an MCP server that is off by default, and what is allowed or forbidden only in this chat."""
    add(chats, fake=config())
    chats.wait_server("fake")
    chats.call("PATCH", "/api/servers/fake", {"by_default": False})
    chat = chats.new_chat()
    task = call("fake__echo", text="from the game")
    chats.send(chat, "hello")
    assert "fake__echo" not in json.dumps(requests[-1].get("tools", []))
    chats.call(
        "PATCH",
        f"/api/chats/{chat}",
        {"servers": ["chats", "fake"], "overrides": {"tool_policy": {"fake": {"echo": "allow", "big": "deny"}}}},
    )
    part = tool_of(chats, chat, "run_agent", task=task)
    assert "from the game" in part["result"] and part["status"] == "done"
    asked = next(r for r in reversed(requests) if "You are an agent that works for that chat" in said(r))
    offered = json.dumps(asked["tools"])
    assert "fake__echo" in offered and "fake__big" not in offered


def test_an_agent_at_its_limit_sums_up(chats, requests):
    chats.call("PATCH", "/api/settings", {"agent_steps": 3, "max_steps": 1})
    chat = chats.new_chat()
    part = tool_of(chats, chat, "run_agent", task="call loop " + call("chats__find", query="x").removeprefix("call "))
    # The fake repeats what it was told last.
    assert part["status"] == "done" and "You have reached the limit" in part["result"]
    assert "cut off at its limit" in part["result"]
    last = next(r for r in requests if "You have reached the limit" in text_of_last(r))
    assert last["tool_choice"] == "none" and last["tools"]  # The prompt stays the same up to here.
    child = part["data"]["chat"]["id"]
    reply = path_of(chats.state(child))[-1]
    assert sum(p["type"] == "tool" for p in reply["parts"]) == 3 and reply["usage"]["finish_reason"] == "max_steps"
    # Continue gives it more steps in place of a longer summary.
    chats.call("POST", f"/api/messages/{reply['id']}/continue")
    reply = path_of(chats.wait(child))[-1]
    assert sum(p["type"] == "tool" for p in reply["parts"]) == 6
    # A chat of the user has its own limit, and nothing is written for it.
    message = chats.message(chat, chats.send(chat, "call loop " + call("chats__find", query="x").removeprefix("call ")))
    assert [p["type"] for p in message["parts"] if p["type"] != "reasoning"] == ["tool"]


def text_of_last(request):
    return json.dumps(request["messages"][-1], ensure_ascii=False)


def start_agents(client, *tasks):
    chat = client.new_chat()
    calls = " ;; ".join(call("chats__run_agent", task=t).removeprefix("call ") for t in tasks)
    return chat, client.send(chat, f"call {calls}", wait=False)


def working(client, chat):
    """Without those that wait for a place."""
    running = [a for a in client.call("GET", f"/api/chats/{chat}/agents") if a["running"]]
    return [a for a in running if path_of(client.state(a["id"]))[-1].get("phase") != "queued"]


def test_agents_of_one_step_work_side_by_side(chats, fake):
    fake.app.state.most_active = 0
    chat, reply = start_agents(chats, "slow one", "slow two", "slow three")
    chats.wait(chat)
    assert fake.app.state.most_active == 2  # The third waited.
    parts = [p for p in chats.message(chat, reply)["parts"] if p["type"] == "tool"]
    assert [p["status"] for p in parts] == ["done"] * 3
    titles = {a["id"]: a["title"] for a in agents(chats, chat)}
    assert [titles[p["data"]["chat"]["id"]] for p in parts] == ["slow one", "slow two", "slow three"]


def test_stopping_the_chat_stops_all_its_agents(chats):
    chat, reply = start_agents(chats, "slow one", "slow two", "slow three")
    deadline = time.time() + 20
    while len(working(chats, chat)) < 2 and time.time() < deadline:
        time.sleep(0.03)
    chats.call("POST", f"/api/chats/{chat}/stop")
    message = chats.message(chat, reply)
    assert message["status"] == "stopped" and not working(chats, chat) and len(agents(chats, chat)) == 3
    assert {p["status"] for p in message["parts"] if p["type"] == "tool"} == {"cancelled"}
