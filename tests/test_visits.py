"""Who opened a shared link, as its owner sees it."""

from __future__ import annotations

import re
import sqlite3
import time

import pytest

from server import visits

from .test_browser import SHOTS, browser, expect, page  # noqa: F401
from .test_links import chat, link, opened  # noqa: F401
from .test_public import HOST, app, cloudflared, outside, publish  # noqa: F401
from .test_users import visitor

PHONE = "Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 Chrome/140.0 Mobile Safari/537.36"


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(visits, "SOON", 0.05)


def seen_by(client, token, ready):
    for _ in range(60):
        if ready(found := client.call("GET", f"/api/links/{token}/visits")):
            return found
        time.sleep(0.05)
    raise AssertionError(found)


def test_what_counts(client, chat, tmp_path):  # noqa: F811
    bob, stranger = visitor(client, "Bob"), visitor(client)
    token = link(client, chat, password="tell nobody")
    opened(client, token)  # The owner.
    opened(stranger, token)  # Only as far as the password.
    for guess in ("no", "nope"):
        stranger.call("POST", f"/api/s/{token}", {"password": guess}, expect=403)
    for who in (stranger, bob):
        who.http.headers["User-Agent"] = PHONE
        who.call("POST", f"/api/s/{token}", {"password": "tell nobody"})
        for _ in range(3):  # One visit.
            opened(who, token)
    found = seen_by(client, token, lambda f: f["sums"]["open"] == 2)
    assert found["sums"] == {"open": 2, "wrong": 2, "download": 0, "over": 0, "preview": 0}
    assert [(v["kind"], v["user"], v["browser"], v["count"]) for v in found["visits"] if v["kind"] == "open"] == [
        ("open", "Bob", "Chrome on Android", 1),
        ("open", None, "Chrome on Android", 1),
    ]
    assert (
        [v["count"] for v in found["visits"] if v["kind"] == "wrong"] == [2]
        and found["days"][-1]["count"] == 2
        and len(found["days"]) == 30
    )
    row = client.call("GET", "/api/links")["links"][0]
    assert row["opened"] == 2 and row["opened_at"] and row["tell"]
    # Nobody else sees it, and no address is kept.
    for path in ("visits", "seen"):
        bob.call("GET" if path == "visits" else "POST", f"/api/links/{token}/{path}", expect=404)
    assert bob.call("GET", "/api/links/news") == {"news": []}
    db = sqlite3.connect(tmp_path / "chat.db")
    assert "127.0.0.1" not in str(db.execute("SELECT * FROM link_visits").fetchall())
    # A card in a chat, and one who comes too late.
    stranger.http.get(
        f"/s/{token}", headers={"User-Agent": "Mozilla/5.0 (compatible; Discordbot/2.0; +https://discordapp.com)"}
    )
    db.execute("UPDATE links SET expires_at = 5")
    db.commit()
    opened(stranger, token, expect=404)
    found = seen_by(client, token, lambda f: f["sums"]["over"] and f["sums"]["preview"])
    assert found["sums"]["open"] == 2
    client.call("DELETE", f"/api/links/{token}")
    assert db.execute("SELECT (SELECT count(*) FROM link_visits) + (SELECT count(*) FROM link_days)").fetchone()[0] == 0


def test_being_told(client, chat):  # noqa: F811
    stranger, token = visitor(client), link(client, chat)
    news = lambda: client.call("GET", "/api/links/news")["news"]
    assert news() == []
    opened(stranger, token)
    seen_by(client, token, lambda f: f["sums"]["open"] == 1)
    [one] = news()
    assert (one["token"], one["name"], one["count"], one["user"], one["outside"], one["target"]) == (
        token,
        "A plan",
        1,
        None,
        False,
        chat,
    )
    assert client.call("POST", f"/api/links/{token}/seen", {}) == {"news": []} and news() == []
    client.call("PATCH", f"/api/links/{token}", {"tell": False})
    client.call("PATCH", f"/api/links/{token}", {"tell": 1}, expect=400)
    stranger.http.headers["User-Agent"] = PHONE  # Somebody else.
    opened(stranger, token)
    seen_by(client, token, lambda f: f["sums"]["open"] == 2)
    assert news() == []


def test_a_file_and_from_outside(client, app, cloudflared, chat):  # noqa: F811
    file = client.call("POST", "/api/library", {"name": "Plan.md", "text": "Plan"})["id"]
    one, two = link(client, file, kind="file"), link(client, chat)
    stranger = visitor(client)
    opened(stranger, one)
    stranger.http.get(f"/api/s/{one}/file")
    stranger.http.get(f"/api/s/{one}/file", headers={"Sec-Fetch-Dest": "image"})
    found = seen_by(client, one, lambda f: f["sums"]["download"])
    assert found["sums"]["open"] == 1 and found["sums"]["download"] == 1
    publish(client, two)
    with outside(app) as web:
        for address in ("203.0.113.5", "203.0.113.6"):
            assert web.get(f"/api/s/{two}", headers={"CF-Connecting-IP": address}).status_code == 200
    found = seen_by(client, two, lambda f: f["sums"]["open"] == 2)
    assert all(v["outside"] for v in found["visits"]) and "203.0" not in str(found)


def test_old_entries_leave_their_sums(client, chat, tmp_path):  # noqa: F811
    token = link(client, chat)
    opened(visitor(client), token)
    seen_by(client, token, lambda f: f["visits"])
    db = sqlite3.connect(tmp_path / "chat.db")
    db.execute("UPDATE link_visits SET at = 5, last_at = 5")
    db.commit()
    found = client.call("GET", f"/api/links/{token}/visits")
    assert found["visits"] == [] and found["sums"]["open"] == 1


def test_in_the_page(page, client, chat):  # noqa: F811
    bob, stranger, token = visitor(client, "Bob"), visitor(client), link(client, chat)
    page.goto(client.base)
    expect(page.get_by_role("button", name="Nothing waits for you")).to_be_visible()
    for who in (bob, stranger):
        who.http.headers["User-Agent"] = PHONE
        opened(who, token)
    seen_by(client, token, lambda f: f["sums"]["open"] == 2)
    page.reload()
    page.get_by_role("button", name="Shared links were opened").click()
    entry = page.get_by_role("region", name="Waiting for you").get_by_role("button", name=re.compile("A plan"))
    expect(entry).to_contain_text("2 new visits, the last just now: A visitor, Chrome on Android")
    entry.click()
    box = page.get_by_role("dialog", name="Share “A plan”")
    visits_ = box.get_by_role("region", name="Who opened it")
    expect(visits_.locator(".visit-sums")).to_have_text("2 visits")
    expect(visits_.get_by_text("Bob, Chrome on Android")).to_be_visible()
    expect(box.get_by_role("button", name=re.compile("^Opened 2 times, last"))).to_have_attribute(
        "aria-expanded", "true"
    )
    visits_.locator(".visit-days > span").last.hover()
    page.screenshot(path=SHOTS / "link-visits.png")
    visits_.get_by_label("Tell me when it is opened").uncheck()
    expect(page.locator(".alerts").get_by_label("Nothing waits for you")).to_be_attached()
    for _ in range(40):
        if not client.call("GET", "/api/links")["links"][0]["tell"]:
            break
        time.sleep(0.05)
    assert not client.call("GET", "/api/links")["links"][0]["tell"]
    page.set_viewport_size({"width": 420, "height": 800})
    assert box.evaluate("e => e.scrollWidth - e.clientWidth") <= 1
