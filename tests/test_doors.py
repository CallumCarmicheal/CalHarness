"""Who gets in from where: this computer, others in the network, and the page that opens at the start."""

from __future__ import annotations

import re
import time

import pytest

from server.app import create_app
from server.config import Config, listening
from server.users import RULES

from .conftest import MAIL, PASSWORD, Client, Served, free_port
from .test_browser import SHOTS, browser, enter, expect

HERE, DESK, PHONE = "127.0.0.1", "192.168.1.5", "192.168.1.9"


@pytest.fixture
def door(tmp_path):
    """A CalHarness, and how it looks from another computer."""
    running, seen = [], {"client": HERE, "server": HERE}

    def start(**config):
        port = free_port()
        app = create_app(Config(data_dir=tmp_path, port=port, lm_home=tmp_path / "lm-studio", **config))

        async def served(scope, receive, send):
            await app(
                {**scope, **{end: (at, port) for end, at in seen.items() if end != "app"}}
                if scope["type"] == "http"
                else scope,
                receive,
                send,
            )

        running.append(Served(served, port))
        seen["app"] = app
        owner = Client(port)
        owner.enter(app.state.api.users.code)
        return port, owner

    yield start, seen
    for served in running:
        served.stop()


def ask(port, method="GET", path="/api/me", host=HERE, body=None, **headers):
    name = f"{host}:{port}"
    http = Client(port).http
    return http.request(
        method,
        path,
        headers={"Host": name, "Origin": f"http://{name}", **{k.replace("_", "-"): v for k, v in headers.items()}},
        **({"json": body or {}} if method != "GET" else {}),
    )


def test_others_in_the_network_sign_in_like_everyone(door):
    start, seen = door
    port, _ = start(host="0.0.0.0")
    seen.update(client=PHONE, server=DESK)
    for name in (DESK, "desk", "DESK.local", "chat.home.example"):
        assert (
            ask(port, host=name).json()["user"] is None and ask(port, path="/api/chats", host=name).status_code == 401
        )
    entered = ask(port, "POST", "/api/session", DESK, {"login": MAIL, "password": PASSWORD})
    cookie = entered.headers["set-cookie"].split(";")[0]
    assert ask(port, path="/api/chats", host=DESK, Cookie=cookie).status_code == 200
    assert ask(port, "POST", "/api/chats", DESK, Cookie=cookie, Origin="http://evil.example").status_code == 403


def test_the_ticket_of_the_start(door):
    start, seen = door
    port, owner = start(host="0.0.0.0", auto_login="sam@example.com")
    accounts = seen["app"].state.api.users

    def enter(ticket, **headers):
        return ask(port, "POST", "/api/session/ticket", body={"ticket": ticket}, **headers)

    assert enter(accounts.new_ticket()).status_code == 403  # There is no Sam yet.
    sam = owner.call("POST", "/api/users", {"name": "Sam", "email": "sam@example.com", "password": PASSWORD})["id"]
    ticket = accounts.new_ticket()
    for wrong in ("", None, ticket[:-1], accounts.ticket[0]):
        assert enter(wrong).status_code == 403
    assert enter(ticket, Origin="http://evil.example").status_code == 403
    entered = enter(ticket)
    assert ask(port, Cookie=entered.headers["set-cookie"].split(";")[0]).json()["user"]["name"] == "Sam"
    assert enter(ticket).status_code == 403  # Once.
    late = accounts.new_ticket()
    assert 29 < accounts.ticket[1] - time.monotonic() <= 30
    accounts.ticket = (accounts.ticket[0], time.monotonic() - 1)
    assert enter(late).status_code == 403
    last = accounts.new_ticket()
    owner.call("PATCH", f"/api/users/{sam}", {"off": True})
    assert enter(last).status_code == 403


def test_who_is_signed_in_at_the_start(door):
    start, seen = door
    _, owner = start(auto_login="")
    sam = owner.call("POST", "/api/users", {"name": "Sam", "email": "sam@example.com", "password": PASSWORD})["id"]
    accounts = seen["app"].state.api.users
    owner.call("PATCH", "/api/users/first", {"name": "Someone new", "email": "new@example.com"})
    for named, who in (
        ("", "first"),
        ("sam", sam),
        ("SAM@example.com", sam),
        (MAIL, None),
        ("1", "first"),
        ("0", "first"),
        ("2", sam),
        (sam, sam),
        ("first", "first"),
        ("3", None),
        ("x", None),
    ):
        accounts.auto = named
        assert (accounts.auto_user() or {}).get("id") == who, named
    accounts.auto = None
    assert accounts.auto_user() is None


