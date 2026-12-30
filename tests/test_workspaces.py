"""Workspaces, mounted folders and folders for chats."""

from __future__ import annotations

import os
import sqlite3


def every(client):
    return {w["name"]: w for w in client.call("GET", "/api/workspaces")["workspaces"]}


def make(client, path, body):
    return client.call("POST", f"/api/{path}", body)["id"]


def of(client, chat):
    c = client.state(chat)["chat"]
    return c["workspace_id"], c["mount_id"], c["folder_id"]


def test_everything_starts_in_one_workspace(client):
    chat = client.new_chat()
    assert list(every(client)) == ["Home"] and of(client, chat) == ("default", None, None)
    client.call("DELETE", "/api/workspaces/default", expect=400)
    client.call("PATCH", "/api/workspaces/default", {"name": "  Home  base "})
    assert list(every(client)) == ["Home base"]
    client.call("POST", "/api/workspaces", {"name": " "}, expect=400)


def test_mounts(client, tmp_path):
    (tmp_path / "a").mkdir()
    work = make(client, "workspaces", {"name": "Work"})
    mount = make(client, f"workspaces/{work}/mounts", {"path": f'"{tmp_path / "a"}"'})
    row = every(client)["Work"]["mounts"][0]
    assert row["name"] == "a" and row["path"] == os.path.realpath(tmp_path / "a") and row["access"] == "r"
    for bad in (str(tmp_path / "a"), str(tmp_path / "none"), "a", "", "\\\\server\\share", "//server/share", None):
        client.call("POST", f"/api/workspaces/{work}/mounts", {"path": bad}, expect=400)
    client.call("PATCH", f"/api/mounts/{mount}", {"access": "all"}, expect=400)
    client.call("PATCH", f"/api/mounts/{mount}", {"access": "wr", "name": "My: a/b"})
    assert (every(client)["Work"]["mounts"][0]["name"], every(client)["Work"]["mounts"][0]["access"]) == (
        "My a b",
        "rw",
    )
    # Two of the same name can be told apart.
    (tmp_path / "x" / "My a b").mkdir(parents=True)
    make(client, f"workspaces/{work}/mounts", {"path": str(tmp_path / "x" / "My a b")})
    assert every(client)["Work"]["mounts"][1]["name"] == "My a b 2"


def test_where_a_chat_is(client, tmp_path):
    work = make(client, "workspaces", {"name": "Work"})
    mount = make(client, f"workspaces/{work}/mounts", {"path": str(tmp_path)})
    outer = make(client, f"workspaces/{work}/folders", {"name": "Outer", "mount_id": mount})
    inner = make(client, f"workspaces/{work}/folders", {"name": "Inner", "parent_id": outer})
    chat = client.call("POST", "/api/chats", {"folder_id": inner}, expect=201)["id"]
    assert of(client, chat) == (work, mount, inner)
    other = client.new_chat()
    client.call("PATCH", f"/api/chats/{other}", {"mount_id": mount})
    assert of(client, other) == (work, mount, None)
    client.call("PATCH", f"/api/chats/{other}", {"workspace_id": "nowhere"}, expect=404)
    client.call("PATCH", f"/api/chats/{other}", {"workspace_id": 5}, expect=400)
    # A branch stays beside its chat, and one that is not saved has a place too.
    client.send(chat, "hello")
    assert (
        client.call("POST", f"/api/messages/{client.state(chat)['chat']['active_leaf_id']}/branch")["folder_id"]
        == inner
    )
    ghost = client.call("POST", "/api/chats", {"temporary": True, "mount_id": mount}, expect=201)
    assert ghost["workspace_id"] == work and ghost["temporary"] == "chat"
    # Moving and removing.
    client.call("PATCH", f"/api/folders/{outer}", {"parent_id": inner}, expect=400)
    client.call("PATCH", f"/api/folders/{inner}", {"parent_id": None, "mount_id": None})
    assert of(client, chat) == (work, None, inner)
    client.call("PATCH", f"/api/folders/{inner}", {"parent_id": outer})
    assert of(client, chat) == (work, mount, inner)
    client.call("DELETE", f"/api/folders/{inner}")
    assert of(client, chat) == (work, mount, outer)
    client.call("DELETE", f"/api/mounts/{mount}")
    assert (
        of(client, chat) == (work, None, outer)
        and every(client)["Work"]["folders"][0]["mount_id"] is None
        and tmp_path.is_dir()
    )
    client.call("DELETE", f"/api/workspaces/{work}")
    assert of(client, chat) == ("default", None, outer) and list(every(client)) == ["Home"]


