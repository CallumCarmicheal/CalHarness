"""The queue above the text box and in the sidebar, long pastes as files, restoring a section's defaults, and phones."""

from __future__ import annotations

import time

import pytest
from playwright.sync_api import expect

from .test_browser import SHOTS, browser, choose_model, finished, last, page, say  # noqa: F401  (fixtures)
from .test_browser_look import settings, too_wide, view


def paste(page, text: str):
    page.evaluate("t => navigator.clipboard.writeText(t)", text)
    page.get_by_role("textbox", name="Message").focus()
    page.keyboard.press("Control+v")


def test_queue(page, client):
    say(page, "hold on, slow story")
    expect(page.get_by_role("button", name="Stop (Esc)")).to_be_visible()
    box = page.get_by_role("textbox", name="Message")
    for text in ("first question", "second question", "third question"):
        say(page, text)
        expect(box).to_have_value("")
    bar = page.get_by_role("region", name="Queue")
    items = bar.get_by_role("listitem")
    expect(items).to_have_count(3)
    bar.get_by_role("button", name="Pause").click()
    expect(bar).to_contain_text("Paused.")
    page.screenshot(path=SHOTS / "queue.png")
    items.nth(2).locator(".grip").drag_to(items.nth(0))
    expect(items.nth(0)).to_contain_text("third question")
    bar.get_by_role("button", name="Move down: third").click()
    expect(items.nth(1)).to_contain_text("third question")
    # Editing one, with a file added.
    bar.get_by_role("button", name="Edit: first").click()
    bar.get_by_label("Queued message", exact=True).fill("first question, better")
    bar.get_by_label("Files for this queued message").set_input_files(
        {"name": "note.txt", "mimeType": "text/plain", "buffer": b"some notes"}
    )
    expect(bar.locator(".file-name")).to_contain_text("note.txt")
    bar.get_by_role("button", name="Save").click()
    expect(items.nth(0)).to_contain_text("note.txt")
    bar.get_by_role("button", name="Remove: second").click()
    expect(items).to_have_count(2)
    # In the sidebar there is more room, and the bar is one line.
    bar.get_by_role("button", name="Show the queue in the sidebar").click()
    panel = page.get_by_role("complementary", name="Queue")
    expect(panel.get_by_role("listitem")).to_have_count(2)
    expect(items).to_have_count(0)
    page.screenshot(path=SHOTS / "queue-sidebar.png")
    assert too_wide(page, ".inspector") == []
    chat = page.url.rsplit("/", 1)[1]
    page.goto("about:blank")  # The server goes on alone.
    client.call("PATCH", f"/api/chats/{chat}/queue", {"paused": False})
    deadline = time.time() + 20
    while (state := client.state(chat))["running"] or state["queue"]:
        assert time.time() < deadline
        time.sleep(0.05)
    page.goto(f"{client.base}/#/chat/{chat}")
    expect(page.locator("article.user")).to_have_count(3)
    expect(page.locator("article.user").nth(1)).to_contain_text("first question, better")


def test_send_now(page, client):
    say(page, "hold on, slow story")
    expect(page.get_by_role("button", name="Stop (Esc)")).to_be_visible()
    say(page, "first question")
    say(page, "urgent question")
    bar = page.get_by_role("region", name="Queue")
    expect(bar.get_by_role("listitem")).to_have_count(2)
    page.screenshot(path=SHOTS / "queue-now.png")
    bar.get_by_role("button", name="Send now: urgent").click()
    expect(page.locator("article.user").nth(1)).to_contain_text("urgent question")
    expect(page.locator("article.user").nth(2)).to_contain_text("first question", timeout=20_000)


