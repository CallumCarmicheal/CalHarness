"""A goal keeps a chat at work until it is reached."""

from __future__ import annotations

import json
import time

import pytest

from server import goals

from .conftest import path_of, text_of
from .test_asking import call
from .test_browser import SHOTS, browser, expect, last, page, say  # noqa: F401

DONE = call("goal__report_goal", state="done", evidence="The test passes.")


def set_goal(client, *lines: str, chat: str = "", **settings) -> str:
    if settings:
        client.call("PATCH", "/api/settings", settings)
    chat = chat or client.new_chat()
    client.call("PUT", f"/api/chats/{chat}/goal", {"text": "\n".join(lines)})
    return chat


def until(client, chat: str, *states: str) -> dict:
    deadline = time.time() + 20
    while (state := client.state(chat))["running"] or state["chat"]["goal"]["state"] not in states:
        assert time.time() < deadline, state["chat"]["goal"]
        time.sleep(0.03)
    return state


def turns(state: dict) -> list[dict]:
    return [m for m in path_of(state) if m["role"] == "user"]


def test_it_goes_on_until_the_goal_is_reached(client):
    chat = set_goal(client, "Begin with the first of the three parts", "Go on with the next", DONE)
    state = until(client, chat, "done")
    goal = state["chat"]["goal"]
    assert goal["turns"] == 3 and goal["said"] == "It is reached." and goal["tokens"] > 0 and not goal.get("seen")
    asked = turns(state)
    assert len(asked) == 3 and text_of(asked[0]).startswith("Begin")
    assert [p.get("turn") for m in asked for p in m["parts"] if p.get("goal")] == [None, 2, 3]
    client.call("PATCH", f"/api/chats/{chat}/goal", {"seen": True})
    assert client.state(chat)["chat"]["goal"]["seen"]
    # Over is over: the next message is only a message.
    client.send(chat, "thanks")
    assert client.state(chat)["chat"]["goal"]["turns"] == 3
    client.call("DELETE", f"/api/chats/{chat}/goal")
    assert client.state(chat)["chat"]["goal"] is None


def test_a_claim_that_does_not_hold_is_sent_back(client):
    chat = set_goal(client, f"{DONE} >> plain", "x", goal_check="checked")
    until(client, chat, "done")
    chat = set_goal(client, "never enough, so write a lot", DONE, goal_turns=3)
    state = until(client, chat, "limit")
    why = [p["why"] for m in turns(state) for p in m["parts"] if p.get("why")]
    assert "It is not_yet." in why and state["chat"]["goal"]["said"] == "3 turns"
    assert text_of(path_of(state)[-1]).startswith("You said: summed up")
    # The user lets it go on, and the limit counts from there.
    client.call("PATCH", f"/api/chats/{chat}/goal", {"paused": False})
    assert until(client, chat, "limit")["chat"]["goal"]["turns"] == 8


def test_the_model_alone_or_a_check_each_time(client):
    state = until(client, set_goal(client, "never enough", DONE, goal_check="model"), "done")
    assert state["chat"]["goal"]["said"] == "The test passes."
    state = until(client, set_goal(client, "Write one good line", "Another", goal_check="always"), "done")
    assert state["chat"]["goal"]["turns"] == 1
    blocked = call("goal__report_goal", state="blocked", evidence="I need the key.")
    assert (
        until(client, set_goal(client, blocked, goal_check="model"), "blocked")["chat"]["goal"]["said"]
        == "I need the key."
    )


def test_what_halts_it(client):
    # Nothing done, again and again.
    state = until(client, set_goal(client, "hm"), "paused")
    assert state["chat"]["goal"]["why"] == "stuck" and state["chat"]["goal"]["turns"] == 3
    state = until(client, set_goal(client, "no model"), "paused")
    assert state["chat"]["goal"]["why"] == "error" and state["chat"]["goal"]["said"]
    state = until(client, set_goal(client, "check badly", DONE), "paused")
    assert "could be read" in state["chat"]["goal"]["said"]
    # Stopped by the user.
    chat = set_goal(client, "write a slow story")
    time.sleep(0.3)
    client.call("POST", f"/api/chats/{chat}/stop")
    assert until(client, chat, "paused")["chat"]["goal"]["why"] == "stopped"


