"""The Library in a real browser."""

from __future__ import annotations

import re

import pytest

from .fake_mcp import png
from .test_asking import call
from .test_browser import SHOTS, browser, expect, finished, last, page, say  # noqa: F401


@pytest.fixture
def lib(client, page):
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    page.set_viewport_size({"width": 1700, "height": 950})
    return page


def test_what_the_model_writes_can_be_read_and_changed(lib, client):
    page = lib
    say(page, f"{call('library__write_item', path='stories/harbour.md', text='# The harbour' + chr(10) * 2 + 'The lamp was red.', about='A short story')} >> library__edit_item "
        '{"item": "stories/harbour.md", "find": "red", "replace": "blue"}')
    chip = last(page).get_by_role("button", name="harbour.md stories")
    expect(chip).to_have_count(1)
    chip.click()
    panel = page.get_by_role("complementary", name="Library")
    expect(panel.get_by_role("heading", name="The harbour")).to_be_visible()
    expect(panel).to_contain_text("The lamp was blue.")
    page.screenshot(path=SHOTS / "library-item.png")
    panel.get_by_label("Version").select_option(index=1)
    expect(panel).to_contain_text("The lamp was red.")
    panel.get_by_role("button", name="Use it again").click()
    expect(panel.get_by_label("Version")).to_contain_text("Newest version, by you")
    panel.get_by_role("button", name="Edit").click()
    panel.get_by_label("Text", exact=True).fill("All new.")
    page.keyboard.press("Control+Enter")
    expect(panel.locator(".library-text")).to_have_text("All new.")
    name = panel.get_by_label("Name, with its folders")
    name.fill("notes/sea.md")
    name.press("Enter")
    # The name can end the wrong way too.
    client.call("POST", "/api/library", {"name": "taken.md", "text": "x"})
    name.fill("taken.md")
    name.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("already something called taken.md")
    page.problems.clear()
    page.get_by_role("button", name="Dismiss").click()
    panel.get_by_role("button", name="Library", exact=True).click()
    panel.get_by_role("button", name="notes 1 item").click()
    expect(panel.get_by_role("button", name=re.compile("^sea.md A short story"))).to_be_visible()


def test_adding_finding_attaching_and_deleting(lib, client):
    page = lib
    page.get_by_role("button", name="Library", exact=True).click()
    panel = page.get_by_role("complementary", name="Library")
    expect(panel).to_contain_text("Drop files here")
    panel.get_by_role("button", name="Folder").click()
    panel.get_by_label("Name of the folder").fill("Lamps")
    page.keyboard.press("Enter")
    panel.get_by_role("button", name="Lamps Empty").click()
    panel.get_by_label("Files for the Library").set_input_files([
        {"name": "red.txt", "mimeType": "text/plain", "buffer": b"first line\nthe marmalade lamp\nlast"},
        {"name": "dot.png", "mimeType": "image/png", "buffer": png()},
        {"name": "x.py", "mimeType": "text/plain", "buffer": b"def lamp():\n    return 1\n"}])
    rows = panel.get_by_role("list", name="Library").get_by_role("listitem")
    expect(rows).to_have_count(3)
    page.screenshot(path=SHOTS / "library.png")
    panel.get_by_label("Search the Library").fill("marmalade")
    hits = panel.get_by_role("list", name="Found in the Library").get_by_role("listitem")
    expect(hits).to_have_count(1)
    expect(hits.locator("mark")).to_have_text("marmalade")
    panel.get_by_label("Search the Library").fill("lamp")
    expect(hits).to_have_count(3)
    page.screenshot(path=SHOTS / "library-search.png")
    panel.get_by_role("button", name="More for red.txt").click()
    page.get_by_role("menuitem", name="Attach to the message").click()
    panel.get_by_role("button", name="More for dot.png").click()
    page.get_by_role("menuitem", name="Attach to the message").click()
    expect(page.locator(".composer .attachments li")).to_have_count(2)
    say(page, "look at these")
    finished(page, "You said: look at these")
    assert len(client.call("GET", "/api/library")["items"]) == 3
    panel.get_by_label("Search the Library").fill("")
    panel.get_by_role("button", name=re.compile("^x.py")).click()
    expect(panel.locator(".code-block")).to_contain_text("def lamp")
    panel.get_by_role("button", name="Delete").click()
    expect(rows).to_have_count(2)
    panel.get_by_role("navigation", name="Folder").get_by_role("button", name="Library").click()
    panel.get_by_role("button", name="More for the folder Lamps").click()
    page.get_by_role("menuitem", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    panel.get_by_role("button", name="Deleted (3)").click()
    panel.get_by_role("button", name="Restore red.txt").click()
    gone = panel.get_by_role("list", name="Deleted items").get_by_role("listitem")
    expect(gone).to_have_count(2)
    panel.get_by_role("button", name="Remove all for good").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    expect(gone).to_have_count(0)
    # The message still shows its picture.
    page.reload()
    expect(page.locator("article.user img")).to_be_visible()
    assert page.locator("article.user img").evaluate("i => i.complete && i.naturalWidth > 0")


def test_deleting_a_folder_always_asks(lib, client):
    page = lib
    client.call("POST", "/api/library", {"name": "a.md", "folder": "old", "text": "x"})
    say(page, call("library__delete_folder", path="old"))
    ask = page.get_by_role("region", name="Allow delete_folder?")
    expect(ask).to_contain_text("with 1 item")
    expect(ask).not_to_contain_text("Always allow")
    page.screenshot(path=SHOTS / "library-ask.png")
    ask.get_by_role("button", name="Proceed").click()
    expect(ask).to_have_count(0)
    page.wait_for_timeout(200)
    assert client.call("GET", "/api/library")["items"] == []


def test_a_folder_becomes_a_knowledge_base(lib, client):
    page = lib
    client.call("PATCH", "/api/servers/knowledge", {"enabled": True})
    client.call("POST", "/api/library", {"name": "lamp.md", "folder": "house", "text": "# Lamps\nNever clean brass with vinegar.", "about": "All about lamps"})
    say(page, "hello")
    finished(page, "You said: hello")
    page.get_by_role("button", name="Library", exact=True).click()
    panel = page.get_by_role("complementary", name="Library")
    panel.get_by_role("button", name="house 1 item").click()
    base = panel.get_by_role("region", name="Knowledge Base")
    base.get_by_role("switch", name="Knowledge Base").click()
    base.get_by_label("What this Knowledge Base is about").fill("The house")
    page.keyboard.press("Enter")
    base.get_by_role("switch", name="Always show").click()
    expect(base.get_by_role("switch", name="Always show")).to_be_checked()
    page.screenshot(path=SHOTS / "knowledge.png")
    say(page, call("knowledge__search", query="brass"))
    finished(page, "Never clean brass")
    base.get_by_role("switch", name="Use it in this chat").click()
    expect(base.get_by_role("switch", name="Use it in this chat")).not_to_be_checked()
    assert client.call("GET", "/api/chats")[0]["overrides"] == {"knowledge_off": ["house"]}
    panel.get_by_role("navigation", name="Folder").get_by_role("button", name="Library").click()
    expect(panel.get_by_role("button", name="house 1 item · Knowledge Base")).to_be_visible()
