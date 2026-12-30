"""The Library: files of the app itself, for the user and the model."""

from __future__ import annotations

import base64
import json
import sqlite3

import pytest

from server import library, usage
from server.db import Connection, migrate, with_shelves
from server.store import Invalid, NotFound

from .conftest import path_of, text_of
from .fake_mcp import png
from .test_asking import answer, asked, call, end


@pytest.fixture
def c(tmp_path):
    conn = with_shelves(sqlite3.connect(tmp_path / "chat.db", isolation_level=None, factory=Connection))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn, tmp_path / "chat.db")
    conn.shelf = "default"
    yield conn
    conn.close()


@pytest.fixture
def lib(client):
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    client.call("PATCH", "/api/settings", {"ui_mode": "off"})
    return client


def paths(items):
    return [i["path"] for i in items]


# --- storage --------------------------------------------------------------


def test_names_are_cleaned_and_never_lead_out():
    assert library.clean_path(" a\\b // c.md ") == "a/b/c.md" and library.clean_path("/a/./b") == "a/b"
    for bad in ("..", "a/../b", "", " / ", "a\nb", "x/" * 20 + "x", "x" * 500, None, 3):
        with pytest.raises(Invalid):
            library.clean_path(bad)


def test_versions_are_kept_and_compressed(c, tmp_path):
    item = library.add(c, tmp_path, "notes/plan.md", text="one " * 1000)
    assert library.write(c, tmp_path, "NOTES/plan.md", "two", "model")["versions"] == 2
    assert library.write(c, tmp_path, item["id"], "two", "model")["versions"] == 2  # Nothing changed.
    first = library.versions(c, item["id"])[-1]["id"]
    assert library.read(tmp_path, first) == "one " * 1000 and library.file_of(tmp_path, first).stat().st_size < 200
    now = library.go_back(c, tmp_path, item["id"], first, "user")
    assert now["versions"] == 3 and now["size"] == 4000 and now["by"] == "user"
    gone = library.remove(c, [item["id"]])
    library.clean_up(tmp_path, gone)
    assert len(gone) == 3 and not list(tmp_path.rglob("*.gz"))


def test_moving_deleting_and_restoring(c, tmp_path):
    a, b = (library.add(c, tmp_path, p, text=p) for p in ("x_1/a.md", "x_1/deep/b.md"))
    library.add(c, tmp_path, "xz1/c.md", text="c")  # The _ in the folder's name is only itself.
    assert library.add(c, tmp_path, "x_1/A.md", text="other")["path"] == "x_1/A (2).md"
    assert library.move(c, "x_1/A (2).md", "xz1/")["path"] == "xz1/A (2).md"
    with pytest.raises(Invalid):
        library.move(c, a["id"], "x_1/deep/b.md")
    library.make_folder(c, "x_1/empty")
    assert library.move_folder(c, "x_1", "y/z") == "y/z"
    assert library.folders(c) == ["xz1", "y", "y/z", "y/z/deep", "y/z/empty"]
    with pytest.raises(Invalid):
        library.move_folder(c, "y", "y/z/more")
    gone = library.drop_folder(c, "Y")
    assert set(gone) == {a["id"], b["id"]} and usage.drop(c, gone)[2] == 2
    assert paths(library.listed(c)) == ["xz1/A (2).md", "xz1/c.md"] and library.folders(c) == ["xz1"]
    with pytest.raises(NotFound):
        library.find(c, a["id"])
    # Nothing is left of it, and its name is free.
    assert not c.execute("SELECT 1 FROM library_versions WHERE item_id = ?", (a["id"],)).fetchone()
    assert library.add(c, tmp_path, "y/z/a.md", text="new")["path"] == "y/z/a.md"


