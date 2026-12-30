"""Users in the page: adding one, signing in, what each level shows, and a workspace with a password."""

from __future__ import annotations

import re
import time

from server.app import create_app
from server.config import Config

from .conftest import Served, free_port
from .test_browser import (
    SHOTS,
    browser,
    choose_model,
    expect,
    finished,
    page,
    say,
)
from .test_users import PASSWORD, share, visitor
from .test_workspaces import every, make


def test_first_other_user(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/users/first", {"name": "Sam Doe", "email": "sam@example.com"})
    page.evaluate("localStorage.clear()")
    page.context.clear_cookies()
    page.reload()
    page.get_by_label("Email or name").fill("sam@example.com")
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign in").click()
    expect(page.locator("#composer")).to_be_visible()
    page.keyboard.press("Control+,")
    settings = page.get_by_role("dialog", name="Settings")
    if not settings.count():
        page.get_by_role("button", name="Settings", exact=True).first.click()
    page.get_by_role("button", name="Your account", exact=True).click()

    def fill(box, name, email):
        for at, value in enumerate((name, email, PASSWORD, PASSWORD)):
            box.locator("input:not([type=radio]):not([type=checkbox])").nth(at).fill(value)

    page.get_by_role("button", name="Open the admin center").click()
    page.get_by_role("button", name="Add a user").click()
    box = page.get_by_role("dialog", name="Add a user")
    box.get_by_label("Set a password").check()
    fill(box, "Bob", "bob@example.com")
    box.get_by_label("Password once more").fill("else")
    box.get_by_role("button", name="Add", exact=True).click()
    expect(box.get_by_role("alert")).to_have_text("The two passwords are not the same.")
    box.get_by_label("Password once more").fill(PASSWORD)
    page.screenshot(path=SHOTS / "users-add.png")
    box.get_by_role("button", name="Add", exact=True).click()
    expect(page.get_by_role("list", name="Users").get_by_role("button", name="Open Bob")).to_be_visible()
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
    expect(page.locator(":not(.connection) > :text-is('Model server')")).to_have_count(
        0
    )  # The status in the sidebar says it too.
    expect(page.get_by_text("Colours and theme").first).to_be_visible()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "users-bob-settings.png")
    page.keyboard.press("Escape")
    # Without a model server he is warned, but there is nothing to press and no address.
    address = client.call("GET", "/api/settings")["lmstudio_url"]
    client.call("PATCH", "/api/settings", {"lmstudio_url": "http://127.0.0.1:9/v1"})
    page.reload()
    warning = page.locator(".sidebar").get_by_role("status").filter(has_text="Model server is not connected")
    expect(warning).to_be_visible()
    expect(warning.get_by_role("button")).to_have_count(0)
    expect(page.locator(".banner")).to_contain_text("An administrator has to look at it")
    expect(page.locator("body")).not_to_contain_text("127.0.0.1:9")
    page.screenshot(path=SHOTS / "users-disconnected.png")
    client.call("PATCH", "/api/settings", {"lmstudio_url": address})
    page.reload()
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
        page.goto(f"http://127.0.0.1:{port}/#setup={served.app.state.api.users.code}")
        page.outside.clear()
        expect(page.get_by_role("heading", name="Welcome to CalHarness")).to_be_visible()
        page.wait_for_timeout(500)
        page.screenshot(path=SHOTS / "welcome-you.png")
        page.get_by_role("button", name="Create my account").click()
        expect(page.get_by_role("alert")).to_have_text("Tell us your name.")
        for label, value in (
            ("Full name", "Sam Doe"),
            ("Email", "sam@example.com"),
            ("Password", PASSWORD),
            ("Password once more", PASSWORD),
        ):
            page.get_by_label(label, exact=label == "Password once more").first.fill(value)
        page.get_by_role("button", name="Create my account").click()
        expect(page.get_by_role("status")).to_contain_text(
            re.compile("reachable|Connected"), timeout=15000
        )  # It has looked at the usual address, so nothing changes the field any more.
        page.get_by_label(re.compile("^Address")).fill(f"http://127.0.0.1:{fake.port}/v1")
        page.get_by_role("button", name="Check again").click()
        expect(page.get_by_role("status")).to_contain_text("Connected to LM Studio.")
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
    page.goto("about:blank")  # Nobody else's page is still open.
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
    page.goto("about:blank")  # Nobody else's page is still open.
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
    box = page.get_by_role("dialog", name="Password of Home")
    box.get_by_label("New password").fill("pw")
    box.get_by_label("Once more").fill("pw")
    box.get_by_role("button", name="Save").click()
    expect(page.get_by_role("button", name="Change or remove the password")).to_be_visible()
    page.screenshot(path=SHOTS / "workspace-password.png")
    page.get_by_role("button", name="Close", exact=True).click()
    # A draft from before there was a password, a search at the side, and a second tab.
    page.evaluate("chat => sessionStorage.setItem(`draft:${chat}`, 'an old secret')", chat)
    side = page.get_by_role("navigation", name="Chats")
    second = page.context.new_page()
    second.goto(client.base)
    for tab in (page, second):
        tab.get_by_role("searchbox").first.fill("secret")
        expect(tab.get_by_text("a secret").first).to_be_visible()
    page.locator(".workspace-button").click()
    with page.expect_event("load"):  # Loaded anew, so nothing is left in its memory either.
        page.get_by_role("menuitem", name="Lock it now").click()
    for tab in (page, second):
        expect(tab.get_by_role("heading", name="Home has a password")).to_be_visible()
        for gone in (".app", ".topbar", ".rail", "nav", "#composer", "dialog"):
            expect(tab.locator(gone)).to_have_count(0)
        kept = tab.evaluate(
            "document.documentElement.outerHTML + document.title + location + JSON.stringify([{...localStorage}, {...sessionStorage}])"
        )
        assert "secret" not in kept and chat not in kept
    second.close()
    page.screenshot(path=SHOTS / "workspace-locked.png")
    page.set_viewport_size({"width": 390, "height": 800})
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "workspace-locked-phone.png")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1500, "height": 950})
    # Keys that open something do nothing here.
    page.keyboard.press("Control+p")
    expect(page.locator("dialog")).to_have_count(0)
    # The page with all workspaces has neither side.
    page.get_by_role("button", name="Cancel", exact=True).click()
    expect(page.get_by_role("article", name="Home")).to_be_visible()
    for gone in ("nav", ".rail", ".sidebar"):
        expect(page.locator(gone)).to_have_count(0)
    page.wait_for_timeout(500)
    page.screenshot(path=SHOTS / "workspace-locked-all.png")
    page.locator(".place-open").click()
    page.get_by_label("Password of Home").fill("pw")
    page.get_by_role("button", name="Open", exact=True).click()
    expect(side.get_by_role("button", name="a secret", exact=True)).to_be_visible()
    expect(page.locator("#composer")).to_be_visible()
    assert not page.evaluate("fetch('/api/workspaces').then(r => r.json())")["workspaces"][0]["locked"]
    side.get_by_role("button", name="a secret", exact=True).click()
    expect(page.locator("#composer")).to_have_value("an old secret")  # The server kept it.


