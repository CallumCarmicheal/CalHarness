"""The Library in a real browser."""

from __future__ import annotations

import re

import pytest

from .fake_mcp import png
from .test_asking import call
from .test_browser import SHOTS, browser, expect, finished, last, page, say
from .test_browser_look import view


@pytest.fixture
def lib(client, page):
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    page.set_viewport_size({"width": 1700, "height": 950})
    return page


def test_what_the_model_writes_can_be_read_and_changed(lib, client):
    page = lib
    say(
        page,
        f"{call('library__write_item', path='stories/harbour.md', text='# The harbour' + chr(10) * 2 + 'The lamp was red.', about='A short story')} >> library__edit_item "
        '{"item": "stories/harbour.md", "find": "red", "replace": "blue"}',
    )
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


def test_sizes_are_grey_until_the_limits_of_the_user(lib, client):
    page = lib
    for name in ("Notes/a.md", "Notes/b.md", "Plans/c.md"):
        client.call(
            "POST", "/api/library", {"name": name, "text": "The lamp was red. " * (900 if name[0] == "N" else 9)}
        )
    panel = view(page, "Library")
    row = panel.get_by_role("button", name=re.compile("^Notes 2 items"))
    expect(row).to_contain_text(re.compile(r"2 items · \d+ (B|KB) · ~8.8K tokens"))
    expect(panel.locator(".band-yellow, .band-red")).to_have_count(0)
    page.screenshot(path=SHOTS / "library-sizes.png")
    client.call("PATCH", "/api/settings", {"library_token_yellow": 1000, "library_token_red": 5000})
    page.reload()
    expect(row.locator(".band-red")).to_have_text("~8.8K tokens")
    row.click()
    expect(panel.locator(".band-yellow")).to_have_count(2)
    page.screenshot(path=SHOTS / "library-bands.png")
    client.call("PATCH", "/api/settings", {"library_token_colours": False})
    page.reload()
    expect(panel.get_by_text("tokens").first).to_be_visible()
    expect(panel.locator(".band-yellow, .band-red")).to_have_count(0)
    page.emulate_media(color_scheme="dark")
    page.get_by_role("button", name="Settings", exact=True).first.click()
    switch = page.get_by_role("switch", name="Colour large numbers of tokens in the Library")
    switch.scroll_into_view_if_needed()
    switch.click()
    expect(page.get_by_label("Red from this many tokens")).to_be_visible()
    page.screenshot(path=SHOTS / "library-limits.png")