def test_search(c, tmp_path):
    library.add(
        c, tmp_path, "a.md", text="one\nThe Lamp is red\nthree\nfour\nlamp again\n" + "x" * 5000 + "lamp" + "y" * 5000
    )
    library.add(c, tmp_path, "lamps/list.txt", text="nothing", about="")
    found, more = library.search(tmp_path, library.listed(c), "lamp", around=1)
    assert paths(f["item"] for f in found) == ["a.md", "lamps/list.txt"] and not more and found[0]["places"] == 3
    assert [(x["line"], x["hit"]) for x in found[0]["lines"]] == [
        (1, False),
        (2, True),
        (3, False),
        (4, False),
        (5, True),
        (6, True),
    ]
    assert max(len(x["text"]) for x in found[0]["lines"]) < 310 and "lamp" in found[0]["lines"][-1]["text"]
    assert library.search(tmp_path, library.listed(c), r"^the \w+ is", True)[0][0]["places"] == 1
    assert library.search(tmp_path, library.listed(c), "a.c")[0] == []  # Not a pattern unless it is said to be one.
    with pytest.raises(Invalid):
        library.search(tmp_path, [], "(", True)


def test_a_pattern_that_never_ends_is_stopped(c, tmp_path, monkeypatch):
    monkeypatch.setattr(library, "SECONDS", 0.5)
    library.add(c, tmp_path, "a.md", text="a" * 60 + "!")
    assert library.search(tmp_path, library.listed(c), r"(a|aa)+$", True) == ([], True)


def test_an_order_by_hand(c, tmp_path):
    for name in ("b.md", "a.md", "c.md", "sub/x.md", "deep/y.md"):
        library.add(c, tmp_path, f"k/{name}", text=name)

    def shown():
        return [f.split("/")[-1] for f, _ in library.inside(c, "k")[0]] + [
            i["path"][2:] for i in library.inside(c, "k")[1]
        ]

    assert shown() == ["deep", "sub", "a.md", "b.md", "c.md"]
    library.arrange(c, "K", ["sub/", "c.md", "k/b.md"])
    assert shown() == ["sub", "deep", "c.md", "b.md", "a.md"]
    library.move(c, "k/c.md", "k/z.md")  # Keeps its place.
    library.move_folder(c, "k", "m")
    assert [i["path"] for i in library.inside(c, "m")[1]] == ["m/z.md", "m/b.md", "m/a.md"]
    library.move(c, "m/z.md", "z.md")
    library.move(c, "z.md", "m/z.md")
    assert [i["path"] for i in library.inside(c, "m")[1]] == ["m/b.md", "m/a.md", "m/z.md"]
    with pytest.raises(NotFound):
        library.arrange(c, "m", ["nope"])
    library.arrange(c, "m", [])
    assert paths(library.listed(c)) == ["m/a.md", "m/b.md", "m/deep/y.md", "m/sub/x.md", "m/z.md"]


def test_the_folder_for_attachments_gets_its_new_name(tmp_path, monkeypatch):
    conn = sqlite3.connect(tmp_path / "old.db", isolation_level=None)
    conn.row_factory = sqlite3.Row
    from server import db

    for file in sorted(db.MIGRATIONS.glob("*.sql")):
        if file.name < "022":
            conn.executescript(file.read_text("utf8"))
    for id, path in (
        ("1", "Attached/a.md"),
        ("2", "attached/sub/b.md"),
        ("3", "Attachments/a.md"),
        ("4", "Attached too/c.md"),
    ):
        conn.execute(
            "INSERT INTO library_items(id, path, kind, origin, created_at, updated_at) VALUES (?, ?, 'text', 'user', 0, 0)",
            (id, path),
        )
    conn.execute("INSERT INTO library_folders VALUES ('Attached/sub')")
    conn.executescript((db.MIGRATIONS / "022_library.sql").read_text("utf8"))
    assert [r["path"] for r in conn.execute("SELECT path FROM library_items ORDER BY id")] == [
        "Attachments/1 a.md",
        "Attachments/sub/b.md",
        "Attachments/a.md",
        "Attached too/c.md",
    ]
    assert conn.execute("SELECT path FROM library_folders").fetchone()["path"] == "Attachments/sub"
    conn.close()


