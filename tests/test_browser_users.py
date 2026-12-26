"""Users in the page: adding one, signing in, what each level shows, and a workspace with a password."""

from __future__ import annotations

from server.app import create_app
from server.config import Config

from .test_browser import SHOTS, browser, expect, finished, page, say  # noqa: F401
from .test_browser import choose_model  # noqa: F401
from .test_users import PASSWORD, share, visitor
from .conftest import Served, free_port
from .test_workspaces import every, make


def test_first_other_user(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    page.keyboard.press("Control+,")
    settings = page.get_by_role("dialog", name="Settings")
    if not settings.count():
        page.get_by_role("button", name="Settings", exact=True).first.click()
    page.get_by_role("button", name="Users", exact=True).click()
    def fill(box, name, email):
        for label, value in (("Full name", name), ("Email", email), ("Password", PASSWORD), ("Password once more", PASSWORD)):
            box.get_by_label(label, exact=label == "Password once more").first.fill(value)
    # Others can only be added once there is a password.
    expect(page.get_by_role("button", name="Add a user")).to_have_count(0)
    page.get_by_role("button", name="Set it up").click()
    box = page.get_by_role("dialog", name="Your account")
    fill(box, "Sam Doe", "sam@example.com")
    page.screenshot(path=SHOTS / "users-finish.png")
    box.get_by_role("button", name="Save").click()
    page.get_by_role("button", name="Users", exact=True).click()
    page.get_by_role("button", name="Add a user").click()
    box = page.get_by_role("dialog", name="Add a user")
    fill(box, "Bob", "bob@example.com")
    box.get_by_label("Password once more").fill("else")
    box.get_by_role("button", name="Add", exact=True).click()
    expect(box.get_by_role("alert")).to_have_text("The two passwords are not the same.")
    box.get_by_label("Password once more").fill(PASSWORD)
    page.screenshot(path=SHOTS / "users-add.png")
    box.get_by_role("button", name="Add", exact=True).click()
    expect(page.get_by_role("textbox", name="Name of Bob")).to_be_visible()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "users-settings.png")
    page.keyboard.press("Escape")
    # The menu at the bottom of the chat list.
    page.get_by_role("button", name="Signed in as Sam Doe").click()
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "users-menu.png")
    page.get_by_role("menuitem", name="Switch user").click()
    # The sign-in page knows who was here in this browser, and nobody else.
    expect(page.get_by_text("sam@example.com")).to_be_visible()
    expect(page.get_by_text("Bob")).to_have_count(0)
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "users-sign-in.png")
    page.get_by_role("button", name="Someone else").click()
    page.get_by_label("Email or name").fill("bob@example.com")
    page.get_by_label("Password").fill("wrong")
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("alert")).to_have_text("The email or the password is not right.")
    page.get_by_label("Password").fill(PASSWORD)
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
    page.keyboard.press("Escape")
    # From Bob to Sam, with only the password to type.
    page.get_by_role("button", name="Signed in as Bob").click()
    page.get_by_role("menuitem", name="Switch to Sam Doe").click()
    expect(page.get_by_text("Welcome back")).to_be_visible()
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("button", name="Signed in as Sam Doe")).to_be_visible()
    page.problems[:] = [p for p in page.problems if "403" not in p and "401" not in p]


def test_the_welcome(page, fake, tmp_path):
    port = free_port()
    served = Served(create_app(Config(data_dir=tmp_path / "new", port=port, lm_home=tmp_path / "lm-studio")), port)
    try:
        page.set_viewport_size({"width": 1500, "height": 1000})
        page.goto(f"http://127.0.0.1:{port}")
        page.outside.clear()
        expect(page.get_by_role("heading", name="Welcome to CalHarness")).to_be_visible()
        page.wait_for_timeout(500)
        page.screenshot(path=SHOTS / "welcome-you.png")
        page.get_by_role("button", name="Create my account").click()
        expect(page.get_by_role("alert")).to_have_text("Tell us your name.")
        for label, value in (("Full name", "Sam Doe"), ("Email", "sam@example.com"), ("Password", PASSWORD), ("Password once more", PASSWORD)):
            page.get_by_label(label, exact=label == "Password once more").first.fill(value)
        page.get_by_role("button", name="Create my account").click()
        page.get_by_label("LM Studio address").fill(f"http://127.0.0.1:{fake.port}/v1")
        page.get_by_role("button", name="Check again").click()
        expect(page.get_by_role("status")).to_contain_text("Connected.")
        page.wait_for_timeout(500)
        page.screenshot(path=SHOTS / "welcome-server.png")
        page.get_by_role("button", name="Next").click()
        page.get_by_role("radio", name="Dark").first.click()
        page.wait_for_timeout(600)
        page.screenshot(path=SHOTS / "welcome-look.png")
        page.get_by_role("button", name="Next").click()
        expect(page.get_by_role("heading", name="You are all set, Sam")).to_be_visible()
        page.wait_for_timeout(500)
        page.screenshot(path=SHOTS / "welcome-ready.png")
        page.set_viewport_size({"width": 390, "height": 800})
        page.wait_for_timeout(200)
        page.screenshot(path=SHOTS / "welcome-phone.png")
        page.set_viewport_size({"width": 1500, "height": 1000})
        page.get_by_role("button", name="Start chatting").click()
        expect(page.get_by_role("button", name="Signed in as Sam Doe")).to_be_visible()
        expect(page.locator("html")).to_have_attribute("data-openui-theme", "dark")
        page.reload()
        expect(page.locator("#composer")).to_be_visible()
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / "welcome-done.png")
        page.outside[:] = [u for u in page.outside if not u.startswith(f"http://127.0.0.1:{port}/")]
    finally:
        page.goto("about:blank")
        served.stop()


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