def test_adding_finding_attaching_and_deleting(lib, client):
    page = lib
    page.get_by_role("button", name="Library", exact=True).click()
    panel = page.get_by_role("complementary", name="Library")
    expect(panel).to_contain_text("Drop files here")
    panel.get_by_role("button", name="Folder", exact=True).click()
    panel.get_by_label("Name of the folder").fill("Lamps")
    page.keyboard.press("Enter")
    panel.get_by_role("button", name="Lamps Empty").click()
    panel.get_by_label("Files for the Library").set_input_files(
        [
            {"name": "red.txt", "mimeType": "text/plain", "buffer": b"first line\nthe marmalade lamp\nlast"},
            {"name": "dot.png", "mimeType": "image/png", "buffer": png()},
            {"name": "x.py", "mimeType": "text/plain", "buffer": b"def lamp():\n    return 1\n"},
        ]
    )
    rows = panel.get_by_role("list", name="Library").get_by_role("listitem")
    expect(rows).to_have_count(3)
    page.screenshot(path=SHOTS / "library.png")
    panel.get_by_role("button", name="Open the search").click()
    expect(panel.get_by_label("Search the Library")).to_be_focused()
    page.wait_for_timeout(350)
    assert panel.get_by_label("Search the Library").bounding_box()["width"] > 180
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
    panel.get_by_label("Search the Library").press("Escape")
    expect(panel.get_by_label("Search the Library")).to_have_count(0)
    panel.get_by_role("button", name=re.compile("^x.py")).click()
    expect(panel.locator(".code-block")).to_contain_text("def lamp")
    panel.get_by_role("button", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(rows).to_have_count(2)
    panel.get_by_role("navigation", name="Folder").get_by_role("button", name="Library").click()
    panel.get_by_role("button", name="More for the folder Lamps").click()
    page.get_by_role("menuitem", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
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
    client.call(
        "POST",
        "/api/library",
        {
            "name": "lamp.md",
            "folder": "house",
            "text": "# Lamps\nNever clean brass with vinegar.",
            "about": "All about lamps",
        },
    )
    say(page, "hello")
    finished(page, "You said: hello")
    page.get_by_role("button", name="Library", exact=True).click()
    panel = page.get_by_role("complementary", name="Library")
    panel.get_by_role("button", name="house 1 item").click()
    base = panel.get_by_role("region", name="Knowledge Base")
    base.get_by_role("switch", name="Knowledge Base").click()
    base.get_by_label("What this Knowledge Base is about").fill("The house")
    page.keyboard.press("Tab")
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


def test_sorted_by_date(lib, client):
    page = lib
    # In the order of the names it would be a, b, c.
    for name, folder in (("b.md", ""), ("old.md", "attic"), ("c.md", ""), ("new.md", "zoo"), ("a.md", "")):
        client.call("POST", "/api/library", {"name": name, "folder": folder, "text": "Hello."})
        page.wait_for_timeout(5)
    client.call("POST", "/api/library/folders", {"path": "empty"})
    page.get_by_role("button", name="Library", exact=True).click()
    panel = page.get_by_role("complementary", name="Library")
    files, folders = panel.locator(".library-list li:not(.folder) b"), panel.locator(".library-list li.folder b")
    expect(files).to_have_text(["a.md", "b.md", "c.md"])

    panel.get_by_role("button", name="Sort: My order").click()
    page.screenshot(path=SHOTS / "library-sort.png")
    page.get_by_role("menuitemradio", name="Newest first").click()
    expect(files).to_have_text(["a.md", "c.md", "b.md"])
    expect(folders).to_have_text(["All workspaces", "zoo", "attic", "empty"])
    # An own order has no place here, but a file can still go into a folder.
    panel.get_by_role("button", name="More for c.md").click()
    expect(page.get_by_role("menuitem", name="Move up")).to_have_count(0)
    page.keyboard.press("Escape")
    page.screenshot(path=SHOTS / "library-newest.png")
    rows = panel.locator(".library-list li:not(.folder)")
    rows.nth(2).drag_to(rows.nth(0), target_position={"x": 60, "y": 4})
    expect(files).to_have_text(["a.md", "c.md", "b.md"])

    panel.get_by_role("button", name="Sort: Newest first").click()
    page.get_by_role("menuitemradio", name="Oldest first").click()
    expect(files).to_have_text(["b.md", "c.md", "a.md"])
    expect(folders).to_have_text(["All workspaces", "attic", "zoo", "empty"])
    # It is kept in this browser.
    page.reload()
    expect(files).to_have_text(["b.md", "c.md", "a.md"])
    page.set_viewport_size({"width": 390, "height": 800})
    page.emulate_media(color_scheme="dark")
    view(page, "Library")
    expect(panel.get_by_role("button", name="Sort: Oldest first")).to_be_in_viewport(ratio=1)
    expect(panel.get_by_role("button", name="Clean up")).to_be_in_viewport(ratio=1)
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "library-sort-phone.png")


def test_order_summaries_and_the_text_of_a_knowledge_base(lib, client):
    page = lib
    for name in ("a.md", "b.md", "c.md"):
        client.call(
            "POST",
            "/api/library",
            {"name": name, "folder": "sea", "text": f"{name} " + "The lamp was red again. " * 20},
        )
    client.call("POST", "/api/library", {"name": "loose.md", "text": "Hello."})
    page.get_by_role("button", name="Library", exact=True).click()
    panel = page.get_by_role("complementary", name="Library")
    # Asked for by hand, it does not wait for a quiet time.
    panel.get_by_role("button", name=re.compile("^sea 3 items")).click()
    names = panel.locator(".library-list b")
    expect(names).to_have_text(["a.md", "b.md", "c.md"])
    expect(panel).to_contain_text("3 files without a summary")
    panel.get_by_role("button", name="More for a.md").click()
    page.get_by_role("menuitem", name="Write a summary").click()
    row = panel.locator(".library-list li").first
    expect(row).to_contain_text("A keeper's log of the red lamp", timeout=20_000)
    expect(row.locator(".library-tags i")).to_have_text(["lamp", "harbour", "log"])
    # Dragging a row above another, the menu, and back to the names.
    rows = panel.locator(".library-list li")
    rows.nth(2).drag_to(rows.nth(0), target_position={"x": 60, "y": 4})
    expect(names).to_have_text(["c.md", "a.md", "b.md"])
    panel.get_by_role("button", name="More for c.md").click()
    page.get_by_role("menuitem", name="Move down").click()
    expect(names).to_have_text(["a.md", "c.md", "b.md"])
    panel.get_by_role("button", name="Sort by name").click()
    expect(names).to_have_text(["a.md", "b.md", "c.md"])
    # What the folder is about.
    panel.get_by_role("switch", name="Knowledge Base").click()
    about = panel.get_by_label("What this Knowledge Base is about")
    about.fill("Mine")
    about.press("Tab")
    panel.get_by_role("button", name="Write this for me").click()
    expect(about).to_have_value("The harbour and its lamp: logs and notes. Knows the summaries.")
    page.screenshot(path=SHOTS / "library-knowledge.png")
    panel.get_by_role("button", name="Put the old text back").click()
    expect(about).to_have_value("Mine")
    panel.get_by_role("button", name=re.compile("^a.md")).click()
    expect(panel.get_by_role("region", name="Summary")).to_contain_text("A keeper's log")
    page.screenshot(path=SHOTS / "library-summary.png")
    # Onto a folder.
    panel.get_by_role("button", name="Library", exact=True).click()
    panel.locator(".library-trail").get_by_role("button", name="Library").click()
    panel.locator("li", has_text="loose.md").drag_to(panel.locator("li.folder").last)
    expect(panel.locator("li.folder").last).to_contain_text("4 items")


def test_a_chat_is_forked_from_the_list(lib, client):
    page = lib
    chat = client.new_chat()
    client.send(chat, "hello there")
    client.call("PATCH", f"/api/chats/{chat}", {"title": "The first"})
    page.reload()
    page.locator(".chat-link", has_text="The first").click(button="right")
    page.screenshot(path=SHOTS / "chat-menu.png")
    page.get_by_role("menuitem", name="Fork").click()
    expect(page.locator(".chat-link[aria-current=page]")).to_contain_text("The first (branch)")
    expect(page.locator(".message.user")).to_contain_text("hello there")
    assert len(client.call("GET", "/api/chats")) == 2


def test_links_to_a_heading(page, client):
    filler = "\n\n".join(["Some words about it."] * 60)
    text = f"# Guide\n\n1. [Genre](#02--genre-and-identity)\n2. [Top](#guide)\n\n## 01 — Start\n\n{filler}\n\n## 02 — Genre and identity\n\nBack to the [top](#guide).\n\n{filler}"
    client.call("POST", "/api/library", {"name": "guide.md", "text": text})
    view(page, "Library").get_by_role("button", name="guide.md").first.click()
    heading = page.locator(".library-text").get_by_role("heading", name="02 — Genre and identity")
    expect(heading).not_to_be_in_viewport()
    page.locator(".library-text").get_by_role("link", name="Genre").click()
    expect(heading).to_be_in_viewport()
    assert heading.bounding_box()["y"] < 300  # At the top, not just somewhere on screen.
    page.locator(".library-text").get_by_role("link", name="top", exact=True).click()
    expect(page.locator(".library-text").get_by_role("heading", name="Guide")).to_be_in_viewport()
    # The same in a reply. The chat stays open, and no other page opens.
    say(page, "hello")
    finished(page, "You said")
    client.call("PATCH", f"/api/messages/{last(page).get_attribute('data-message-id')}", {"texts": {"0": text}})
    where = page.url
    last(page).get_by_role("link", name="Genre").click()
    expect(last(page).get_by_role("heading", name="02 — Genre and identity")).to_be_in_viewport()
    assert page.url == where and len(page.context.pages) == 1


def test_the_header_stays_and_the_list_can_be_asked_for_again(lib, client):
    page = lib
    for n in range(30):
        client.call("POST", "/api/library", {"name": f"note {n:02}.md", "text": "x"})
    page.get_by_role("button", name="Library", exact=True).click()
    panel = page.get_by_role("complementary", name="Library")
    rows = panel.get_by_role("list", name="Library").get_by_role("listitem")
    expect(rows).to_have_count(31)  # With "All workspaces".
    rows.last.scroll_into_view_if_needed()
    expect(panel.get_by_role("button", name="Open the search")).to_be_in_viewport()
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "library-scrolled.png")
    with page.expect_response(lambda r: "/api/library?" in r.url) as answer:
        panel.get_by_role("button", name="Refresh the list").click()
    assert answer.value.ok
    expect(panel.get_by_role("button", name="Refresh the list")).to_be_enabled()
    panel.get_by_role("button", name="Open the search").click()
    page.keyboard.type("note 07")
    expect(panel.get_by_role("list", name="Found in the Library").get_by_role("listitem")).to_have_count(1)
    page.wait_for_timeout(350)
    page.screenshot(path=SHOTS / "library-searching.png")
    box, turn = (
        panel.get_by_label("Search the Library").bounding_box(),
        panel.get_by_role("button", name="Refresh the list").bounding_box(),
    )
    assert (
        box["x"] + box["width"] <= turn["x"]
        and turn["x"] + turn["width"] < panel.bounding_box()["x"] + panel.bounding_box()["width"]
    )
    assert panel.locator(".library-top").evaluate("e => getComputedStyle(e).backgroundColor") == panel.evaluate(
        "e => getComputedStyle(e).backgroundColor"
    )


def test_what_a_file_takes_of_the_context(lib, client):
    page = lib
    for name, size in (("long/big.md", 14_800), ("long/small.md", 370)):
        client.call("POST", "/api/library", {"name": name, "text": "x" * size})
    say(page, "Hello")  # Now the model in use is known, with a context of 8,192 tokens.
    view(page, "Library")
    panel = page.get_by_role("complementary", name="Library")
    folder = panel.get_by_role("button", name=re.compile("^long"))
    expect(folder).to_contain_text(re.compile(r"2 items · \d+ B · ~4.1K tokens"))
    folder.click()
    expect(panel.get_by_role("button", name=re.compile("^small"))).to_contain_text("~100 tokens")
    big = panel.get_by_role("button", name=re.compile("^big"))
    expect(big).to_contain_text("~4K tokens")
    page.screenshot(path=SHOTS / "library-tokens.png")
    big.click()
    expect(panel.locator(".library-facts")).to_contain_text(
        re.compile(r"14,800 characters · ~4K tokens, 49% of the context")
    )
