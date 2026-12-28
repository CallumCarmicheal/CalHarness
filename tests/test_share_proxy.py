"""A port for shared links alone, which a reverse proxy of the user's own leads to."""

from __future__ import annotations

import base64
import re
import ssl

import httpx2
import pytest

from server.app import create_app, secured
from server.config import Config

from .conftest import Client, Served, free_port
from .fake_mcp import png
from .test_browser import SHOTS, browser, expect  # noqa: F401
from .test_links import link
from .test_users import visitor

NAME = "share.example.com"


@pytest.fixture
def proxied(tmp_path, fake):
    running = []

    def start(**more) -> Client:
        port = free_port()
        served = Served(
            create_app(
                Config(
                    **{
                        "data_dir": tmp_path,
                        "port": port,
                        "lm_home": tmp_path / "lm-studio",
                        "share_port": free_port(),
                        "share_domain": NAME,
                        **more,
                    }
                )
            ),
            port,
        )
        running.append(served)
        client = Client(port)
        client.served = served
        client.enter(served.app.state.api.users.code)
        client.call(
            "PATCH",
            "/api/admin/settings",
            {
                "lmstudio_url": f"http://127.0.0.1:{fake.port}/v1",
                "smart_titles": False,
                "suggestions": False,
                "recaps": False,
                "summaries": False,
            },
        )
        return client

    yield start
    for served in running:
        if served.thread.is_alive():
            served.stop()


def through(client, name=NAME, scheme="https", **headers) -> httpx2.Client:
    return httpx2.Client(
        base_url=f"http://127.0.0.1:{client.served.app.state.api.proxied.door.port}",
        headers={"Host": name, "Origin": f"{scheme}://{name}", "X-Forwarded-For": "203.0.113.9", **headers},
        timeout=10,
        trust_env=False,
    )


def chat_in(client) -> str:
    id = client.new_chat()
    client.send(
        id,
        "hello",
        attachments=[
            client.call("POST", "/api/attachments", {"name": "a.png", "data": base64.b64encode(png()).decode()})
        ],
    )
    client.call("PATCH", f"/api/chats/{id}", {"title": "A plan"})
    return id


def put(client, token, on=True, expect=200):
    return client.call("POST", f"/api/links/{token}/proxy", {"on": on}, expect=expect)


def test_only_what_was_opened_there(proxied):
    client = proxied()
    chat = chat_in(client)
    one, two = link(client, chat), link(client, chat)
    assert client.call("GET", "/api/links")["proxy"] == f"https://{NAME}"
    with through(client) as web:
        assert web.get(f"/api/s/{one}").status_code == 404
        assert {l["token"]: l["at_proxy"] for l in put(client, one)["links"]} == {
            one: f"https://{NAME}/s/{one}",
            two: None,
        }
        copy = web.get(f"/api/s/{one}").json()["copy"]
        assert copy["title"] == "A plan" and web.get(next(iter(copy["given"].values()))).status_code == 200
        assert web.get(f"/s/{one}").status_code == 200 and "noindex" in web.get(f"/s/{one}").headers["x-robots-tag"]
        cookie = {
            "Cookie": "; ".join(f"{k}={v}" for k, v in client.http.cookies.items())
        }  # The session counts for nothing there.
        for path in (
            f"/api/s/{two}",
            "/",
            "/api/me",
            "/api/chats",
            f"/api/chats/{chat}",
            "/api/links",
            "/api/settings",
            "/index.html",
            "/assets/%2e%2e/index.html",
        ):
            assert web.get(path, headers=cookie).status_code == 404, path
        for method, path in (
            ("POST", "/api/session"),
            ("POST", "/api/setup"),
            ("DELETE", f"/api/links/{one}"),
            ("POST", "/api/chats"),
        ):
            assert web.request(method, path, json={}, headers=cookie).status_code in (404, 405), path
        assert web.get(f"/api/s/{one}", headers={"Host": "127.0.0.1:8770"}).status_code == 421
        put(client, one, False)
        assert web.get(f"/api/s/{one}").status_code == 404
    login = link(client, chat, access="login")
    put(client, login, expect=400)
    put(client, one)
    client.call("PATCH", f"/api/links/{one}", {"access": "login"})
    assert not [l for l in client.call("GET", "/api/links")["links"] if l["at_proxy"]]
    sam = visitor(client, "Sam", computer=False)
    assert sam.http.post(f"/api/links/{link(sam, chat_in(sam))}/proxy", json={"on": True}).status_code == 403