def test_the_menu_of_the_first_user(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    page.reload()
    button = page.get_by_role("button", name="Signed in as Me, in Home")
    button.click()
    menu = page.get_by_role("menu", name="User")
    for name in ("Your account", "Admin center", "Add a user", "Sign out"):
        expect(menu.get_by_text(name).first).to_be_visible()
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "users-menu-alone.png")
    menu.get_by_role("menuitem", name="Add a user").click()
    expect(page.get_by_role("dialog", name="Add a user")).to_be_visible()


def test_two_users_at_once(page, browser, client):
    """Two browsers, one server: nothing of one shows in the other."""
    client.call("PATCH", "/api/admin/settings", {"default_model": "fake-good"})
    bob = visitor(client, "Bob")
    there = browser.new_context(viewport={"width": 1400, "height": 900})
    try:
        two = there.new_page()
        page.context.clear_cookies()
        for p, login in ((page, "me@example.com"), (two, bob.mail)):
            p.goto(client.base)
            p.evaluate("localStorage.clear()")
            p.reload()
            p.get_by_label("Email or name").fill(login)
            p.get_by_label("Password").fill(PASSWORD)
            p.get_by_role("button", name="Sign in").click()
            expect(p.locator("#composer")).to_be_visible()
        say(page, "mine alone")
        say(two, "from bob")
        finished(page, "You said: mine alone")
        finished(two, "You said: from bob")
        for p, own, other in ((page, "mine alone", "from bob"), (two, "from bob", "mine alone")):
            side = p.get_by_role("navigation", name="Chats")
            expect(side.get_by_role("button", name=own, exact=True)).to_be_visible()
            expect(side.get_by_role("button", name=other, exact=True)).to_have_count(0)
        two.get_by_role("button", name="Signed in as Bob").click()
        two.get_by_role("menuitem", name="Sign out").click()
        expect(two.get_by_text("Welcome back")).to_be_visible()
        say(page, "still here")
        finished(page, "You said: still here")
    finally:
        there.close()
    page.problems[:] = [p for p in page.problems if "403" not in p and "401" not in p]


