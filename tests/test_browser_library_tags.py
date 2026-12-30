"""Naming something of the Library in a message: by dragging, with the # list, and as a chip that keeps up with a new name."""

from __future__ import annotations

import base64

from .fake_mcp import png
from .test_browser import SHOTS, browser, expect, page


def test_naming_files(page, client):
    page.set_viewport_size({"width": 1600, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    plan = client.call("POST", "/api/library", {"name": "Plan for May.md", "text": "The meeting is in May."})["id"]
    client.call("POST", "/api/library", {"name": "style.md", "folder": "guides", "text": "# Style\nBe brief."})
    client.call(
        "POST", "/api/library", {"name": "sea.png", "data": base64.b64encode(png((60, 40, 90), (60, 40))).decode()}
    )
    client.call("PUT", "/api/library/knowledge?workspace=default", {"path": "guides", "about": "How we write"})
    page.reload()
    box = page.locator("#composer")
    page.get_by_role("button", name="Library", exact=True).first.click()
    rows = page.get_by_role("list", name="Library")
    # Dragged from the list, a file and a Knowledge Base are named where the cursor is.
    box.fill("Compare")
    rows.get_by_role("listitem").filter(has_text="Plan for May.md").drag_to(box)
    expect(box).to_have_value("Compare #lib:Plan for May.md ")
    rows.get_by_role("listitem").filter(has_text="guides").drag_to(box)
    expect(box).to_have_value("Compare #lib:Plan for May.md #kb:guides ")
    expect(page.locator(".composer-tags mark")).to_have_count(2)
    page.keyboard.press("Control+z")
    expect(box).to_have_value("Compare #lib:Plan for May.md ")
    page.keyboard.press("Control+y")
    # A # alone says what each prefix names, and choosing one lists what it has.
    page.keyboard.type("and #")
    line = page.get_by_role("listbox", name="What a # can name")
    expect(line.get_by_role("option")).to_have_text(
        ["#lib: files of the Library", "#kb: Knowledge Bases and what is in them"]
    )
    for name, width in (("wide", 1600), ("phone", 390)):
        for scheme in ("light", "dark"):
            page.set_viewport_size({"width": width, "height": 950 if width > 1000 else 800})
            page.emulate_media(color_scheme=scheme)
            page.screenshot(path=SHOTS / f"tags-prefixes-{name}-{scheme}.png")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1600, "height": 950})
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(box).to_have_value("Compare #lib:Plan for May.md #kb:guides and #kb:")
    expect(page.get_by_role("listbox", name="What can be named").get_by_role("option")).to_have_count(2)
    for _ in "#kb:":
        page.keyboard.press("Backspace")
    # The # list has them too.
    page.keyboard.type("#lib:se")
    expect(page.get_by_role("listbox", name="What can be named").get_by_role("option")).to_have_count(1)
    page.screenshot(path=SHOTS / "tags-list.png")
    page.keyboard.press("Enter")
    expect(box).to_have_value("Compare #lib:Plan for May.md #kb:guides and #lib:sea.png ")
    # A name goes as a whole, and a draft keeps the ids.
    page.keyboard.press("Backspace")
    page.keyboard.press("Backspace")
    expect(box).to_have_value("Compare #lib:Plan for May.md #kb:guides and ")
    assert f"#lib:{plan}" in page.evaluate("JSON.stringify(sessionStorage)")
    page.keyboard.type("#lib:sea.png")
    client.call("PATCH", f"/api/library/{plan}", {"path": "work/June.md"})
    page.reload()
    expect(box).to_have_value("Compare #lib:June.md #kb:guides and #lib:sea.png")
    page.screenshot(path=SHOTS / "tags-box.png")
    page.get_by_role("button", name="Send (Enter)").click()
    asked = page.locator("article.user")
    expect(asked.get_by_role("button", name="June.md, open in the Library")).to_be_visible()
    expect(asked.locator(".attachments")).to_have_count(0)
    chat = client.call("GET", "/api/chats")[0]
    client.wait(chat["id"])
    parts = client.state(chat["id"])["messages"][0]["parts"]
    assert f"#lib:{plan}" in parts[-1]["text"] and any(p.get("text") == "The meeting is in May." for p in parts)
    assert chat["title"].startswith("Compare #lib:June.md #kb:guides")
    page.screenshot(path=SHOTS / "tags-chat.png")
    # Editing shows names as well.
    asked.hover()
    asked.get_by_role("button", name="Edit").click()
    expect(page.get_by_role("textbox", name="Message text")).to_have_value(
        "Compare #lib:June.md #kb:guides and #lib:sea.png"
    )
    page.keyboard.press("Escape")
    # A press opens it: the Knowledge Base as a folder, the file as itself.
    asked.get_by_role("button", name="guides, open in the Library").click()
    expect(page.get_by_role("navigation", name="Folder")).to_contain_text("guides")
    asked.get_by_role("button", name="June.md, open in the Library").click()
    expect(page.get_by_role("textbox", name="Name, with its folders")).to_have_value("work/June.md")
    # Renamed, the chip has the new name. Deleted, it says so.
    page.get_by_role("textbox", name="Name, with its folders").fill("work/July.md")
    page.keyboard.press("Enter")
    expect(asked.get_by_role("button", name="July.md, open in the Library")).to_be_visible()
    page.get_by_role("button", name="Delete", exact=True).last.click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(asked.locator(".tag-chip.gone")).to_have_text("June.md")