# --- tools ----------------------------------------------------------------


def test_the_model_writes_reads_and_changes(lib, requests):
    chat = lib.new_chat()

    def does(tool, **args):
        lib.send(chat, call(f"library__{tool}", **args))
        return next(p for p in path_of(lib.state(chat))[-1]["parts"] if p["type"] == "tool")

    made = does(
        "write_item",
        path="stories/harbour.md",
        text="The lamp was red.\nThe sea was red.",
        about="A story about a harbour",
    )
    assert made["status"] == "done" and made["data"]["item"]["path"] == "stories/harbour.md"
    assert "2 times" in does("edit_item", item="stories/harbour.md", find="red", replace="blue")["result"]
    assert (
        does("edit_item", item="stories/harbour.md", find="lamp was red", replace="lamp was blue")["status"] == "done"
    )
    assert "lamp was blue.\nThe sea was red." in does("view_item", item=made["data"]["item"]["id"])["result"]
    does("write_item", path="stories/harbour.md", text="The end.", append=True)
    assert "4: The end." not in (hit := does("search_items", text="the end")["result"]) and "3: The end." in hit
    assert "A story about a harbour" in does("list_items", folder="Stories")["result"]
    assert "no folder" in does("list_items", folder="nowhere")["result"]
    top = does("list_items")["result"]  # As ls shows it.
    assert (
        "- stories/ (folder, 1 item)" in top
        and "harbour.md" not in top
        and "harbour.md" in does("list_items", all=True)["result"]
    )
    does("write_item", path="stories/zebra.md", text="x")
    assert "1. zebra.md\n2. harbour.md" in does("order_items", folder="stories", items=["zebra.md"])["result"]
    does("describe_item", item="stories/zebra.md", about="On stripes")
    assert (inside := does("list_items", folder="stories")["result"]).index("On stripes") < inside.index("harbour.md")
    lib.call(
        "DELETE",
        f"/api/library/{next(i['id'] for i in lib.call('GET', '/api/library')['items'] if 'zebra' in i['path'])}",
    )
    assert does("move_item", item="stories", to="old/")["result"].endswith("old/stories.")
    all = lib.call("GET", "/api/library")
    assert [(i["path"], i["versions"], i["by"], i["chat_title"]) for i in all["items"]] == [
        ("old/stories/harbour.md", 3, "model", lib.state(chat)["chat"]["title"])
    ]
    # Deleting asks. For a folder it always does.
    part = asked(lib, chat, call("library__delete_item", item="old/stories/harbour.md"))
    assert "for good" in part["ask"]["text"] and part["ask"]["always"] is False
    answer(lib, chat, part, "deny")
    end(lib, chat)
    part = asked(lib, chat, call("library__delete_folder", path="old"))
    assert part["ask"]["details"] == ["old/stories/harbour.md"] and part["ask"]["always"] is False
    answer(lib, chat, part, "always")
    end(lib, chat)
    assert next(t["policy"] for t in lib.servers()["library"]["tools"] if t["name"] == "delete_folder") == "ask"
    assert lib.call("GET", "/api/library")["items"] == []


def test_long_texts_come_in_pieces(lib):
    lib.call("PATCH", "/api/settings", {"tool_result_limit": 2000})
    lib.call("POST", "/api/library", {"name": "long.txt", "text": "\n".join(f"line {i}" for i in range(1, 400))})
    lib.call("POST", "/api/library", {"name": "wide.txt", "text": "z" * 5000 + "END"})
    chat = lib.new_chat()

    def view(**args):
        lib.send(chat, call("library__view_item", **args))
        part = next(p for p in path_of(lib.state(chat))[-1]["parts"] if p["type"] == "tool")
        assert "full_length" not in part
        return part["result"]

    seen, at = [], 1
    for _ in range(9):
        got = view(item="long.txt", from_line=at)
        seen += [x for x in got.split("\n") if x.startswith("line ")]
        if "[Goes on. Next: " not in got:
            break
        at = int(got.rsplit("from_line ", 1)[1].rstrip("]"))
    assert seen == [f"line {i}" for i in range(1, 400)]
    assert (
        "library__view_item with item" in (got := view(item="wide.txt")) and "from_line 1, from_character 1700]" in got
    )
    assert view(item="wide.txt", from_line=1, from_character=3400).endswith("END")


