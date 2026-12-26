"""Agents and messages between chats, on the page."""

from __future__ import annotations

import pytest

from .test_asking import call
from .test_browser import SHOTS, browser, expect, finished, last, page, say  # noqa: F401


@pytest.fixture
def chats(client, page):  # noqa: F811
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    client.call("PATCH", "/api/settings", {"ui_mode": "off", "suggestions": False})
    for tool in ("find", "send"):
        client.call("PUT", "/api/permissions", {"server": "chats", "tool": tool, "policy": "allow"})
    return page


def test_an_agent_is_seen_below_its_chat(chats, client):
    page, side = chats, chats.get_by_role("navigation", name="Chats")
    say(page, call("chats__run_agent", task="slow " + "counting " * 40))
    card = last(page).get_by_role("button", name="Agent, at work")
    expect(card).to_be_visible()
    row = side.locator("li.agent")
    expect(row.get_by_role("img", name="Replying")).to_be_visible()
    expect(last(page)).to_have_attribute("aria-busy", "false", timeout=30_000)
    expect(row).to_have_count(1)
    page.screenshot(path=SHOTS / "agent.png")
    last(page).locator(".wrote-item").click()
    expect(page.get_by_role("heading", level=1)).to_contain_text("slow counting")
    expect(page.locator(".message.user .from-chat")).to_contain_text("Task from")
    page.screenshot(path=SHOTS / "agent-chat.png")
    page.locator(".topbar .from-chat").click()
    expect(row).to_have_count(1)
    # In another chat it is out of the way.
    page.get_by_role("button", name="New chat (Alt+N)").click()
    say(page, "hello")
    finished(page, "You said: hello")
    expect(row).to_have_count(0)


def test_an_agent_that_asks(chats, client):
    page = chats
    client.call("PUT", "/api/permissions", {"server": "chats", "tool": "find", "policy": "ask"})
    say(page, call("chats__run_agent", task=call("chats__find", query="zebra")))
    last(page).get_by_role("button", name="Needs your answer").click()
    page.get_by_role("button", name="Proceed").click()
    expect(last(page)).to_contain_text("No other chat", timeout=15_000)
    page.locator(".topbar .from-chat").click()
    expect(last(page)).to_have_attribute("aria-busy", "false", timeout=15_000)


def test_a_message_from_another_chat(chats, client):
    page = chats
    there = client.new_chat()
    client.send(there, "plans for the garden")
    say(page, call("chats__send", chat=there, message="buy seeds"))
    last(page).locator(".wrote-item").click()
    expect(page.locator(".message.user").last).to_contain_text("buy seeds")
    page.locator(".message.user .from-chat").click()
    expect(page.locator(".message.user").last).to_contain_text("chats__send")
