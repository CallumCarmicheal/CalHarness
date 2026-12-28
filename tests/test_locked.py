"""A workspace with a password, seen by a session that did not give it: nothing of it may come out, at any address."""

from __future__ import annotations

import base64
import json
import re
import time

import httpx2
import pytest

from server.users import RULES

from .conftest import Client
from .fake_mcp import png

SECRET = "zanzibar"  # In every name and text there is.


@pytest.fixture
def shut(client, tmp_path):
    """A workspace with something of every kind in it. Open for `client`, not for a second session of the same user."""
    folder = tmp_path / f"{SECRET}-mount"
    folder.mkdir()
    (folder / f"{SECRET}.png").write_bytes(png((7, 8, 9)))
    before = {w["id"] for w in client.call("GET", "/api/workspaces")["workspaces"]}
    work = next(
        w["id"]
        for w in client.call("POST", "/api/workspaces", {"name": "Shut"}, expect=201)["workspaces"]
        if w["id"] not in before
    )
    ids = {"workspace": work}
    client.call("PATCH", f"/api/workspaces/{work}", {"system_prompt": f"About {SECRET}."})
    client.call(
        "POST",
        f"/api/workspaces/{work}/mounts",
        {"path": str(folder), "name": f"{SECRET} files", "access": "r"},
        expect=201,
    )
    client.call("POST", f"/api/workspaces/{work}/folders", {"name": f"{SECRET} folder"}, expect=201)
    place = next(w for w in client.call("GET", "/api/workspaces")["workspaces"] if w["id"] == work)
    ids |= {"mount": place["mounts"][0]["id"], "folder": place["folders"][0]["id"]}
    ids["chat"] = client.new_chat(workspace_id=work)
    picture = client.call(
        "POST", "/api/attachments", {"name": f"{SECRET}.png", "data": base64.b64encode(png((1, 2, 3))).decode()}
    )
    ids["message"] = client.send(ids["chat"], f"tell me of {SECRET}", attachments=[picture])
    client.call("PATCH", f"/api/chats/{ids['chat']}", {"title": f"The {SECRET} plan"})
    ids["item"] = client.call(
        "POST", f"/api/library?workspace={work}", {"name": f"{SECRET}.md", "text": f"# {SECRET}"}, expect=201
    )["id"]
    ids["token"] = client.call(
        "POST", "/api/links", {"kind": "chat", "target": ids["chat"], "access": "login"}, expect=201
    )["token"]
    client.call("PUT", f"/api/workspaces/{work}/password", {"password": "pw"})
    other = Client(client.served.port)
    other.enter("")
    return ids | {"picture": picture["url"], "file": (folder / f"{SECRET}.png").as_posix()}, other


def test_no_address_tells_anything(client, shut):
    ids, other = shut
    names = {
        "name": ids["picture"].rsplit("/", 1)[1],
        "message": ids["message"],
        "chat": ids["chat"],
        "kind": "chat",
        "at": "0",
        "token": ids["token"],
        "block": "0",
        "extra": "x",
        "file": "ui.js",
        "user": "default",
    }
    asked = 0
    for method, route in RULES:
        if method != "GET" or route.startswith(("/s/", "/api/s/")):  # A link was made to be opened by others.
            continue
        for id in ids.values():
            path = re.sub(
                r"\{(\w+)(:\w+)?\}",
                lambda m: (
                    id
                    if m[1] == "id"
                    else {"kind": "workspace" if "shares" in route else "json"}.get(m[1]) or names.get(m[1], "x")
                ),
                route,
            )
            for more in ("", f"?workspace={ids['workspace']}&q={SECRET}&kind=chat&target={ids['chat']}"):
                with other.http.stream("GET", path + more, timeout=5) as r:
                    if "event-stream" in r.headers.get("content-type", ""):
                        text = next((line for line in r.iter_lines() if line.startswith("data:")), "")
                    else:
                        text = r.read().decode("utf-8", "replace")
                asked += 1
                told = text.replace(f"q={SECRET}", "")
                assert SECRET not in told.lower(), (path + more, told[:300])
            if "{id}" not in route:
                break
    assert asked > 100
    # The same session gets all of it with the password.
    other.call("POST", f"/api/workspaces/{ids['workspace']}/unlock", {"password": "pw"})
    assert SECRET in json.dumps(other.state(ids["chat"]))


