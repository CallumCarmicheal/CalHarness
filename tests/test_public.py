"""The doors besides the one on this computer: single links for everyone, and all of CalHarness for a tunnel of the user's own."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import threading
import time
from pathlib import Path

import httpx2
import psutil
import pytest

from server import public
from server.config import Config

from .test_links import chat, link  # noqa: F401
from .test_users import PASSWORD, account, visitor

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
    return httpx2.Client(base_url=f"http://127.0.0.1:{app.state.api.public.door.port}", headers={"Host": host, "Origin": f"https://{host}", "Cf-Connecting-Ip": "203.0.113.9"}, timeout=10, trust_env=False)


def test_only_the_links_that_were_opened(app, client, chat, cloudflared):  # noqa: F811
    one, two = link(client, chat), link(client, chat)
    shown = {l["token"]: l["public"] for l in publish(client, one)["links"]}
    assert shown == {one: f"https://{HOST}/s/{one}", two: None}
    with outside(app) as web:
        assert web.get(f"/api/s/{one}").json()["copy"]["title"] == "A plan"
        page = web.get(f"/s/{one}")
        assert page.status_code == 200 and "script-src 'self'" in page.headers["content-security-policy"] and "noindex" in page.headers["x-robots-tag"]
        script = page.text.split('src="/assets/')[1].split('"')[0]
        assert web.get(f"/assets/{script}").status_code == 200 and web.get("/icon.svg").status_code == 200
        assert "sandbox" in web.get("/live").headers["content-security-policy"]
        for path in (f"/api/s/{two}", f"/s/{two}", "/s/other", "/", "/index.html", "/copy.html", "/api/me", "/api/chats", f"/api/chats/{chat}", "/api/links", "/api/settings", "/api/status", "/assets/../index.html",
                     "/assets/%2e%2e/index.html", "/assets/..%2f..%2f..%2frequirements.txt", "/api/monitor/events", "/api/local-image?path=C:/x.png"):
            assert web.get(path).status_code == 404, path
        for method, path in (("POST", "/api/chats"), ("DELETE", f"/api/chats/{chat}"), ("DELETE", f"/api/links/{one}"), ("POST", f"/api/links/{two}/public"), ("POST", "/api/session"), ("PUT", f"/api/s/{one}")):
            assert web.request(method, path, json={"on": True}).status_code in (404, 405), path
        assert web.get(f"/api/s/{one}", headers={"Host": f"127.0.0.1:{client.served.port}"}).status_code == 421
        assert web.post(f"/api/s/{one}", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
    started = cloudflared()
    assert len(started) == 1 and started[0]["token"] is None and started[0]["args"][:3] == ["tunnel", "--config", str(app.state.api.config.data_dir / "cloudflared-empty.yml")]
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
    token = link(client, chat, access="password", password="open sesame")
    publish(client, token)
    with outside(app) as web:
        assert web.get(f"/api/s/{token}").json() == {"wants": "password"}
        assert web.post(f"/api/s/{token}", json={"password": "wrong"}).status_code == 403
        entered = web.post(f"/api/s/{token}", json={"password": "open sesame"})
        assert entered.status_code == 200 and "; Secure" in entered.headers["set-cookie"] and "HttpOnly" in entered.headers["set-cookie"]
        cookie = entered.headers["set-cookie"].split(";")[0]
        assert "copy" in web.get(f"/api/s/{token}", headers={"Cookie": cookie}).json()


def test_who_may_and_what_cannot(app, client, chat, cloudflared):  # noqa: F811
    account(client)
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


class Own:
    """The listener for the user's own tunnel, on a loop of its own."""

    def __init__(self, app, server):
        self.loop = server.server.servers[0].get_loop()
        self.door = asyncio.run_coroutine_threadsafe(self._open(app), self.loop).result(10)

    @staticmethod
    async def _open(app):
        door = public.Door(public.Outside(app, "chat.example.com", lambda: app.state.api.users.alone))
        await door.open()
        return door

    def close(self):
        asyncio.run_coroutine_threadsafe(self.door.close(), self.loop).result(10)


def test_all_of_it_through_a_tunnel_of_ones_own(app, client):
    own = Own(app, client.served)
    try:
        headers = {"Host": "chat.example.com", "Origin": "https://chat.example.com", "Cf-Connecting-Ip": "203.0.113.9"}
        with httpx2.Client(base_url=f"http://127.0.0.1:{own.door.port}", headers=headers, timeout=10, trust_env=False) as web:
            assert web.get("/api/me").status_code == 403 and "password first" in web.get("/").json()["error"]  # Nobody has to sign in yet.
            account(client)
            assert web.get("/").status_code == 200 and web.get("/api/me").json()["user"] is None and web.get("/api/chats").status_code == 401
            entered = web.post("/api/session", json={"login": "me@example.com", "password": PASSWORD})
            assert entered.status_code == 200 and all("; Secure" in c for c in entered.headers.get_list("set-cookie"))
            cookie = {"Cookie": entered.headers["set-cookie"].split(";")[0]}
            assert web.get("/api/settings", headers=cookie).status_code == 200
            assert web.post("/api/chats", json={}, headers={**cookie, "Origin": "http://chat.example.com"}).status_code == 403
            assert web.get("/api/me", headers={"Host": f"127.0.0.1:{client.served.port}"}).status_code == 421
            assert web.get("/api/me", headers={"Host": "other.example.com"}).status_code == 421
        # Led to the port of the page by mistake, a tunnel gets nothing.
        for more in ({"Cf-Connecting-Ip": "203.0.113.9"}, {"Cf-Ray": "1"}, {"Host": "chat.example.com"}):
            assert client.http.get("/api/me", headers=more).status_code == 421
    finally:
        own.close()


def test_the_address_from_the_env_file(monkeypatch, tmp_path):
    for given, kept in (("https://Chat.Example.com/", "chat.example.com"), ("", "")):
        monkeypatch.setenv("CALHARNESS_OUTSIDE", given)
        monkeypatch.setenv("CALHARNESS_PORT", "9000")
        assert (Config(data_dir=tmp_path).outside, Config(data_dir=tmp_path).outside_port) == (kept, 9001)
    monkeypatch.setenv("CALHARNESS_OUTSIDE", "chat example")
    with pytest.raises(SystemExit):
        Config(data_dir=tmp_path)