def test_it_stays_after_a_restart_with_its_visits(proxied):
    client = proxied()
    token = link(client, chat_in(client))
    put(client, token)
    client.served.stop()
    client = proxied()
    with through(client) as web:
        assert web.get(f"/api/s/{token}").status_code == 200
    client.served.stop()  # Writes what is left.
    client = proxied()
    found = client.call("GET", f"/api/links/{token}/visits")
    assert found["sums"]["open"] == 1 and found["visits"][0]["outside"]


@pytest.mark.parametrize("https", [True, False])
def test_a_password_with_and_without_https(proxied, https):
    client = proxied(share_https=https)
    token, scheme = link(client, chat_in(client), password="open sesame"), "https" if https else "http"
    assert put(client, token)["links"][0]["at_proxy"].startswith(f"{scheme}://{NAME}/s/")
    with through(client, scheme=scheme) as web:
        assert web.get(f"/api/s/{token}").json() == {"wants": "password"}
        assert (
            web.post(
                f"/api/s/{token}",
                json={"password": "open sesame"},
                headers={"Origin": f"{'http' if https else 'https'}://{NAME}"},
            ).status_code
            == 403
        )
        entered = web.post(f"/api/s/{token}", json={"password": "open sesame"})
        given = entered.headers["set-cookie"]
        assert entered.status_code == 200 and ("; Secure" in given) == https and "HttpOnly" in given
        assert "copy" in web.get(f"/api/s/{token}", headers={"Cookie": given.split(";")[0]}).json()


@pytest.mark.parametrize("both", [False, True])
def test_https_from_the_proxy_to_here(proxied, tmp_path, both):
    """For a proxy on another computer. With HTTPS for the network too, both use one certificate."""
    client = proxied(share_proxy_https=True, https=both)
    token = link(client, chat_in(client), password="open sesame")
    put(client, token)
    folder, port = tmp_path / "https", client.served.app.state.api.proxied.door.port
    trusting = ssl.create_default_context(cafile=str(folder / "authority.crt"))
    more = {"headers": {"Host": NAME, "Origin": f"https://{NAME}"}, "timeout": 10, "trust_env": False}
    with httpx2.Client(base_url=f"https://127.0.0.1:{port}", verify=trusting, **more) as web:
        assert web.get(f"/s/{token}").status_code == 200 and web.get("/api/me").status_code == 404
        entered = web.post(f"/api/s/{token}", json={"password": "open sesame"})
        assert entered.status_code == 200 and "; Secure" in entered.headers["set-cookie"]
        assert web.get(f"/api/s/{token}", headers={"Host": "127.0.0.1"}).status_code == 421
    with httpx2.Client(**more) as web, pytest.raises(httpx2.TransportError):
        web.get(f"http://127.0.0.1:{port}/s/{token}")
    # Its public name is not in the certificate, or every device would have to trust a new one.
    config, before = client.served.app.state.api.config, (folder / "authority.crt").read_bytes()
    secured(config)
    assert (folder / "authority.crt").read_bytes() == before and NAME not in ssl._ssl._test_decode_cert(
        str(folder / "server.crt")
    ).__repr__()


def test_without_one_and_with_a_port_in_use(client, proxied):
    assert client.call("GET", "/api/links")["proxy"] is None
    put(client, link(client, chat_in(client)), expect=400)
    other = proxied(share_port=client.served.port)  # The rest works.
    assert other.call("GET", "/api/links")["proxy"] is None