def test_pausing_while_it_is_checked(client):
    chat = set_goal(client, "check slowly", DONE)
    time.sleep(1)
    client.call("PATCH", f"/api/chats/{chat}/goal", {"paused": True})
    time.sleep(3)
    state = client.state(chat)
    assert state["chat"]["goal"]["state"] == "paused" and not state["running"]


def test_a_goal_needs_words_and_can_change(client):
    chat = client.new_chat()
    client.call("PUT", f"/api/chats/{chat}/goal", {"text": " "}, expect=400)
    client.call("PUT", f"/api/chats/{chat}/goal", {"text": "x" * 5000}, expect=400)
    client.call("PATCH", f"/api/chats/{chat}/goal", {"paused": False}, expect=404)
    set_goal(client, "hm", chat=chat)
    until(client, chat, "paused")
    set_goal(client, "Something else", chat=chat)
    goal = client.state(chat)["chat"]["goal"]
    assert goal["state"] == "paused" and goal["text"] == "Something else"
    client.call("PATCH", f"/api/chats/{chat}/goal", {"paused": False})
    state = until(client, chat, "paused")
    assert any("has changed the goal" in p["text"] for m in turns(state) for p in m["parts"] if p["type"] == "context")
    # A copy has no goal of its own.
    branch = client.call("POST", f"/api/messages/{path_of(state)[-1]['id']}/branch", {}, expect=None)
    assert branch["goal"] is None


def test_what_a_check_sees():
    said = lambda text: {"id": "m" + text[:9], "role": "assistant", "parts": [{"type": "text", "text": text}]}  # noqa: E731
    begins = {
        "role": "user",
        "parts": [{"type": "context", "text": "", "goal": "g", "begins": True}, {"type": "text", "text": "Do it"}],
    }
    tool = {
        "id": "t",
        "role": "assistant",
        "parts": [
            {"type": "tool", "server": "x", "tool": "run", "input": {"a": 1}, "status": "done", "result": "y" * 9000}
        ],
    }
    work = goals.work_of([said("before"), begins, tool, said("after")], "g")
    assert (
        work[0] == {"the_user_wrote": "Do it"}
        and work[2] == {"reply": 3, "in_this_one_reply": ["Text: after"]}
        and len(work) == 3
        and len(work[1]["in_this_one_reply"][0]) < 4200
    )
    assert len(json.dumps(goals.work_of([begins, *[said("z" * 3000)] * 20], "g"))) <= goals.SEEN * 1.1
    assert goals.read_answer('```json\n{"reason": "a  b", "verdict": "reached"}\n```') == ("reached", "a b")
    for bad in ("reached", "{}", '{"reason": "", "verdict": "yes"}', "[]"):
        assert goals.read_answer(bad) == ("", "")


def test_a_goal_on_the_page(page, client):
    box = page.get_by_role("textbox", name="Message")
    box.fill("/goal Begin with the first of the three parts, which are long")
    box.press("Shift+Enter")
    page.keyboard.type(DONE)
    box.press("Enter")
    bar = page.get_by_role("region", name="Goal", exact=True)
    expect(bar).to_contain_text("Reached", timeout=15000)
    expect(bar).to_contain_text("2 turns")
    expect(page.get_by_text("Goal, turn 2")).to_be_visible()
    page.screenshot(path=SHOTS / "goal.png")
    bar.get_by_role("button", name="Clear the goal").click()
    expect(bar).to_have_count(0)
    page.locator(".message.user").first.click(button="right")
    page.get_by_role("menuitem", name="Make this the goal").click()
    expect(box).to_have_value("Begin with the first of the three parts, which are long\n" + DONE)
