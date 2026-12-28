"""Undoing changes of files in the page, what a project says, and where a chat is."""

from __future__ import annotations

import pytest

from .test_asking import call
from .test_browser import SHOTS, browser, expect, finished, last, page, say  # noqa: F401
from .test_workspaces import make


@pytest.fixture
def garden(client, tmp_path):
    root = tmp_path / "Garden"
    root.mkdir()
    (root / "plan.txt").write_text("roses\nbeans\n")
    (root / "AGENTS.md").write_text("Speak of plants.")
    client.call("PATCH", "/api/servers/files", {"enabled": True})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good", "ui_mode": "off", "undo_files": True})
    for tool in ("edit", "write", "patch"):
        client.call("PUT", "/api/permissions", {"server": "files", "tool": tool, "policy": "allow"})
    client.mount = make(client, "workspaces/default/mounts", {"path": str(root), "access": "rw"})
    return root


def test_undo_in_the_page(page, client, garden):
    page.set_viewport_size({"width": 1400, "height": 900})
    chat = client.new_chat(mount_id=client.mount)
    client.send(
        chat,
        call("files__read", path="plan.txt")
        + " >> "
        + call("files__edit", path="plan.txt", find="beans", replace="peas").removeprefix("call "),
    )
    client.send(chat, call("files__edit", path="plan.txt", find="roses", replace="tulips"))
    page.goto(f"{client.base}/#/chat/{chat}")
    lines = page.get_by_role("group", name="Changed files")
    expect(lines).to_have_count(2)
    # The first alone cannot go back, because the second came after it.
    lines.first.get_by_role("button", name="Undo…").click()
    box = page.get_by_role("dialog", name="Undo changes to files?")
    expect(box).to_contain_text("changed again since")
    expect(box.get_by_role("button", name="Undo", exact=True)).to_be_disabled()
    box.get_by_role("switch", name="Also those of the replies below").click()
    expect(box).to_contain_text("is changed back")
    page.screenshot(path=SHOTS / "undo-dialog.png")
    box.get_by_role("button", name="Undo", exact=True).click()
    expect(box).to_have_count(0)
    assert (garden / "plan.txt").read_text() == "roses\nbeans\n"
    expect(lines.first).to_contain_text("1 file put back")
    lines.last.get_by_role("button", name="Do again…").click()
    expect(page.get_by_role("dialog")).to_contain_text("changed again since")
    page.keyboard.press("Escape")
    # What the project says, in the settings of the chat.
    (garden / "AGENTS.md").write_text("Speak of stones.")
    page.get_by_role("button", name="Chat settings").click()
    note = page.get_by_text("This chat follows")
    note.scroll_into_view_if_needed()
    expect(note).to_contain_text("Garden/AGENTS.md. It has changed since.")
    note.get_by_role("button", name="Read it again").click()
    expect(note).not_to_contain_text("changed since")
    page.screenshot(path=SHOTS / "project-notes.png")


def test_the_card_says_where(page, client, garden):
    page.set_viewport_size({"width": 1400, "height": 900})
    folder = make(client, "workspaces/default/folders", {"name": "Beds", "mount_id": client.mount})
    inside, outside = client.new_chat(folder_id=folder), client.new_chat()
    client.send(inside, "about beds")
    client.send(outside, "about nothing")
    page.goto(client.base)
    page.get_by_role("radio", name="Recent").click()
    side = page.get_by_role("navigation", name="Chats")
    side.get_by_role("button", name="about beds", exact=True).hover()
    card = page.get_by_role("tooltip")
    expect(card).to_contain_text("Garden")
    expect(card).to_contain_text("Beds")
    expect(card.locator(".where code")).to_have_text(
        str(garden).replace("\\", "/") if "/" in card.locator(".where code").inner_text() else str(garden)
    )
    page.screenshot(path=SHOTS / "chat-card-place.png")
    side.get_by_role("button", name="about nothing", exact=True).hover()
    expect(card).to_contain_text("In no mount or folder")