def test_how_it_is_written(monkeypatch):
    def read(**given):
        for key in ("PORT", "URL", "PROXY_HTTPS", "DOMAIN", "HTTPS", "USE_HTTPS", "HOST"):
            monkeypatch.setenv(f"CALHARNESS_SHARE_{key}", given.get(key, ""))
        return Config()

    assert (
        read().share_address is None
        and not read().share_proxy_https
        and read(PORT="8770", DOMAIN=NAME, USE_HTTPS="true").share_proxy_https
    )
    assert (
        read(PORT="8770", URL=NAME, PROXY_HTTPS="1").share_proxy_https
        and read(PORT="8770", URL=NAME).share_address == f"https://{NAME}"
    )
    assert (
        read(PORT="8770", URL="http://share.example.com:80/").share_address == "http://share.example.com"
        and read(PORT="8770", URL="https://share.example.com:8443").share_domain == "share.example.com:8443"
    )
    with pytest.raises(SystemExit, match="SHARE_URL"):
        read(PORT="8770", URL="https://share.example.com/path")
    # Names from before still count.
    assert read(PORT="8770", DOMAIN="https://Share.Example.com/").share_address == "https://share.example.com"
    assert read(PORT="8770", DOMAIN="share.example.com:443").share_domain == "share.example.com"
    assert (
        read(PORT="8770", DOMAIN="share.example.com:8080", HTTPS="0").share_address == "http://share.example.com:8080"
    )
    assert read(PORT="8770", DOMAIN="bücher.example").share_domain == "xn--bcher-kva.example"
    for bad in (
        {"PORT": "8770"},
        {"PORT": "8765", "DOMAIN": NAME},
        {"PORT": "x", "DOMAIN": NAME},
        {"PORT": "8770", "DOMAIN": "a b"},
        {"PORT": "8770", "DOMAIN": NAME, "HOST": "here"},
        {"PORT": "8770", "DOMAIN": NAME, "HTTPS": "maybe"},
    ):
        with pytest.raises(SystemExit):
            read(**bad)


def test_in_the_page(browser, proxied, monkeypatch):  # noqa: F811
    port = free_port()
    client = proxied(
        share_port=port, share_domain=f"share.localhost:{port}", share_https=False
    )  # Browsers find such names at this computer.
    chat = chat_in(client)
    context = browser.new_context(viewport={"width": 1400, "height": 1000})
    context.grant_permissions(["clipboard-read", "clipboard-write"], origin=client.base)
    context.add_cookies([{"name": k, "value": v, "url": client.base} for k, v in client.http.cookies.items()])
    page = context.new_page()
    page.goto(f"{client.base}/#/chat/{chat}")
    page.get_by_role("button", name="Share this chat").click()
    box = page.get_by_role("dialog", name="Share “A plan”")
    box.get_by_role("button", name="Add a new one").click()
    box.get_by_label("Open to the internet").check()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "share-proxy-new.png")
    box.get_by_role("button", name="Make a link").click()
    there = box.locator(".public-link a")
    expect(there).to_contain_text(f"share.localhost:{port}/s/")
    address = there.get_attribute("href")
    assert page.evaluate("navigator.clipboard.readText()") == address
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "share-proxy.png")
    other = browser.new_context().new_page()
    other.goto(address)
    expect(other.get_by_role("heading", name="A plan")).to_be_visible()
    expect(other.locator(".attachments img")).to_be_visible()
    box.get_by_role("button", name="Close it there").click()
    expect(there).to_have_count(0)
    other.reload()
    expect(other.get_by_role("heading", name="A plan")).to_have_count(0)
    expect(box.get_by_role("button", name=re.compile("through Cloudflare"))).to_be_visible()
    box.get_by_role("button", name="Open it to the internet at share.localhost").click()
    expect(there).to_be_visible()