def test_a_temporary_chat_only_reads(lib):
    lib.call("POST", "/api/library", {"name": "a.md", "text": "hello there"})
    chat = lib.call("POST", "/api/chats", {"temporary": True})["id"]
    lib.send(chat, call("library__view_item", item="a.md"))
    assert "hello there" in text_of(path_of(lib.state(chat))[-1])
    lib.send(chat, call("library__write_item", path="b.md", text="x"))
    assert "Nothing is saved" in text_of(path_of(lib.state(chat))[-1])
    part = lib.call("POST", "/api/attachments", {"name": "secret.txt", "data": base64.b64encode(b"secret").decode()})
    lib.send(chat, "look", attachments=[part])
    assert paths(lib.call("GET", "/api/library")["items"]) == ["a.md"]
    lib.call("POST", f"/api/chats/{chat}/keep")
    assert paths(lib.call("GET", "/api/library")["items"]) == ["a.md", "Attachments/secret.txt"]


# --- files of messages ----------------------------------------------------


def attach(client, name, data):
    return client.call("POST", "/api/attachments", {"name": name, "data": base64.b64encode(data).decode()}, expect=201)


def test_attached_files_are_in_the_library_until_nothing_uses_them(client, tmp_path):
    text, image = attach(client, "a/b: notes.txt", b"some notes"), attach(client, "dot.png", png())
    chat = client.new_chat()
    client.send(chat, "look", attachments=[text, image])
    items = client.call("GET", "/api/library")["items"]
    assert {i["id"]: i["kind"] for i in items} == {text["id"]: "text", image["id"]: "image"} and all(
        i["origin"] == "attached" for i in items
    )
    # Attached again, it is still the same one.
    again = client.call("POST", f"/api/library/{text['id']}/attach")
    assert again["text"] == "some notes" and again["id"] == text["id"]
    other = client.new_chat()
    client.send(other, "and here", attachments=[again])
    assert len(client.call("GET", "/api/library")["items"]) == 2
    copy = client.call("POST", "/api/chats/import", client.call("GET", f"/api/chats/{chat}/export.json"), expect=201)[
        "id"
    ]
    client.call("DELETE", f"/api/chats/{chat}")
    assert len(client.call("GET", "/api/library")["items"]) == 2
    client.call("DELETE", f"/api/chats/{copy}")
    assert [i["id"] for i in client.call("GET", "/api/library")["items"]] == [text["id"]]
    assert not list((tmp_path / "media").glob("*.png"))
    # Moved out of its folder, it is the user's own.
    client.call("PATCH", f"/api/library/{text['id']}", {"path": "Mine/notes.txt"})
    client.call("DELETE", f"/api/chats/{other}")
    assert paths(client.call("GET", "/api/library")["items"]) == ["Mine/notes.txt"]


def test_after_compaction_files_are_read_from_the_library(lib, requests):
    from .test_compaction import noted, settled, wait_for

    text, image = attach(lib, "lamp.txt", b"The secret word is marmalade."), attach(lib, "dot.png", png())
    chat = lib.new_chat()
    lib.send(chat, "here", attachments=[text, image])
    lib.send(chat, "second question")
    lib.call("POST", f"/api/chats/{chat}/compact")
    wait_for(lambda: noted(lib, chat))
    settled(lib, chat)
    lib.send(chat, call("library__view_item", item=text["id"]))
    sent = json.dumps(requests[-1], ensure_ascii=False)
    assert (
        f"Attached text {text['id']}" in sent
        and f"Image {image['id']}, address" in sent
        and "They are in the Library" in sent
    )
    assert "read_attachment" not in sent and "marmalade" in text_of(path_of(lib.state(chat))[-1])
    # Without the Library, the chat gives its files itself.
    lib.call("PATCH", "/api/servers/library", {"enabled": False})
    lib.send(chat, "more")
    assert "chat_files__read_attachment" in json.dumps(requests[-1])