def test_everything_can_be_dragged(page, client, garden):
    page.set_viewport_size({"width": 1400, "height": 950})
    beds, sheds = (make(client, "workspaces/default/folders", {"name": n}) for n in ("Beds", "Sheds"))
    chat, inner = client.new_chat(), client.new_chat(folder_id=beds)
    client.send(chat, "about weeds")
    client.send(inner, "about beds")
    page.goto(client.base)
    side = page.get_by_role("navigation", name="Chats")
    button = lambda name: side.get_by_role("button", name=name, exact=True)  # noqa: E731
    place = lambda: {
        f["name"]: (f["mount_id"], f["parent_id"])
        for f in client.call("GET", "/api/workspaces")["workspaces"][0]["folders"]
    }  # noqa: E731
    expect(side.get_by_text("Nothing here yet")).to_be_visible()
    # A folder into another, and not into itself or what is in it.
    button("Beds").drag_to(button("Sheds"))
    expect(side.locator(".place").nth(1)).to_have_css("margin-left", "14px")
    assert place() == {"Beds": (None, sheds), "Sheds": (None, None)}
    button("Sheds").drag_to(button("Beds"))
    # Both into the mount, with the chat in them.
    button("Sheds").drag_to(button("Garden"))
    expect(page.get_by_text("Moved to Garden. What it may do there: Read, Write")).to_be_visible()
    assert place() == {"Beds": (client.mount, sheds), "Sheds": (client.mount, None)}
    assert client.state(inner)["chat"]["access"] == {client.mount: "rw"}
    # A chat into the mount, and out again.
    button("about weeds").drag_to(button("Garden"))
    expect(button("Today")).to_have_count(0)
    assert client.state(chat)["chat"]["mount_id"] == client.mount
    page.screenshot(path=SHOTS / "sidebar-sections.png")
    button("about weeds").drag_to(button("Folders"))
    expect(button("Today")).to_be_visible()
    assert client.state(chat)["chat"]["mount_id"] is None and client.state(chat)["chat"]["access"] == {}
    # All parts fold, and stay so.
    for name in ("Garden", "Today"):
        button(name).click()
    expect(button("Sheds")).to_have_count(0)
    page.reload()
    expect(button("Garden")).to_have_attribute("aria-expanded", "false")
    expect(button("about weeds")).to_have_count(0)
    page.screenshot(path=SHOTS / "sidebar-folded.png")
    # Adding from the plus of a part.
    side.get_by_role("button", name="Add to Garden").click()
    page.get_by_role("menuitem", name="New folder").click()
    page.get_by_role("textbox", name="Name").fill("Paths")
    page.get_by_role("button", name="Create").click()
    button("Garden").click()
    expect(button("Paths")).to_be_visible()
    assert place()["Paths"] == (client.mount, None)


def test_a_folder_goes_with_its_chats(page, client):
    page.set_viewport_size({"width": 1400, "height": 900})
    folder = make(client, "workspaces/default/folders", {"name": "Old"})
    deep = make(client, "workspaces/default/folders", {"name": "Older", "parent_id": folder})
    chats = [client.new_chat(folder_id=folder), client.new_chat(folder_id=deep)]
    for c in chats:
        client.send(c, "about dust")
    page.goto(client.base)
    side = page.get_by_role("navigation", name="Chats")
    side.get_by_role("button", name="Old", exact=True).click(button="right")
    page.get_by_role("menuitem", name="Remove the folder").click()
    box = page.get_by_role("dialog", name="Remove Old?")
    tick = box.get_by_role("checkbox", name="Also delete the 2 chats in it")
    expect(tick).not_to_be_checked()
    tick.check()
    page.screenshot(path=SHOTS / "remove-folder.png")
    box.get_by_role("button", name="Remove").click()
    expect(side.get_by_role("button", name="Older")).to_have_count(0)
    assert client.call("GET", "/api/chats") == []