def test_not_even_how_much_is_in_it(client, shut):
    ids, other = shut
    client.call("PATCH", f"/api/workspaces/{ids['workspace']}", {"defaults": {"model": "secret-model"}})
    row = next(w for w in other.call("GET", "/api/workspaces")["workspaces"] if w["id"] == ids["workspace"])
    assert {k: v for k, v in row.items() if v not in (None, [], {}, "", False)}.keys() == {
        "id",
        "name",
        "position",
        "created_at",
        "level",
        "has_password",
        "locked",
    }, row
    assert not [c for c in other.call("GET", "/api/chats") if c["workspace_id"] == ids["workspace"]]


def test_its_pictures(client, shut):
    ids, other = shut
    get = lambda who, address, **q: who.http.get(address, params=q)  # noqa: E731
    mine = get(client, ids["picture"])
    assert (
        mine.status_code == 200 and mine.headers["cache-control"] == "no-store"
    )  # The browser keeps none, so it is asked for each time.
    assert get(other, ids["picture"]).status_code == 404
    assert get(client, "/api/local-image", path=ids["file"]).status_code == 200
    assert get(other, "/api/local-image", path=ids["file"]).status_code in (403, 404)
    client.call("POST", f"/api/workspaces/{ids['workspace']}/lock")
    assert get(client, ids["picture"]).status_code == 404  # At once, also for whoever brought it and just saw it.
    assert get(client, "/api/local-image", path=ids["file"]).status_code in (403, 404)
    # One that is also somewhere else stays there.
    free = client.new_chat()
    client.call("POST", f"/api/workspaces/{ids['workspace']}/unlock", {"password": "pw"})
    client.send(free, "again", attachments=[{"type": "image", "url": ids["picture"], "name": "x.png"}])
    client.call("POST", f"/api/workspaces/{ids['workspace']}/lock")
    assert get(client, ids["picture"]).status_code == 200


def test_nothing_can_be_changed_or_taken_out(client, shut):
    ids, other = shut
    work, chat = ids["workspace"], ids["chat"]
    for method, path, body in (
        ("POST", f"/api/chats/{chat}/send", {"text": "x"}),
        ("PATCH", f"/api/chats/{chat}", {"workspace_id": "default"}),
        ("DELETE", f"/api/chats/{chat}", None),
        ("POST", f"/api/messages/{ids['message']}/branch", {}),
        ("POST", f"/api/chats/{chat}/export", {}),
        ("POST", f"/api/chats/{chat}/copy.html", {}),
        ("POST", f"/api/chats/{chat}/aside", {"text": "x"}),
        ("DELETE", f"/api/workspaces/{work}", None),
        ("PATCH", f"/api/workspaces/{work}", {"name": "x"}),
        ("PUT", f"/api/workspaces/{work}/relock", {"hours": None}),
        ("PATCH", f"/api/folders/{ids['folder']}", {"name": "x"}),
        ("DELETE", f"/api/mounts/{ids['mount']}", None),
        ("POST", f"/api/library/{ids['item']}/attach", {}),
        ("PATCH", f"/api/library/{ids['item']}", {"text": "x"}),
        ("POST", "/api/library/move?workspace=default", {"ids": [ids["item"]], "to": "default"}),
        ("POST", "/api/links", {"kind": "chat", "target": chat}),
        ("POST", "/api/links", {"kind": "file", "target": ids["item"]}),
        ("POST", "/api/chats", {"workspace_id": work}),
        ("PUT", f"/api/workspaces/{work}/password", {"password": "", "current": "wrong"}),
    ):
        r = other.http.request(method, path, json=body)
        assert r.status_code >= 400 and SECRET not in r.text, (method, path, r.status_code, r.text[:200])
    # What was shared with a link on purpose can still be opened, and be taken back.
    assert SECRET in json.dumps(other.call("GET", f"/api/s/{ids['token']}"))
    other.call("DELETE", f"/api/links/{ids['token']}")