def test_the_start_lists_every_address(monkeypatch, tmp_path):
    from server import app as main

    monkeypatch.setattr(main, "in_network", lambda host: [DESK, "10.0.0.2"] if host == "0.0.0.0" else [host])
    monkeypatch.setattr(main.socket, "gethostname", lambda: "Desk")
    at = lambda **config: [a for a, _ in main.addresses(Config(data_dir=tmp_path, port=80, https_port=443, **config))]  # noqa: E731
    here = ["http://127.0.0.1:80", "http://localhost:80"]
    assert at(host=HERE) == here
    assert at(host="0.0.0.0") == [*here, f"http://{DESK}:80", "http://10.0.0.2:80", "http://desk:80"] and at(
        host=DESK
    ) == [*here, f"http://{DESK}:80"]
    assert at(host="0.0.0.0", https=True, https_host="0.0.0.0", https_names=["chat.lan"]) == [
        *here,
        "https://localhost:443",
        f"https://{DESK}:443",
        "https://10.0.0.2:443",
        "https://desk:443",
        "https://chat.lan:443",
    ]
    assert at(host=HERE, share_port=8770, share_domain="share.example.com", share_https=True) == [
        *here,
        "https://share.example.com",
    ]


def test_without_a_ticket_nobody_gets_in(door):
    """Wherever the request comes from, and whatever it says about that."""
    start, _ = door
    port, _ = start(auto_login="")
    for more in ({}, {"X_Forwarded_For": HERE}, {"Forwarded": "for=127.0.0.1"}):
        assert (
            ask(port, path="/api/chats", **more).status_code == 401
            and ask(port, "POST", "/api/session/ticket", **more).status_code == 403
        )


