"""The doors besides the one on this computer: single links for everyone, and all of CalHarness for a tunnel of the user's own."""

from __future__ import annotations

import base64
import json
import sqlite3
import sys
import threading
import time
from pathlib import Path

import httpx2
import psutil
import pytest

from server import public, store

from .fake_mcp import png
from .test_links import change, chat, link  # noqa: F401
from .test_users import PASSWORD, visitor

HOST = "some-quiet-words.trycloudflare.com"


@pytest.fixture
def app(client):
    return client.served.app


@pytest.fixture
def cloudflared(app, tmp_path, monkeypatch):
    log = tmp_path / "cloudflared.log"
    monkeypatch.setenv("FAKE_CLOUDFLARED", str(log))
    monkeypatch.setenv("TUNNEL_TOKEN", "the-users-own")
    app.state.api.public.command = lambda: [sys.executable, str(Path(__file__).parent / "fake_cloudflared.py")]
    app.state.api.public.named = app.state.api.public.found_here = yes
    return lambda: [json.loads(line) for line in log.read_text().splitlines()]


async def yes(host: str) -> bool:
    return True


def test_a_name_that_is_not_known_yet(app, client, chat, cloudflared, monkeypatch):  # noqa: F811
    """The address is only given once the internet knows it, and it is said when this computer does not. A new tunnel keeps the links that are open."""
    door, asked = app.state.api.public, []

    async def named(host):
        asked.append(host)
        return len(asked) > 1

    async def not_here(host):
        assert len(asked) > 1  # Asked too early, it would remember the no.
        return False

    door.named, door.found_here = named, not_here
    one, two = link(client, chat), link(client, chat)
    publish(client, one)
    links = {l["token"]: l for l in publish(client, two)["links"]}
    assert asked == [HOST, HOST] and "VPN" in links[one]["trouble"] and links[two]["public"]
    door.found_here = yes
    links = client.call("POST", f"/api/links/{one}/public", {"on": True, "again": True})["links"]
    assert len(cloudflared()) == 2 and all(l["public"] and not l["trouble"] for l in links)
    assert not psutil.pid_exists(cloudflared()[0]["pid"])
    with outside(app) as web:
        assert web.get(f"/api/s/{one}").status_code == web.get(f"/api/s/{two}").status_code == 200


def publish(client, token, on=True, expect=200):
    return client.call("POST", f"/api/links/{token}/public", {"on": on}, expect=expect)


def outside(app, host=HOST) -> httpx2.Client:
    """Somebody on the internet. What cloudflared passes on comes from this computer, with the name of the address."""
    return httpx2.Client(
        base_url=f"http://127.0.0.1:{app.state.api.public.door.port}",
        headers={"Host": host, "Origin": f"https://{host}", "Cf-Connecting-Ip": "203.0.113.9"},
        timeout=10,
        trust_env=False,
    )