def test_the_password_counts_for_a_while(client, shut, monkeypatch):
    ids, other = shut
    work, chat, now = ids["workspace"], ids["chat"], time.time()
    row = lambda who: next(w for w in who.call("GET", "/api/workspaces")["workspaces"] if w["id"] == work)  # noqa: E731
    assert row(client)["relock"] is None and row(client)["locks_in"] is None
    for bad in (0, -1, 1.5, "4", True, 9000):
        client.call("PUT", f"/api/workspaces/{work}/relock", {"hours": bad}, expect=400)
    client.call("PUT", f"/api/workspaces/{work}/relock", {"hours": 4})
    assert 14_300 < row(client)["locks_in"] <= 14_400
    with (
        httpx2.Client(base_url=client.base, cookies=client.http.cookies, timeout=20, trust_env=False) as http,
        http.stream("GET", f"/api/chats/{chat}/events") as r,
    ):
        lines = r.iter_lines()
        next(line for line in lines if line.startswith("data:"))
        monkeypatch.setattr("server.users.time.time", lambda: now + 4 * 3600 + 60)
        client.call("GET", f"/api/chats/{chat}", expect=423)  # Still signed in, and asked again.
        assert row(client)["locked"] and row(client)["locks_in"] is None
        assert client.http.get(ids["picture"]).status_code == 404
        other.call("POST", f"/api/workspaces/{work}/unlock", {"password": "pw"})  # Each session has its own time.
        other.state(chat)
        time.sleep(2.2)
        other.send(chat, "written after that")
        assert "written after that" not in "".join(lines)  # A page that is open hears no more.
    client.call("POST", f"/api/workspaces/{work}/unlock", {"password": "pw"})
    client.state(chat)
    client.call("PUT", f"/api/workspaces/{work}/relock", {"hours": None})
    monkeypatch.setattr("server.users.time.time", lambda: now + 30 * 86_400)
    assert not row(client)["locked"]


@pytest.fixture
def clock(monkeypatch):
    """The time of the server, to go on by hand."""
    at = {"now": time.time()}
    monkeypatch.setattr("server.users.time.time", lambda: at["now"])
    return lambda seconds: at.update(now=at["now"] + seconds)


