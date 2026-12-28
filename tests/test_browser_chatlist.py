"""The list of chats: dragging stays within a mount, unmounting, and the list by last use."""

from __future__ import annotations

import os
import sqlite3
import time

from .test_asking import call
from .test_browser import SHOTS, browser, expect, page, say  # noqa: F401
from .test_workfiles import project  # noqa: F401
from .test_workspaces import make


def title(client, name, **place):
    chat = client.new_chat(**place)
    client.call("PATCH", f"/api/chats/{chat}", {"title": name})
    return chat


def test_dragging_and_unmounting(page, client, project):  # noqa: F811
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    inside = title(client, "Seeds", mount_id=client.mount)
    loose = title(client, "Loose one")
    sub = make(client, "workspaces/default/folders", {"name": "Beds", "mount_id": client.mount})
    make(client, "workspaces/default/folders", {"name": "Ideas"})
    page.goto(client.base)
    side = page.get_by_role("navigation", name="Chats")
    link = lambda name: side.get_by_role("button", name=name, exact=True)  # noqa: E731
    place = lambda chat: {k: client.state(chat)["chat"][k] for k in ("mount_id", "folder_id")}  # noqa: E731
    link("Seeds").drag_to(link("Beds"))
    expect(side.locator("li.place").filter(has_text="Beds")).to_contain_text("1")
    assert place(inside) == {"mount_id": client.mount, "folder_id": sub}
    # Back out by dropping it on a chat that lies in the mount itself, and not out of the mount.
    client.call("PATCH", f"/api/chats/{client.chat}", {"title": "Neighbour"})
    page.reload()
    link("Seeds").drag_to(link("Neighbour"))
    page.wait_for_function(
        "id => fetch(`/api/chats/${id}`).then(r => r.json()).then(s => s.chat.folder_id === null)", arg=inside
    )
    # Anywhere else too: out of the mount, and into it.
    where = "([id, mount, folder]) => fetch(`/api/chats/${id}`).then(r => r.json()).then(s => s.chat.mount_id === mount && !!s.chat.folder_id === folder)"
    link("Seeds").drag_to(link("Loose one"))
    page.wait_for_function(where, arg=[inside, None, False])
    link("Loose one").drag_to(link("Beds"))
    page.wait_for_function(where, arg=[loose, client.mount, True])
    link("Seeds").drag_to(link("Neighbour"))
    page.wait_for_function(where, arg=[inside, client.mount, False])
    link("Loose one").drag_to(link("Ideas"))
    page.wait_for_function(where, arg=[loose, None, True])
    # The menu takes it out of the mount, and with it goes what it could do there.
    link("Loose one").click(button="right")
    expect(page.get_by_role("menuitem", name="Unmount")).to_have_count(0)
    page.keyboard.press("Escape")
    link("Seeds").click(button="right")
    page.get_by_role("menuitem", name="Unmount").click()
    page.wait_for_function(
        "id => fetch(`/api/chats/${id}`).then(r => r.json()).then(s => s.chat.mount_id === null)", arg=inside
    )
    assert client.state(inside)["chat"]["access"] == {}
    link("Seeds").click()
    expect(page.get_by_role("button", name="Access to mounts: Asks for access")).to_be_visible()
    say(page, call("files__read", path=str(project / "notes.txt")))
    ask = page.locator(".tool-ask")
    expect(ask).to_contain_text("This chat may not read in Project yet.")
    page.screenshot(path=SHOTS / "folder-request.png")
    ask.get_by_label("Let this chat read in Project").check()
    ask.get_by_role("button", name="Proceed").click()
    expect(page.get_by_role("button", name="Access to mounts: Read", exact=True)).to_be_visible()
    other = project.parent / "Elsewhere"
    other.mkdir()
    client.call("PATCH", f"/api/chats/{inside}", {"access": {str(other): "rw"}})
    page.get_by_role("button", name="Access to mounts: Mixed access").click()
    page.screenshot(path=SHOTS / "opened-folders.png")
    page.locator("button[aria-label^=Close][aria-label*=Elsewhere]").click()
    expect(page.get_by_role("button", name="Access to mounts: Read", exact=True)).to_be_visible()


def test_the_list_by_last_use(page, client, project, tmp_path):  # noqa: F811
    days = {"Now": 0, "Old": 400, "Very old": 800}
    chats = {name: title(client, name, **({"mount_id": client.mount} if name == "Old" else {})) for name in days}
    client.call("DELETE", f"/api/chats/{client.chat}")
    with sqlite3.connect(tmp_path / "chat.db") as c:
        for name, ago in days.items():
            c.execute(
                "UPDATE chats SET updated_at = ? WHERE id = ?", (int((time.time() - ago * 86400) * 1000), chats[name])
            )
    page.goto(client.base)
    side = page.get_by_role("navigation", name="Chats")
    expect(side.get_by_role("radio", name="Folders")).to_be_checked()
    side.get_by_role("radio", name="Recent").click()
    recent = side.get_by_role("list", name="Recent chats")
    expect(recent.locator(".group-name")).to_have_text(["Today", "Earlier"])
    expect(recent.locator(".chat-link")).to_have_text(["Now", "Old", "Very old"])
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "recent.png")
    page.reload()
    expect(side.get_by_role("radio", name="Recent")).to_be_checked()
    side.get_by_role("radio", name="Recent").press("ArrowLeft")
    expect(side.get_by_role("button", name="Project", exact=True)).to_be_visible()
    assert os.path.isdir(project)
