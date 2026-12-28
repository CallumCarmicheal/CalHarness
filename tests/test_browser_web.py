"""Web search in the page: turning it on, the globe beside the message box, what is asked and what was found."""

from __future__ import annotations

from .test_asking import call
from .test_browser import SHOTS, browser, expect, last, page, say
from .test_web import searx


def test_the_web_in_settings_and_chat(page, client, searx):
    address, asked = searx
    page.set_viewport_size({"width": 1400, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good", "web_engines": ["duckduckgo", "exa"]})
    page.goto(client.base)
    globe = page.get_by_role("button", name="Web search in this chat")
    expect(page.get_by_role("button", name="Tool calls: Ask me")).to_be_visible()
    expect(globe).to_have_count(0)

    page.get_by_role("button", name="Settings", exact=True).first.click()
    box = page.get_by_role("dialog", name="Settings")
    box.get_by_role("navigation", name="Settings sections").get_by_text("Web search").click()
    box.get_by_role("switch", name="Web search", exact=True).click()
    box.get_by_role("switch", name="DuckDuckGo").click()
    box.get_by_role("switch", name="Exa").click()
    field = box.get_by_label("Your own SearXNG")
    field.fill(address)
    field.press("Tab")
    expect(box.get_by_role("switch", name="On in new chats")).to_be_checked()
    page.screenshot(path=SHOTS / "web-settings.png")
    page.keyboard.press("Escape")
    settings = client.call("GET", "/api/settings")
    assert settings["web_engines"] == [] and settings["web_searxng"] == address

    # For a new chat, and then in it.
    expect(globe).to_have_attribute("aria-pressed", "true")
    globe.click()
    expect(globe).to_have_attribute("aria-pressed", "false")
    say(page, "hello")
    expect(page.get_by_role("button", name="Stop")).to_have_count(0)
    chat = client.call("GET", "/api/chats")[0]["id"]
    assert "internet" not in client.call("GET", f"/api/chats/{chat}")["chat"]["servers"]
    globe.click()
    expect(globe).to_have_attribute("aria-pressed", "true")

    say(page, call("internet__search", query="old mill"))
    ask = page.locator(".tool-ask")
    expect(ask).to_contain_text("Search the web with these words?")
    assert not asked
    page.screenshot(path=SHOTS / "web-ask.png")
    ask.get_by_role("button", name="Proceed").first.click()
    card = last(page).get_by_role("region", name="Tool call: search")
    card.get_by_role("button", name="search").first.click()
    link = card.get_by_role("link", name="The old mill")
    expect(link).to_have_attribute("href", "https://mill.example/old")
    assert asked == ["old mill"]
    page.screenshot(path=SHOTS / "web-found.png")

    # An address that the model made up is always asked about, and cannot be allowed for good.
    client.call("PUT", "/api/permissions", {"server": "internet", "tool": "open_page", "policy": "allow"})
    say(page, call("internet__open_page", url="http://127.0.0.1/secret?x=1"))
    expect(last(page)).to_contain_text("not on the internet")
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(color_scheme="dark")
    page.screenshot(path=SHOTS / "web-phone.png")