def test_it_locks_when_nobody_is_there(client, shut, clock):
    ids, other = shut
    work, chat = ids["workspace"], ids["chat"]
    row = lambda who=client: next(w for w in who.call("GET", "/api/workspaces")["workspaces"] if w["id"] == work)  # noqa: E731
    here = lambda window="a", workspace=work, who=client, **more: (
        work in who.call("POST", "/api/session/here", {"window": window, "workspace": workspace, **more})["open"]
    )  # noqa: E731
    auto = lambda away=None, left=False, closed=False, expect=200: client.call(
        "PUT", f"/api/workspaces/{work}/autolock", {"away": away, "left": left, "closed": closed}, expect=expect
    )  # noqa: E731
    opened = lambda: client.call("POST", f"/api/workspaces/{work}/unlock", {"password": "pw"})  # noqa: E731
    for bad in (4, 1441, "30", True, 5.5):
        auto(bad, expect=400)
    auto(left="yes", expect=400)
    assert (
        other.http.put(
            f"/api/workspaces/{work}/autolock", json={"away": None, "left": False, "closed": False}
        ).status_code
        == 423
    )

    def closed():
        assert (
            client.http.get(f"/api/chats/{chat}").status_code == 423
            and client.http.get(ids["picture"]).status_code == 404
            and row()["locked"]
        )

    # Away: no key, pointer or touch in any window.
    clock(7200)
    auto(30)
    assert row()["locks_in"] == 1800 and row()["locks_by"] == "away"
    clock(1700)
    assert here("b", None, active=True) and row()["locks_in"] == 1800  # Somebody is in another workspace.
    clock(1799)
    assert here() and row()["locks_in"] == 1  # Open, but nobody touched it.
    clock(2)
    closed()
    assert not here(active=True) and row()["locked"]  # Coming back too late changes nothing.
    closed()
    opened()
    assert row()["locks_in"] == 1800
    # With a time that is over sooner.
    client.call("PUT", f"/api/workspaces/{work}/relock", {"hours": 1})
    clock(1799), here(active=True), clock(1000), here(active=True), clock(799)
    assert row()["locks_by"] == "time" and row()["locks_in"] == 2
    here(active=True), clock(3)
    closed()
    client.call("POST", f"/api/workspaces/{work}/unlock", {"password": "pw"})
    client.call("PUT", f"/api/workspaces/{work}/relock", {"hours": None})

    # Left: once no window is in it.
    auto(left=True)
    here("a"), here("b")
    clock(100)
    assert here("a", "default") and here("b")
    assert not here("b", None)  # The page with all workspaces.
    closed()
    opened(), here("a")
    client.call("POST", "/api/session/here", {"window": "a", "workspace": None, "gone": True})
    clock(5)
    assert here("c")  # It was only loaded anew.
    clock(290)
    assert row()["locked"] is False  # One in the background is seldom heard.
    clock(400)  # The browser crashed, or the computer sleeps.
    assert not here("c")
    closed()
    # Closed: any window of CalHarness keeps it open.
    opened()
    auto(closed=True)
    here("c", "default")
    clock(200)
    assert here("c", "default")
    here("c", "default", gone=True)
    clock(10)
    assert not row()["locked"]
    clock(10)
    closed()
    # Another session has its own time.
    other.call("POST", f"/api/workspaces/{work}/unlock", {"password": "pw"})
    assert here("x", who=other) and not row(other)["locked"]
    closed()


def test_what_was_typed_waits_behind_the_password(client, shut):
    ids, other = shut
    work, chat, path = ids["workspace"], ids["chat"], f"/api/workspaces/{ids['workspace']}/drafts"
    client.call("PUT", path, {"chat": chat, "text": f"half a {SECRET}", "files": []})
    client.call(
        "PUT",
        path,
        {"chat": None, "text": "new one", "files": [{"type": "image", "url": ids["picture"], "name": "x.png"}]},
    )
    client.call("POST", f"/api/workspaces/{work}/lock")
    client.call("GET", path, expect=423)
    client.call(
        "PUT", path, {"chat": chat, "text": f"half a {SECRET}, and more", "files": []}
    )  # It locked while something was typed.
    assert other.http.get(path).status_code == 423
    client.call("POST", f"/api/workspaces/{work}/unlock", {"password": "pw"})
    assert {d["chat"]: d["text"] for d in client.call("GET", path)["drafts"]} == {
        chat: f"half a {SECRET}, and more",
        None: "new one",
    }
    client.call("PUT", path, {"chat": None, "text": "", "files": []})
    client.call("PUT", path, {"chat": "none", "text": "x", "files": []})
    client.call("PUT", path, {"chat": chat, "text": "x", "files": "y"}, expect=400)
    client.call("DELETE", f"/api/chats/{chat}")
    assert client.call("GET", path)["drafts"] == []


def test_a_reply_goes_on_behind_the_password(client, shut):
    ids, _ = shut
    work, chat = ids["workspace"], ids["chat"]
    before = len(client.state(chat)["messages"])
    client.call("POST", f"/api/chats/{chat}/send", {"text": "slow please"})
    client.call("POST", f"/api/workspaces/{work}/lock")
    time.sleep(3)
    client.call("POST", f"/api/workspaces/{work}/unlock", {"password": "pw"})
    for _ in range(80):
        if client.state(chat)["messages"][-1]["status"] == "done":
            break
        time.sleep(0.1)
    messages = client.state(chat)["messages"]
    assert (
        len(messages) == before + 2
        and messages[-1]["status"] == "done"
        and any(p.get("text") for p in messages[-1]["parts"])
    )
