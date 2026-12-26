"""The Appearance page, the thinking box, editing tool results, and that nothing is wider than its box."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from .test_browser import SHOTS, browser, finished, last, page, say  # noqa: F401  (fixtures)
from .test_plugins import forge  # noqa: F401
from .tool_helpers import add, allow, config


def var(page, name: str) -> str:
    return page.evaluate("n => getComputedStyle(document.documentElement).getPropertyValue(n)", name).strip()


def too_wide(page, inside: str) -> list[str]:
    """Boxes that need sideways scrolling although they are not made for it."""
    return page.evaluate("""s => [...document.querySelectorAll(`${s}, ${s} *`)].filter(e => e.scrollWidth > e.clientWidth + 1 && e.clientWidth
        && ['auto', 'scroll'].includes(getComputedStyle(e).overflowX)).map(e => e.tagName + '.' + e.className)""", inside)


def view(page, name: str):
    page.get_by_role("toolbar", name="Right sidebar").get_by_role("button", name=name, exact=True).click()
    return page.get_by_role("complementary", name=name)


def test_appearance_applies_and_is_kept(page, client):
    say(page, "markdown please")
    finished(page, "Second point")
    panel = view(page, "Appearance")
    page.screenshot(path=SHOTS / "appearance-light.png")
    panel.get_by_label("Dark", exact=True).check()
    panel.get_by_role("radio", name="Tokyo Night").click()
    panel.get_by_role("radio", name="Orange").click()
    panel.get_by_role("slider", name="Text size").fill("18")
    panel.get_by_role("slider", name="Rounded corners").fill("0")
    panel.get_by_label("Font", exact=False).first.select_option("serif")
    panel.get_by_label("Plain", exact=True).check()
    panel.get_by_label("Added after the app's styles").fill(".topbar h1 { letter-spacing: 3px }")
    page.screenshot(path=SHOTS / "appearance-dark.png")
    for check in ("before", "after"):
        assert (var(page, "--size"), var(page, "--openui-radius-m")) == ("18px", "0px")
        assert page.evaluate("getComputedStyle(document.querySelector('main')).backgroundColor") == "rgb(26, 27, 38)"
        assert "Georgia" in page.evaluate("getComputedStyle(document.body).fontFamily")
        assert "18px" in var(page, "--openui-text-body-default")  # Visual replies follow too.
        assert page.evaluate("getComputedStyle(document.querySelector('.topbar h1')).letterSpacing") == "3px"
        if check == "before":
            page.wait_for_timeout(700)
            page.evaluate("localStorage.clear()")  # So it must come from the server.
            page.reload()
            expect(page.locator("html")).to_have_attribute("data-messages", "plain")
    page.goto(client.base + "/?safe")
    expect(page.locator("html")).to_have_attribute("data-messages", "plain")
    assert page.evaluate("getComputedStyle(document.querySelector('.topbar h1')).letterSpacing") == "normal"
    view(page, "Appearance").get_by_role("button", name="Back to the original look").click()
    assert var(page, "--size") == "15px"


CODE = "```python\ndef total(prices):  # adds\n    return sum(prices) + 1\n```\n\n```\n{\"name\": \"lamp\", \"price\": 40, \"tags\": [\"a\", \"b\"], \"on\": true}\n```\n\n```nonsense\nx\n```"


def test_code_is_coloured_by_the_theme(page, client):
    say(page, "hello")
    finished(page, "You said: hello")
    client.call("PATCH", f"/api/messages/{last(page).get_attribute('data-message-id')}", {"texts": {"0": CODE}})
    blocks = last(page).locator(".code-block")
    expect(blocks.first.locator(".code-title")).to_contain_text("Python")
    colour = "e => getComputedStyle(e).color"
    before = blocks.first.locator(".hljs-keyword").first.evaluate(colour)
    assert before != blocks.first.locator(".hljs-comment").evaluate(colour)
    view(page, "Appearance").get_by_label("Code colours").select_option("dracula")
    page.wait_for_function("old => getComputedStyle(document.querySelector('.hljs-keyword')).color !== old", arg=before)
    page.screenshot(path=SHOTS / "code-light.png")
    blocks.first.get_by_role("button", name="Copy code").click()
    assert page.evaluate("navigator.clipboard.readText()").startswith("def total(prices):  # adds")


def test_context_popover(page):
    say(page, "hello there")
    finished(page, "You said: hello there")
    page.get_by_label("Message", exact=True).fill("a draft " * 60)
    page.get_by_role("button", name="Show what fills the context").click()
    box = page.get_by_role("dialog", name="Context")
    for name in ("Your messages", "Replies", "Draft", "Kept for the reply", "Free"):
        expect(box).to_contain_text(name)
    page.screenshot(path=SHOTS / "context-popover.png")
    page.keyboard.press("Escape")
    expect(box).to_have_count(0)
    expect(page.get_by_role("complementary", name="Session")).to_contain_text("Your messages")


def test_plugin_buttons(page, client, forge):  # noqa: F811
    panel = view(page, "Plugins")
    panel.get_by_role("switch", name="Forge image generator").click()
    panel.get_by_label("Forge address").fill(f"http://127.0.0.1:{forge.port}")
    panel.get_by_role("button", name="Save", exact=True).click()
    expect(panel.get_by_role("button", name="Saved")).to_be_disabled()
    page.screenshot(path=SHOTS / "plugins.png")
    say(page, "say ```imagegen.positive\nslow lighthouse at dusk\n```")
    finished(page, "lighthouse")
    client.call("PATCH", f"/api/messages/{last(page).get_attribute('data-message-id')}",
                {"texts": {"0": "Here is a prompt:\n\n```imagegen.positive\nslow lighthouse at dusk, waves, warm light\n```\n\n```imagegen.negative\nfog\n```"}})
    last(page).get_by_role("button", name="Generate into chat").click()
    expect(last(page).locator(".extra .shimmer")).to_have_text("Generating the image…")
    expect(last(page).locator(".extra img")).to_be_visible()
    page.screenshot(path=SHOTS / "plugin-image.png")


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
    card.get_by_role("button", name="Result").click()
    card.get_by_role("button", name="Show the original").click()
    expect(card).to_contain_text("echo: wrong")


@pytest.mark.parametrize("width", [1600, 700])
def test_nothing_is_wider_than_its_box(page, client, width):
    page.set_viewport_size({"width": width, "height": 800})
    client.call("PATCH", "/api/plugins/forge", {"enabled": True})
    page.reload()
    for name in ("Chat settings", "Session", "Tools", "Plugins", "Appearance", "Settings"):
        if name == "Chat settings" and width == 1600:
            say(page, "hello")
            finished(page, "You said: hello")
        panel = view(page, name)
        if name == "Tools":
            panel.locator("summary").first.click()
            expect(panel.get_by_label("Permission for view_images")).to_be_visible()
        page.wait_for_timeout(150)
        assert too_wide(page, ".inspector") == [], name
        page.screenshot(path=SHOTS / f"{name.lower().replace(' ', '-')}-{width}.png")


def test_smart_title_reaches_the_list(page, client):
    client.call("PATCH", "/api/settings", {"smart_titles": True})
    say(page, "why do cats purr")
    expect(page.get_by_role("heading", level=1)).to_have_text("A smart name")
    expect(page.locator(".sidebar .current")).to_contain_text("A smart name")
