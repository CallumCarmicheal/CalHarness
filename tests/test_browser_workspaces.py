"""Workspaces in the page: the switcher, folders, moving chats, and looking at a change before it is made."""

from __future__ import annotations

from .test_browser import SHOTS, browser, expect, finished, last, page, say  # noqa: F401
from .test_asking import call
from .test_workspaces import every, make


def test_workspaces(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    page.goto(client.base)
    say(page, "about the garden")
    finished(page, "about the garden")
    side = page.get_by_role("navigation", name="Chats")
    side.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="New folder for chats").click()
    page.get_by_role("textbox", name="Name").fill("Ideas")
    page.get_by_role("button", name="Create").click()
    folder = side.get_by_role("button", name="Ideas", exact=True)
    expect(folder).to_be_visible()
    # Dragged into it.
    side.get_by_role("button", name="about the garden", exact=True).drag_to(folder)
    expect(page.locator(".topbar .from-chat")).to_have_text("Ideas")
    folder.click()
    expect(side.get_by_role("button", name="about the garden", exact=True)).to_have_count(0)
    folder.click()
    # A new chat goes where it was started.
    folder.hover()
    side.get_by_role("button", name="New chat in Ideas").click()
    say(page, "second thought")
    finished(page, "second thought")
    folder_id = every(client)["My chats"]["folders"][0]["id"]
    assert [c["folder_id"] for c in client.call("GET", "/api/chats")] == [folder_id] * 2
    page.screenshot(path=SHOTS / "workspace-folders.png")
    # Another workspace has none of these.
    side.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="New workspace").click()
    page.get_by_role("textbox", name="Name").fill("Work")
    page.get_by_role("button", name="Create").click()
    expect(page.get_by_role("dialog", name="Workspace")).to_be_visible()
    page.get_by_role("button", name="Close", exact=True).click()
    expect(side.locator(".workspace-button")).to_contain_text("Work")
    expect(side.locator("li")).to_have_count(0)
    # The first page offers only the chats of this workspace.
    expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    expect(page.locator(".welcome .recent")).to_have_count(0)
    # Moved by the menu.
    side.locator(".workspace-button").click()
    page.get_by_role("menuitemradio", name="My chats").click()
    side.get_by_role("button", name="second thought", exact=True).click(button="right")
    page.get_by_role("menuitem", name="Move to…").click()
    page.get_by_role("dialog").get_by_role("button", name="Work").click()
    expect(side.get_by_role("button", name="second thought", exact=True)).to_have_count(0)
    page.reload()
    expect(side.locator(".workspace-button")).to_contain_text("My chats")


def test_a_folder_to_work_in(page, client, tmp_path):
    root = tmp_path / "Garden"
    root.mkdir()
    (root / "plan.txt").write_bytes(b"Roses\nTulips\nLilies\n")
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/servers/files", {"enabled": True})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    page.goto(client.base)
    side = page.get_by_role("navigation", name="Chats")
    side.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="Folders and settings").click()
    box = page.get_by_role("dialog", name="Workspace")
    box.get_by_label("Add a folder").fill(str(tmp_path / "nope"))
    box.get_by_role("button", name="Add", exact=True).click()
    expect(box.get_by_role("alert")).to_contain_text("There is no folder")
    box.get_by_label("Add a folder").fill(str(root))
    box.get_by_role("button", name="Add", exact=True).click()
    expect(box.locator(".mounts li")).to_have_count(1)
    box.get_by_role("radio", name="Also run commands").click()
    expect(box.get_by_text("You are asked about every command")).to_be_visible()
    page.screenshot(path=SHOTS / "workspace-settings.png")
    # The way out stays in sight in a low window.
    page.set_viewport_size({"width": 1500, "height": 420})
    box.get_by_role("heading", name="System prompt").scroll_into_view_if_needed()
    expect(box.get_by_role("button", name="Close", exact=True)).to_be_in_viewport(ratio=1)
    page.set_viewport_size({"width": 1500, "height": 950})
    box.get_by_role("button", name="Close", exact=True).click()
    side.get_by_role("button", name="Garden", exact=True).hover()
    side.get_by_role("button", name="New chat in Garden").click()
    say(page, call("files__edit", path="Garden/plan.txt", find="Tulips", replace="Daisies"))
    ask = page.locator(".tool-ask")
    expect(ask.locator(".diff .added")).to_have_text("+Daisies")
    expect(ask.locator(".diff .gone")).to_have_text("-Tulips")
    page.screenshot(path=SHOTS / "workspace-change.png")
    ask.get_by_role("button", name="Proceed").click()
    expect(ask).to_have_count(0)
    assert (root / "plan.txt").read_bytes() == b"Roses\nDaisies\nLilies\n"
    expect(page.get_by_role("button", name="Stop")).to_have_count(0)
    done = last(page).get_by_role("region", name="Tool call: edit")
    expect(done.locator(".brief")).to_have_text("Garden/plan.txt")
    expect(done.locator(".line-counts")).to_have_text("+1 −1")
    say(page, call("files__run", command="echo grown"))
    expect(page.locator(".ask-command")).to_have_text("echo grown")
    expect(page.locator(".tool-ask .ask-always")).to_have_count(0)
    page.screenshot(path=SHOTS / "workspace-command.png")
    page.get_by_role("button", name="Deny", exact=False).first.click()
