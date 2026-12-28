"""Press and hold on a touch screen, which opens the same menus as a right click. See web/src/hold.ts. Chromium with touch, so not how an iPhone marks text."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from .test_browser import MAIL, SHOTS, browser, choose_model, enter, finished, last, say  # noqa: F401  (fixtures)


@pytest.fixture
def phone(browser, client):  # noqa: F811
    context = browser.new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, color_scheme="dark"
    )
    enter(context, client)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    SHOTS.mkdir(exist_ok=True)
    page.set_default_timeout(8000)
    page.goto(client.base)
    page.touch = context.new_cdp_session(page)
    yield page
    context.close()
    assert not errors


def finger(page, kind, *at):
    page.touch.send(
        "Input.dispatchTouchEvent", {"type": f"touch{kind}", "touchPoints": [{"x": x, "y": y} for x, y in at]}
    )


def middle(target):
    target.scroll_into_view_if_needed()
    box = target.bounding_box()
    return box["x"] + min(box["width"] / 2, 60), box["y"] + box["height"] / 2


def hold(page, target, wait=650):
    at = middle(target)
    finger(page, "Start", at)
    page.wait_for_timeout(wait)
    finger(page, "End")
    page.wait_for_timeout(150)
    return at


def test_hold_opens_the_menu(phone, client):
    chat = client.new_chat()
    client.send(chat, "markdown please")
    client.call("PATCH", f"/api/chats/{chat}", {"title": "Recipes"})
    phone.reload()
    phone.get_by_role("button", name="Show chats").click()
    link = phone.locator(".chat-link").first
    menu = phone.get_by_role("menu")
    x, y = hold(phone, link)
    # It stays open when the finger is lifted, that is no click, and it is not under the finger.
    expect(menu).to_be_visible()
    expect(phone.locator(".sidebar")).to_be_visible()
    box = menu.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 390 and box["y"] >= 0 and box["y"] + box["height"] <= 844
    assert y < box["y"] or y > box["y"] + box["height"]
    assert min(b.bounding_box()["height"] for b in menu.get_by_role("menuitem").all()) >= 44
    phone.screenshot(path=SHOTS / "hold-chat.png")
    menu.get_by_role("menuitem", name="Rename").tap()
    expect(menu).to_have_count(0)
    phone.keyboard.press("Escape")
    # A short tap is a click as ever.
    link.tap()
    expect(phone.locator(".message.assistant")).to_contain_text("Second point")
    # In a message, with a way to mark the text.
    text = phone.locator(".message.assistant p").first
    hold(phone, text)
    expect(menu).to_be_visible()
    phone.screenshot(path=SHOTS / "hold-message.png")
    phone.emulate_media(color_scheme="light")
    phone.screenshot(path=SHOTS / "hold-message-light.png")
    menu.get_by_role("menuitem", name="Mark this text").tap()
    expect(menu).to_have_count(0)
    assert phone.evaluate("getSelection().toString().trim()") == text.inner_text().strip()
    phone.evaluate("getSelection().removeAllRanges()")


def test_what_is_no_hold(phone, client):
    chat = client.new_chat()
    client.send(chat, "markdown please")
    phone.goto(f"{client.base}/#/chat/{chat}")
    text, menu = phone.locator(".message.assistant p").first, phone.get_by_role("menu")
    expect(text).to_be_visible()
    hold(phone, text, 200)  # Too short.
    expect(menu).to_have_count(0)
    x, y = middle(text)
    finger(phone, "Start", (x, y))  # Moving is scrolling.
    for n in range(1, 6):
        finger(phone, "Move", (x, y + 8 * n))
    phone.wait_for_timeout(700)
    finger(phone, "End")
    expect(menu).to_have_count(0)
    finger(phone, "Start", (x, y))  # Trembling is not.
    phone.wait_for_timeout(100)
    finger(phone, "Move", (x + 3, y + 3))
    phone.wait_for_timeout(600)
    finger(phone, "End")
    expect(menu).to_be_visible()
    phone.touchscreen.tap(5, 840)
    expect(menu).to_have_count(0)
    # The message box keeps the menu of the phone, for pasting.
    hold(phone, phone.get_by_role("textbox", name="Message"))
    expect(menu).to_have_count(0)
