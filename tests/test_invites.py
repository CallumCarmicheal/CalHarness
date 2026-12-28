"""Links with which people make their own account or a new password, and registering without one."""

from __future__ import annotations

import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor

from server import invites as invites_module

from .conftest import MAIL, PASSWORD
from .test_browser import SHOTS, browser, expect, page  # noqa: F401
from .test_users import visitor

OTHER = "another long password"


def make(client, expect=201, **more):
    return client.call("POST", "/api/invites", more, expect=expect)


def use(who, key, expect=201, **more):
    return who.call("POST", "/api/invite/use", {"key": key, "password": OTHER, **more}, expect=expect)


def in_db(tmp_path, *sql):
    db = sqlite3.connect(tmp_path / "chat.db")
    rows = db.execute(*sql).fetchall()
    db.commit()
    db.close()
    return rows


def test_an_account_of_ones_own(client, tmp_path):
    made = make(client, name="Bob", email="bob@example.com", computer=True)
    assert len(made["key"]) >= 43 and made["key"] not in str(in_db(tmp_path, "SELECT * FROM invites"))
    listed = client.call("GET", "/api/invites")["invites"]
    assert [(i["name"], i["by"], i["computer"], i["admin"], i["user"]) for i in listed] == [
        ("Bob", "Me", True, False, None)
    ] and "key" not in listed[0]
    bob = visitor(client)
    assert bob.call("POST", "/api/invite", {"key": made["key"]})["email"] == "bob@example.com"
    # What does not fit leaves the link as it is, and the rights are not for whoever opens it to choose.
    use(bob, made["key"], name="Robert", email=MAIL, expect=400)
    use(bob, made["key"], name="Robert", email="robert@example.com", password="short", expect=400)
    use(bob, made["key"], name="Robert", email="robert@example.com", admin=True)
    me = bob.call("GET", "/api/me")["user"]
    assert (me["name"], me["admin"], me["computer"]) == ("Robert", False, True)
    assert bob.new_chat() and client.call("GET", "/api/invites")["invites"] == []
    again = visitor(client)
    gone = use(again, made["key"], name="Eve", email="eve@example.com", expect=404)
    assert (
        gone
        == again.call("POST", "/api/invite", {"key": "never was"}, expect=404)
        == again.call("POST", "/api/invite", {}, expect=404)
    )
    assert (
        make(client, name="Me", expect=400)
        and make(client, email="nothing", expect=400)
        and make(client, admin="yes", expect=400)
    )
    boss = visitor(client)
    use(boss, make(client, admin=True)["key"], name="Ann", email="ann@example.com")
    assert boss.call("GET", "/api/admin")


def test_two_at_once(client):
    key = make(client)["key"]
    both = [visitor(client) for _ in range(4)]
    with ThreadPoolExecutor(4) as pool:
        done = [
            *pool.map(
                lambda n: (
                    both[n]
                    .http.post(
                        "/api/invite/use",
                        json={"key": key, "password": OTHER, "name": f"P{n}", "email": f"p{n}@example.com"},
                    )
                    .status_code
                ),
                range(4),
            )
        ]
    assert sorted(done) == [201, 404, 404, 404] and len(client.call("GET", "/api/users")["users"]) == 2


def test_when_it_is_over(client, tmp_path):
    old = make(client)
    new = client.call("POST", f"/api/invites/{old['id']}/renew")["key"]
    who = visitor(client)
    use(who, old["key"], name="A", email="a@example.com", expect=404)
    assert who.call("POST", "/api/invite", {"key": new})
    assert client.call("DELETE", f"/api/invites/{old['id']}")["invites"] == []
    use(who, new, name="A", email="a@example.com", expect=404)
    client.call("POST", f"/api/invites/{old['id']}/renew", expect=404)
    late = make(client)["key"]
    in_db(tmp_path, "UPDATE invites SET expires_at = 1")
    use(who, late, name="A", email="a@example.com", expect=404)
    assert client.call("GET", "/api/invites")["invites"] == []
    # It counts no longer than whoever made it may make one.
    ann = visitor(client, "Ann")
    client.call("PATCH", f"/api/users/{ann.id}", {"admin": True})
    hers = make(ann, admin=True)["key"]
    client.call("PATCH", f"/api/users/{ann.id}", {"admin": False})
    use(who, hers, name="A", email="a@example.com", expect=404)
    assert ann.http.get("/api/invites").status_code == ann.http.post("/api/invites", json={}).status_code == 403


def test_a_forgotten_password(client):
    bob = visitor(client, "Bob")
    first, key = make(client, user=bob.id)["key"], make(client, user=bob.id, admin=True)["key"]
    who = visitor(client)
    use(who, first, expect=404)  # Only the newest counts.
    assert who.call("POST", "/api/invite", {"key": key})["password"] is True
    use(who, key, name="Changed", email="changed@example.com")
    me = who.call("GET", "/api/me")["user"]
    assert (me["id"], me["name"], me["email"], me["admin"]) == (bob.id, "Bob", bob.mail, False)
    assert bob.call("GET", "/api/me")["user"] is None  # Signed out where the old one was used.
    assert visitor(client).http.post("/api/session", json={"login": bob.mail, "password": PASSWORD}).status_code == 403
    use(visitor(client), key, expect=404)
    # A password that was given meanwhile, and an account that is switched off.
    key = make(client, user=bob.id)["key"]
    client.call("PATCH", f"/api/users/{bob.id}", {"password": PASSWORD})
    use(visitor(client), key, expect=404)
    key = make(client, user=bob.id)["key"]
    client.call("PATCH", f"/api/users/{bob.id}", {"off": True})
    use(visitor(client), key, expect=404)
    make(client, user=bob.id, expect=400)
    make(client, user="first", expect=400)
    make(client, user="nobody", expect=404)
    client.call("DELETE", f"/api/users/{bob.id}")


