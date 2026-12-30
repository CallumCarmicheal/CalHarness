"""Workspaces in the page: the switcher, folders, moving chats, and looking at a change before it is made."""

from __future__ import annotations

import os

from .test_asking import call
from .test_browser import SHOTS, browser, expect, finished, last, page, say
from .test_workspaces import every, make


def test_workspaces(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    page.goto(client.base)
    say(page, "about the garden")
    finished(page, "about the garden")
    side = page.get_by_role("navigation", name="Chats")
    side.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="New folder").click()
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
    side.get_by_role("button", name="Add to Ideas").click()
    page.get_by_role("menuitem", name="New chat").click()
    say(page, "second thought")
    finished(page, "second thought")
    folder_id = every(client)["Home"]["folders"][0]["id"]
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
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "workspace-menu.png")
    expect(page.get_by_role("menuitemradio", name="Home")).to_contain_text("2 chats")
    page.keyboard.press("Escape")
    page.keyboard.press("Alt+1")
    expect(side.locator(".workspace-button")).to_contain_text("Home")
    side.get_by_role("button", name="second thought", exact=True).click(button="right")
    page.get_by_role("menuitem", name="Move to…").click()
    page.get_by_role("dialog").get_by_role("button", name="Work").click()
    expect(side.get_by_role("button", name="second thought", exact=True)).to_have_count(0)
    page.reload()
    expect(side.locator(".workspace-button")).to_contain_text("Home")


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
    page.get_by_role("menuitem", name="Mounts and settings").click()
    box = page.get_by_role("dialog", name="Workspace")
    box.get_by_role("button", name="Add a mount").click()
    find = page.get_by_role("dialog", name="Add a mount")
    find.get_by_label("Path", exact=True).fill(str(tmp_path / "nope"))
    find.get_by_role("button", name="Go", exact=True).click()
    expect(find.get_by_role("alert")).to_contain_text("There is no folder")
    find.get_by_label("Path", exact=True).fill(str(tmp_path))
    find.get_by_role("button", name="Go", exact=True).click()
    find.get_by_role("list", name="Folders").get_by_role("button", name="Garden").click()
    expect(find.get_by_label("Path", exact=True)).to_have_value(os.path.realpath(root))
    page.screenshot(path=SHOTS / "mount-browser.png")
    find.get_by_role("button", name="Up one folder").click()
    expect(find.get_by_role("list", name="Folders").get_by_role("button", name="Garden")).to_be_visible()
    find.get_by_role("list", name="Folders").get_by_role("button", name="Garden").click()
    find.get_by_role("button", name="Write").click()
    find.get_by_role("button", name="Mount Garden").click()
    expect(find).to_have_count(0)
    expect(box.locator(".mounts li")).to_have_count(1)
    box.get_by_role("button", name="Execute").click()
    expect(box.get_by_text("commands run without asking, except risky ones")).to_be_visible()
    page.screenshot(path=SHOTS / "workspace-settings.png")
    # The way out stays in sight in a low window.
    page.set_viewport_size({"width": 1500, "height": 420})
    box.get_by_role("heading", name="System prompt").scroll_into_view_if_needed()
    expect(box.get_by_role("button", name="Close", exact=True)).to_be_in_viewport(ratio=1)
    page.set_viewport_size({"width": 1500, "height": 950})
    box.get_by_role("button", name="Close", exact=True).click()
    side.get_by_role("button", name="Garden", exact=True).hover()
    expect(page.locator("#chat-card")).to_contain_text(os.path.realpath(root))
    expect(page.locator("#chat-card")).to_contain_text("0 chats")
    side.get_by_role("button", name="Add to Garden").click()
    page.get_by_role("menuitem", name="New chat").click()
    say(page, "what is in the garden?")
    finished(page, "what is in the garden?")
    client.send(page.url.rsplit("/", 1)[1], call("files__read", path="Garden/plan.txt"))
    for tool in ("edit", "run"):  # As someone who wants to be asked although the mount is open.
        client.call("PUT", "/api/permissions", {"server": "files", "tool": tool, "policy": "ask"})
    say(page, call("files__edit", path="Garden/plan.txt", find="Tulips", replace="Daisies"))
    ask = page.locator(".tool-ask")
    expect(ask.locator(".diff .added")).to_have_text("+Daisies")
    expect(ask.locator(".diff .gone")).to_have_text("-Tulips")
    page.screenshot(path=SHOTS / "workspace-change.png")
    ask.get_by_role("button", name="Proceed").click()
    expect(ask).to_have_count(0)
    expect(page.get_by_role("button", name="Stop")).to_have_count(0)
    assert (root / "plan.txt").read_bytes() == b"Roses\nDaisies\nLilies\n"
    done = last(page).get_by_role("region", name="Tool call: edit")
    expect(done.locator(".brief")).to_have_text("Garden/plan.txt")
    expect(done.locator(".line-counts")).to_have_text("+1 −1")
    say(page, call("files__run", command="echo grown"))
    expect(page.locator(".ask-command")).to_have_text("echo grown")
    expect(page.locator(".tool-ask .ask-always")).to_have_count(1)
    page.screenshot(path=SHOTS / "workspace-command.png")
    page.get_by_role("button", name="Deny", exact=False).first.click()
    expect(page.get_by_role("button", name="Stop")).to_have_count(0)
    # What this chat may do is changed below its message box, and stays with it.
    page.get_by_role("button", name="Access to mounts: Read, Write, Execute").click()
    may = page.get_by_role("group", name="Access to Garden")
    may.get_by_role("button", name="Execute").click()
    expect(page.get_by_role("button", name="Access to mounts: Read, Write", exact=True)).to_be_visible()
    may.get_by_role("button", name="Read").click()
    expect(page.get_by_role("button", name="Access to mounts: Write", exact=True)).to_be_visible()
    page.screenshot(path=SHOTS / "mount-access.png")
    page.keyboard.press("Escape")
    chat = client.call("GET", "/api/chats")[0]
    assert list(chat["access"].values()) == ["w"]
    # The menu of the mount.
    side.get_by_role("button", name="Garden", exact=True).click(button="right")
    expect(page.get_by_role("menuitem", name="Open in file explorer")).to_be_visible()
    page.screenshot(path=SHOTS / "mount-menu.png")
    page.get_by_role("menuitem", name="Rename").click()
    page.get_by_role("textbox", name="Name").fill("Yard")
    page.get_by_role("button", name="Rename", exact=True).click()
    expect(side.get_by_role("button", name="Yard", exact=True)).to_be_visible()
    # A new chat starts with what the mount says, unless something else is chosen first.
    side.get_by_role("button", name="New chat (Alt+N)").click()
    expect(page.get_by_role("button", name="Access to mounts: Asks for access")).to_be_visible()
    side.get_by_role("button", name="Add to Yard").click()
    page.get_by_role("menuitem", name="New chat").click()
    page.get_by_role("button", name="Access to mounts: Read, Write, Execute").click()
    page.get_by_role("group", name="Access to Yard").get_by_role("button", name="Execute").click()
    page.keyboard.press("Escape")
    say(page, "hello there")
    finished(page, "hello there")
    assert list(client.call("GET", "/api/chats")[0]["access"].values()) == ["rw"]