def test_folders_are_not_endless(client):
    parent = None
    for i in range(8):
        parent = make(client, "workspaces/default/folders", {"name": str(i), "parent_id": parent})
    client.call("POST", "/api/workspaces/default/folders", {"name": "9", "parent_id": parent}, expect=400)


def test_a_prompt_of_its_own(client, requests):
    client.call("PATCH", "/api/settings", {"system_prompt": "General", "ui_mode": "off"})
    work = make(client, "workspaces", {"name": "Work"})
    client.call("PATCH", f"/api/workspaces/{work}", {"system_prompt": "You are at work"})
    for place, own, said in (
        ({}, None, "General"),
        ({"workspace_id": work}, None, "You are at work"),
        ({"workspace_id": work}, "Mine", "Mine"),
    ):
        chat = client.call("POST", "/api/chats", {**place, **({"system_prompt": own} if own else {})}, expect=201)["id"]
        client.send(chat, "x")
        assert requests[-1]["messages"][0]["content"].endswith(said)


def test_a_workspace_is_the_border_between_chats(client):
    from .conftest import path_of
    from .test_asking import call

    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    for tool in ("find", "ask", "send"):
        client.call("PUT", "/api/permissions", {"server": "chats", "tool": tool, "policy": "allow"})
    here, there = client.new_chat(), client.new_chat()
    client.send(there, "a submarine")
    client.call("PATCH", f"/api/chats/{there}", {"workspace_id": make(client, "workspaces", {"name": "Work"})})
    for name, args in (
        ("find", {"query": "submarine"}),
        ("ask", {"chat": there, "question": "x"}),
        ("send", {"chat": there, "message": "x"}),
    ):
        client.send(here, call(f"chats__{name}", **args))
        result = path_of(client.state(here))[-1]["parts"][0]["result"]
        assert "No other chat" in result or "There is no chat" in result


def test_looking_for_a_folder(client, tmp_path):
    from urllib.parse import quote

    for name in ("Beta", "alpha", ".hidden"):
        (tmp_path / name).mkdir()
    (tmp_path / "file.txt").write_text("x")
    look = lambda path, expect=None: client.call("GET", f"/api/browse?path={quote(str(path))}", expect=expect)  # noqa: E731
    here = look(tmp_path)
    assert [f["name"] for f in here["folders"]] == ["alpha", "Beta", ".hidden"] and here["path"] == os.path.realpath(
        tmp_path
    )
    assert here["above"][-1]["path"] == here["path"] and look(here["above"][-2]["path"])["path"] == os.path.dirname(
        here["path"]
    )
    start = look("")
    assert start["path"] == "" and any(
        os.path.realpath(tmp_path).lower().startswith(f["path"].lower()) for f in start["folders"]
    )
    for wrong in ("//server/share", "relative", tmp_path / "nope", tmp_path / "file.txt"):
        look(wrong, expect=400)


def test_opening_a_mount(client, tmp_path, monkeypatch):
    from server import workspaces

    opened = []
    monkeypatch.setattr(workspaces, "show_in_explorer", opened.append)
    mount = make(client, "workspaces/default/mounts", {"path": str(tmp_path)})
    client.call("POST", f"/api/mounts/{mount}/open", {"path": "C:/Windows"})  # The page cannot name one.
    assert opened == [os.path.realpath(tmp_path)]
    client.call("POST", "/api/mounts/nope/open", expect=404)


