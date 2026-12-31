"""The notes that replace old messages, as the user sees them."""

from __future__ import annotations

from playwright.sync_api import expect

from .conftest import path_of
from .test_browser import SHOTS, browser, finished, page, say
from .test_browser_look import too_wide


def test_shorten_read_edit_and_take_back(page, client):
    for text in ("slow notes for the lamp", "how tall is it", "and which colour"):
        say(page, text)
        finished(page, f"You said: {text}")
    page.get_by_role("button", name="Show what fills the context").click()
    page.get_by_role("dialog", name="Context").get_by_role("button", name="Compact").click()
    expect(page.get_by_text("Compacting: writing notes")).to_be_visible()
    page.screenshot(path=SHOTS / "notes-writing.png")
    line = page.get_by_role("region", name="Shortened for the model")
    expect(line).to_contain_text("The model has notes on everything above", timeout=15000)
    expect(page.locator("article")).to_have_count(6)  # Every message is still there.
    line.get_by_role("button").first.click()
    expect(line).to_contain_text("The lamp is 40 cm tall.")
    page.screenshot(path=SHOTS / "notes.png")
    line.get_by_role("button", name="Edit").click()
    line.get_by_label("Notes").fill("The lamp is **blue**.")
    line.get_by_role("button", name="Save").click()
    expect(line.locator("strong")).to_have_text("blue")
    expect(line).to_contain_text("Edited by you")

    page.locator(".jump").hover()
    expect(page.locator(".jump li.noted")).to_have_count(1)
    page.screenshot(path=SHOTS / "notes-marks.png")
    page.mouse.move(800, 300)
    page.keyboard.press("Control+Space")
    page.keyboard.type("compact this")
    expect(page.get_by_role("option", name="Compact this chat")).to_have_attribute(
        "aria-disabled", "true"
    )  # Only the newest question stands below the notes.
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(300)
    assert too_wide(page, "main") == []
    expect(page.get_by_role("button", name="Hide chats")).to_have_count(0)  # It would lie over the chat.
    page.screenshot(path=SHOTS / "notes-390.png")
    page.set_viewport_size({"width": 1600, "height": 900})
    expect(page.get_by_role("button", name="Hide chats")).to_be_visible()
    expect(page.get_by_role("complementary", name="Session")).to_be_visible()
    page.get_by_role("button", name="What the model sees").click()
    sees = page.get_by_role("dialog", name="What the model sees")
    sees.get_by_role("group", name="Show only one kind").get_by_role("button", name="Compaction").click()
    expect(sees.locator("[data-piece]")).to_have_count(1)
    expect(sees.get_by_role("region", name="Compaction notes")).to_contain_text("The lamp is **blue**.")
    page.screenshot(path=SHOTS / "context-compaction.png")
    page.keyboard.press("Escape")
    # A message above is edited, so the notes are out of date.
    path = path_of(client.state(client.call("GET", "/api/chats")[0]["id"]))
    client.call("PATCH", f"/api/messages/{path[1]['id']}", {"texts": {"0": "The lamp is 50 cm tall."}})
    expect(line.get_by_text("Out of date")).to_be_visible()
    expect(line).to_contain_text("The model is told how it reads now")
    line.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "notes-stale.png")
    page.set_viewport_size({"width": 390, "height": 800})
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(300)
    line.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "notes-stale-390.png")
    page.set_viewport_size({"width": 1600, "height": 900})
    line.get_by_role("button", name="Write anew").click()
    expect(line).to_have_count(0)
    expect(line).to_be_visible(timeout=15000)
    if not line.locator(".notes").count():
        line.get_by_role("button").first.click()
    expect(line).to_contain_text("The lamp is 40 cm tall.", timeout=15000)
    expect(line.get_by_text("Out of date")).to_have_count(0)
    line.get_by_role("button", name="Delete the notes").click()
    expect(line).to_have_count(0)


def test_the_setting(page, client):
    page.get_by_role("button", name="App settings").click()
    box = page.get_by_role("dialog", name="Settings")
    box.get_by_role("searchbox", name="Search settings").fill("shorten")
    expect(box.get_by_label("Shorten long chats for the model")).to_be_visible()
    expect(box.get_by_label("Shorten when this full, in percent").first).to_be_visible()
    page.screenshot(path=SHOTS / "notes-setting.png")


def test_pin_and_watch_the_notes_being_written(page, client):
    for text in ("slow notes for the lamp", "how tall is it", "and which colour"):
        say(page, text)
        finished(page, f"You said: {text}")
    first = page.locator("article").first
    first.hover()
    first.get_by_role("button", name="Pin: the model").click()
    sign = first.get_by_role("button", name="Pinned. Unpin")
    expect(sign).to_be_visible()
    second = page.locator("article").nth(3)
    second.hover()
    second.get_by_role("button", name="Pin: the model").click()
    session = page.get_by_role("complementary", name="Session")
    expect(session.locator(".kept-list li")).to_have_count(2)
    page.screenshot(path=SHOTS / "pinned.png")
    session.get_by_role("button", name="Compact", exact=True).click()
    expect(session).to_be_visible()  # What the user has open stays.
    page.get_by_role("button", name="Compacting: writing notes").click()
    panel = page.get_by_role("complementary", name="Compaction")
    expect(panel).to_contain_text("Writing the notes")
    panel.get_by_role("button", name="What it thought").click()
    expect(panel).to_contain_text("The lamp matters most")
    expect(panel).to_contain_text("What the user wants")
    page.screenshot(path=SHOTS / "notes-live.png")
    page.reload()
    expect(panel).to_contain_text("What the user wants")
    expect(panel).to_contain_text("Written", timeout=15000)
    expect(panel).to_contain_text("The lamp is 40 cm tall.")
    panel.get_by_role("button", name="What it thought").click()
    expect(panel).to_contain_text("The lamp matters most")
    page.screenshot(path=SHOTS / "notes-panel.png")
    sign.click()
    expect(sign).to_have_count(0)
