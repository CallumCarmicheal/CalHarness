"""What can be chosen for a chat before its first message."""

from __future__ import annotations

from .test_browser import SHOTS, browser, choose_model, expect, finished, last, page, say
from .test_browser_look import view


def shown(page, name: str):
    """The view at the right, which may be open already."""
    page.wait_for_timeout(300)
    side = page.get_by_role("complementary", name=name)
    return side if side.is_visible() else view(page, name)


def test_tools_before_the_first_message(page, client, requests):
    client.call("PATCH", "/api/servers/images", {"enabled": True, "by_default": False})
    page.reload()
    choose_model(page, "fake-good")
    side = shown(page, "Session")
    images = side.get_by_role("switch", name="Images on this computer")
    expect(images).not_to_be_checked()
    images.click()
    expect(images).to_be_checked()
    side.get_by_role("button", name="Tools of Images on this computer").click()
    side.get_by_label("view_images in this chat").select_option("deny")
    expect(side.get_by_label("view_images in this chat")).to_have_value("deny")
    for name, width, scheme in (("wide", 1500, "light"), ("wide-dark", 1500, "dark")):
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(color_scheme=scheme)
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / f"new-chat-tools-{name}.png")
    assert client.call("GET", "/api/chats") == []  # Nothing is made until something is said.

    say(page, "hello")
    finished(page, "You said: hello")
    chat = client.state(page.url.rsplit("/", 1)[1])["chat"]
    assert "images" in chat["servers"] and chat["overrides"]["tool_policy"] == {"images": {"view_images": "deny"}}
    expect(images).to_be_checked()

    page.get_by_role("button", name="New chat").first.click()
    expect(images).not_to_be_checked()  # The next one starts as always.


def test_all_settings_before_the_first_message(page, client):
    page.locator("#composer").fill("what I had typed")
    side = shown(page, "Chat settings")
    expect(side.get_by_text("You can set them before the first message")).to_be_visible()
    page.screenshot(path=SHOTS / "new-chat-settings.png")
    side.get_by_role("button", name="Set up this chat").click()
    expect(side.get_by_role("spinbutton", name="Temperature")).to_be_visible()
    expect(page.locator("#composer")).to_have_value("what I had typed")
    side.get_by_role("spinbutton", name="Temperature").fill("0.3")
    page.keyboard.press("Tab")
    id = page.url.rsplit("/", 1)[1]
    page.locator("#composer").focus()
    page.keyboard.press("Enter")
    finished(page, "You said: what I had typed")
    state = client.state(id)
    assert state["chat"]["sampling"] == {"temperature": 0.3} and len(client.call("GET", "/api/chats")) == 1
    page.get_by_role("button", name="New chat").first.click()
    expect(page.locator("#composer")).to_have_value("")


def test_a_new_chat_on_a_phone(page):
    page.set_viewport_size({"width": 390, "height": 844})
    for name, there in (("Session", "Tools"), ("Chat settings", "Set up this chat")):
        expect(shown(page, name).get_by_text(there).first).to_be_visible()
        page.wait_for_timeout(200)
        page.screenshot(path=SHOTS / f"new-chat-{name.split()[0].lower()}-phone.png")
        page.get_by_role("button", name="Close sidebar").click()
