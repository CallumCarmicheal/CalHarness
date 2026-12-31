"""Plan first: nothing is changed until the user accepts a plan."""

from __future__ import annotations

from server import plan_first
from server.tools import Tool

from .conftest import path_of
from .test_asking import call
from .test_browser import SHOTS, browser, expect, finished, page, say
from .test_chat_tools import said
from .test_workfiles import allow, project, result
from .tool_helpers import allow as always
from .tool_helpers import fake_server, tool_parts, wait_part


def way(client, chat, approval, **more):
    return client.call("PATCH", f"/api/chats/{chat}", {"overrides": {"approval": approval}}, **more)


def told(client, chat):
    """What each message of the user says about it."""
    return [
        [p["plan_first"] for p in m["parts"] if p.get("plan_first")]
        for m in path_of(client.state(chat))
        if m["role"] == "user"
    ]


def accept(client, chat, approval="ask"):
    client.call("POST", f"/api/chats/{chat}/accept", {"approval": approval}, expect=202)
    return client.wait(chat)


def test_what_looks_and_what_changes():
    def of(source, name, **args):
        return plan_first.verdict({"server": source, "tool": name, "input": args}, None, True)

    for source, name in (("files", "read"), ("files", "commands"), ("user", "ask"), ("internet", "open_page")):
        assert of(source, name) == "", name
    for source, name in (
        ("files", "write"),
        ("files", "run"),
        ("memory", "forget"),
        ("library", "new"),
        ("chats", "send"),
        ("later", "x"),
    ):
        assert of(source, name) == "no", name
    assert of("files", "commands", stop=True) == "no"
    part = {"server": "x", "tool": "y"}
    assert plan_first.verdict(part, Tool("x", "y", "", {}, looks=True), False) == ""
    assert plan_first.verdict(part, Tool("x", "y", "", {}), False) == "ask"


def test_nothing_changes_until_it_is_accepted(client, project, requests):
    chat = client.chat
    allow(client, "rwx")
    way(client, chat, "plan")
    assert "treasure" in result(client, "read", path="notes.txt")
    for tool, args in (
        ("write", {"path": "new.txt", "text": "x"}),
        ("run", {"command": "echo changed"}),
    ):
        assert result(client, tool, **args) == plan_first.REFUSED
    assert not (project / "new.txt").exists()
    assert plan_first.REFUSED in said(requests[-1]) and plan_first.ON in said(requests[-1])
    accept(client, chat)
    assert plan_first.ACCEPTED in said(requests[-1])
    assert client.state(chat)["chat"]["overrides"]["approval"] == "ask"
    assert "changed" in result(client, "run", command="echo changed")
    assert told(client, chat) == [["on"], ["on"], ["on"], ["accepted"], []]
    client.call("POST", f"/api/chats/{chat}/accept", {}, expect=400)


def test_switching_it_off_is_told_once(client):
    chat = client.new_chat()
    client.call("POST", f"/api/chats/{chat}/accept", {}, expect=400)
    way(client, chat, "plan")
    client.call("POST", f"/api/chats/{chat}/accept", {}, expect=400)  # Nothing was said yet.
    client.send(chat, "look")
    way(client, chat, "auto")
    client.send(chat, "go")
    client.send(chat, "on")
    assert told(client, chat) == [["on"], ["off"], []]
    # A new version of a message gets what counts now.
    way(client, chat, "plan")
    asked = path_of(client.state(chat))[-2]
    at = next(i for i, p in enumerate(asked["parts"]) if p["type"] == "text")
    client.call("PATCH", f"/api/messages/{asked['id']}", {"texts": {str(at): "other"}, "regenerate": True})
    client.wait(chat)
    assert told(client, chat) == [["on"], ["off"], ["on"]]


def test_a_tool_server_that_does_not_say_it_only_looks_asks(fake_server):
    client, chat = fake_server, fake_server.new_chat()
    always(client, "echo")
    always(client, "big")
    way(client, chat, "plan")
    client.send(chat, call("fake__echo", text="hi"))
    assert tool_parts(path_of(client.state(chat))[-1])[0]["status"] == "done"
    part = wait_part(client, chat, client.send(chat, call("fake__big", length=3), wait=False), "approval")
    client.call("POST", f"/api/chats/{chat}/approve", {"call_id": part["call_id"], "decision": "once"})
    assert tool_parts(path_of(client.wait(chat))[-1])[0]["result"] == "xxx"


def test_its_agents_change_nothing_either(client, project, requests):
    chat = client.chat
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    allow(client, "rwx")
    way(client, chat, "plan")
    task = call("files__write", path="new.txt", text="x")
    client.send(chat, call("chats__run_agent", task=task))
    assert not (project / "new.txt").exists()
    assert any(plan_first.ON_AGENT in said(r) and plan_first.REFUSED in said(r) for r in requests)
    agent = tool_parts(path_of(client.state(chat))[-1])[0]["data"]["chat"]["id"]
    client.call("POST", f"/api/chats/{agent}/accept", {}, expect=400)
    accept(client, chat, "auto")
    assert client.state(agent)["chat"]["overrides"]["approval"] == "auto"


def test_a_goal_waits_for_the_plan(client, requests):
    chat = client.new_chat()
    way(client, chat, "plan")
    client.call("PUT", f"/api/chats/{chat}/goal", {"text": "Three parts"})
    client.wait(chat)
    assert len(path_of(client.state(chat))) == 2 and client.state(chat)["chat"]["goal"]["state"] == "on"


def test_on_the_page(page, client, project):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good", "suggestions": False})
    page.goto(client.base)
    page.get_by_role("button", name="Tool calls: Ask me").click()
    page.screenshot(path=SHOTS / "plan-first-menu.png")
    page.get_by_role("menuitemradio", name="Plan first, change nothing").click()
    expect(page.get_by_role("button", name="Tool calls: Plan first")).to_be_visible()
    bar = page.get_by_role("region", name="Plan first")
    expect(bar).to_have_count(0)
    say(page, "tidy the notes")
    finished(page, "tidy the notes")
    expect(bar).to_be_visible()
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        for name, size in (("wide", (1500, 950)), ("phone", (390, 800))):
            page.set_viewport_size({"width": size[0], "height": size[1]})
            page.wait_for_timeout(300)
            page.screenshot(path=SHOTS / f"plan-first-{name}-{scheme}.png")
    page.set_viewport_size({"width": 1500, "height": 950})
    bar.get_by_role("button", name="Accept the plan").click()
    expect(page.get_by_text("You accepted the plan")).to_be_visible()
    expect(bar).to_have_count(0)
    expect(page.get_by_role("button", name="Tool calls: Ask me")).to_be_visible()
    expect(page.get_by_role("button", name="Stop")).to_have_count(0)
    page.screenshot(path=SHOTS / "plan-first-accepted.png")
