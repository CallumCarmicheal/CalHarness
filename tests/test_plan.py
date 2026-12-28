"""The plan that the model keeps while it works."""

from __future__ import annotations

import asyncio
import json

import pytest

from server import plan
from server.asking import Call
from server.tools import ToolError

from .conftest import path_of
from .test_asking import call
from .test_browser import SHOTS, browser, expect, last, page, say  # noqa: F401


@pytest.fixture
def planning(client):
    client.call("PATCH", "/api/servers/plan", {"enabled": True})


def change(data, **args):
    return asyncio.run(plan.Plan().run(Call("update_plan" if data else "set_plan", args, data=data))).data


def shown(data):
    return " ".join(f"{s['id']}{s['text']}:{s['state']}" for s in data["steps"])


def test_steps_are_ticked_off_added_and_removed():
    at = change(None, steps=["a", {"text": " b\n"}, "c"])
    assert shown(at) == "1a:now 2b:todo 3c:todo"
    at = change(at, done=[1])
    assert shown(at) == "1a:done 2b:now 3c:todo"
    at = change(at, add=["d", "e"], after=2, remove=[3])
    assert shown(at) == "1a:done 2b:now 4d:todo 5e:todo"
    at = change(at, start=5)
    assert shown(at) == "1a:done 2b:todo 4d:todo 5e:now"
    at = change(at, done="5", undo=[1])
    assert shown(at) == "1a:now 2b:todo 4d:todo 5e:done"
    assert shown(change(at, done=[1, 2, 4])).count("done") == 4


@pytest.mark.parametrize("args", [{}, {"done": [9]}, {"done": ["x"]}, {"remove": [1]}, {"add": ["x"] * 50}])
def test_changes_that_make_no_sense_are_refused(args):
    with pytest.raises(ToolError):
        change(change(None, steps=["a"]), **args)


def test_only_a_plan_is_taken_from_outside():
    good = {"steps": [{"id": 1, "text": "a", "state": "now", "more": 1}]}
    assert plan.clean(good) == {"steps": [{"id": 1, "text": "a", "state": "now"}]}
    for bad in (
        None,
        [],
        {"steps": []},
        {"steps": [{"id": "1", "text": "a", "state": "now"}]},
        {"steps": good["steps"] * 2},
        {"steps": [{"id": 1, "text": "a", "state": "x"}]},
    ):
        assert plan.clean(bad) is None


def test_the_plan_is_kept_in_the_chat_and_runs_without_asking(client, planning):
    chat = client.new_chat()
    client.send(chat, call("plan__set_plan", steps=["Look", "Write"]))
    client.send(chat, call("plan__update_plan", done=[1]))
    part = next(p for p in path_of(client.state(chat))[-1]["parts"] if p["type"] == "tool")
    assert shown(part["data"]) == "1Look:done 2Write:now" and "1 of 2 done" in part["result"]
    # An exported chat brings it along.
    copy = client.call("POST", "/api/chats/import", client.call("GET", f"/api/chats/{chat}/export.json"), expect=201)
    assert (
        next(p for p in path_of(client.state(copy["id"]))[-1]["parts"] if p["type"] == "tool")["data"] == part["data"]
    )
    # A tool that is off is off, and comes back as it was.
    policy = lambda: next(t["policy"] for t in client.servers()["plan"]["tools"] if t["name"] == "set_plan")  # noqa: E731
    assert policy() == "allow"
    for to, now in (("deny", "deny"), ("on", "allow"), ("ask", "ask")):
        client.call("PUT", "/api/permissions", {"server": "plan", "tool": "set_plan", "policy": to})
        assert policy() == now


def test_the_plan_above_the_message_box(planning, page):
    say(
        page,
        f"{call('plan__set_plan', steps=['Read the notes', 'Compare them', 'Write it down'])} >> plan__update_plan {json.dumps({'done': [1], 'add': ['Check it']})}",
    )
    expect(last(page)).to_have_attribute("aria-busy", "false")
    bar = page.get_by_role("region", name="Plan", exact=True)
    expect(bar).to_contain_text("1 of 4 done")
    expect(bar.get_by_role("listitem", name="In progress: Compare them")).to_be_visible()
    page.screenshot(path=SHOTS / "plan.png")
    last(page).get_by_role("button", name="Worked").click()
    last(page).locator(".tool-card").last.get_by_role("button").first.click()
    expect(last(page).get_by_role("list", name="Plan")).to_contain_text("Check it")
    bar.get_by_role("button", name="1 of 4 done", exact=True).click()
    expect(bar.get_by_role("list")).to_have_count(0)
    expect(bar).to_contain_text("Compare them")
    bar.get_by_role("button", name="Hide the plan").click()
    expect(bar).to_have_count(0)
    # Taken away until it changes again.
    say(page, call("plan__update_plan", done=[2, 3, 4]))
    expect(bar).to_contain_text("All done")
    expect(last(page)).to_have_attribute("aria-busy", "false")
    say(page, "thanks")
    expect(bar).to_have_count(0)


def plan_of(client, chat):
    return plan.standing(path_of(client.state(chat)))