def test_a_folder_with_or_without_its_chats(client):
    import base64

    folder = make(client, "workspaces/default/folders", {"name": "Old"})
    deep = make(client, "workspaces/default/folders", {"name": "Older", "parent_id": folder})
    keep = make(client, "workspaces/default/folders", {"name": "Kept", "parent_id": folder})
    text, shared = (
        client.call("POST", "/api/attachments", {"name": n, "data": base64.b64encode(n.encode()).decode()}, expect=201)
        for n in ("only.txt", "shared.txt")
    )
    gone, temporary, other = (
        client.new_chat(folder_id=deep),
        client.new_chat(folder_id=deep, temporary=True),
        client.new_chat(),
    )
    client.send(gone, "look", attachments=[text, shared])
    client.send(other, "look", attachments=[shared])
    # Without it, what is inside goes one level up.
    stays = client.new_chat(folder_id=keep)
    client.call("DELETE", f"/api/folders/{keep}")
    assert of(client, stays)[2] == folder
    client.call("PATCH", f"/api/chats/{stays}", {"folder_id": None, "mount_id": None})
    client.call("DELETE", f"/api/folders/{folder}", {"chats": True})
    assert {c["id"] for c in client.call("GET", "/api/chats")} == {other, stays} and every(client)["Home"][
        "folders"
    ] == []
    client.call("GET", f"/api/chats/{temporary}", expect=404)
    # The file that only this chat had is gone too, the other is still used.
    assert [i["id"] for i in client.call("GET", "/api/library")["items"]] == [shared["id"]]


def test_a_folder_takes_its_chats_to_another_mount(client, tmp_path):
    mounts = []
    for name in ("One", "Two"):
        (tmp_path / name).mkdir()
        mounts.append(
            make(
                client,
                "workspaces/default/mounts",
                {"path": str(tmp_path / name), "access": "r" if name == "One" else "rw"},
            )
        )
    outer, inner = (
        make(client, "workspaces/default/folders", {"name": n, "mount_id": mounts[0]}) for n in ("Outer", "Inner")
    )
    chat = client.new_chat(folder_id=inner)
    client.call("PATCH", f"/api/folders/{inner}", {"parent_id": outer, "mount_id": mounts[0]})
    client.call("PATCH", f"/api/folders/{outer}", {"parent_id": inner, "mount_id": mounts[0]}, expect=400)
    client.call("PATCH", f"/api/folders/{outer}", {"parent_id": None, "mount_id": mounts[1]})
    assert of(client, chat) == ("default", mounts[1], inner)
    assert client.state(chat)["chat"]["access"] == {mounts[1]: "rw"}  # And none in the one it left.


def test_a_folder_says_what_its_chats_start_with(client, requests, tmp_path):
    """The nearest place that says something counts: folder, folder around it, mount, workspace."""
    for name in ("One", "Two"):
        (tmp_path / name).mkdir()
    one, two = (
        make(client, "workspaces/default/mounts", {"path": str(tmp_path / n), "access": "r"}) for n in ("One", "Two")
    )
    outer = make(client, "workspaces/default/folders", {"name": "Outer", "mount_id": one})
    inner = make(client, "workspaces/default/folders", {"name": "Inner", "parent_id": outer})
    client.call("PATCH", "/api/settings", {"ui_mode": "off", "turn_context": False})

    def start(**where):
        return client.state(client.new_chat(**where))["chat"]["access"].get(where.get("mount_id") or one)

    def prompt(chat):
        client.send(chat, "hello")
        first = requests[-1]["messages"][0]
        return first["content"] if first["role"] == "system" else ""

    before = client.new_chat(folder_id=inner)
    assert start(folder_id=inner) == "r"
    client.call("PATCH", f"/api/folders/{outer}", {"access": "rw"})
    assert start(folder_id=inner) == "rw" and start(mount_id=one) == "r"
    client.call("PATCH", f"/api/folders/{inner}", {"access": ""})
    assert not start(folder_id=inner)
    assert client.state(before)["chat"]["access"] == {one: "r"}  # What is there already keeps what it has.
    client.call("PATCH", f"/api/folders/{inner}", {"access": "all"}, expect=400)
    for path, text in (
        ("workspaces/default", "W"),
        (f"mounts/{one}", "M"),
        (f"folders/{outer}", "O"),
        (f"folders/{inner}", "I"),
    ):
        client.call("PATCH", f"/api/{path}", {"system_prompt": f"I am {text}."})
        assert f"I am {text}." in prompt(before)
    client.call("PATCH", f"/api/folders/{inner}", {"system_prompt": None})
    assert "I am O." in prompt(before)
    # Access was meant for the mount it was in.
    client.call("PATCH", f"/api/folders/{outer}", {"parent_id": None, "mount_id": two})
    folders = {f["name"]: f for f in every(client)["Home"]["folders"]}
    assert (
        folders["Outer"]["access"] is None
        and folders["Inner"]["access"] is None
        and folders["Outer"]["system_prompt"] == "I am O."
    )
    loose = make(client, "workspaces/default/folders", {"name": "Loose"})
    client.call("PATCH", f"/api/folders/{loose}", {"access": "rwx"}, expect=400)