def test_locking_all_tabs(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    page.goto(client.base)
    say(page, "a secret plan")
    finished(page, "You said: a secret plan")
    chat = page.url
    page.locator("#composer").fill("half a sentence")
    two = page.context.new_page()
    two.goto(client.base)
    expect(two.locator("#composer")).to_be_visible()
    page.get_by_role("button", name="Signed in as Me").click()
    page.screenshot(path=SHOTS / "lock-menu.png")
    page.get_by_role("menuitem", name="Lock All tabs").click()
    for p in (page, two):
        expect(p.get_by_role("button", name="Unlock")).to_be_visible()
        expect(p.locator("#composer")).to_have_count(0)
        assert "secret" not in p.content() and "secret" not in p.title()
    page.screenshot(path=SHOTS / "lock-wide.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(color_scheme="dark")
    page.screenshot(path=SHOTS / "lock-phone.png")
    page.set_viewport_size({"width": 1500, "height": 950})
    page.reload()
    page.get_by_label("Password").fill("wrong")
    page.get_by_role("button", name="Unlock").click()
    expect(page.get_by_role("alert")).to_contain_text("not the password")
    two.get_by_label("Password").fill(PASSWORD)
    two.keyboard.press("Enter")
    for p in (two, page):
        expect(p.locator("#composer")).to_be_visible()
    assert page.url == chat
    expect(page.locator("#composer")).to_have_value("half a sentence")
    expect(page.get_by_text("You said: a secret plan")).to_be_visible()
    two.keyboard.press("Alt+l")
    expect(page.get_by_role("button", name="Unlock")).to_be_visible()
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("button", name="Sign in")).to_be_visible()
    two.close()
    page.problems[:] = [p for p in page.problems if "403" not in p and "401" not in p]


def test_switching_without_a_password(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    bob = visitor(client, "Bob")
    page.goto(client.base)

    def enter(login):
        page.get_by_label("Email or name").fill(login)
        page.get_by_label("Password").fill(PASSWORD)
        page.get_by_role("button", name="Sign in").click()

    page.context.clear_cookies()
    page.reload()
    enter("me@example.com")
    page.get_by_role("button", name="Signed in as Me").click()
    page.get_by_role("menuitem", name="Your account").click()
    here = page.get_by_role("region", name="Where you are signed in")
    expect(here.get_by_role("listitem").filter(has_text="this one")).to_have_count(1)
    here.get_by_text("Stay signed in when I switch user").click()
    allow = page.get_by_role("switch", name="Allow auto-login")
    expect(allow).to_be_checked()
    with page.expect_response(lambda r: "/api/users/" in r.url and r.request.method == "PATCH"):
        page.get_by_text("Allow auto-login", exact=True).click()
    expect(allow).not_to_be_checked()
    here.scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "users-sessions.png")
    page.keyboard.press("Escape")
    # From the command palette.
    page.keyboard.press("Control+p")
    page.keyboard.type("switch user")
    page.keyboard.press("Enter")
    page.get_by_role("option", name="Someone else").click()
    expect(page.get_by_text("Still signed in")).to_be_visible()
    page.screenshot(path=SHOTS / "users-waiting.png")
    page.get_by_role("button", name="Someone else").click()
    enter(bob.mail)
    page.get_by_role("button", name="Signed in as Bob").click()
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "users-menu-two.png")
    page.get_by_role("menuitem", name="Switch to Me").click()
    expect(page.get_by_role("button", name="Signed in as Me")).to_be_visible()
    # Bob did not ask to stay, so he needs his password.
    page.get_by_role("button", name="Signed in as Me").click()
    page.get_by_role("menuitem", name="Switch to Bob").click()
    expect(page.get_by_text("Welcome back")).to_be_visible()
    page.problems[:] = [p for p in page.problems if "403" not in p and "401" not in p]


