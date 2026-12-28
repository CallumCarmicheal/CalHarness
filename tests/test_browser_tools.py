"""Tool cards, approvals and the Tools dialog in a real browser."""

from __future__ import annotations

import json

import pytest
from playwright.sync_api import expect

from .test_browser import SHOTS, browser, finished, last, page, say  # noqa: F401  (fixtures)
from .tool_helpers import SECRET, add, allow, config


@pytest.fixture
def tools(client, page):
    add(client, fake=config())
    client.wait_server("fake")
    return page


def test_approval_card_survives_reload_and_runs(tools, client):
    page = tools
    say(
        page,
        'call fake__echo {"text": "hi <b>there</b>"} >> fake__echo {"text": "again"} >> fake__fail {"reason": "no luck"}',
    )
    card = page.get_by_role("region", name="Allow echo?")
    expect(card).to_contain_text("hi <b>there</b>")
    page.screenshot(path=SHOTS / "approval-light.png")
    expect(page.get_by_role("img", name="Needs your answer")).to_be_visible()
    page.reload()
    card.get_by_role("button", name="Edit").click()
    box = card.get_by_label("Arguments")
    box.fill("{oops")
    card.get_by_label("Always allow echo in every chat").check()
    card.get_by_role("button", name="Proceed").click()
    expect(card.get_by_role("alert")).to_contain_text("cannot be used")
    box.fill('{"text": "hi <i>you</i>"}')
    page.screenshot(path=SHOTS / "approval-edit.png")
    card.get_by_role("button", name="Proceed").click()
    ask = page.get_by_role("region", name="Allow fail?")
    ask.get_by_role("button", name="Deny with reason").click()
    ask.get_by_label("Reason").fill("not today")
    page.keyboard.press("Enter")
    finished(page, "echo: hi <i>you</i> | echo: again | The user did not allow this call. Their reason: not today")
    last(page).get_by_role("button", name="Worked").click()
    done = last(page).locator(".tool-card")
    expect(done).to_have_count(3)
    expect(done.nth(2)).to_contain_text("Not allowed")
    done.first.get_by_role("button").first.click()
    expect(done.first).to_contain_text('{"text":"hi <i>you</i>"}')
    done.first.get_by_role("button", name="Arguments").click()
    expect(done.first).to_contain_text("You changed these")
    done.first.get_by_role("button", name="Result").click()
    page.emulate_media(color_scheme="dark")
    page.screenshot(path=SHOTS / "tools-dark.png")


def test_approval_shortcuts(tools, requests):
    page = tools
    say(page, 'call fake__echo {"text": "a"} >> fake__echo {"text": "b"}')
    ask = page.get_by_role("region", name="Allow echo?")
    expect(ask).to_contain_text("a")
    composer = page.get_by_label("Message", exact=True)
    composer.fill("my next message")
    page.keyboard.press("Control+Enter")  # Meant for the message, so it must not approve anything.
    page.wait_for_timeout(300)
    expect(ask).to_be_visible()
    expect(ask).to_contain_text("a")
    assert len(requests) == 1
    page.get_by_role("button", name="Remove: my next message").click()  # It was queued instead.
    composer.focus()
    page.keyboard.press("Control+Enter")
    expect(ask.locator("dd")).to_have_text("b")
    page.keyboard.press("Control+.")
    finished(page, "Tool said: echo: a | The user did not allow this call.")


def test_images_cut_results_and_stop(tools, client):
    page = tools
    allow(client, "picture", "big", "slow")
    client.call("PATCH", "/api/settings", {"tool_result_limit": 1000})
    say(page, 'call fake__picture {} >> fake__big {"length": 5000}')
    finished(page, "Tool said:")
    last(page).get_by_role("button", name="Worked").click()
    assert last(page).locator(".tool-images img").evaluate("e => e.naturalWidth") == 120
    expect(last(page)).to_contain_text("it had 5,000 characters")
    page.screenshot(path=SHOTS / "tool-image.png")
    say(page, 'call fake__slow {"seconds": 60}')
    expect(last(page)).to_contain_text("Running")
    page.keyboard.press("Escape")
    finished(page, "You stopped this reply.")
    expect(last(page).locator(".tool-state")).to_have_text("Stopped")


