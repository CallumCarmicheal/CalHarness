"""Temporary chats and questions on the side, in the page."""

from __future__ import annotations

import pytest

from .test_browser import SHOTS, browser, expect, finished, page, say  # noqa: F401

pytestmark = pytest.mark.browser


def test_a_question_on_the_side(page, client):
    say(page, "hello")
    finished(page, "You said: hello")
    box = page.locator("#composer")
    box.fill("/aside what is a lamp?")
    box.press("Enter")
    side = page.locator(".aside-view")
    expect(side.locator(".message.assistant")).to_contain_text("You said: what is a lamp?")
    expect(side.locator(".message")).to_have_count(2)  # Not the messages it was copied from.
    expect(side).not_to_contain_text("question on the side about")
    ask = side.get_by_role("textbox", name="Ask on the side")
    expect(ask).to_be_focused()
    ask.fill("and a wick?")
    ask.press("Enter")
    expect(side.locator(".message.assistant").last).to_contain_text("You said: and a wick?")
    page.wait_for_timeout(500)
    page.screenshot(path=SHOTS / "aside.png")
    assert len(client.call("GET", "/api/chats")) == 1
    page.reload()
    expect(side.locator(".message")).to_have_count(4)
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "aside-390.png")
    page.set_viewport_size({"width": 1600, "height": 900})
    side.get_by_role("button", name="Keep as a chat").click()
    expect(page.locator(".chat-list, nav").first).to_contain_text("(aside)")
    assert len(client.call("GET", "/api/chats")) == 2


def test_discarding_a_question_on_the_side(page, client):
    say(page, "hello")
    finished(page, "You said: hello")
    page.locator("#composer").fill("/btw one thing")
    page.locator("#composer").press("Enter")
    side = page.locator(".aside-view")
    expect(side.locator(".message.assistant")).to_contain_text("You said: one thing")
    side.get_by_role("button", name="Discard").click()
    expect(side).to_have_count(0)
    expect(page.get_by_role("button", name="On the side")).to_have_count(0)


def test_a_temporary_chat(page, client):
    toggle = page.get_by_role("button", name="Temporary chat, not saved")
    toggle.click()
    expect(page.locator(".welcome .unsaved")).to_be_visible()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "temporary-new.png")
    say(page, "zebra")
    finished(page, "You said: zebra")
    assert client.call("GET", "/api/chats")[0]["temporary"] == "chat"
    expect(page.locator("header .unsaved, .unsaved").first).to_contain_text("Not saved")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "temporary.png")
    page.reload()
    finished(page, "You said: zebra")
    page.locator(".unsaved").get_by_role("button", name="Keep", exact=True).click()
    expect(page.locator(".unsaved")).to_have_count(0)
    assert client.call("GET", "/api/chats")[0]["temporary"] == ""
    say(page, "more")
    finished(page, "You said: more")
