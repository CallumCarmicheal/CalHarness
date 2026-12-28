"""The list of work nobody waits for, and work that goes on after it was cut off."""

from __future__ import annotations

import json
import time

import pytest

from .conftest import path_of
from .test_asking import call
from .test_background import WORK, summing  # noqa: F401
from .test_users import visitor
from .tool_helpers import fake_server  # noqa: F401


@pytest.fixture
def api(client):
    return client.served.app.state.api


def until(ready, what="it", seconds=10):
    end = time.time() + seconds
    while not (found := ready()):
        assert time.time() < end, f"Waited in vain for {what}"
        time.sleep(0.02)
    return found


def tasks(client, **want):
    return [i for i in client.call("GET", "/api/tasks")["items"] if all(i.get(k) == v for k, v in want.items())]


def do(client, id, what, expect=200):
    return client.call("POST", "/api/tasks", {"id": id, "do": what}, expect=expect)


def lacking(client, chat):
    """A chat whose summaries were cut off before the first one was made."""
    api = client.served.app.state.api
    work = api.agent.background
    one, work._one, begun = work._one, None, []

    async def slow(*_):
        import asyncio

        begun.append(True)
        await asyncio.sleep(60)

    work._one = slow
    client.send(chat, WORK)
    until(lambda: begun and chat in work.tasks, "the summaries")  # Only then is it written down what there is to do.
    api_call(api, lambda: work.stop(chat))
    until(lambda: chat not in work.tasks)
    work._one = one


def api_call(api, work):
    """On the loop of the server."""
    loop = api.agent.background.loop.get_loop()
    import asyncio

    async def run():
        return work()

    return asyncio.run_coroutine_threadsafe(run(), loop).result(5)


def test_what_was_cut_off_is_known_and_goes_on_by_itself(summing):  # noqa: F811
    client, work = summing, summing.served.app.state.api.agent.background
    chat = client.new_chat()
    lacking(client, chat)
    (task,) = tasks(client, kind="chat")
    assert (
        task["state"] == "waiting"
        and task["what"] == "Summaries"
        and "quiet for a minute" in task["why"]
        and task["chat"]["id"] == chat
    )
    assert client.call("GET", "/api/tasks?brief=1") == {"working": 0, "failed": 0}
    work.quiet = 0
    work.last = lambda: 0.0
    api_call(client.served.app.state.api, work.woken.set)
    until(lambda: path_of(client.state(chat))[-1]["parts"][0].get("worked"), "the summary")
    until(lambda: not tasks(client, kind="chat", state="waiting"))
    (done,) = tasks(client, kind="chat", state="finished")
    assert done["what"] == "Summaries" and done["chat"]["id"] == chat and done["seconds"] >= 0


def test_start_stop_and_leave_out(summing, requests):  # noqa: F811
    client, work = summing, summing.served.app.state.api.agent.background
    chat, other = client.new_chat(), client.new_chat()
    for id in (chat, other):
        lacking(client, id)
    do(client, f"chat:{chat}", "stop")  # It is put off, never lost.
    assert [
        (i["state"], "10 quiet minutes" in i["why"]) for i in tasks(client, kind="chat") if i["chat"]["id"] == chat
    ] == [("waiting", True)]
    do(client, f"chat:{other}", "drop")
    assert not [i for i in tasks(client) if i["chat"]["id"] == other]
    work.quiet, work.last = 0, time.monotonic
    api_call(client.served.app.state.api, work.woken.set)
    time.sleep(0.4)
    assert not path_of(client.state(chat))[-1]["parts"][0].get("worked")  # Not that soon.
    do(client, "all", "start")
    until(lambda: path_of(client.state(chat))[-1]["parts"][0].get("worked"), "the summary")
    assert not path_of(client.state(other))[-1]["parts"][0].get("worked")
    do(client, "chat:nope", "start", expect=404)
    do(client, f"chat:{chat}", "burn", expect=400)


def test_stopped_while_it_runs(summing):  # noqa: F811
    """The work goes back into the line, and is made after a longer quiet time."""
    client, api = summing, summing.served.app.state.api
    work, chat = api.agent.background, client.new_chat()
    lacking(client, chat)
    one = work._one

    async def slow(*_):
        import asyncio

        await asyncio.sleep(60)

    work._one = slow
    do(client, f"chat:{chat}", "start")
    until(lambda: tasks(client, kind="chat", state="running"), "the work")
    do(client, "all", "stop")
    until(lambda: tasks(client, kind="chat", state="waiting"), "its place in the line")
    work._one, work.later, work.last = one, 0, lambda: 0.0
    api_call(api, work.woken.set)
    until(lambda: path_of(client.state(chat))[-1]["parts"][0].get("worked"), "the summary")


def test_no_model_is_loaded_for_it(summing, requests):  # noqa: F811
    client, api = summing, summing.served.app.state.api
    chat = client.new_chat()
    lacking(client, chat)

    async def none(*_):
        return None

    loaded, api.agent.background.loaded = api.agent.background.loaded, none
    before = len(requests)
    do(client, f"chat:{chat}", "start")
    until(lambda: any("No model is loaded" in t["why"] for t in tasks(client, kind="chat")), "the reason")
    assert len(requests) == before
    api.agent.background.loaded = loaded
    do(client, f"chat:{chat}", "start")
    until(lambda: path_of(client.state(chat))[-1]["parts"][0].get("worked"), "the summary")