def test_servers_can_be_managed(page, client):
    page.get_by_role("button", name="Settings", exact=True).click()
    dialog = page.get_by_role("dialog", name="Settings").locator("[data-section=Tools]")
    page.get_by_role("navigation", name="Settings sections").get_by_role("button", name="Tools", exact=True).click()
    dialog.get_by_role("button", name="Add a server").click()
    dialog.get_by_label("Paste a command, an address or JSON").fill(
        json.dumps({"mcpServers": {"fake": config(), "bad": {"command": "no-such-program"}}})
    )
    dialog.get_by_role("button", name="Add", exact=True).click()
    fake, bad = dialog.locator("[data-server=fake]"), dialog.locator("[data-server=bad]")
    expect(fake.locator("header")).to_contain_text("Ready", timeout=20000)
    expect(bad.locator("header")).to_contain_text("Trying again")
    expect(fake).to_contain_text("7 tools")
    fake.get_by_role("button", name="fake").click()
    fake.get_by_label("Use echo").click()
    expect(fake.locator("header")).to_contain_text("6 of 7 tools")
    expect(fake.get_by_label("Permission for echo")).to_have_count(0)
    fake.get_by_role("button", name="All on").click()
    fake.get_by_label("Permission for echo").select_option("allow")
    expect(fake.get_by_label("Permission for echo")).to_have_value("allow")
    expect(fake.locator("header")).to_contain_text("1 without asking")
    page.screenshot(path=SHOTS / "servers-tools.png")
    dialog.get_by_label("Find a tool").fill("echo")
    expect(fake.get_by_role("listitem")).to_have_count(1)
    expect(bad).to_have_count(0)
    page.keyboard.press("Escape")
    fake.get_by_text("Server settings").click()
    fake.get_by_text("Configuration").click()
    box = fake.get_by_label("Configuration of fake")
    assert SECRET not in box.input_value() and "••••••" in box.input_value()
    fake.get_by_text("Error output").click()
    assert SECRET not in page.content()
    page.screenshot(path=SHOTS / "servers.png")
    # Typing is not lost when the list refreshes.
    box.fill(box.input_value() + " ")
    page.wait_for_timeout(2500)
    assert box.input_value().endswith(" ")
    fake.get_by_label("Turn on fake").click()
    expect(fake.locator("header")).to_contain_text("Off")
    bad.locator(".fold").click()
    bad.get_by_role("button", name="Remove").click()
    page.get_by_role("dialog", name="Remove bad?").get_by_role("button", name="Remove").click()
    expect(bad).to_have_count(0)
    # A plain command is enough.
    dialog.get_by_role("button", name="Add a server").click()
    dialog.get_by_label("Paste a command, an address or JSON").fill("no-such-program mcp-server-lamp --fast")
    expect(dialog.locator(".made-server")).to_contain_text("no-such-program")
    page.screenshot(path=SHOTS / "server-command.png")
    dialog.get_by_role("button", name="Add", exact=True).click()
    expect(dialog.locator("[data-server=no-such-program] header")).to_contain_text("Trying again")
    expect(bad).to_have_count(0)


def test_tools_for_one_chat(tools, client, requests):
    page = tools
    say(page, "hello")
    finished(page, "You said: hello")
    assert "tools" in requests[-1]
    page.get_by_role("button", name="What the model sees").click()
    expect(page.get_by_role("dialog").locator("[data-piece]").filter(has_text="fake__")).to_have_count(7)
    page.screenshot(path=SHOTS / "context-tools.png")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Chat settings").click()
    side = page.get_by_role("complementary", name="Chat settings")
    side.get_by_role("button", name="Tools of fake").click()
    side.get_by_label("echo in this chat").select_option("deny")
    expect(side).to_contain_text("6 of 7 on, 1 set here")
    page.screenshot(path=SHOTS / "chat-tools.png")
    say(page, "without echo")
    finished(page, "You said: without echo")
    names = [t["function"]["name"] for t in requests[-1]["tools"]]
    assert "fake__echo" not in names and len(names) == 6
    side.get_by_label("fake", exact=True).click()
    expect(page.get_by_text("Chosen for this chat")).to_be_visible()
    say(page, "hello again")
    finished(page, "You said: hello again")
    assert "tools" not in requests[-1]