def test_a_wider_list_and_going_into_a_folder(page, client, tmp_path):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    (tmp_path / "code").mkdir()
    home = every(client)["Home"]["id"]
    client.call("POST", f"/api/workspaces/{home}/mounts", {"path": str(tmp_path / "code"), "name": "devel-mnt"})
    mount = every(client)["Home"]["mounts"][0]["id"]
    above = None
    for name in ("Primary Code", "Terminal App"):
        client.call("POST", f"/api/workspaces/{home}/folders", {"name": name, "mount_id": mount, "parent_id": above})
        above = next(f["id"] for f in every(client)["Home"]["folders"] if f["name"] == name)
    client.new_chat(title="Colours of the prompt", folder_id=above)
    client.new_chat(title="Somewhere else")
    page.goto(client.base)
    side = page.get_by_role("navigation", name="Chats")

    # It gets wider, never narrower than the setting, and stays so.
    wide = lambda: round(side.bounding_box()["width"])  # noqa: E731
    before, edge = wide(), side.get_by_role("separator", name="Width of the chat list")
    box = edge.bounding_box()
    page.mouse.move(box["x"] + 3, 500)
    page.mouse.down()
    page.mouse.move(box["x"] + 203, 500, steps=4)
    page.mouse.up()
    assert abs(wide() - before - 200) <= 5
    page.reload()
    expect(side.get_by_role("button", name="Somewhere else", exact=True)).to_be_visible()
    assert abs(wide() - before - 200) <= 5
    edge.press("ArrowLeft")
    assert abs(wide() - before - 180) <= 5
    page.screenshot(path=SHOTS / "sidebar-wide.png")
    edge.dblclick()
    assert wide() == before
    edge.press("ArrowLeft")
    assert wide() == before

    def into(name):
        side.get_by_role("button", name=name, exact=True).click(button="right")
        page.get_by_role("menuitem", name="Go into").click()

    into("Terminal App")
    where = side.get_by_role("group", name="Where you are")
    expect(where).to_have_text("Homedevel-mntPrimary CodeTerminal App")
    chat = side.get_by_role("button", name="Colours of the prompt", exact=True)
    expect(chat).to_be_visible()
    expect(side.get_by_role("button", name="Somewhere else", exact=True)).to_have_count(0)
    page.screenshot(path=SHOTS / "sidebar-into.png")
    # A new chat goes there, also after the page was loaded anew.
    page.reload()
    expect(chat).to_be_visible()
    say(page, "made in here")
    finished(page, "made in here")
    page.keyboard.press("Alt+n")
    say(page, "and one more")
    finished(page, "and one more")
    assert [c["folder_id"] for c in client.call("GET", "/api/chats")].count(above) == 3
    expect(where).to_be_visible()
    # One level up, and a chat from elsewhere leads out.
    side.get_by_role("button", name="Up to Primary Code").click()
    expect(where).to_have_text("Homedevel-mntPrimary Code")
    expect(side.get_by_role("button", name="Terminal App", exact=True)).to_be_visible()
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 844})
    if not where.is_visible():
        page.get_by_role("button", name="Show chats").first.click()
    expect(where).to_be_visible()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "sidebar-into-phone.png")
    page.set_viewport_size({"width": 1500, "height": 950})
    side.get_by_role("radio", name="Recent").click()
    side.get_by_role("button", name="Somewhere else", exact=True).click()
    side.get_by_role("radio", name="Folders").click()
    expect(where).to_have_count(0)
    into("devel-mnt")
    where.get_by_role("button", name="Home").click()
    expect(side.get_by_role("button", name="Somewhere else", exact=True)).to_be_visible()