def test_only_the_links_that_were_opened(app, client, chat, cloudflared):  # noqa: F811
    one, two = link(client, chat), link(client, chat)
    shown = {l["token"]: l["public"] for l in publish(client, one)["links"]}
    assert shown == {one: f"https://{HOST}/s/{one}", two: None}
    with outside(app) as web:
        assert web.get(f"/api/s/{one}").json()["copy"]["title"] == "A plan"
        page = web.get(f"/s/{one}")
        assert (
            page.status_code == 200
            and "script-src 'self'" in page.headers["content-security-policy"]
            and "noindex" in page.headers["x-robots-tag"]
        )
        script = page.text.split('src="/assets/')[1].split('"')[0]
        assert web.get(f"/assets/{script}").status_code == 200 and web.get("/icon.svg").status_code == 200
        assert "sandbox" in web.get("/live").headers["content-security-policy"]
        for path in (
            f"/api/s/{two}",
            f"/s/{two}",
            "/s/other",
            "/",
            "/index.html",
            "/copy.html",
            "/api/me",
            "/api/chats",
            f"/api/chats/{chat}",
            "/api/links",
            "/api/settings",
            "/api/status",
            "/assets/../index.html",
            "/assets/%2e%2e/index.html",
            "/assets/..%2f..%2f..%2frequirements.txt",
            "/api/monitor/events",
            "/api/local-image?path=C:/x.png",
        ):
            assert web.get(path).status_code == 404, path
        for method, path in (
            ("POST", "/api/chats"),
            ("DELETE", f"/api/chats/{chat}"),
            ("DELETE", f"/api/links/{one}"),
            ("POST", f"/api/links/{two}/public"),
            ("POST", "/api/session"),
            ("PUT", f"/api/s/{one}"),
        ):
            assert web.request(method, path, json={"on": True}).status_code in (404, 405), path
        assert web.get(f"/api/s/{one}", headers={"Host": f"127.0.0.1:{client.served.port}"}).status_code == 421
        assert web.post(f"/api/s/{one}", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
    started = cloudflared()
    assert (
        len(started) == 1
        and started[0]["token"] is None
        and started[0]["args"][:3]
        == ["tunnel", "--config", str(app.state.api.config.data_dir / "cloudflared-empty.yml")]
    )
    # The second link uses the same address, and the way in is closed after the last one.
    publish(client, two)
    assert len(cloudflared()) == 1
    client.call("DELETE", f"/api/links/{one}")
    with outside(app) as web:
        assert web.get(f"/api/s/{one}").status_code == 404 and web.get(f"/api/s/{two}").status_code == 200
        publish(client, two, on=False)
        with pytest.raises(httpx2.HTTPError):
            web.get(f"/api/s/{two}")
    assert not psutil.pid_exists(started[0]["pid"]) and client.http.get(f"/api/s/{two}").status_code == 200


def test_a_password_counts_also_when_the_owner_opened_it(app, client, chat, cloudflared):  # noqa: F811
    """The listener is started by a request of the owner, who would see it without the password."""
    token = link(client, chat, password="open sesame")
    publish(client, token)
    with outside(app) as web:
        assert web.get(f"/api/s/{token}").json() == {"wants": "password"}
        assert web.post(f"/api/s/{token}", json={"password": "wrong"}).status_code == 403
        entered = web.post(f"/api/s/{token}", json={"password": "open sesame"})
        assert (
            entered.status_code == 200
            and "; Secure" in entered.headers["set-cookie"]
            and "HttpOnly" in entered.headers["set-cookie"]
        )
        cookie = entered.headers["set-cookie"].split(";")[0]
        assert "copy" in web.get(f"/api/s/{token}", headers={"Cookie": cookie}).json()


def test_who_may_and_what_cannot(app, client, chat, cloudflared):  # noqa: F811
    assert "Nobody can sign in" in publish(client, link(client, chat, access="login"), expect=400)["error"]
    token = link(client, chat)
    publish(client, token)
    client.call("PATCH", f"/api/links/{token}", {"access": "login"})
    assert client.call("GET", "/api/links")["links"][0]["public"] is None and not app.state.api.public.door
    sam = visitor(client, "Sam", computer=False)
    own = sam.new_chat()
    sam.send(own, "hello")
    assert sam.http.post(f"/api/links/{link(sam, own)}/public", json={"on": True}).status_code == 403
    assert sam.http.post(f"/api/links/{token}/public", json={"on": True}).status_code == 403


def test_it_ends_with_the_tunnel_and_the_link(app, client, chat, cloudflared, monkeypatch, tmp_path):  # noqa: F811
    token = link(client, chat)
    monkeypatch.setenv("FAKE_CLOUDFLARED_MODE", "refused")
    assert "429 Too Many Requests" in publish(client, token, expect=502)["error"] and not app.state.api.public.door
    monkeypatch.setenv("FAKE_CLOUDFLARED_MODE", "ends")
    publish(client, token)
    wait(lambda: client.call("GET", "/api/links")["links"][0]["public"] is None)
    assert Path(f"{tmp_path / 'cloudflared.log'}.written").exists()  # All it wrote was read.
    monkeypatch.setenv("FAKE_CLOUDFLARED_MODE", "")
    monkeypatch.setattr(public, "LOOK_AGAIN", 0.1)
    publish(client, token)
    db = sqlite3.connect(tmp_path / "chat.db")
    db.execute("UPDATE links SET expires_at = 1")
    db.commit()
    db.close()
    wait(lambda: not app.state.api.public.door)
    wait(lambda: not psutil.pid_exists(cloudflared()[-1]["pid"]))


def wait(done, seconds=10):
    until = time.time() + seconds
    while not done():
        assert time.time() < until
        time.sleep(0.05)


def test_all_of_it_through_a_tunnel_or_proxy_of_ones_own(client):
    """At the ordinary port, under whatever name, and with no more rights than anyone."""
    headers = {
        "Host": "chat.example.com",
        "Origin": "https://chat.example.com",
        "X-Forwarded-For": "127.0.0.1",
        "Cf-Connecting-Ip": "203.0.113.9",
    }
    with httpx2.Client(base_url=client.base, headers=headers, timeout=10, trust_env=False) as web:
        assert (
            web.get("/").status_code == 200
            and web.get("/api/me").json()["user"] is None
            and web.get("/api/chats").status_code == 401
        )
        entered = web.post("/api/session", json={"login": "me@example.com", "password": PASSWORD})
        assert entered.status_code == 200 and all("; Secure" in c for c in entered.headers.get_list("set-cookie"))
        cookie = {"Cookie": entered.headers["set-cookie"].split(";")[0]}
        assert (
            web.get("/api/settings", headers=cookie).status_code == 200
            and web.post("/api/chats", json={}, headers=cookie).status_code < 300
        )
        assert web.post("/api/chats", json={}, headers={**cookie, "Origin": "https://evil.example"}).status_code == 403
        # One that does not pass on the name is told so.
        assert (
            "Host header"
            in web.post("/api/chats", json={}, headers={**cookie, "Host": "127.0.0.1:8765"}).json()["error"]
        )
    # Without HTTPS a cookie that is Secure would never come back.
    plain = client.http.post("/api/session", json={"login": "me@example.com", "password": PASSWORD})
    assert plain.status_code == 200 and "Secure" not in plain.headers["set-cookie"]


def test_a_picture_behind_a_password_for_a_day(app, client, cloudflared, monkeypatch, tmp_path):
    """Only through its own link, only for whoever gave the password, and no longer than a day."""
    folder = tmp_path / "pictures"
    folder.mkdir()
    client.call("PATCH", "/api/settings", {"image_folders": [str(folder)]})

    def shared(colour, **more):
        id = client.new_chat()
        client.send(
            id,
            "look",
            attachments=[
                client.call(
                    "POST", "/api/attachments", {"name": "a.png", "data": base64.b64encode(png(colour)).decode()}
                )
            ],
        )
        of_folder = folder / f"{colour[0]}.png"  # And one of a folder, which gets a number.
        of_folder.write_bytes(png(colour))
        before = client.state(id)
        change(
            tmp_path, before["chat"]["active_leaf_id"], [{"type": "text", "text": f"![x](<{of_folder.as_posix()}>)"}]
        )
        token = link(client, id, **more)
        publish(client, token)
        return token, next(p["url"] for m in before["messages"] for p in m["parts"] if p["type"] == "image").rsplit(
            "/", 1
        )[1]

    (closed, secret), (free, plain) = shared((1, 2, 3), password="tell nobody"), shared((4, 5, 6))
    links = app.state.api.links
    with outside(app) as web:
        assert app.state.api.public.door.port != client.served.port
        assert web.get(f"/api/s/{free}/media/{plain}").status_code == 200
        # Neither from its own link without the password, nor from another one, nor at its ordinary address.
        for path in (
            f"/api/s/{closed}/media/{secret}",
            f"/api/s/{closed}/picture/0",
            f"/api/s/{free}/media/{secret}",
            f"/api/media/{secret}",
            f"/api/s/none/media/{secret}",
        ):
            assert web.get(path).status_code == 404, path

        def enter():
            entered = web.post(f"/api/s/{closed}", json={"password": "tell nobody"})
            given = entered.headers["set-cookie"]
            assert (
                "Max-Age=86400" in given
                and f"Path=/api/s/{closed}" in given
                and "HttpOnly" in given
                and "Secure" in given
            )
            return {"Cookie": given.split(";")[0]}

        def seen(cookie, token=closed):
            both = {
                web.get(f"/api/s/{token}/{which}", headers=cookie).status_code
                for which in (f"media/{secret}", "picture/0" if token == closed else "picture/1")
            }
            assert len(both) == 1  # An address that was copied is asked the same as the page.
            return both.pop()

        cookie = enter()
        web.cookies.clear()
        assert seen(cookie) == 200 and seen({}) == 404 and seen(cookie, free) == 404
        assert "tell nobody" not in str(links.opened) and cookie["Cookie"].split("=")[1] not in str(links.opened)
        now = store.now()
        monkeypatch.setattr(store, "now", lambda: now + 86_400_000 + 5000)
        assert seen(cookie) == 404 and web.get(f"/api/s/{closed}", headers=cookie).json() == {"wants": "password"}
        links._forget()  # As the timer does it, also when nobody comes again. The link itself goes on.
        assert not links.opened and web.get(f"/s/{closed}").status_code == 200
        newer = enter()
        web.cookies.clear()
        assert seen(newer) == 200 and len(links.opened[closed]) == 1  # The one from a day ago is forgotten.
        monkeypatch.undo()
        # It ends with the way in, and does not come back with it.
        publish(client, closed, on=False)
        assert seen(newer) == 404 and closed not in links.opened
        publish(client, closed)
        assert seen(newer) == 404
        last = enter()
        web.cookies.clear()
        client.call("DELETE", f"/api/links/{closed}")
        assert seen(last) == 404 and not links.opened
        web.post(f"/api/s/{free}", json={})  # One without a password has nothing to remember.
        assert not links.opened
