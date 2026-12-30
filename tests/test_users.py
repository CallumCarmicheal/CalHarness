"""Users, signing in, sharing, and passwords of workspaces."""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import time
from contextlib import closing

import httpx2
import pytest

from server import users
from server.app import create_app
from server.config import Config
from server.store import Invalid

from .conftest import PASSWORD, Client, Served, free_port
from .fake_mcp import png
from .test_asking import answer, asked, call
from .test_workspaces import every, make

ADMIN = users.Who("first", "Me", True, True)


def visitor(client, name=None, password=PASSWORD, **more):
    """Someone with a browser of their own. With a name they are added and signed in."""
    other = Client(client.served.port)
    if name:
        other.mail = f"{name.lower()}@example.com"
        other.id = client.call("POST", "/api/users", {"name": name, "email": other.mail, "password": password, **more})[
            "id"
        ]
        other.call("POST", "/api/session", {"login": other.mail, "password": password})
    return other


def share(client, kind, id, other, level):
    client.call("PUT", f"/api/shares/{kind}/{id}", {"user": other.id, "level": level})


def home(client):
    return next(w["id"] for w in client.call("GET", "/api/workspaces")["workspaces"] if w["owner"] is None)


def test_signing_in(client):
    bob = visitor(client, "Bob")
    assert client.call("GET", "/api/me")["user"]["id"] == "first"  # Whoever added the user stays signed in.
    stranger = visitor(client)
    r = stranger.http.get("/api/me")
    assert r.json() == {
        "user": None,
        "setup": False,
        "new": False,
        "register": False,
        "waiting": [],
        "looking": None,
        "locked": None,
        "title": "CalHarness",
    }  # Not even who uses this computer.
    stranger.call("GET", "/api/chats", expect=401)
    r = bob.http.post("/api/session", json={"login": bob.mail, "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    bob.call("DELETE", "/api/session")
    bob.call("GET", "/api/chats", expect=401)
    client.call("POST", "/api/users", {"name": "bob", "email": "other@example.com", "password": PASSWORD}, expect=400)
    for wrong in (
        {"name": " "},
        {"email": "BOB@example.com"},
        {"email": "nothing"},
        {"password": "short"},
        {"password": "x" * 73},
        {"password": None},
    ):
        client.call(
            "POST", "/api/users", {"name": "Ann", "email": "ann@example.com", "password": PASSWORD, **wrong}, expect=400
        )
    # The name does too, for those from before there were emails, and neither cares for capitals.
    for login in ("BOB", "Bob@Example.com "):
        visitor(client).call("POST", "/api/session", {"login": login, "password": PASSWORD})
    # The email of someone else is for the one who runs the app.
    bob.call("POST", "/api/session", {"login": "bob", "password": PASSWORD})
    assert [u["email"] for u in bob.call("GET", "/api/users")["users"]] == [None, "bob@example.com"]
    assert [u["email"] for u in client.call("GET", "/api/users")["users"]] == ["me@example.com", "bob@example.com"]
    # Nobody goes without a password.
    client.call("PATCH", "/api/users/first", {"password": None, "current": PASSWORD}, expect=400)


def test_only_bcrypt_is_kept(client, tmp_path):
    bob = visitor(client, "Bob")
    client.call("PUT", "/api/workspaces/default/password", {"password": "my own words"})
    db = sqlite3.connect(tmp_path / "chat.db")
    kept = [
        r[0]
        for r in db.execute(
            "SELECT password FROM users UNION ALL SELECT password FROM workspaces WHERE password IS NOT NULL"
        )
    ]
    assert len(kept) == 3 and all(k.startswith("$2b$") and len(k) == 60 for k in kept)
    for file in tmp_path.glob("chat.db*"):
        assert b"open sesame" not in file.read_bytes() and b"my own words" not in file.read_bytes()
    # One from before bcrypt still opens, and is replaced when it does.
    salt = bytes(16)
    old = f"{salt.hex()}:{hashlib.scrypt(b'from before', salt=salt, n=2**14, r=8, p=1).hex()}"
    db.execute("UPDATE users SET password = ? WHERE id = ?", (old, bob.id))
    db.commit()
    client.served.app.state.api.users.rows[bob.id]["password"] = old
    bob.call("POST", "/api/session", {"login": "bob", "password": "wrong"}, expect=403)
    bob.call("POST", "/api/session", {"login": "bob", "password": "from before"})
    new = db.execute("SELECT password FROM users WHERE id = ?", (bob.id,)).fetchone()[0]
    assert new.startswith("$2b$") and users.matches("from before", new) and not users.matches("else", new)


def test_an_unknown_name_is_answered_like_a_wrong_password(client):
    visitor(client, "Bob")
    stranger = visitor(client)
    said = [
        stranger.call("POST", "/api/session", {"login": login, "password": "wrong"}, expect=403)["error"]
        for login in ("bob", "nobody", "", "me@example.com")
    ]
    assert set(said) == {"The email or the password is not right."}


def test_the_first_start(tmp_path):
    def start(folder):
        port = free_port()
        return Served(create_app(Config(data_dir=folder, port=port, lm_home=tmp_path / "lm-studio")), port), Client(
            port
        )

    served, new = start(tmp_path / "one")
    code = served.app.state.api.users.code
    try:
        me = new.call("GET", "/api/me")
        assert me["new"] and me["setup"] and me["user"] is None
        # Until then nobody gets in, and an account without a password takes no password at all.
        for path in ("/api/chats", "/api/settings", "/api/status", "/api/users", "/api/servers"):
            new.call("GET", path, expect=401)
        for wrong in ("", "x", None):
            new.call("POST", "/api/session", {"login": "Me", "password": wrong}, expect=403)
        first = {
            "code": code.lower().replace("-", " "),
            "name": "Sam Doe",
            "email": "sam@example.com",
            "password": PASSWORD,
        }
        for wrong in ("", None, "AAAA-AAAA-AAAA"):
            assert "not the code" in new.call("POST", "/api/setup", {**first, "code": wrong}, expect=403)["error"]
        new.call("POST", "/api/setup", {**first, "email": ""}, expect=400)
        new.call("POST", "/api/setup", first)
        me = new.call("GET", "/api/me")
        assert not me["new"] and not me["setup"] and me["user"]["name"] == "Sam Doe" and me["user"]["admin"]
        # Nobody else can do it again.
        stranger = Client(served.port)
        stranger.call("POST", "/api/setup", {**first, "password": "something else"}, expect=403)
        stranger.call("GET", "/api/chats", expect=401)
    finally:
        served.stop()


def test_whoever_was_there_before_sees_no_welcome(client):
    assert not client.call("GET", "/api/me")["new"]


def test_guessing_gets_slow(client):
    bob, stranger = visitor(client, "Bob"), visitor(client)
    said = [
        stranger.http.post("/api/session", json={"login": bob.mail, "password": "wrong"}).json()["error"]
        for _ in range(6)
    ]
    assert said[0] == "The email or the password is not right." and "Too many" in said[-1]
    # The right one has to wait too. Else the answer would give it away.
    assert (
        "Too many"
        in stranger.call("POST", "/api/session", {"login": bob.mail, "password": PASSWORD}, expect=403)["error"]
    )


def test_a_new_password_ends_other_sessions(client):
    bob = visitor(client, "Bob", "the first one")
    again = visitor(client)
    again.call("POST", "/api/session", {"login": bob.mail, "password": "the first one"})
    bob.call("PATCH", f"/api/users/{bob.id}", {"password": "the second one", "current": "bad"}, expect=403)
    bob.call("PATCH", f"/api/users/{bob.id}", {"password": "the second one", "current": "the first one"})
    bob.call("GET", "/api/chats")
    again.call("GET", "/api/chats", expect=401)
    # The admin can give a new one, without the old one.
    client.call("PATCH", f"/api/users/{bob.id}", {"password": "the third one"})
    bob.call("GET", "/api/chats", expect=401)
    # Nobody makes themself more than they are.
    bob.call("POST", "/api/session", {"login": bob.mail, "password": "the third one"})
    bob.call("PATCH", f"/api/users/{bob.id}", {"computer": True}, expect=403)
    bob.call("PATCH", "/api/users/first", {"name": "Bobs"}, expect=403)


def test_sessions_outlive_a_restart(client, tmp_path):
    bob = visitor(client, "Bob")
    kept = [c.value for c in bob.http.cookies.jar]
    client.served.stop()
    port = free_port()
    later = Served(create_app(Config(data_dir=tmp_path, port=port, lm_home=tmp_path / "lm-studio")), port)
    try:  # The cookie is named after the port, which is another one in this test.
        other = Client(port)
        other.http.cookies.set(f"calharness_{port}", kept[0])
        assert other.call("GET", "/api/me")["user"]["name"] == "Bob"
    finally:
        later.stop()


def test_locking_a_session(client, tmp_path):
    bob, phone = visitor(client, "Bob"), visitor(client)
    phone.call("POST", "/api/session", {"login": bob.mail, "password": PASSWORD})
    chat = bob.call("POST", "/api/chats", {})["id"]
    with bob.http.stream("GET", f"/api/chats/{chat}/events") as live:
        lines = live.iter_lines()
        next(lines)
        bob.call("POST", "/api/session/lock")
        phone.call("PATCH", f"/api/chats/{chat}", {"title": "While it is locked"})
        assert "While it is locked" not in "".join(lines)  # The server ends it instead.
    for method, path in (
        ("GET", "/api/chats"),
        ("GET", f"/api/chats/{chat}"),
        ("GET", f"/api/chats/{chat}/events"),
        ("GET", f"/api/media/{'0' * 32}.png"),
        ("PATCH", f"/api/users/{bob.id}"),
        ("POST", "/api/session/park"),
        ("POST", "/api/session/lock"),
    ):
        bob.call(method, path, expect=401)
    me = bob.call("GET", "/api/me")
    assert me["user"] is None and me["locked"] == {"name": "Bob"}
    assert phone.call("GET", "/api/me")["user"]["name"] == "Bob"  # Another device stays open.
    assert client.call("GET", "/api/me")["locked"] is None

    # It stays locked after a restart.
    port = free_port()
    client.served.stop()
    later = Served(create_app(Config(data_dir=tmp_path, port=port, lm_home=tmp_path / "lm-studio")), port)
    try:
        again = Client(port)
        again.http.cookies.set(f"calharness_{port}", next(c.value for c in bob.http.cookies.jar))
        again.call("GET", "/api/chats", expect=401)
        again.call("POST", "/api/session/unlock", {}, expect=403)
        again.call("POST", "/api/session/unlock", {"password": "not this one"}, expect=403)
        again.call("POST", "/api/session/unlock", {"password": PASSWORD})
        assert again.call("GET", f"/api/chats/{chat}")
        again.call("POST", "/api/session/unlock", {})  # Another tab was first.
        for _ in range(5):
            again.call("POST", "/api/session/lock")
            again.call("POST", "/api/session/unlock", {"password": PASSWORD})
        again.call("POST", "/api/session/lock")
        for _ in range(5):
            again.call("POST", "/api/session/unlock", {"password": "wrong"}, expect=403)
        assert "Too many" in again.call("POST", "/api/session/unlock", {"password": PASSWORD}, expect=403)["error"]
        again.call("DELETE", "/api/session")  # Signing out needs no password.
        assert again.call("GET", "/api/me")["locked"] is None
        again.call("POST", "/api/session/unlock", {"password": PASSWORD}, expect=401)
    finally:
        later.stop()


def test_a_locked_session_is_not_left_by_another_way(client):
    """Neither by somebody who waits in this browser nor by the ticket of the start."""
    bob = visitor(client, "Bob")
    eve = visitor(client, "Eve")
    bob.call("POST", "/api/session/park")
    bob.call("POST", "/api/session", {"login": eve.mail, "password": PASSWORD})
    bob.call("POST", "/api/session/lock")
    assert bob.call("GET", "/api/me")["waiting"] == []
    bob.call("POST", "/api/session/resume", {"user": bob.id}, expect=403)
    bob.call("POST", "/api/session/ticket", {"ticket": "x"}, expect=403)


def fill(path, ids):
    for name, value in ids.items():
        path = path.replace("{" + name + "}", value)
    return path


def test_every_route_is_guarded(client):
    """Somebody else's things look as if they were not there, on every route."""
    chat = client.new_chat()
    client.send(chat, "the secret plan")
    message = client.state(chat)["messages"][-1]["id"]
    folder = make(client, "workspaces/default/folders", {"name": "Mine"})
    item = client.call("POST", "/api/library", {"name": "secret.md", "text": "secret"})["id"]
    bob, stranger = visitor(client, "Bob"), visitor(client)
    ids = {
        "library": item,
        "chat": chat,
        "message": message,
        "workspace": "default",
        "folder": folder,
        "queue": "none",
        "mount": "none",
    }
    tried = 0
    for (method, path), rule in users.RULES.items():
        if rule == "open":
            continue
        kind = rule[0] if isinstance(rule, tuple) else rule if rule == "library" else ""
        kinds = ("workspace", "folder", "chat") if "{kind}" in path else (kind,)
        for k in kinds:
            where = fill(
                path,
                {
                    "id": ids.get(k, "none"),
                    "kind": k if "/shares/" in path else "md",
                    "name": "none",
                    "extra": "none",
                    "file": "none",
                    "path:path": "",
                },
            )
            r = stranger.http.request(method, where, json={})
            assert r.status_code == 401, (method, where, r.status_code)
            if rule == "user":
                continue
            r = bob.http.request(method, where + "?workspace=default" * (k == "library"), json={})
            assert r.status_code == (404 if rule == "library" or isinstance(rule, tuple) and len(rule) == 2 else 403), (
                method,
                where,
                r.status_code,
                r.text,
            )
            tried += 1
    assert tried > 60
    # They have a Library of their own instead.
    assert (
        bob.call("GET", "/api/library")["items"] == []
        and client.call("GET", f"/api/library/{item}")["path"] == "secret.md"
    )
    # What is filtered instead.
    assert bob.call("GET", "/api/chats") == [] and [
        w["name"] for w in bob.call("GET", "/api/workspaces")["workspaces"]
    ] == ["Home"]
    assert (
        not bob.call("GET", "/api/search?q=secret")["results"]
        if isinstance(bob.call("GET", "/api/search?q=secret"), dict)
        else not bob.call("GET", "/api/search?q=secret")
    )
    for path in ("status", "servers", "plugins", "settings", "variables"):
        bob.http.get(f"/api/{path}?chat={chat}").status_code == 404 or pytest.fail(path)
    assert client.state(chat)["chat"]["title"]


def test_levels_of_a_chat(client):
    chat, other = client.new_chat(), client.new_chat()
    client.send(chat, "hello")
    message = client.state(chat)["messages"][0]["id"]
    bob = visitor(client, "Bob")
    listed = lambda: {c["id"]: c["level"] for c in bob.call("GET", "/api/chats")}  # noqa: E731
    share(client, "chat", chat, bob, "read")
    assert listed() == {chat: "read"}
    row = bob.call("GET", "/api/workspaces")["workspaces"][1]
    assert (row["level"], row["owner"], row["mounts"], row["folders"]) == ("", "Me", [], [])
    assert bob.state(chat)["messages"]
    bob.call("POST", f"/api/chats/{chat}/send", {"text": "no"}, expect=403)
    bob.call("PUT", f"/api/messages/{message}/pin", {"pinned": True}, expect=403)
    share(client, "chat", chat, bob, "interact")
    bob.send(chat, "hello from Bob")
    for method, path, body in (
        ("PATCH", f"chats/{chat}", {"title": "x"}),
        ("DELETE", f"chats/{chat}", None),
        ("DELETE", f"messages/{message}", None),
        ("POST", f"messages/{message}/branch", None),
    ):
        bob.call(method, f"/api/{path}", body, expect=403)
    share(client, "chat", chat, bob, "full")
    bob.call("PATCH", f"/api/chats/{chat}", {"title": "Ours"})
    # Full access is not ownership: no sharing on, no taking it away, and nothing that the owner's computer would do later.
    bob.call("PUT", f"/api/shares/chat/{chat}", {"user": bob.id, "level": "full"}, expect=403)
    assert bob.http.patch(f"/api/chats/{chat}", json={"workspace_id": home(bob)}).status_code in (403, 404)
    for loose in (
        {"overrides": {"approval": "auto"}},
        {"overrides": {"tool_policy": {"files": {"run": "allow"}}}},
        {"servers": None},
        {"access": {"C:/": "rwx"}},
    ):
        bob.call("PATCH", f"/api/chats/{chat}", loose, expect=403)
    assert client.state(chat)["chat"]["workspace_id"] == "default"
    share(client, "chat", chat, bob, None)
    assert listed() == {}
    bob.call("GET", f"/api/chats/{chat}", expect=404)
    assert client.state(other)


def test_levels_of_folders_and_workspaces(client):
    outer = make(client, "workspaces/default/folders", {"name": "Outer"})
    inner = make(client, "workspaces/default/folders", {"name": "Inner", "parent_id": outer})
    deep, top = client.new_chat(folder_id=inner), client.new_chat()
    bob = visitor(client, "Bob")
    share(client, "folder", outer, bob, "interact")
    assert [(c["id"], c["level"], c["folder_id"]) for c in bob.call("GET", "/api/chats")] == [(deep, "interact", inner)]
    bob.call("GET", f"/api/chats/{top}", expect=404)
    bob.send(deep, "in there")
    bob.call("POST", "/api/chats", {"folder_id": inner}, expect=403)  # Chats that are there, but no new ones.
    share(client, "folder", inner, bob, "full")
    mine = bob.new_chat(folder_id=inner)
    assert client.state(mine)["chat"]["made_by"] == bob.id
    bob.call("POST", "/api/chats", {"folder_id": outer}, expect=403)
    share(client, "workspace", "default", bob, "read")
    assert {c["id"]: c["level"] for c in bob.call("GET", "/api/chats")} == {deep: "full", top: "read", mine: "full"}
    bob.call("POST", "/api/chats", {"workspace_id": "default"}, expect=403)
    share(client, "workspace", "default", bob, "full")
    bob.new_chat(workspace_id="default")
    bob.call("DELETE", "/api/workspaces/default", expect=403)
    bob.call("PUT", "/api/workspaces/default/password", {"password": "x"}, expect=403)
    client.call("PUT", f"/api/shares/chat/{top}", {"user": "first", "level": "read"}, expect=404)
    client.call("PUT", f"/api/shares/chat/{top}", {"user": bob.id, "level": "own"}, expect=400)


def test_what_is_not_saved_is_private(client):
    bob = visitor(client, "Bob")
    share(client, "workspace", "default", bob, "full")
    ghost = client.new_chat(temporary=True)
    assert ghost not in [c["id"] for c in bob.call("GET", "/api/chats")]
    bob.call("GET", f"/api/chats/{ghost}", expect=404)
    his = bob.new_chat(temporary=True, workspace_id="default")
    client.call("GET", f"/api/chats/{his}", expect=404)
    chat = client.new_chat()
    client.send(chat, "hi")
    aside = bob.call("POST", f"/api/chats/{chat}/aside", {"text": "between us"})["id"]
    client.call("GET", f"/api/chats/{aside}", expect=404)
    bob.wait(aside)


def test_no_longer_shared_ends_what_is_open(client):
    chat, bob = client.new_chat(), visitor(client, "Bob")
    share(client, "chat", chat, bob, "read")
    with (
        httpx2.Client(base_url=client.base, cookies=bob.http.cookies, timeout=20, trust_env=False) as http,
        http.stream("GET", f"/api/chats/{chat}/events") as r,
    ):
        lines = r.iter_lines()
        next(line for line in lines if line.startswith("data:"))
        share(client, "chat", chat, bob, None)
        time.sleep(2.2)
        client.send(chat, "only for me")
        assert "only for me" not in "".join(lines)  # It ends.


def test_a_workspace_with_a_password(client):
    work = make(client, "workspaces", {"name": "Work"})
    chat = client.new_chat(workspace_id=work)
    client.send(chat, "about salaries")
    client.call("PUT", f"/api/workspaces/{work}/password", {"password": "pw"})
    client.state(chat)  # Open for whoever set it.
    client.call("POST", f"/api/workspaces/{work}/lock")
    row = every(client)["Work"]
    assert row["locked"] and row["has_password"] and "password" not in row and row["mounts"] == row["folders"] == []
    client.call("GET", f"/api/chats/{chat}", expect=423)
    client.call("DELETE", f"/api/workspaces/{work}", expect=423)
    client.call("POST", "/api/chats", {"workspace_id": work}, expect=423)
    assert client.call("GET", "/api/chats") == [] and "salaries" not in json.dumps(
        client.call("GET", "/api/search?q=salaries")
    )
    client.call("POST", f"/api/workspaces/{work}/unlock", {"password": "no"}, expect=403)
    client.call("POST", f"/api/workspaces/{work}/unlock", {"password": "pw"})
    assert len(client.call("GET", "/api/chats")) == 1
    # Each user opens it for themself.
    bob = visitor(client, "Bob")
    share(client, "workspace", work, bob, "read")
    bob.call("GET", f"/api/chats/{chat}", expect=423)
    bob.call("POST", f"/api/workspaces/{work}/unlock", {"password": "pw"})
    bob.state(chat)
    client.call("PUT", f"/api/workspaces/{work}/password", {"password": None, "current": "bad"}, expect=403)
    client.call("PUT", f"/api/workspaces/{work}/password", {"password": None, "current": "pw"})
    assert not every(client)["Work"]["has_password"]


def test_the_computer_is_a_right_of_its_own(client, requests, tmp_path):
    """Whatever is shared, tools that use this computer are neither offered to nor allowed by someone who may not use it."""
    client.call("PATCH", "/api/servers/files", {"enabled": True, "loading": "always"})
    client.call("PATCH", "/api/servers/plan", {"enabled": True, "loading": "always"})
    mount, bob = make(client, "workspaces/default/mounts", {"path": str(tmp_path)}), visitor(client, "Bob")
    share(client, "workspace", "default", bob, "full")
    names = lambda: {t["function"]["name"] for t in requests[-1].get("tools", [])}  # noqa: E731
    bob.send(bob.new_chat(mount_id=mount), "hi")
    assert names() and not any("read" in n or "run" in n for n in names())
    client.call("PATCH", f"/api/users/{bob.id}", {"computer": True})
    bob.send(bob.new_chat(mount_id=mount), "hi")
    assert any("read" in n for n in names())


def test_who_may_allow_a_call(client, tmp_path):
    client.call("PATCH", "/api/servers/files", {"enabled": True, "loading": "always"})
    mount = make(client, "workspaces/default/mounts", {"path": str(tmp_path), "access": "rw"})
    chat = client.new_chat(mount_id=mount)
    bob = visitor(client, "Bob")
    share(client, "chat", chat, bob, "full")
    client.call("PUT", "/api/permissions", {"server": "files", "tool": "write", "policy": "ask"})
    part = asked(client, chat, call("files__write", path=f"{tmp_path.name}/a.txt", text="x"))
    answer(bob, chat, part, "once", expect=403)
    answer(bob, chat, part, "deny")
    client.wait(chat)
    assert not (tmp_path / "a.txt").exists()


def test_removing_a_user_keeps_their_chats(client):
    bob = visitor(client, "Bob")
    chat = bob.new_chat()
    client.call("GET", f"/api/chats/{chat}", expect=404)
    client.call("DELETE", "/api/users/first", expect=400)
    client.call("DELETE", f"/api/users/{bob.id}")
    assert client.state(chat) and "Home (Bob)" in every(client)
    bob.call("GET", "/api/chats", expect=401)


def test_each_user_has_a_look_of_their_own(client):
    bob = visitor(client, "Bob")
    client.call("PATCH", "/api/settings", {"appearance": {"theme": "dark"}})
    bob.call("PATCH", "/api/settings", {"appearance": {"theme": "light"}})
    assert (
        client.call("GET", "/api/settings")["appearance"]["theme"] == "dark"
        and bob.call("GET", "/api/settings")["appearance"]["theme"] == "light"
    )
    bob.call("PATCH", "/api/settings", {"lmstudio_url": "http://127.0.0.1:1/v1"}, expect=403)


def test_only_administrators_learn_where_the_model_server_is(client):
    bob = visitor(client, "Bob")
    address = "http://127.0.0.1:9/v1"
    client.call("PATCH", "/api/settings", {"lmstudio_url": address, "lmstudio_token": "very-secret"})
    assert address in client.call("GET", "/api/status")["error"]
    for change in ({"lmstudio_url": "http://127.0.0.1:1/v1"}, {"lmstudio_token": "x"}):
        bob.call("PATCH", "/api/settings", change, expect=403)
    seen = [bob.call("GET", f"/api/{path}") for path in ("settings", "status")]
    # Nor from a reply that failed, which stays in the chat.
    said = bob.message(chat := bob.new_chat(), bob.send(chat, "hello"))
    assert said["status"] == "error" and "not reachable" in said["error"]
    text = json.dumps([*seen, said])
    assert "127.0.0.1:9" not in text and "very-secret" not in text
    bob.call("GET", "/api/admin/settings", expect=403)
    assert client.call("GET", "/api/settings")["lmstudio_url"] == address


def test_passwords():
    kept = users.hashed("a")
    assert (
        users.matches("a", kept)
        and not users.matches("b", kept)
        and not users.matches(None, kept)
        and kept != users.hashed("a")
    )
    for bad in ("", None, 5, "x" * 201):
        with pytest.raises(Invalid):
            users.hashed(bad)


# --- the Library ----------------------------------------------------------


def upload(who, chat, name, text="attached", data=None):
    part = who.call(
        "POST", "/api/attachments", {"name": name, "data": base64.b64encode(data or text.encode()).decode()}, expect=201
    )
    who.send(chat, "look", attachments=[part])
    return part


def test_each_workspace_has_a_library(client):
    bob = visitor(client, "Bob")
    work = client.call("POST", "/api/workspaces", {"name": "Work"})["workspaces"][-1]["id"]
    for who, where, text in ((client, "", "one"), (client, f"?workspace={work}", "two"), (bob, "", "three")):
        assert (
            who.call("POST", f"/api/library{where}", {"name": "plan.md", "text": text}, expect=201)["path"] == "plan.md"
        )
        who.call(
            "PUT",
            f"/api/library/knowledge{where}",
            {
                "path": who.call("POST", f"/api/library/folders{where}", {"path": "Facts"}) and "Facts",
                "on": True,
                "about": text,
            },
        )
    for who, where, text in ((client, "", "one"), (client, f"?workspace={work}", "two"), (bob, "", "three")):
        found = who.call("GET", f"/api/library{where}")
        assert [i["path"] for i in found["items"]] == ["plan.md"] and [k["about"] for k in found["knowledge"]] == [text]
        assert who.call("GET", f"/api/library/{found['items'][0]['id']}")["text"] == text
        assert [
            h["id"] for h in who.call("GET", f"/api/library/search?q={text}{where.replace('?', '&')}")["found"]
        ] == [found["items"][0]["id"]]
    # To another workspace of one's own, but not to someone else's.
    mine = client.call("GET", "/api/library")["items"][0]["id"]
    client.call("POST", "/api/library/move", {"id": mine, "to": home(bob)}, expect=404)
    assert client.call("POST", "/api/library/move", {"id": mine, "to": work}) == {"moved": 1}
    assert sorted(i["path"] for i in client.call("GET", f"/api/library?workspace={work}")["items"]) == [
        "plan (2).md",
        "plan.md",
    ]
    # What was in a workspace that goes is kept.
    client.call("DELETE", f"/api/workspaces/{work}")
    assert sorted(i["path"] for i in client.call("GET", "/api/library")["items"]) == ["plan (2).md", "plan.md"]


def test_the_library_of_a_shared_chat_stays_with_its_owner(client, requests):
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    chat, bob = client.new_chat(), visitor(client, "Bob")
    part = upload(client, chat, "mine.md")
    share(client, "chat", chat, bob, "full")

    def offered(who, text):
        requests.clear()
        who.send(chat, text)
        return json.dumps(next(r for r in requests if "stream" in r and r["stream"]))

    assert "library__" in offered(client, "again") and "library__" not in offered(bob, "and me")
    # What Bob attaches there goes to the owner, and nothing to Bob.
    upload(bob, chat, "bobs.md")
    assert sorted(i["path"] for i in client.call("GET", "/api/library")["items"]) == [
        "Attachments/bobs.md",
        "Attachments/mine.md",
    ]
    assert bob.call("GET", "/api/library")["items"] == []
    bob.call("GET", f"/api/library/{part['id']}", expect=404)
    # An id is only a text: a copy with that id in Bob's own chat does not open the owner's file.
    own = bob.new_chat()
    bob.send(own, "mine now", attachments=[{**part, "text": "made up"}])
    assert [i["id"] != part["id"] for i in bob.call("GET", "/api/library")["items"]] == [True]


def test_a_picture_needs_more_than_its_address(client):
    chat, bob, stranger = client.new_chat(), visitor(client, "Bob"), visitor(client)
    url = upload(client, chat, "me.png", data=png((1, 2, 3)))["url"]
    get = lambda who: who.http.get(url).status_code  # noqa: E731
    assert (get(client), get(bob), get(stranger)) == (200, 404, 401)
    # Writing the address, sending it as an attachment or bringing it in a file does not help.
    own = bob.new_chat()
    bob.send(own, f"![x]({url})")
    assert (
        bob.http.post(
            f"/api/chats/{own}/send", json={"text": "x", "attachments": [{"type": "image", "url": url, "name": "x"}]}
        ).status_code
        == 400
    )
    file = bob.http.get(f"/api/chats/{own}/export.json").json()
    file["messages"][0]["parts"].append({"type": "image", "url": url, "name": "x"})
    bob.http.post("/api/chats/import", json=file)
    assert get(bob) == 404
    share(client, "chat", chat, bob, "read")
    assert get(bob) == 200
    client.call("DELETE", f"/api/chats/{chat}")  # It is still in the Library of the owner.
    client.served.app.state.api.seen.clear()
    assert (get(client), get(bob)) == (200, 404)


def test_where_one_is_signed_in(client):
    bob, again, other = visitor(client, "Bob"), visitor(client), visitor(client, "Eve")
    again.http.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
    again.call("POST", "/api/session", {"login": bob.mail, "password": PASSWORD})
    seen = bob.call("GET", "/api/sessions")["sessions"]
    assert [(s["here"], s["browser"]) for s in sorted(seen, key=lambda s: s["here"])] == [
        (False, "Firefox on Linux"),
        (True, ""),
    ]
    theirs = next(s["id"] for s in seen if not s["here"])
    # Nobody ends what is not theirs, and the one in use is not ended here.
    other.call("DELETE", f"/api/sessions/{theirs}")
    bob.call("DELETE", f"/api/sessions/{next(s['id'] for s in seen if s['here'])}")
    again.call("GET", "/api/chats")
    assert len(bob.call("DELETE", f"/api/sessions/{theirs}")["sessions"]) == 1
    again.call("GET", "/api/chats", expect=401)
    again.call("POST", "/api/session", {"login": bob.mail, "password": PASSWORD})
    bob.call("DELETE", "/api/sessions/others")
    again.call("GET", "/api/chats", expect=401)
    bob.call("GET", "/api/chats")
    other.call("GET", "/api/chats")


def test_staying_signed_in_while_another_user_is_here(client):
    bob, stranger = visitor(client, "Bob"), visitor(client)
    eve = visitor(client, "Eve")
    bob.call("POST", "/api/session/park")
    bob.call("GET", "/api/chats", expect=401)
    assert [w["name"] for w in bob.call("GET", "/api/me")["waiting"]] == ["Bob"] and stranger.call("GET", "/api/me")[
        "waiting"
    ] == []
    # Only this browser has the cookie, and only that of Bob.
    stranger.call("POST", "/api/session/resume", {"user": bob.id}, expect=403)
    bob.call("POST", "/api/session/resume", {"user": eve.id}, expect=403)
    bob.call("POST", "/api/session", {"login": eve.mail, "password": PASSWORD})
    assert bob.call("GET", "/api/me")["user"]["name"] == "Eve"
    bob.call("POST", "/api/session/resume", {"user": bob.id})
    me = bob.call("GET", "/api/me")
    assert me["user"]["name"] == "Bob" and me["waiting"] == []
    # A new password ends the one that waits too.
    bob.call("POST", "/api/session/park")
    client.call("PATCH", f"/api/users/{bob.id}", {"password": "something else"})
    assert bob.call("GET", "/api/me")["waiting"] == []
    bob.call("POST", "/api/session/resume", {"user": bob.id}, expect=403)


def test_roles(client):
    bob, eve = visitor(client, "Bob"), visitor(client, "Eve")
    account_id = "first"
    # The last administrator stays one.
    client.call("PATCH", f"/api/users/{account_id}", {"admin": False}, expect=400)
    bob.call("PATCH", f"/api/users/{bob.id}", {"admin": True}, expect=403)
    bob.call("GET", "/api/admin", expect=403)
    client.call("PATCH", f"/api/users/{bob.id}", {"admin": True})
    assert bob.call("GET", "/api/me")["user"]["admin"]
    assert {u["name"] for u in bob.call("GET", "/api/admin")["users"]} == {"Me", "Bob", "Eve"}
    # With two, one can step back. What a removed user had goes to whoever removed them.
    client.call("PATCH", f"/api/users/{account_id}", {"admin": False})
    client.call("GET", "/api/admin", expect=403)
    bob.call("PATCH", f"/api/users/{bob.id}", {"off": True}, expect=400)
    bob.call("DELETE", f"/api/users/{bob.id}", expect=400)
    bob.call("DELETE", f"/api/users/{account_id}", expect=400)
    bob.call("DELETE", f"/api/users/{eve.id}")
    assert "Home (Eve)" in [w["name"] for w in bob.call("GET", "/api/workspaces")["workspaces"]]


def test_switching_a_user_off(client):
    bob = visitor(client, "Bob")
    chat = bob.new_chat()
    client.call("PATCH", f"/api/users/{bob.id}", {"off": True})
    bob.call("GET", "/api/chats", expect=401)
    assert (
        "switched off" in bob.http.request("POST", "/api/session", json={"login": bob.mail, "password": PASSWORD}).text
    )
    assert (
        "not right" in bob.http.request("POST", "/api/session", json={"login": bob.mail, "password": "wrong one"}).text
    )  # Not told to anyone else.
    client.call("PATCH", f"/api/users/{bob.id}", {"off": False})
    bob.call("POST", "/api/session", {"login": bob.mail, "password": PASSWORD})
    assert [c["id"] for c in bob.call("GET", "/api/chats")] == [chat]


def test_what_each_user_has(client):
    bob = visitor(client, "Bob")
    chat = bob.new_chat()
    bob.message(chat, bob.send(chat, "hello"))
    seen = client.call("GET", "/api/admin")
    of = {u["name"]: u for u in seen["users"]}
    assert (
        (of["Bob"]["chats"], of["Bob"]["messages"], of["Me"]["chats"]) == (1, 2, 0)
        and of["Bob"]["storage"]["chats"] > 0
        and seen["storage"]["database"] > 0
    )
    assert of["Bob"]["seen_at"] and "hello" not in str(seen) and "password" not in of["Bob"]
    session = of["Bob"]["sessions"][0]["id"]
    client.call("DELETE", f"/api/users/{bob.id}/sessions/{session}")
    bob.call("GET", "/api/chats", expect=401)


def test_looking_as_another_user(client):
    bob, eve = visitor(client, "Bob"), visitor(client, "Eve")
    chat = bob.new_chat()
    message = bob.send(chat, "a secret of bob")
    bob.message(chat, message)
    shut = bob.call("POST", "/api/workspaces", {"name": "Shut"})["id"]
    bob.call("PUT", f"/api/workspaces/{shut}/password", {"password": "closed"})
    look = f"/api/users/{bob.id}/look"
    # Only an administrator, and only with their own password.
    eve.call("POST", look, {"password": PASSWORD}, expect=403)
    client.call("POST", look, {"password": "wrong one"}, expect=403)
    client.call("POST", look, {"password": PASSWORD})
    me = client.call("GET", "/api/me")
    assert me["user"]["name"] == "Bob" and not me["user"]["admin"] and me["looking"]["by"] == "Me"
    assert [(c["id"], c["level"]) for c in client.call("GET", "/api/chats")] == [(chat, "read")]
    assert "a secret of bob" in str(client.state(chat))
    # Everything can be read but what has a password, and nothing changes.
    assert {w["name"]: w["locked"] for w in client.call("GET", "/api/workspaces")["workspaces"]} == {
        "Home": False,
        "Shut": True,
    }
    client.call("POST", f"/api/workspaces/{shut}/unlock", {"password": "closed"}, expect=403)
    for method, path, body in (
        ("POST", f"/api/chats/{chat}/send", {"text": "hi"}),
        ("PATCH", f"/api/chats/{chat}", {"title": "mine"}),
        ("DELETE", f"/api/chats/{chat}", {}),
        ("PATCH", "/api/settings", {"appearance": {}}),
        ("PATCH", f"/api/users/{bob.id}", {"name": "Rob"}),
        ("DELETE", "/api/session", {}),
        ("POST", "/api/links", {}),
        ("POST", look, {"password": PASSWORD}),
    ):
        client.call(method, path, body, expect=403)
    client.call("GET", "/api/admin", expect=403)
    # Bob is only told when the setting says so, and the record is there either way.
    assert bob.call("GET", "/api/sessions")["looks"] == [] and bob.call("GET", "/api/me")["looking"] is None
    client.call("DELETE", "/api/session/look")
    assert len(next(u for u in client.call("GET", "/api/admin")["users"] if u["id"] == bob.id)["looks"]) == 1
    client.call("PATCH", "/api/settings", {"show_looks": True})
    assert bob.call("GET", "/api/sessions")["looks"][0]["ended_at"]
    client.call("POST", look, {"password": PASSWORD})
    assert [(x["by"], x["ended_at"]) for x in bob.call("GET", "/api/sessions")["looks"][:1]] == [("Me", None)]
    client.call("DELETE", "/api/session/look")
    assert client.call("GET", "/api/me")["user"]["name"] == "Me" and client.call("GET", "/api/chats") == []
    assert bob.call("GET", "/api/sessions")["looks"][0]["ended_at"] and eve.call("GET", "/api/sessions")["looks"] == []
    # Not as another administrator.
    client.call("PATCH", f"/api/users/{bob.id}", {"admin": True})
    client.call("POST", look, {"password": PASSWORD}, expect=403)


def test_reading_as_another_user_changes_nothing(client, tmp_path):
    """Proxy as lets every GET through, so none of them may write."""
    bob = visitor(client, "Bob")
    chat = bob.new_chat()
    message = bob.send(chat, "hello")
    item = bob.call("POST", "/api/library", {"name": "note.md", "text": "a note"})["id"]
    space = home(bob)
    client.call("POST", f"/api/users/{bob.id}/look", {"password": PASSWORD})
    file = next(tmp_path.rglob("chat.db"))

    def kept():
        with closing(sqlite3.connect(f"file:{file.as_posix()}?mode=ro", uri=True)) as c:
            return [
                line
                for line in c.iterdump()
                if '"sessions"' not in line and '"users"' not in line and '"looks"' not in line
            ]

    before, asked = kept(), 0
    for (method, path), rule in users.RULES.items():
        if method != "GET" or rule in ("open", "admin") or "events" in path:
            continue
        where = (
            path.replace("/chats/{id}", f"/chats/{chat}")
            .replace("/messages/{id}", f"/messages/{message}")
            .replace("/workspaces/{id}", f"/workspaces/{space}")
            .replace("/library/{id}", f"/library/{item}")
            .replace("{kind}", "chat")
            .replace("{id}", chat)
        )
        assert client.http.get(where).status_code < 500, where
        asked += 1
    assert asked > 20 and sorted(set(kept()) ^ set(before)) == []


def test_the_look_of_a_workspace_is_each_users_own(client):
    work, bob = make(client, "workspaces", {"name": "Work"}), visitor(client, "Bob")
    client.call("PUT", f"/api/workspaces/{work}/look", {"look": {"accent": "#ff0000"}})
    bob.call("PUT", f"/api/workspaces/{work}/look", {"look": {}}, expect=404)
    share(client, "workspace", work, bob, "read")
    assert every(bob)["Work"]["look"] is None and every(client)["Work"]["look"] == {"accent": "#ff0000"}
    bob.call(
        "PUT", f"/api/workspaces/{work}/look", {"look": {"accent": "#0000ff"}}
    )  # It only changes how it is for them.
    assert every(client)["Work"]["look"] == {"accent": "#ff0000"} and every(bob)["Work"]["look"] == {
        "accent": "#0000ff"
    }
    for bad in ("red", 5, {"css": "x" * 200_001}):
        client.call("PUT", f"/api/workspaces/{work}/look", {"look": bad}, expect=400)
    client.call("PUT", f"/api/workspaces/{work}/look", {"look": None})
    assert every(client)["Work"]["look"] is None and every(bob)["Work"]["look"]
    chat = client.new_chat(workspace_id=work)
    client.send(chat, "hi")
    client.call("PUT", f"/api/workspaces/{work}/look", {"look": {"accent": "#ff0000", "css": "body{}"}})
    token = client.call("POST", "/api/links", {"kind": "chat", "target": chat}, expect=201)["token"]
    assert client.call("GET", f"/api/s/{token}")["copy"]["look"] == {
        "accent": "#ff0000"
    }  # As the chat looks there, without their CSS.
    client.call("DELETE", f"/api/workspaces/{work}")
    assert "Work" not in every(bob)


def test_only_administrators_are_offered_a_restart(client):
    again = []
    client.served.app.state.restart = lambda *_: again.append(1)
    bob = visitor(client, "Bob")
    assert client.call("GET", "/api/about")["can_restart"] is True
    assert bob.call("GET", "/api/about")["can_restart"] is False
    bob.call("POST", "/api/restart", {"force": True}, expect=403)
    assert not again