def test_the_admin_center(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    bob = visitor(client, "Bob")
    chat = bob.new_chat()
    bob.message(chat, bob.send(chat, "a question of bob"))
    page.goto(client.base)
    page.context.clear_cookies()
    page.reload()
    page.get_by_label("Email or name").fill("me@example.com")
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign in").click()
    page.get_by_role("button", name="Signed in as Me").click()
    page.get_by_role("menuitem", name="Admin center").click()
    row = page.get_by_role("list", name="Users").get_by_role("button", name="Open Bob")
    expect(row).to_contain_text("bob@example.com")
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "admin-users.png")
    # Users are not told about Proxy as unless it is switched on here.
    tell = page.get_by_role("switch", name="Tell users about Proxy as")
    expect(tell).not_to_be_checked()
    page.get_by_text("Tell users about Proxy as").click()
    expect(tell).to_be_checked()
    page.get_by_text("Tell users about Proxy as").click()
    expect(tell).not_to_be_checked()
    assert client.call("GET", "/api/settings")["show_looks"] is False
    row.click()
    expect(page.get_by_text("Bob can see when it was done")).to_have_count(0)
    expect(page.get_by_role("region", name="Storage")).to_contain_text("1 chat, 2 messages")
    page.screenshot(path=SHOTS / "admin-one.png")
    # A user becomes an administrator, after a question, and back.
    rights = page.get_by_role("region", name="Rights")
    rights.get_by_text("Administrator", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Make administrator").click()
    expect(page.get_by_role("region", name="Proxy as")).to_have_count(0)
    rights.get_by_text("Administrator", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Make a user").click()
    # Looking as him: his chats, a bar, and nothing to write with.
    page.get_by_role("button", name="Proxy as Bob…").click()
    box = page.get_by_role("dialog", name="Proxy as Bob?")
    box.get_by_label("Your own password").fill("wrong one")
    box.get_by_role("button", name="Start").click()
    expect(box.get_by_role("alert")).to_contain_text("not the password")
    box.get_by_label("Your own password").fill(PASSWORD)
    box.get_by_role("button", name="Start").click()
    bar = page.get_by_role("status", name="Proxy as")
    expect(bar).to_contain_text("You see CalHarness as Bob")
    page.get_by_role("navigation", name="Chats").get_by_role("button", name="a question of bob", exact=True).click()
    expect(page.get_by_text("You can read this chat, but not write in it.")).to_be_visible()
    expect(page.locator("#composer")).to_have_count(0)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "admin-proxy.png")
    page.get_by_role("button", name="Signed in as Bob").click()
    expect(page.get_by_role("menuitem", name="Sign out")).to_have_count(0)
    page.keyboard.press("Escape")
    bar.get_by_role("button", name="Stop").click()
    expect(page.get_by_role("heading", name="Admin center")).to_be_visible()
    expect(bar).to_have_count(0)
    page.get_by_role("button", name="Open Bob").click()
    expect(page.get_by_role("region", name="Record of Proxy as")).to_contain_text("Me")
    # Off, and then gone.
    page.get_by_role("region", name="Rights").get_by_text("Can sign in").click()
    expect(page.get_by_role("region", name="Signed in")).to_contain_text("Nowhere at the moment")
    page.get_by_role("button", name="Remove Bob").click()
    page.get_by_role("dialog", name="Remove Bob?").get_by_role("button", name="Remove", exact=True).click()
    expect(page.get_by_role("list", name="Users").get_by_role("listitem")).to_have_count(1)
    page.set_viewport_size({"width": 420, "height": 850})
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "admin-phone.png")
    page.problems[:] = [p for p in page.problems if "403" not in p and "401" not in p]