def test_the_user_changes_the_plan(client, planning):
    chat = client.new_chat()
    client.call("PUT", f"/api/chats/{chat}/plan", {"from": "", "steps": []}, expect=400)
    client.send(chat, call("plan__set_plan", steps=["Look", "Write", "Send"]))
    id, before = plan_of(client, chat)
    steps = [
        {"id": 2, "text": " Write  it ", "state": "now"},
        {"id": 0, "text": "Read it", "state": "todo"},
        {"id": 1, "text": "Look", "state": "done"},
    ]
    client.call("PUT", f"/api/chats/{chat}/plan", {"from": "old", "steps": steps}, expect=400)
    client.call(
        "PUT", f"/api/chats/{chat}/plan", {"from": id, "steps": [{"id": 1, "text": "", "state": "now"}]}, expect=400
    )
    client.call("PUT", f"/api/chats/{chat}/plan", {"from": id, "steps": steps})
    id, now = plan_of(client, chat)
    assert id.startswith("user:") and shown(now) == "2Write it:now 3Read it:todo 1Look:done"
    # The model hears of it once, and its next change builds on it.
    client.send(chat, "go on")
    told = [p for p in path_of(client.state(chat))[-2]["parts"] if p.get("plan_at")]
    assert len(told) == 1 and "3. [ ] Read it" in told[0]["text"] and "Send" not in told[0]["text"]
    client.send(chat, call("plan__update_plan", done=[2]))
    assert not any(p.get("plan_at") for p in path_of(client.state(chat))[-2]["parts"])
    id, now = plan_of(client, chat)
    assert shown(now) == "2Write it:done 3Read it:now 1Look:done"
    # A copy and an export have the user's version too.
    client.call("PUT", f"/api/chats/{chat}/plan", {"from": id, "steps": steps[:1]})
    copy = client.call("POST", "/api/chats/import", client.call("GET", f"/api/chats/{chat}/export.json"), expect=201)
    assert shown(plan_of(client, copy["id"])[1]) == "2Write it:now"
    branch = client.call("POST", f"/api/messages/{path_of(client.state(chat))[-1]['id']}/branch", {}, expect=None)
    assert shown(plan_of(client, branch["id"])[1]) == "2Write it:now"
    # Thrown away is thrown away.
    client.call("PUT", f"/api/chats/{chat}/plan", {"from": plan_of(client, chat)[0], "steps": []})
    client.send(chat, call("plan__update_plan", done=[2]))
    assert "no plan yet" in path_of(client.state(chat))[-1]["parts"][0]["result"]
    assert "thrown the plan away" in json.dumps(path_of(client.state(chat))[-2]["parts"])


def test_a_result_brings_the_change_while_it_works():
    call_ = {
        "type": "tool",
        "server": "plan",
        "call_id": "c1",
        "data": {"steps": [{"id": 1, "text": "a", "state": "now"}]},
    }
    own = plan.by_user([{"id": 1, "text": "b", "state": "now"}], 5, "c1")
    message = {"parts": [call_], "plan": own}
    assert plan.news([message])[0] == 5
    assert (
        plan.news([{**message, "parts": [call_, {"type": "tool", "server": "x", "call_id": "c2", "plan_at": 5}]}])
        is None
    )
    later = {**call_, "call_id": "c3"}
    assert (
        plan.standing([{**message, "parts": [call_, later]}])[0] == "c3"
        and plan.news([{**message, "parts": [call_, later]}]) is None
    )


def test_changing_the_plan_on_the_page(planning, page):
    say(page, call("plan__set_plan", steps=["Read the notes", "Compare them", "Write it down"]))
    expect(last(page)).to_have_attribute("aria-busy", "false")
    bar = page.get_by_role("region", name="Plan", exact=True)
    bar.get_by_role("button", name="Change the plan").click()
    bar.get_by_role("textbox", name="Step 2").fill("Compare all of them")
    bar.get_by_role("textbox", name="Step 2").press("Enter")
    page.keyboard.type("Ask for more")
    page.keyboard.press("Alt+ArrowDown")
    expect(bar.get_by_role("textbox", name="Step 4")).to_have_value("Ask for more")
    bar.get_by_role("checkbox", name="Done: Read the notes").check()
    page.screenshot(path=SHOTS / "plan-change.png")
    bar.get_by_role("button", name="Save").click()
    expect(bar).to_contain_text("1 of 4 done")
    expect(bar.get_by_role("listitem").last).to_contain_text("Ask for more")
    say(page, "go on")
    expect(page.get_by_text("You changed the plan")).to_be_visible()
    bar.get_by_role("button", name="Change the plan").click()
    bar.get_by_role("button", name="Throw the plan away").click()
    expect(bar).to_have_count(0)
    # One can be written by hand too.
    box = page.get_by_role("textbox", name="Message")
    box.fill("/plan")
    box.press("Enter")
    bar.get_by_role("textbox", name="Step 1").fill("Mine")
    bar.get_by_role("button", name="Save").click()
    expect(bar.get_by_role("list", name="Plan")).to_contain_text("Mine")