def test_tools_of_one_chat(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    client.call("PATCH", "/api/servers/files", {"enabled": True})
    page.goto(client.base)
    say(page, "hello")
    finished(page, "hello")
    page.get_by_role("button", name="Tools of Files in mounts").click()
    choice = page.get_by_label("write in this chat")
    expect(choice.locator("option").first).to_have_text("General: Allowed")
    choice.select_option("ask")
    page.get_by_label("run in this chat").select_option("deny")
    expect(page.locator(".chat-server", has_text="Files in mounts")).to_contain_text("2 set here")
    page.screenshot(path=SHOTS / "chat-tools.png")
    own = lambda: client.call("GET", "/api/chats")[0]["overrides"].get("tool_policy")  # noqa: E731
    assert own() == {"files": {"write": "ask", "run": "deny"}}
    page.get_by_label("All tools of Files in mounts in this chat").select_option("")
    expect(page.locator(".chat-server", has_text="Files in mounts")).not_to_contain_text("set here")
    assert own() is None


def test_properties_of_a_folder_and_a_mount(page, client, tmp_path):
    (tmp_path / "Garden").mkdir()
    client.call("PATCH", "/api/settings", {"default_model": "fake-good", "system_prompt": "Be kind."})
    mount = client.call("POST", "/api/workspaces/default/mounts", {"path": str(tmp_path / "Garden"), "access": "r"})[
        "id"
    ]
    folder = client.call("POST", "/api/workspaces/default/folders", {"name": "Seeds", "mount_id": mount})["id"]
    client.new_chat(folder_id=folder)
    page.set_viewport_size({"width": 1500, "height": 950})
    page.goto(client.base)
    page.reload()
    side = page.get_by_role("navigation", name="Chats")
    side.get_by_role("button", name="Seeds", exact=True).click(button="right")
    page.get_by_role("menuitem", name="Properties").click()
    box = page.get_by_role("dialog", name="Properties of the folder")
    expect(box).to_contain_text("Home / Garden")
    expect(box).to_contain_text("1 chat")
    expect(box).to_contain_text("Now as Garden: Read")
    box.get_by_role("switch", name="Its own access").click()
    box.get_by_role("group", name="New chats may").get_by_role("button", name="Write").click()
    expect(box.get_by_role("button", name="Write")).to_have_attribute("aria-pressed", "true")
    box.get_by_role("switch", name="Its own system prompt").click()
    expect(box.get_by_label("System prompt of this folder")).to_have_value("Be kind.")
    box.get_by_label("System prompt of this folder").fill("Talk of seeds.")
    page.screenshot(path=SHOTS / "properties-folder.png")
    box.get_by_label("Name", exact=True).fill("Bulbs")
    box.get_by_role("button", name="Done").click()
    side.get_by_role("button", name="Bulbs", exact=True).click(button="right")
    page.get_by_role("menuitem", name="New chat").click()
    page.get_by_role("button", name="Access to mounts: Read, Write", exact=True).click()
    page.screenshot(path=SHOTS / "access.png")
    popup = page.get_by_role("dialog", name="Access to mounts")
    popup.get_by_role("button", name="What new chats start with").click()
    expect(box).to_be_visible()
    saved = client.call("GET", "/api/workspaces")["workspaces"][0]["folders"][0]
    assert (saved["name"], saved["access"], saved["system_prompt"]) == ("Bulbs", "rw", "Talk of seeds.")
    page.keyboard.press("Escape")
    side.get_by_role("button", name="Garden", exact=True).click(button="right")
    page.get_by_role("menuitem", name="Properties").click()
    box = page.get_by_role("dialog", name="Properties of the mount")
    box.get_by_role("group", name="New chats may").get_by_role("button", name="Execute").click()
    expect(box.get_by_role("button", name="Execute")).to_have_attribute("aria-pressed", "true")
    page.screenshot(path=SHOTS / "properties-mount.png")
    page.set_viewport_size({"width": 390, "height": 800})
    page.screenshot(path=SHOTS / "properties-390.png")


def test_the_home_of_all_workspaces(page, client):
    ids = {}
    for name in ("Garden", "Work", "Music", "Travel"):
        before = {w["id"] for w in client.call("GET", "/api/workspaces")["workspaces"]}
        ids[name] = next(
            w["id"]
            for w in client.call("POST", "/api/workspaces", {"name": name}, expect=201)["workspaces"]
            if w["id"] not in before
        )
        chat = client.call("POST", "/api/chats", {"workspace_id": ids[name]}, expect=201)["id"]
        client.send(chat, f"about {name}")
        client.call("PATCH", f"/api/chats/{chat}", {"title": f"Plans for {name}"})
    page.reload()
    side = page.get_by_role("navigation", name="Chats")
    side.locator(".workspace-button").click()
    menu = page.get_by_role("menu", name="Workspaces")
    expect(menu.get_by_role("menuitemradio")).to_have_count(3)  # The one at hand and the last two.
    expect(menu.get_by_role("menuitemradio").first).to_contain_text("Home")
    expect(menu.get_by_role("menuitemradio").nth(1)).to_contain_text("Travel")
    assert menu.bounding_box()["width"] >= 300
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "workspace-last.png")
    menu.get_by_role("menuitem", name="View more (2)").click()
    home = page.locator(".workspace-home")
    expect(home.locator(".place-card")).to_have_count(5)
    page.wait_for_timeout(800)
    page.screenshot(path=SHOTS / "workspace-home.png")
    find = home.get_by_role("searchbox")
    find.fill("plans for mus")  # Also by what is in it.
    expect(home.locator(".place-card")).to_have_count(1)
    find.fill("")
    home.get_by_role("button", name="Plans for Garden").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Plans for Garden")
    expect(side.locator(".workspace-button")).to_contain_text("Garden")
    page.goto(f"{client.base}/#/workspaces")
    home.get_by_role("article", name="Work").locator(".place-open").click()
    expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    expect(side.locator(".workspace-button")).to_contain_text("Work")
    page.set_viewport_size({"width": 390, "height": 800})
    page.goto(f"{client.base}/#/workspaces")
    page.reload()
    expect(home).to_be_visible()
    page.wait_for_timeout(800)
    page.screenshot(path=SHOTS / "workspace-home-phone.png")
    home.get_by_role("button", name="New workspace").click()
    expect(page.get_by_role("dialog", name="New workspace")).to_be_visible()