def test_the_password_of_the_last_workspace(page, client):
    """Asked for when CalHarness opens, with a way out, and again when its time is over."""
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    before = {w["id"] for w in client.call("GET", "/api/workspaces")["workspaces"]}
    work = next(
        w["id"]
        for w in client.call("POST", "/api/workspaces", {"name": "Secure"}, expect=201)["workspaces"]
        if w["id"] not in before
    )
    chat = client.new_chat(workspace_id=work)
    client.send(chat, "a secret")
    client.call("PUT", f"/api/workspaces/{work}/password", {"password": "pw"})
    page.goto(client.base)
    page.reload()
    side, asked = (
        page.get_by_role("navigation", name="Chats"),
        page.get_by_role("heading", name="Secure has a password"),
    )
    page.locator(".workspace-button").click()
    menu = page.get_by_role("menu", name="Workspaces")
    expect(menu.get_by_role("img", name="Locked with a password")).to_have_count(1)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "workspace-padlock.png")
    menu.get_by_role("menuitemradio", name="Secure").click()
    expect(asked).to_be_visible()
    page.goto(client.base)
    page.reload()
    expect(asked).to_be_visible()  # It was the last one.
    page.get_by_role("button", name="Cancel", exact=True).click()
    card = page.get_by_role("article", name="Secure")
    expect(card.get_by_role("img", name="Locked with a password")).to_be_visible()
    page.wait_for_timeout(700)
    page.screenshot(path=SHOTS / "workspace-home-locked.png")
    card.locator(".place-open").click()
    # The address of a chat in it asks too, and goes there afterwards.
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    expect(asked).to_be_visible()
    expect(page.get_by_text("a secret")).to_have_count(0)
    page.get_by_label("Password of Secure").fill("pw")
    page.get_by_role("button", name="Open", exact=True).click()
    expect(page.locator("article").get_by_text("a secret").first).to_be_visible()
    page.locator(".workspace-button").click()
    expect(menu.get_by_role("img", name="Has a password, and is open")).to_have_count(1)
    page.get_by_role("menuitem", name="Mounts and settings").click()
    page.get_by_role("combobox", name="Expire password session").select_option("hours")
    many = page.get_by_role("spinbutton", name="How many")
    expect(many).to_have_value("4")
    many.fill("48")
    many.press("Enter")
    expect(many).to_have_value("2")
    expect(page.get_by_role("combobox", name="Expire password session")).to_have_value("days")
    many.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "workspace-relock.png")
    assert next(w for w in client.call("GET", "/api/workspaces")["workspaces"] if w["id"] == work)["relock"] == 48
    # Its time runs out while the chat is open. Nobody has to click for it to go.
    for given in client.served.app.state.api.users.unlocked.values():
        if work in given:
            given[work] = time.time() - 48 * 3600 + 4
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    expect(page.locator("article").get_by_text("a secret").first).to_be_visible()
    expect(asked).to_be_visible(timeout=12_000)
    expect(page.get_by_text("a secret")).to_have_count(0)
    expect(side.locator("li")).to_have_count(0)