def test_files_from_before_come_in_once(start_app, tmp_path):
    client = start_app()
    chat = client.new_chat()
    part = attach(client, "old.txt", b"from before")
    client.send(chat, "look", attachments=[part])
    client.served.stop()
    base = sqlite3.connect(tmp_path / "chat.db")
    base.execute("DELETE FROM library_items")
    base.execute("DELETE FROM settings WHERE key = 'library_filled'")
    base.commit()
    base.close()
    client = start_app()
    assert paths(client.call("GET", "/api/library")["items"]) == ["Attachments/old.txt"]
    client.call("DELETE", f"/api/library/{part['id']}")
    client.served.stop()
    client = start_app()
    assert client.call("GET", "/api/library")["items"] == []


# --- the user -------------------------------------------------------------


def test_what_the_user_can_do(client, tmp_path):
    image = client.call(
        "POST",
        "/api/library",
        {"name": "dot.png", "folder": "pictures", "data": base64.b64encode(png()).decode()},
        expect=201,
    )
    page = client.call("POST", "/api/library", {"name": "page.html", "text": "<script>alert(1)</script>"}, expect=201)
    file = client.http.get(f"/api/library/{page['id']}/file")
    assert (
        file.headers["content-disposition"].startswith("attachment")
        and file.headers["content-type"] == "application/octet-stream"
        and file.text.startswith("<script>")
    )
    changed = client.call("PATCH", f"/api/library/{page['id']}", {"text": "new", "about": " a  page ", "path": "web/"})
    assert (changed["path"], changed["about"], changed["text"], changed["versions"]) == (
        "web/page.html",
        "a page",
        "new",
        2,
    )
    old = changed["history"][-1]["id"]
    assert client.call("GET", f"/api/library/{page['id']}?version={old}")["text"].startswith("<script>")
    client.call("GET", f"/api/library/{page['id']}?version={'0' * 32}", expect=404)
    assert client.call("PATCH", f"/api/library/{page['id']}", {"version": old})["versions"] == 3
    assert client.call("GET", "/api/library/search?q=ALERT")["found"][0]["id"] == page["id"]
    assert client.call("DELETE", "/api/library/folders", {"path": "web"}) == {"deleted": 1}
    client.call("POST", "/api/library/remove", {}, expect=400)
    assert not list((tmp_path / "library").rglob("*.gz"))  # Its three versions went from the disk at once.
    assert client.call("POST", "/api/library/remove", {"ids": [image["id"]]}) == {"removed": 1}
    client.call("GET", f"/api/library/{image['id']}", expect=404)
    assert not list((tmp_path / "library").rglob("*.gz")) and not list((tmp_path / "media").glob("*.png"))


def test_the_list_says_what_each_takes_on_the_drive(client, tmp_path):
    item = client.call("POST", "/api/library", {"name": "a.md", "text": "x" * 50_000})
    disk = lambda: client.call("GET", "/api/library")["items"][0]["disk"]  # noqa: E731
    files = lambda: [f.stat().st_size for f in (tmp_path / "library").rglob("*.gz")]  # noqa: E731
    assert disk() == sum(files()) < 1000  # Compressed.
    client.call("PATCH", f"/api/library/{item['id']}", {"text": "y" * 60_000})
    assert len(files()) == 2 and disk() == sum(files())  # With the version before.
    client.call("PATCH", "/api/settings", {"library_size_red": 0}, expect=400)