def test_deleting_a_workspace(page, client):
    """A choice for each kind, and what goes for good is named once more."""
    from .test_workspaces import every, filled, make

    filled(client)
    make(client, "workspaces", {"name": "Other"})
    page.reload()
    page.locator(".workspace-button").click()
    page.get_by_role("menuitemradio", name="Work").or_(
        page.get_by_role("menuitem", name="Work", exact=True)
    ).first.click()
    page.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="Mounts and settings").click()
    page.get_by_role("button", name="Delete this workspace…").click()
    box = page.get_by_role("dialog", name="Delete Work?")
    expect(box).to_contain_text("1 chat")
    expect(box).to_contain_text("2 files and 1 Knowledge Base")
    page.screenshot(path=SHOTS / "delete-workspace.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "delete-workspace-phone.png")
    assert box.evaluate("d => d.scrollWidth - d.clientWidth") <= 0
    page.set_viewport_size({"width": 1400, "height": 900})
    box.get_by_role("group", name="Library").get_by_role("radio", name="Move").click()
    box.get_by_label("Move to").select_option(label="Other")
    expect(box).to_contain_text("move to Other")
    box.get_by_role("button", name="Delete…").click()
    sure = page.get_by_role("dialog", name="Delete Work for good?")
    expect(sure).to_contain_text("1 chat is deleted with it. This cannot be undone.")
    page.screenshot(path=SHOTS / "delete-workspace-sure.png")
    sure.get_by_role("button", name="Delete for good").click()
    expect(sure).to_have_count(0)
    assert list(every(client)) == ["Home", "Other"]