def test_a_workspace_locks_by_itself(page, client, monkeypatch):
    at = {"on": 0.0}
    real = time.time
    monkeypatch.setattr("server.users.time.time", lambda: real() + at["on"])
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    chat = client.new_chat()
    client.send(chat, "a secret")
    page.set_viewport_size({"width": 1500, "height": 1000})
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()

    def me(path, method="GET", body=None):
        return page.evaluate(
            "([p, m, b]) => fetch('/api' + p, { method: m, headers: b ? { 'Content-Type': 'application/json' } : {}, body: b ? JSON.stringify(b) : undefined }).then(r => r.json())",
            [path, method, body],
        )

    work = me("/workspaces")["workspaces"][0]["id"]
    me("/workspaces", "POST", {"name": "Other"})
    me(f"/workspaces/{work}/password", "PUT", {"password": "pw"})
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    page.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="Mounts and settings").click()
    page.get_by_role("switch", name="Lock when CalHarness is closed").check()
    page.get_by_role("switch", name="Lock when you leave it").check()
    expect(page.get_by_role("switch", name="Lock when CalHarness is closed")).to_have_count(0)  # Closing is leaving.
    page.route(
        "**/autolock", lambda route: (page.wait_for_timeout(400), route.continue_())
    )  # Saved only after the next thing was typed.
    page.get_by_role("switch", name="Lock when you are away").check()
    minutes = page.get_by_label("Minutes away")
    minutes.fill("3")
    minutes.press("Enter")
    expect(page.get_by_text("from 5 to 1440")).to_be_visible()
    page.wait_for_timeout(900)
    expect(page.get_by_text("from 5 to 1440")).to_be_visible()
    page.unroute("**/autolock")
    minutes.fill("20")
    minutes.press("Enter")
    expect(page.get_by_text("from 5 to 1440")).to_have_count(0)
    page.get_by_role("switch", name="Lock when you are away").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "auto-lock-settings.png")
    row = me("/workspaces")["workspaces"][0]
    assert (row["lock_away"], row["lock_left"], row["lock_closed"], row["locked"]) == (20, True, True, False)
    page.get_by_role("button", name="Close", exact=True).first.click()

    # Loading it anew is not leaving. What is typed is kept, and not in the browser.
    box, stored = (
        page.locator("#composer"),
        lambda: page.evaluate("JSON.stringify(sessionStorage) + JSON.stringify(localStorage)"),
    )
    box.fill("half a sentence")
    page.wait_for_timeout(1200)
    assert "half a" not in stored()
    page.reload()
    expect(box).to_have_value("half a sentence")
    page.wait_for_timeout(300)

    # To the page with all of them.
    unlock = page.get_by_label("Password of Home")
    box.press_sequentially(", and more")
    page.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="All workspaces").click()
    expect(page.locator(".padlock:not(.open)").first).to_be_visible()
    expect(page).to_have_url(re.compile("#/workspaces$"))
    assert "half a" not in stored() and me("/workspaces")["workspaces"][0]["locked"]
    page.screenshot(path=SHOTS / "auto-lock-left.png")
    page.get_by_role("button", name=re.compile("^Home")).last.click()
    unlock.fill("pw")
    page.get_by_role("button", name="Open", exact=True).click()
    expect(page.locator("article.user")).to_contain_text("a secret")  # Where it was.
    expect(box).to_have_value("half a sentence, and more")

    # Another window keeps it open.
    second = page.context.new_page()
    second.goto(f"{client.base}/#/chat/{chat}")
    expect(second.locator("article.user")).to_contain_text("a secret")
    second.wait_for_timeout(400)
    page.keyboard.press("Alt+2")
    expect(page.locator(".workspace-button")).to_contain_text("Other")
    page.wait_for_timeout(400)
    assert not me("/workspaces")["workspaces"][0]["locked"]
    second.close(run_before_unload=False)
    at["on"] += 400
    assert me("/workspaces")["workspaces"][0]["locked"]

    # Away: a notice first, and anything done keeps it open.
    me(f"/workspaces/{work}/unlock", "POST", {"password": "pw"})
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    expect(box).to_be_visible()
    page.wait_for_timeout(400)
    me(f"/workspaces/{work}/autolock", "PUT", {"away": 20, "left": False, "closed": False})
    at["on"] += 20 * 60 - 45
    page.reload()
    notice = page.get_by_role("status").filter(has_text="locks in a minute")
    expect(notice).to_be_visible()
    page.screenshot(path=SHOTS / "auto-lock-notice.png")
    notice.get_by_role("button", name="Stay").click()
    expect(notice).to_have_count(0)
    assert me("/workspaces")["workspaces"][0]["locks_in"] > 1100
    at["on"] += 20 * 60 + 1
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")  # As when the computer wakes up.
    expect(unlock).to_be_visible()
    expect(page.locator("article")).to_have_count(0)
    page.screenshot(path=SHOTS / "auto-lock-locked.png")


def test_a_name_for_the_model(page, client):
    from .test_browser_look import settings as opened

    box = opened(page, "Your account")
    field = box.get_by_label("Nickname for the model")
    field.fill("Lexi")
    field.press("Enter")
    box.get_by_role("switch", name="Give my name to the model").click()
    expect(box).to_contain_text("The user's nickname is Lexi.")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "account-nickname.png")
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 800})
    field.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "account-nickname-390.png")
    field.fill("")
    field.press("Enter")
    expect(box).to_contain_text("The user's name is Me.")