def test_long_paste_becomes_a_file(page, client):
    box = page.get_by_role("textbox", name="Message")
    paste(page, "short text")
    expect(box).to_have_value("short text")
    long = "A line about the lighthouse.\n" * 200
    paste(page, long)
    chip = page.locator(".composer .attachments li")
    expect(chip).to_contain_text("Pasted text.txt")
    expect(chip).to_contain_text("5,800 characters in 201 lines")
    expect(box).to_have_value("short text")
    page.screenshot(path=SHOTS / "pasted-file.png")
    chip.get_by_role("button", name="Put in the message").click()
    expect(chip).to_have_count(0)
    assert box.input_value() == "short text" + long
    box.fill("what is this?")
    paste(page, long)
    expect(chip).to_have_count(1)
    page.keyboard.press("Enter")
    expect(page.locator("article.user")).to_contain_text("Pasted text.txt")
    finished(page, "You said")


def test_restore_the_defaults_of_a_section(page):
    dialog = settings(page, "Fonts and text")
    button = dialog.get_by_role("button", name="Restore defaults: Fonts and text")
    expect(button).to_be_disabled()
    dialog.get_by_role("slider", name="Text size").fill("19")
    dialog.get_by_role("slider", name="Rounded corners").fill("2")
    page.screenshot(path=SHOTS / "restore.png")
    button.click()
    ask = page.get_by_role("dialog", name="Restore “Fonts and text” to its defaults?")
    page.screenshot(path=SHOTS / "restore-ask.png")
    ask.get_by_role("button", name="Cancel").click()
    expect(dialog.get_by_role("slider", name="Text size")).to_have_value("19")
    button.click()
    ask.get_by_role("button", name="Restore").click()
    expect(dialog.get_by_role("slider", name="Text size")).to_have_value("15")
    expect(dialog.get_by_role("slider", name="Rounded corners")).to_have_value("2")  # Another section.
    expect(button).to_be_disabled()


@pytest.mark.parametrize("width", [390])
def test_phone(page, client, width):
    say(page, "markdown please")
    finished(page, "Second point")
    say(page, "a second message")
    finished(page, "You said")
    page.set_viewport_size({"width": width, "height": 844})
    page.reload()
    finished(page, "You said")
    if page.locator(".scrim").count():
        page.locator(".scrim").click(position={"x": width - 10, "y": 400})
    expect(page.locator(".sidebar")).to_have_count(0)
    assert page.locator("main").bounding_box()["width"] == width  # Nothing beside the chat.
    page.screenshot(path=SHOTS / "phone-chat.png")
    assert too_wide(page, ".conversation") == []
    # What belongs to a message does not lie on top of each other.
    stats, tools = last(page).locator(".stats").bounding_box(), last(page).locator(".tools").bounding_box()
    assert tools["y"] >= stats["y"] + stats["height"] - 1 or tools["x"] >= stats["x"] + stats["width"] - 1
    view(page, "Session")
    page.screenshot(path=SHOTS / "phone-session.png")
    assert too_wide(page, ".inspector") == []
    page.get_by_role("button", name="Close sidebar").click()
    page.get_by_role("button", name="Views and settings").click()
    page.screenshot(path=SHOTS / "phone-menu.png")
    page.get_by_role("menuitem", name="Monitor").click()
    expect(page.locator("[data-tile=cpu] .number")).to_contain_text("%")
    page.screenshot(path=SHOTS / "phone-monitor.png")
    page.get_by_role("button", name="Show chats").click()
    page.screenshot(path=SHOTS / "phone-chats.png")
    page.locator(".chat-link").first.click()
    dialog = settings(page)
    page.screenshot(path=SHOTS / "phone-settings.png")
    dialog.get_by_role("button", name="Close").click()
    expect(dialog).to_have_count(0)
    page.screenshot(path=SHOTS / "phone-after.png")
    say(page, "hold on, slow story")
    for text in ("the first one that waits, with quite a lot of text in it so that it has to be cut", "second"):
        say(page, text)
    expect(page.get_by_role("region", name="Queue").get_by_role("listitem")).to_have_count(2)
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "phone-queue.png")
    assert too_wide(page, ".conversation") == []