def test_a_reply_elsewhere_comes_first(summing):  # noqa: F811
    client, api = summing, summing.served.app.state.api
    chat, work = client.new_chat(), api.agent.background
    lacking(client, chat)
    one, seen = work._one, []

    async def slow(*a):
        import asyncio

        seen.append(a)
        await asyncio.sleep(2)  # Long enough to be seen while the computer is busy.
        await one(*a)

    work._one = slow
    do(client, f"chat:{chat}", "start")
    until(lambda: tasks(client, kind="chat", state="running"), "the work")
    client.send(client.new_chat(), "hello")
    assert not path_of(client.state(chat))[-1]["parts"][0].get("worked")
    api_call(api, work.woken.set)
    until(lambda: path_of(client.state(chat))[-1]["parts"][0].get("worked"), "the summary")
    assert len(seen) == 2


def test_one_thought_by_hand_however_short(summing, requests):  # noqa: F811
    client = summing
    client.call("PATCH", "/api/settings", {"summaries": False, "summary_min": 5000})
    chat = client.new_chat()
    reply = client.send(chat, "think field")
    client.call("POST", f"/api/messages/{reply}/summarise", {"part": 0}, expect=202)
    until(lambda: path_of(client.state(chat))[-1]["parts"][0].get("summary"), "the summary")
    client.call("POST", f"/api/messages/{reply}/summarise", {"part": 1}, expect=400)
    chat = client.new_chat()
    reply = client.send(chat, WORK)
    client.call("POST", f"/api/messages/{reply}/summarise", {"part": 2}, expect=202)
    parts = until(lambda: (p := path_of(client.state(chat))[-1]["parts"])[2].get("summary") and p, "the summary")
    assert not parts[0].get("summary") and not parts[0].get("worked")
    client.call("POST", f"/api/messages/{reply}/summarise", expect=202)
    until(
        lambda: (p := path_of(client.state(chat))[-1]["parts"])[0].get("worked") and p[0].get("summary"), "all of them"
    )


def test_files_of_the_library(client, api):
    client.call("PATCH", "/api/settings", {"library_summaries": True})
    ids = [
        client.call("POST", "/api/library", {"name": f"{n}.md", "text": f"About {n}. " * 60})["id"]
        for n in ("lamps", "tables")
    ]
    waiting = tasks(client, kind="library")
    assert {i["item"] for i in waiting} == set(ids) and all("quiet minute" in i["why"] for i in waiting)
    do(client, f"library:{ids[1]}", "stop")
    assert "after all others" in tasks(client, item=ids[1])[0]["why"]
    do(client, f"library:{ids[0]}", "drop")
    assert [i["state"] for i in tasks(client, item=ids[0])] == ["out"]
    do(client, f"library:{ids[1]}", "start")
    until(lambda: tasks(client, item=ids[1], state="finished"), "the summary", 15)
    assert [i["state"] for i in tasks(client, item=ids[0])] == ["out"]
    do(client, f"library:{ids[0]}", "start")
    until(lambda: tasks(client, item=ids[0], state="finished"), "the other summary", 15)


def test_others_do_not_see_it(summing):  # noqa: F811
    client = summing
    chat = client.new_chat()
    lacking(client, chat)
    robin = visitor(client, "Robin")
    assert robin.call("GET", "/api/tasks")["items"] == []
    robin.call("POST", "/api/tasks", {"id": f"chat:{chat}", "do": "stop"}, expect=404)
    assert tasks(client, kind="chat")


def test_agents_of_a_chat_and_a_link_with_them(client, requests):
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    client.call("PUT", "/api/permissions", {"server": "chats", "tool": "run_agent", "policy": "allow"})
    chat = client.new_chat()
    client.send(chat, call("chats__run_agent", task="measure the lamp"))
    (agent,) = client.call("GET", f"/api/chats/{chat}/agents")
    assert (
        agent["status"] == "done"
        and agent["title"] == "measure the lamp"
        and "measure the lamp" in agent["result"]
        and not agent["running"]
    )
    made = client.call("POST", "/api/links", {"kind": "chat", "target": chat, "options": {}}, expect=201)
    copy = client.http.get(f"/api/s/{made['token']}").json()["copy"]
    assert copy["agents"] == [] and agent["id"] not in json.dumps(copy)
    made = client.call("POST", "/api/links", {"kind": "chat", "target": chat, "options": {"agents": True}}, expect=201)
    assert made["links"][0]["agents"] == 1
    copy = client.http.get(f"/api/s/{made['token']}").json()["copy"]
    assert [(a["id"], a["title"], len(a["messages"])) for a in copy["agents"]] == [("agent-1", "measure the lamp", 2)]
    assert agent["id"] not in json.dumps(copy)
    tool = next(p for m in copy["messages"] for p in m["parts"] if p["type"] == "tool")
    assert tool["data"]["chat"] == {"id": "agent-1", "title": "measure the lamp", "agent": True}