def filled(client, name="Work") -> tuple[str, str, str]:
    """A workspace with a chat in a folder, a file that came with its message, one of its own and a Knowledge Base."""
    work = make(client, "workspaces", {"name": name})
    folder = make(client, f"workspaces/{work}/folders", {"name": "Plans"})
    chat = client.call("POST", "/api/chats", {"folder_id": folder, "model": "fake-good"}, expect=201)["id"]
    client.send(chat, "read this", attachments=[{"type": "file", "name": "notes.txt", "text": "the attached one"}])
    client.call("POST", f"/api/library?workspace={work}", {"name": "Red.md", "folder": "Lamps", "text": "a red lamp"})
    client.call("PUT", f"/api/library/knowledge?workspace={work}", {"path": "Lamps"})
    return work, folder, chat


def paths(client, workspace):
    return sorted(i["path"] for i in client.call("GET", f"/api/library?workspace={workspace}")["items"])


def test_a_workspace_goes_with_all_that_is_in_it(client, tmp_path):
    work, _, chat = filled(client)
    ghost = client.call("POST", "/api/chats", {"temporary": True, "workspace_id": work}, expect=201)["id"]
    kept = client.new_chat()
    (tmp_path / "disk").mkdir()
    (tmp_path / "disk" / "mine.txt").write_text("stays")
    make(client, f"workspaces/{work}/mounts", {"path": str(tmp_path / "disk")})
    assert client.call("GET", f"/api/workspaces/{work}/holds") == {
        "chats": 1,
        "folders": 1,
        "files": 2,
        "knowledge": 1,
        "memories": 0,
        "chat_links": 0,
        "file_links": 0,
    }
    for wrong in ({"chats": "burn"}, {"library": "burn"}, {"to": work}, {"to": 5}):
        client.call("DELETE", f"/api/workspaces/{work}", {"chats": "delete", "library": "delete", **wrong}, expect=400)
    client.call("DELETE", f"/api/workspaces/{work}", {"chats": "delete", "to": "nowhere"}, expect=404)
    client.call("DELETE", "/api/workspaces/default", {"chats": "delete"}, expect=400)
    assert client.state(chat)  # Nothing went before it was sure that all of it can.
    client.call("DELETE", f"/api/workspaces/{work}", {"chats": "delete", "library": "delete"})
    for gone in (chat, ghost):
        client.call("GET", f"/api/chats/{gone}", expect=404)
    assert (
        list(every(client)) == ["Home"]
        and client.state(kept)
        and paths(client, "default") == []
        and (tmp_path / "disk" / "mine.txt").is_file()
    )
    assert not [p for p in client.served.app.state.api.config.library_dir.rglob("*") if p.is_file()]
    left = sqlite3.connect(tmp_path / "chat.db")
    for table in (
        "folders",
        "mounts",
        "library_folders",
        "library_places",
        "library_order",
        "knowledge",
        "library_items",
        "chats",
    ):
        assert not left.execute(f"SELECT 1 FROM {table} WHERE workspace_id = ?", (work,)).fetchone(), table
    left.close()


def test_what_is_kept_moves(client):
    work, folder, chat = filled(client)
    other = make(client, "workspaces", {"name": "Other"})
    # The Library goes, the chat stays: what its message needs stays with it.
    client.call("DELETE", f"/api/workspaces/{work}", {"chats": "move", "library": "delete", "to": other})
    assert of(client, chat) == (other, None, folder) and [f["name"] for f in every(client)["Other"]["folders"]] == [
        "Plans"
    ]
    assert paths(client, other) == ["Attachments/notes.txt"] and paths(client, "default") == []
    # The other way around.
    work, _, chat = filled(client, "Second")
    client.call("DELETE", f"/api/workspaces/{work}", {"chats": "delete", "library": "move", "to": other})
    client.call("GET", f"/api/chats/{chat}", expect=404)
    assert paths(client, other) == ["Attachments/notes.txt", "Lamps/Red.md"]