def test_registering(client, monkeypatch):
    who, body = (
        visitor(client),
        {"name": "Eve", "email": "eve@example.com", "password": OTHER, "admin": True, "computer": True},
    )
    assert who.call("GET", "/api/me")["register"] is False
    who.call("POST", "/api/register", body, expect=403)
    client.call("PATCH", "/api/admin/settings", {"registration": True})
    assert who.call("GET", "/api/me")["register"] is True
    who.call("POST", "/api/register", {**body, "email": MAIL}, expect=400)
    who.call("POST", "/api/register", body, expect=201)
    me = who.call("GET", "/api/me")["user"]
    assert (me["name"], me["admin"], me["computer"]) == ("Eve", False, False)
    assert who.http.patch("/api/admin/settings", json={"registration": False}).status_code == 403
    monkeypatch.setattr(invites_module, "REGISTERED", 1)
    visitor(client).call("POST", "/api/register", {**body, "name": "Al", "email": "al@example.com"}, expect=403)


def test_in_the_page(page, client, browser):  # noqa: F811
    page.set_viewport_size({"width": 1400, "height": 1000})
    page.goto(f"{client.base}/#/admin")
    if not page.get_by_role("heading", name="Admin center").count():
        page.get_by_role("button", name="Signed in as Me").click()
        page.get_by_role("menuitem", name="Admin center").click()
    page.get_by_role("button", name="Add a user").click()
    box = page.get_by_role("dialog", name="Add a user")
    box.get_by_label("Full name").fill("Bob")
    page.wait_for_timeout(250)
    page.screenshot(path=SHOTS / "invite-new.png")
    box.get_by_role("button", name="Make the link").click()
    link = box.get_by_label("The link").input_value()
    page.wait_for_timeout(250)
    page.screenshot(path=SHOTS / "invite-made.png")
    box.get_by_role("button", name="Done").click()
    waiting = page.get_by_role("region", name="Open links")
    expect(waiting).to_contain_text("Bob")
    page.get_by_label("People can register themselves").click()
    expect(page.get_by_label("People can register themselves")).to_be_checked()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "admin-center.png", full_page=True)
    page.locator(".admin > .inner").screenshot(path=SHOTS / "admin-whole.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(300)
    page.locator(".admin > .inner").screenshot(path=SHOTS / "admin-phone.png")
    page.set_viewport_size({"width": 1400, "height": 1000})

    context = browser.new_context(viewport={"width": 900, "height": 800})
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    other = context.new_page()
    other.goto(link)
    expect(other.get_by_text("Me invites you")).to_be_visible()
    assert "invite" not in other.url and other.get_by_label("Full name").input_value() == "Bob"
    other.get_by_label("Email").fill("bob@example.com")
    other.get_by_label("Password").first.fill(OTHER)
    other.get_by_label("Password once more").fill(OTHER)
    other.screenshot(path=SHOTS / "invite-page.png")
    other.get_by_role("button", name="Create account").click()
    expect(other.locator("#composer")).to_be_visible()
    # The same link once more, in the tab that is open already.
    other.evaluate("(to) => { location.href = to; }", link)
    expect(other.get_by_role("alert")).to_contain_text("does not work any more")
    other.get_by_role("button", name="Go on").click()
    expect(other.locator("#composer")).to_be_visible()

    page.get_by_role("button", name="Read again").click()
    expect(waiting).to_have_count(0)
    page.get_by_role("button", name="Open Bob").click()
    page.get_by_role("button", name="Link for a new password").click()
    link = page.get_by_role("dialog", name="New password for Bob").get_by_label("The link").input_value()
    page.wait_for_timeout(250)
    page.screenshot(path=SHOTS / "invite-password.png")
    third = browser.new_context().new_page()
    third.goto(link)
    expect(third.get_by_text("Choose a new password, Bob")).to_be_visible()
    third.get_by_label("New password").first.fill(PASSWORD)
    third.get_by_label("New password once more").fill(PASSWORD)
    third.get_by_role("button", name="Save and sign in").click()
    expect(third.locator("#composer")).to_be_visible()

    fourth = browser.new_context().new_page()
    fourth.goto(client.base)
    fourth.get_by_role("button", name="Create an account").click()
    fourth.get_by_label("Full name").fill("Eve")
    fourth.get_by_label("Email").fill("eve@example.com")
    fourth.get_by_label("Password").first.fill(OTHER)
    fourth.get_by_label("Password once more").fill(OTHER)
    fourth.get_by_role("button", name="Create account").click()
    expect(fourth.locator("#composer")).to_be_visible()
    expect(fourth.get_by_role("button", name=re.compile("Signed in as Eve"))).to_be_visible()
