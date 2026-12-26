"""The Appearance page, the thinking box, editing tool results, and that nothing is wider than its box."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from .test_browser import SHOTS, browser, finished, last, page, say  # noqa: F401  (fixtures)
from .tool_helpers import add, allow, config


def var(page, name: str) -> str:
    return page.evaluate("n => getComputedStyle(document.documentElement).getPropertyValue(n)", name).strip()


def too_wide(page, inside: str) -> list[str]:
    """Boxes that need sideways scrolling although they are not made for it."""
    return page.evaluate("""s => [...document.querySelectorAll(`${s}, ${s} *`)].filter(e => e.scrollWidth > e.clientWidth + 1 && e.clientWidth
        && ['auto', 'scroll'].includes(getComputedStyle(e).overflowX)).map(e => e.tagName + '.' + e.className)""", inside)


def settings(page, tab: str):
    page.get_by_role("button", name="Settings", exact=True).click()
    page.get_by_role("tab", name=tab).click()


def test_appearance_applies_and_is_kept(page, client):
    say(page, "markdown please")
    finished(page, "Second point")
    settings(page, "Appearance")
    dialog = page.get_by_role("dialog")
    page.screenshot(path=SHOTS / "appearance-light.png")
    dialog.get_by_label("Dark", exact=True).check()
    dialog.get_by_role("radio", name="Midnight").click()
    dialog.get_by_role("radio", name="Violet").click()
    dialog.get_by_role("slider", name="Text size").fill("18")
    dialog.get_by_role("slider", name="Rounded corners").fill("0")
    dialog.get_by_label("Font").first.select_option("serif")
    dialog.get_by_label("Plain", exact=True).check()
    dialog.get_by_label("Added after the app's styles").fill(".topbar h1 { letter-spacing: 3px }")
    page.screenshot(path=SHOTS / "appearance-dark.png")
    for check in ("before", "after"):
        assert (var(page, "--size"), var(page, "--pick"), var(page, "--openui-radius-m")) == ("18px", "#8a6fe0", "0px")
        assert "Georgia" in page.evaluate("getComputedStyle(document.body).fontFamily")
        assert "18px" in var(page, "--openui-text-body-default")  # Visual replies follow too.
        assert page.evaluate("getComputedStyle(document.querySelector('.topbar h1')).letterSpacing") == "3px"
        if check == "before":
            page.wait_for_timeout(700)
            page.evaluate("localStorage.clear()")  # So it must come from the server.
            page.reload()
            expect(page.locator("html")).to_have_attribute("data-messages", "plain")
    page.screenshot(path=SHOTS / "look-midnight.png")
    page.goto(client.base + "/?safe")
    expect(page.locator("html")).to_have_attribute("data-messages", "plain")
    assert page.evaluate("getComputedStyle(document.querySelector('.topbar h1')).letterSpacing") == "normal"
    settings(page, "Appearance")
    page.get_by_role("button", name="Back to the original look").click()
    assert var(page, "--size") == "15px"


def test_thinking_box(page):
    say(page, "slow long thoughts")
    box = last(page).get_by_role("region", name="Thinking")
    expect(box.locator(".shimmer")).to_have_text("Thinking")
    expect(box).to_contain_text("Thought 10.", timeout=15000)
    body = box.locator(".fold-body")
    assert body.evaluate("e => e.scrollHeight - e.scrollTop - e.clientHeight") < 60 and body.evaluate("e => e.clientHeight") < 140
    page.screenshot(path=SHOTS / "thinking-light.png")
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(250)
    page.screenshot(path=SHOTS / "thinking-dark.png")
    expect(last(page)).to_contain_text("You said: slow long thoughts", timeout=15000)
    expect(body).to_have_count(0)
    expect(box.get_by_role("button")).to_contain_text("Thought for")
    box.get_by_role("button").click()
    expect(box).to_contain_text("Thought 1.")


def test_tool_results_can_be_edited(page, client):
    add(client, fake=config())
    client.wait_server("fake")
    allow(client, "echo")
    say(page, 'call fake__echo {"text": "wrong"}')
    finished(page, "Tool said: echo: wrong")
    last(page).get_by_role("button", name="Edit").click()
    page.get_by_label("Result of echo").fill("right")
    page.screenshot(path=SHOTS / "edit-tool.png")
    page.get_by_role("button", name="Save", exact=True).click()
    card = last(page).get_by_role("region", name="Tool call: echo")
    expect(card).to_contain_text("Edited")
    card.get_by_role("button").first.click()
    expect(card).to_contain_text("right")
    card.get_by_role("button", name="Show the original").click()
    expect(card).to_contain_text("echo: wrong")


@pytest.mark.parametrize("width", [1600, 700])
def test_nothing_is_wider_than_its_box(page, client, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.get_by_role("button", name="Tools", exact=True).click()
    page.locator("[data-server=images] summary").first.click()
    expect(page.get_by_label("Permission for view_images")).to_be_visible()
    page.screenshot(path=SHOTS / f"tools-{width}.png")
    assert too_wide(page, "dialog[open]") == []
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Settings", exact=True).click()
    for tab in ("General", "Appearance", "Replies", "Tools and images"):
        page.get_by_role("tab", name=tab).click()
        assert too_wide(page, "dialog[open]") == [], tab
    page.screenshot(path=SHOTS / f"settings-{width}.png")


def test_smart_title_reaches_the_list(page, client):
    client.call("PATCH", "/api/settings", {"smart_titles": True})
    say(page, "why do cats purr")
    expect(page.get_by_role("heading", level=1)).to_have_text("A smart name")
    expect(page.locator(".sidebar .current")).to_contain_text("A smart name")