def test_the_env_file(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("")
    monkeypatch.setenv("CALHARNESS_ENV", str(tmp_path / ".env"))  # Not the one of whoever runs the tests.

    def config(**given):
        for key in ("HOST", "HTTP_HOST", "HTTPS_HOST", "AUTO_LOGIN", "AUTO_LOGIN_USER", "AUTO_LOGIN_USER_ID"):
            monkeypatch.setenv(f"CALHARNESS_{key}", given.get(key, ""))
        return Config(data_dir=tmp_path)

    assert (config().host, listening(config().host), config().auto_login) == (HERE, HERE, None)
    assert (
        listening(config(HOST="0.0.0.0").host) == "0.0.0.0"
        and config(HOST="localhost").host == HERE
        and listening(config(HOST=DESK).host) == [HERE, DESK]
    )
    assert (
        config(AUTO_LOGIN="1").auto_login == ""
        and config(AUTO_LOGIN="1", AUTO_LOGIN_USER="sam").auto_login == "sam"
        and config(AUTO_LOGIN_USER="sam").auto_login is None
    )
    assert (
        config(AUTO_LOGIN="1", AUTO_LOGIN_USER="sam", AUTO_LOGIN_USER_ID="1").auto_login == "1"
    )  # Two older names, which still count: this one and HOST.
    for wrong in ({"HOST": "my-pc"}, {"AUTO_LOGIN": "sam"}):
        with pytest.raises(SystemExit):
            config(**wrong)


def test_the_pages_that_open_at_the_start(door, browser, tmp_path):
    start, seen = door
    port, owner = start(auto_login="")
    base, accounts = f"http://127.0.0.1:{port}", seen["app"].state.api.users
    context = browser.new_context(viewport={"width": 1100, "height": 900})
    try:
        page = context.new_page()
        ticket = accounts.new_ticket()
        page.goto(f"{base}/#ticket={ticket}")
        expect(page.get_by_role("button", name=re.compile("^Signed in as Me"))).to_be_visible()
        assert ticket not in page.url
        page.get_by_role("button", name=re.compile("^Signed in as Me")).click()
        page.get_by_role("menuitem", name="Sign out").click()
        expect(page.get_by_text("Welcome back")).to_be_visible()
        page.goto("about:blank")
        page.goto(f"{base}/#ticket={ticket}")  # It was used.
        expect(page.get_by_label("Password")).to_be_visible()
        # One from before there had to be an account keeps its chats.
        chat = owner.new_chat()
        accounts.rows["first"]["password"] = None
        page.goto("about:blank")
        page.goto(base)
        expect(page.get_by_role("heading", name="Your account")).to_be_visible()
        for label, value in (
            ("Code", "wrong"),
            ("Full name", "Sam Doe"),
            ("Email", "sam@example.com"),
            ("Password", PASSWORD),
            ("Password once more", PASSWORD),
        ):
            page.get_by_label(label, exact=label == "Password once more").first.fill(value)
        page.get_by_role("button", name="Create my account").click()
        expect(page.get_by_role("alert")).to_contain_text("not the code")
        # The page that CalHarness opens knows it, and asks only when it is an old one.
        page.goto("about:blank")
        page.goto(f"{base}/#setup=OLD1-CODE-HERE")
        for label, value in (
            ("Full name", "Sam Doe"),
            ("Email", "sam@example.com"),
            ("Password", PASSWORD),
            ("Password once more", PASSWORD),
        ):
            page.get_by_label(label, exact=label == "Password once more").first.fill(value)
        expect(page.get_by_label("Code")).to_have_count(0)
        page.get_by_role("button", name="Create my account").click()
        expect(page.get_by_label("Code")).to_have_value("")
        page.screenshot(path=SHOTS / "setup-code.png")
        page.screenshot(path=SHOTS / "setup-code.png")
        page.get_by_label("Code").fill(accounts.code)
        page.get_by_role("button", name="Create my account").click()
        expect(page.get_by_role("button", name=re.compile("^Signed in as Sam Doe"))).to_be_visible()
        assert any(c["id"] == chat for c in page.evaluate("fetch('/api/chats').then(r => r.json())"))
    finally:
        context.close()


def test_only_the_user_allows_the_auto_login(door, capsys):
    start, seen = door
    port, owner = start(auto_login="sam@example.com")
    accounts = seen["app"].state.api.users
    sam = owner.call("POST", "/api/users", {"name": "Sam", "email": "sam@example.com", "password": PASSWORD})["id"]
    cookie = (
        ask(port, "POST", "/api/session/ticket", body={"ticket": accounts.new_ticket()})
        .headers["set-cookie"]
        .split(";")[0]
    )
    assert ask(port, Cookie=cookie).json()["user"]["auto_login"] is True
    before = accounts.new_ticket()
    assert ask(port, "PATCH", f"/api/users/{sam}", body={"auto_login": False}, Cookie=cookie).status_code == 200
    assert ask(port, Cookie=cookie).json()["user"]["auto_login"] is False
    # Also not with a ticket from before, and whoever wrote the .env file cannot switch it on again.
    assert ask(port, "POST", "/api/session/ticket", body={"ticket": before}).status_code == 403
    assert ask(port, "POST", "/api/session/ticket", body={"ticket": accounts.new_ticket()}).status_code == 403
    with pytest.raises(Exception, match="403|Only this user"):
        owner.call("PATCH", f"/api/users/{sam}", {"auto_login": True})
    owner.call("PATCH", f"/api/users/{sam}", {"name": "Samuel"})
    assert accounts.auto_user() is None and accounts.auto_named()["id"] == sam
    assert "auto_login" not in next(u for u in owner.call("GET", "/api/users")["users"] if u["id"] == sam)
    assert ask(port, "POST", "/api/session", body={"login": "sam@example.com", "password": PASSWORD}).status_code == 200


def test_copying_without_https(browser, client):
    """At an address of the network browsers give no clipboard. The page falls back to the old way."""
    context = browser.new_context()
    context.add_init_script("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
    context.add_init_script(
        "document.addEventListener('copy', () => { window.copied = document.activeElement.value; })"
    )
    enter(context, client)
    chat = client.new_chat()
    client.send(chat, "hello there")
    try:
        page = context.new_page()
        page.goto(f"{client.base}/#/chat/{chat}")
        page.get_by_role("button", name=re.compile("^Copy")).first.click()
        page.wait_for_function("window.copied")
        assert "hello there" in page.evaluate("window.copied")
    finally:
        context.close()


def test_what_is_open_without_signing_in(door):
    """Everything else needs a session. Whoever adds something here has to say why it is safe for everyone on the internet."""
    start, seen = door
    port, _ = start()
    assert {route for route, rule in RULES.items() if rule == "open"} == {
        ("GET", "/"),
        ("GET", "/live"),
        ("GET", "/{path:path}"),
        ("GET", "/view/{chat}/{message}/{block}"),  # The page, without anything of anyone.
        ("GET", "/api/me"),
        ("POST", "/api/setup"),
        ("POST", "/api/session"),
        (
            "DELETE",
            "/api/session",
        ),  # Ends only the session of the cookie, also while it is locked. Without one it is refused.
        ("POST", "/api/session/unlock"),  # Only a locked session, by its cookie and the password.
        ("POST", "/api/session/ticket"),
        ("POST", "/api/session/resume"),
        ("POST", "/api/invite"),
        ("POST", "/api/invite/use"),  # Only with 256 random bits, once and for 48 hours.
        ("POST", "/api/register"),  # Off until an administrator allows it. Never more than an ordinary account.
        (
            "GET",
            "/calharness.crt",
        ),  # The certificate a device has to trust, without its key. Everyone who connects is shown it.
        ("GET", "/app.webmanifest"),  # The name on the sign-in page and the icons, to install the page as an app.
        ("GET", "/s/{token}"),
        ("GET", "/api/s/{token}"),
        ("POST", "/api/s/{token}"),
        ("GET", "/api/s/{token}/media/{name}"),
        ("GET", "/api/s/{token}/picture/{at}"),
        ("GET", "/api/s/{token}/sealed/{name}"),
        ("GET", "/api/s/{token}/file"),  # links.py asks for what the link needs.
    }
    # And really asked, each of them.
    for (method, path), rule in RULES.items():
        if rule != "open":
            assert ask(port, method, re.sub(r"\{\w+(:\w+)?\}", "x", path)).status_code == 401, (method, path)
