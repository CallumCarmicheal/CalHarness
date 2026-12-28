"""Commands typed into the message box."""

from __future__ import annotations

from playwright.sync_api import expect

from .test_browser import SHOTS, browser, finished, page, say  # noqa: F401  (fixtures)
from .test_browser_look import too_wide


def test_commands_in_the_message_box(page, client):
    say(page, "hello")
    finished(page, "You said")
    box, options = (
        page.get_by_label("Message", exact=True),
        page.get_by_role("listbox", name="Commands").get_by_role("option"),
    )
    box.press_sequentially("/")
    expect(options.first).to_contain_text("/new")
    expect(options.filter(has_text="/compact")).to_contain_text("Nothing to shorten yet")
    page.screenshot(path=SHOTS / "slash.png")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(200)
    assert too_wide(page, "main") == []
    page.screenshot(path=SHOTS / "slash-390.png")
    page.set_viewport_size({"width": 1600, "height": 900})
    # Something that cannot be done now is not run, and stays in the box.
    box.press_sequentially("compact")
    box.press("Enter")
    expect(box).to_have_value("/compact")
    # Tab completes. What follows is typed beside the command.
    box.fill("/ren")
    box.press("Tab")
    expect(page.locator(".slash-chip")).to_have_text("/rename")
    expect(box).to_have_value("")
    expect(page.get_by_role("button", name="Run /rename")).to_be_disabled()
    box.press_sequentially("About the lamp")
    page.screenshot(path=SHOTS / "slash-chip.png")
    box.press("Enter")
    expect(page.get_by_role("heading", name="About the lamp")).to_be_visible()
    expect(box).to_have_value("")
    # Backspace at its start takes the command away.
    box.fill("/rename ")
    box.press("Backspace")
    expect(box).to_have_value("/rename")
    box.fill("/model good")
    expect(page.get_by_role("listbox", name="Change the model").get_by_role("option").first).to_be_visible()
    box.press("Enter")
    expect(box).to_have_value("")
    box.fill("/fork")
    box.press("Enter")
    expect(page.get_by_role("heading", name="About the lamp (branch)")).to_be_visible()
    assert len(client.call("GET", "/api/chats")) == 2
    box.fill("/n")
    page.get_by_role("option", name="/new New chat").click()
    expect(page.get_by_role("heading", name="New chat")).to_be_visible()


def test_a_slash_in_text_is_text(page, client):
    box = page.get_by_label("Message", exact=True)
    say(page, "/usr/bin is a folder")
    finished(page, "You said: /usr/bin is a folder")
    box.fill("/nothinglikethis")
    page.wait_for_timeout(150)
    for text in ("/nothinglikethis", "/whatever is this"):  # A mistyped command does not go to the model.
        box.fill(text)
        box.press("Enter")
        expect(box).to_have_value(text)
        expect(page.get_by_text("so nothing is sent")).to_be_visible()
    box.fill("/nothinglikethis")
    page.get_by_role("button", name="Send it as a message").click()
    finished(page, "You said: /nothinglikethis")
    # Escape closes the list, and only that.
    box.fill("/new")
    box.press("Escape")
    expect(page.get_by_role("listbox")).to_have_count(0)
    box.press("Enter")
    expect(page.get_by_role("listbox", name="Commands")).to_be_visible()  # Still a command, so it is not sent.
    # A space after it changes nothing, and what it does not take is kept.
    for text, left in (("/auto ", ""), ("/auto and more", "and more")):
        box.fill(text)
        box.press("Enter")
        expect(box).to_have_value(left)
        expect(page.get_by_text("Tool calls in this chat")).to_be_visible()
    box.fill("/model good")
    box.press("Escape")
    box.press("Enter")
    expect(page.get_by_role("listbox", name="Change the model")).to_be_visible()
    box.fill("")
    box.press("Backspace")  # The chip.
    box.fill(" /new")  # On purpose.
    box.press("Enter")
    finished(page, "You said: /new")
    assert not any("wrap" in t for t in page.locator("article").all_inner_texts())


def test_what_belongs_to_the_app_is_in_the_palette(page, client):
    box = page.get_by_label("Message", exact=True)
    box.fill("/")
    names = page.get_by_role("listbox", name="Commands").locator("b").all_inner_texts()
    assert "/new" in names and not {"/wrap", "/theme", "/dark", "/settings", "/workspace", "/account"} & set(names), (
        names
    )
    box.fill("/wrap")
    expect(page.get_by_text("This is in the command palette")).to_be_visible()
    page.screenshot(path=SHOTS / "slash-elsewhere.png")
    box.press("Enter")
    palette = page.get_by_role("dialog")
    expect(palette.get_by_role("option", name="Wrap long lines in code blocks")).to_be_visible()
    page.keyboard.press("Enter")
    expect(page.get_by_text("Long lines in code blocks")).to_be_visible()
    expect(box).to_have_value("")
