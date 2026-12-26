"""The notes that replace old messages, as the user sees them."""

from __future__ import annotations

from playwright.sync_api import expect

from .test_browser import SHOTS, browser, finished, page, say  # noqa: F401  (fixtures)
from .test_browser_look import too_wide


def test_shorten_read_edit_and_take_back(page, client):
    for text in ("slow notes for the lamp", "how tall is it", "and which colour"):
        say(page, text)
        finished(page, f"You said: {text}")
    page.get_by_role("button", name="Show what fills the context").click()
    page.get_by_role("dialog", name="Context").get_by_role("button", name="Make room").click()
    expect(page.get_by_text("Writing notes to make room")).to_be_visible()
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
    page.keyboard.press("Control+Shift+P")
    page.keyboard.type("make room")
    expect(page.get_by_role("option", name="Make room in the context")).to_have_count(0)  # Only the newest question stands below the notes.
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(300)
    assert too_wide(page, "main") == []
    expect(page.get_by_role("button", name="Hide chats")).to_have_count(0)  # It would lie over the chat.
    page.screenshot(path=SHOTS / "notes-390.png")
    page.set_viewport_size({"width": 1600, "height": 900})
    expect(page.get_by_role("button", name="Hide chats")).to_be_visible()
    expect(page.get_by_role("complementary", name="Session")).to_be_visible()
    line.get_by_role("button", name="Send the messages again").click()
    expect(line).to_have_count(0)


def test_the_setting(page, client):
    page.get_by_role("button", name="App settings").click()
    box = page.get_by_role("dialog", name="Settings")
    box.get_by_role("searchbox").fill("shorten")
    expect(box.get_by_label("Shorten long chats for the model")).to_be_visible()
    expect(box.get_by_label("Shorten when this full, in percent").first).to_be_visible()
    page.screenshot(path=SHOTS / "notes-setting.png")
