"""Users in the page: adding one, signing in, what each level shows, and a workspace with a password."""

from __future__ import annotations

from .test_browser import SHOTS, browser, expect, finished, page, say  # noqa: F401
from .test_browser import choose_model  # noqa: F401
from .test_users import share, visitor
from .test_workspaces import every, make


def test_first_other_user(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    page.keyboard.press("Control+,")
    settings = page.get_by_role("dialog", name="Settings")
    if not settings.count():
        page.get_by_role("button", name="Settings", exact=True).first.click()
    page.get_by_role("button", name="Users", exact=True).click()
    page.get_by_role("button", name="Add a user").click()
    box = page.get_by_role("dialog", name="Add a user")
    box.get_by_role("textbox", name="Name").fill("Bob")
    box.get_by_label("Password").fill("sesame")
    page.screenshot(path=SHOTS / "users-add.png")
    box.get_by_role("button", name="Add", exact=True).click()
    expect(page.get_by_role("textbox", name="Name of Bob")).to_be_visible()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "users-settings.png")
    page.get_by_role("button", name="Sign out").click()
    # The sign-in page.
    page.get_by_role("button", name="Bob").click()
    page.get_by_label("Password of Bob").fill("wrong")
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("alert")).to_have_text("This is not the password.")
    page.screenshot(path=SHOTS / "users-sign-in.png")
    page.get_by_label("Password of Bob").fill("sesame")
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    # Nothing that Bob may not use.
    expect(page.locator(".rail").get_by_role("button", name="Monitor")).to_have_count(0)
    # A Library, but not that of the first user.
    page.locator(".rail").get_by_role("button", name="Library").click()
    expect(page.get_by_role("complementary", name="Library")).to_contain_text("Files you attach")
    page.locator(".rail").get_by_role("button", name="Settings", exact=True).click()
    expect(page.get_by_text("LM Studio connection")).to_have_count(0)
    expect(page.get_by_text("Colours and theme").first).to_be_visible()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "users-bob-settings.png")
    page.problems[:] = [p for p in page.problems if "403" not in p and "401" not in p]


def test_what_each_level_shows(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    folder = make(client, "workspaces/default/folders", {"name": "Together"})
    bob = visitor(client, "Bob")
    chats = {}
    for level in ("read", "interact", "full"):
        chats[level] = client.new_chat()
        client.send(chats[level], f"about {level}")
        client.call("PATCH", f"/api/chats/{chats[level]}", {"title": f"Chat {level}"})
        share(client, "chat", chats[level], bob, level)
    page.context.clear_cookies()
    page.context.add_cookies([{"name": c.name, "value": c.value, "url": client.base} for c in bob.http.cookies.jar])
    composer = page.locator("#composer")
    for level, write, change in (("read", False, False), ("interact", True, False), ("full", True, True)):
        page.goto(f"{client.base}/#/chat/{chats[level]}")
        page.reload()
        expect(page.locator(".topbar h1")).to_have_text(f"Chat {level}")
        expect(composer).to_have_count(1 if write else 0)
        row = page.get_by_role("navigation", name="Chats").locator("li", has_text=f"Chat {level}")
        row.hover()
        expect(row.get_by_role("button", name=f"Delete Chat {level}")).to_have_count(1 if change else 0)
        last = page.locator("article").last
        last.hover()
        expect(last.get_by_role("button", name="Regenerate", exact=True)).to_be_visible(visible=write)
        expect(last.get_by_role("button", name="Delete", exact=True)).to_be_visible(visible=change)
        page.screenshot(path=SHOTS / f"users-level-{level}.png")
    say(page, "written by Bob")
    finished(page, "written by Bob")
    # The owner shares a folder in the page.
    page.context.clear_cookies()
    page.context.add_cookies([{"name": c.name, "value": c.value, "url": client.base} for c in client.http.cookies.jar])
    page.goto(client.base)
    page.reload()
    page.get_by_role("button", name="Together", exact=True).click(button="right")
    page.get_by_role("menuitem", name="Share…").click()
    page.get_by_label("What Bob can do").select_option("interact")
    expect(page.get_by_text("Can also write in the chats that are there")).to_be_visible()
    page.screenshot(path=SHOTS / "users-share.png")
    assert client.call("GET", f"/api/shares/folder/{folder}")["users"][0]["level"] == "interact"
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "users-share-phone.png")


def test_a_locked_workspace(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    chat = client.new_chat()
    client.send(chat, "a secret")
    page.goto(client.base)
    page.reload()
    page.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="Mounts and settings").click()
    page.get_by_role("button", name="Set a password").click()
    box = page.get_by_role("dialog", name="Password of My chats")
    box.get_by_label("New password").fill("pw")
    box.get_by_label("Once more").fill("pw")
    box.get_by_role("button", name="Save").click()
    expect(page.get_by_role("button", name="Change or remove the password")).to_be_visible()
    page.screenshot(path=SHOTS / "workspace-password.png")
    page.get_by_role("button", name="Close", exact=True).click()
    page.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="Lock it now").click()
    expect(page.get_by_role("heading", name="My chats has a password")).to_be_visible()
    side = page.get_by_role("navigation", name="Chats")
    expect(side.locator("li")).to_have_count(0)
    expect(page.locator("#composer")).to_have_count(0)
    page.screenshot(path=SHOTS / "workspace-locked.png")
    page.get_by_label("Password of My chats").fill("pw")
    page.get_by_role("button", name="Open", exact=True).click()
    expect(side.get_by_role("button", name="a secret", exact=True)).to_be_visible()
    expect(page.locator("#composer")).to_be_visible()
    assert not every(client)["My chats"]["locked"]
