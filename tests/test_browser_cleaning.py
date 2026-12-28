"""The windows that show what is left over, and choosing several files, in a real browser."""

from __future__ import annotations

import re

from .test_browser import SHOTS, browser, expect, page  # noqa: F401
from .test_browser_look import view
from .test_usage import names, two_chats


def test_deleting_a_chat_shows_its_files(page, client):
    one, other, _ = two_chats(client)
    client.call("PATCH", f"/api/chats/{one}", {"title": "First one"})
    client.call("PATCH", f"/api/chats/{other}", {"title": "Second one"})
    page.goto(f"{client.base}/#/chat/{one}")
    page.get_by_role("button", name="Delete First one").click(force=True)
    box = page.get_by_role("dialog", name="Delete this chat?")
    expect(box).to_contain_text("Files to delete1 image, 1 text file")
    expect(box).to_contain_text("Files retained1 image")
    box.get_by_role("button", name="See more").nth(1).click()
    expect(box.locator(".used-in")).to_contain_text("Second one")
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "delete-chat.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "delete-chat-phone.png")
    box.get_by_label("Delete related media if not used elsewhere").uncheck()
    expect(box).to_contain_text("All 3 files stay in the Library.")
    box.get_by_label("Delete related media if not used elsewhere").check()
    box.get_by_role("button", name="Delete", exact=True).click()
    expect(box).to_have_count(0)
    page.wait_for_timeout(500)
    assert names(client.call("GET", "/api/library")["items"]) == ["both.png"]


def test_cleaning_up_and_choosing(page, client):
    page.set_viewport_size({"width": 1700, "height": 950})
    one, _, _ = two_chats(client)
    client.call("DELETE", f"/api/chats/{one}", {"files": False})
    for n in range(4):
        client.call("POST", "/api/library", {"name": f"n{n}.md", "text": "x"}, expect=201)
    page.reload()
    page.get_by_role("button", name="Library", exact=True).click()
    panel = page.get_by_role("complementary", name="Library")
    panel.get_by_role("button", name="Clean up").click()
    page.get_by_role("menuitem", name="Clean up unused files…").click()
    box = page.get_by_role("dialog", name="Clean up unused files")
    left = box.get_by_role("region", name="Left from chats")
    expect(left.get_by_label("mine.png")).to_be_checked()
    expect(left.get_by_label("note.txt")).not_to_be_checked()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "cleaning.png")
    # Shift takes all between.
    own = box.get_by_role("region", name="In no chat, but yours")
    own.get_by_label("n0.md").click()
    own.locator("li").nth(2).click(modifiers=["Shift"])
    expect(own.locator("input:checked")).to_have_count(3)
    own.get_by_label("n1.md").click()
    expect(own.locator("li.chosen")).to_have_count(2)
    left.get_by_role("button", name="View").click()
    expect(left.locator(".file-text")).to_have_text("a note")
    left.locator("button.picture").click()  # Large, over the window.
    expect(page.locator("dialog.spotlight")).to_be_visible()
    page.keyboard.press("Escape")
    box.get_by_role("button", name=re.compile("^Delete 3 files")).click()
    expect(box).to_contain_text("1 image, 2 text files will be deleted for good")
    page.screenshot(path=SHOTS / "cleaning-sure.png")
    box.get_by_role("button", name="Delete for good").click()
    expect(box.locator(".file-list li")).to_have_count(3)
    box.get_by_role("button", name="Close").last.click()
    # In the Library, with Ctrl and Shift.
    client.call("POST", "/api/library", {"name": "n9.md", "text": "x"}, expect=201)
    panel.get_by_role("button", name="Refresh the list").click()
    row = lambda name: panel.get_by_role("button", name=re.compile(f"^{name}"))  # noqa: E731
    row("n1.md").click(modifiers=["Control"])
    row("n9.md").click(modifiers=["Shift"])
    bar = panel.get_by_role("toolbar", name="Chosen files")
    expect(bar).to_contain_text("3 chosen")
    page.screenshot(path=SHOTS / "library-chosen.png")
    # Escape closes a menu first, and then nothing is chosen any more.
    bar.get_by_role("button", name="Move to a folder").click()
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
    expect(bar).to_contain_text("3 chosen")
    page.keyboard.press("Escape")
    expect(bar).to_have_count(0)
    row("n1.md").click(modifiers=["Control"])
    row("n9.md").click(modifiers=["Shift"])
    row("n3.md").click()
    expect(bar).to_contain_text("2 chosen")
    bar.get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(bar).to_have_count(0)
    assert names(client.call("GET", "/api/library")["items"]) == ["both.png", "n3.md", "note.txt"]
    # What uses it.
    panel.get_by_role("button", name=re.compile("^Attachments")).click()
    expect(row("both.png")).to_contain_text("In 1 chat")
    row("both.png").click()
    expect(panel.get_by_role("region", name="Used in").get_by_role("listitem")).to_have_count(1)
    page.screenshot(path=SHOTS / "library-used.png")


def test_the_disk(page, client, tmp_path):
    two_chats(client)
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 844})
    next((tmp_path / "media").glob("*.png")).unlink()
    page.reload()
    view(page, "Library").get_by_role("button", name="Clean up").click()
    page.get_by_role("menuitem", name="Clean up removed files…").click()
    box = page.get_by_role("dialog", name="Clean up removed files")
    expect(box.locator(".file-list li")).to_have_count(1)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "cleaning-phone.png")
    box.get_by_role("button", name=re.compile("^Delete 1 file")).click()
    box.get_by_role("button", name="Delete for good").click()
    expect(box).to_contain_text("Nothing is left over.")
    page.problems.clear()  # The picture that is gone.
