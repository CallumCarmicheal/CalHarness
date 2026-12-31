"""Which chats use what, what is left over, and deleting for good."""

from __future__ import annotations

import base64
import os
import sqlite3
import time

from server.db import load_migrations, migrate

from .fake_mcp import png
from .test_asking import call


def brought(client, name: str, data: bytes) -> dict:
    return client.call("POST", "/api/attachments", {"name": name, "data": base64.b64encode(data).decode()}, expect=201)


def two_chats(client) -> tuple[str, str, dict[str, dict]]:
    """The first has a picture and a text of its own, and a picture that the second has too."""
    one, other = client.new_chat(), client.new_chat()
    client.send(
        one,
        "look",
        attachments=[
            brought(client, "mine.png", png((1, 2, 3))),
            brought(client, "note.txt", b"a note"),
            brought(client, "both.png", png((9, 9, 9))),
        ],
    )
    items = {i["path"].split("/")[-1]: i for i in client.call("GET", "/api/library")["items"]}
    client.send(other, "and here", attachments=[client.call("POST", f"/api/library/{items['both.png']['id']}/attach")])
    return one, other, items


def names(items: list[dict]) -> list[str]:
    return sorted(i["path"].split("/")[-1] for i in items)


def on_disk(tmp_path) -> tuple[int, int]:
    return len(list((tmp_path / "media").glob("*.png"))), len(list((tmp_path / "library").rglob("*.gz")))


def test_a_chat_goes_with_its_files(client, tmp_path):
    one, other, items = two_chats(client)
    found = client.call("GET", f"/api/chats/{one}/files")
    assert names(found["go"]) == ["mine.png", "note.txt"] and names(found["stay"]) == ["both.png"]
    assert found["uses"] == {items["both.png"]["id"]: [other]} and other in found["chats"] and one not in found["chats"]
    uses = client.call("GET", "/api/library/uses")
    assert (
        sorted(uses["uses"][items["both.png"]["id"]]) == sorted([one, other])
        and uses["uses"][items["mine.png"]["id"]] == [one]
        and uses["hidden"] == {}
    )
    assert on_disk(tmp_path) == (2, 1)
    client.call("DELETE", f"/api/chats/{one}", {"files": True})
    assert names(client.call("GET", "/api/library")["items"]) == ["both.png"] and on_disk(tmp_path) == (1, 0)


def test_the_files_can_stay_and_be_cleaned_up_later(client, tmp_path):
    one, _, items = two_chats(client)
    client.call("POST", "/api/library", {"name": "own.md", "text": "mine"}, expect=201)
    client.call("POST", "/api/library", {"name": "rule.md", "folder": "Rules", "text": "always"}, expect=201)
    client.call("PUT", "/api/library/knowledge", {"path": "Rules"})
    client.call("DELETE", f"/api/chats/{one}", {"files": False})
    assert on_disk(tmp_path)[0] == 2
    left = client.call("GET", "/api/library/unused")["items"]
    assert {i["path"].split("/")[-1]: bool(i["keep"]) for i in left} == {
        "mine.png": False,
        "note.txt": False,
        "own.md": True,
    }
    # What a chat uses by now stays.
    assert client.call(
        "POST", "/api/library/remove", {"ids": [items["both.png"]["id"], items["mine.png"]["id"]], "unused": True}
    ) == {"removed": 1}
    assert (
        names(client.call("GET", "/api/library")["items"]) == ["both.png", "note.txt", "own.md", "rule.md"]
        and on_disk(tmp_path)[0] == 1
    )
    for wrong in ({}, {"ids": []}, {"ids": "all"}, {"ids": [5]}):
        client.call("POST", "/api/library/remove", wrong, expect=400)


def test_what_a_list_names_is_not_used_by_it(client):
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    id = client.call("POST", "/api/library", {"name": "own.md", "text": "mine"}, expect=201)["id"]
    chat = client.new_chat()
    client.send(chat, call("library__list_items"))
    assert id in str(client.state(chat)["messages"]) and client.call("GET", "/api/library/uses")["uses"] == {}
    client.send(chat, f"See #lib:{id}")
    assert client.call("GET", "/api/library/uses")["uses"] == {id: [chat]}


def test_a_picture_in_a_chat_stays_there(client, tmp_path):
    _, _, items = two_chats(client)
    client.call("DELETE", f"/api/library/{items['mine.png']['id']}")
    assert "mine.png" not in names(client.call("GET", "/api/library")["items"])
    assert client.http.get(items["mine.png"]["url"]).status_code == 200 and on_disk(tmp_path)[0] == 2


def test_nothing_of_a_deleted_file_stays_in_the_database(client, tmp_path):
    client.call("PATCH", "/api/servers/knowledge", {"enabled": True})
    id = client.call(
        "POST",
        "/api/library",
        {"name": "secret.md", "folder": "Rules", "text": "# Zebra\nThe quagga sleeps."},
        expect=201,
    )["id"]
    client.call("PUT", "/api/library/knowledge", {"path": "Rules"})
    client.send(client.new_chat(), call("knowledge__search", text="quagga", words="quagga", query="quagga"))
    c = sqlite3.connect(tmp_path / "chat.db")
    assert "quagga" in c.execute("SELECT text FROM knowledge_sections WHERE item_id = ?", (id,)).fetchone()[0]
    client.call("DELETE", f"/api/library/{id}")
    for table, column in (
        ("library_items", "id"),
        ("library_versions", "item_id"),
        ("library_drafts", "item_id"),
        ("knowledge_indexed", "item_id"),
        ("knowledge_sections", "item_id"),
    ):
        assert not c.execute(f"SELECT 1 FROM {table} WHERE {column} = ?", (id,)).fetchone(), table
    c.close()


def test_the_disk_against_the_database(client, tmp_path):
    _, _, items = two_chats(client)
    old = time.time() - 7200
    for path, data in (
        ("media/" + "a" * 32 + ".png", png((5, 5, 5))),
        ("library/bb/" + "b" * 32 + ".gz", b""),
        ("media/holiday.png", png()),
    ):
        (tmp_path / path).parent.mkdir(exist_ok=True)
        (tmp_path / path).write_bytes(data)
        os.utime(tmp_path / path, (old, old))
    (tmp_path / "media" / ("c" * 32 + ".png")).write_bytes(png())  # From just now: a message may be about to have it.
    (tmp_path / "media" / items["mine.png"]["url"].rsplit("/", 1)[1]).unlink()
    found = client.call("GET", "/api/library/disk")
    assert (
        {f["name"][0]: f["kind"] for f in found["strays"]} == {"a": "image", "b": "text"}
        and names(found["missing"]) == ["mine.png"]
        and found["view"]
        and found["all"]
    )
    assert client.http.get(f"/api/library/disk/{'a' * 32}.png").headers["content-type"] == "image/png"
    for not_left in ("c" * 32 + ".png", items["both.png"]["url"].rsplit("/", 1)[1], "holiday.png", "..%2Fchat.db"):
        assert client.http.get(f"/api/library/disk/{not_left}").status_code == 404
    # Only what is really left over goes, whatever is asked for.
    both = items["both.png"]
    assert client.call(
        "POST",
        "/api/library/disk",
        {
            "files": ["a" * 32 + ".png", "holiday.png", both["url"].rsplit("/", 1)[1]],
            "items": [items["mine.png"]["id"], both["id"]],
        },
    ) == {"removed": 2}
    after = client.call("GET", "/api/library/disk")
    assert [f["name"][0] for f in after["strays"]] == ["b"] and after["missing"] == []
    assert (tmp_path / "media" / "holiday.png").exists() and client.http.get(both["url"]).status_code == 200


def test_what_was_only_hidden_is_deleted_for_good(tmp_path, start_app):
    client = start_app()
    _, _, items = two_chats(client)
    for chat in client.call("GET", "/api/chats"):
        client.call("DELETE", f"/api/chats/{chat['id']}", {"files": False})
    client.served.stop()
    c = sqlite3.connect(tmp_path / "chat.db")
    # As it was before.
    c.executescript(
        "".join(
            f"ALTER TABLE {table} DROP COLUMN {key};"
            for table in ("mounts", "folders", "chats")
            for key in ("memory_inherit", "memory_contribute")
        )
        + "ALTER TABLE sessions DROP COLUMN locked_at; DROP TABLE background_agents; DROP TABLE commands; DROP TABLE made_times; DROP TABLE made_folders; DROP TRIGGER folder_memories; DROP TRIGGER mount_memories; DROP TRIGGER workspace_memories; DROP TABLE place_memories;"
        "ALTER TABLE memories DROP COLUMN headline; ALTER TABLE memories DROP COLUMN always;"
        "ALTER TABLE workspaces DROP COLUMN memory_on; ALTER TABLE workspaces DROP COLUMN memory_levels;"
        "DROP TABLE chat_pages; DROP TABLE workspace_pages; ALTER TABLE users DROP COLUMN auto_login; ALTER TABLE users DROP COLUMN nickname; ALTER TABLE users DROP COLUMN tell_name; DROP INDEX library_path; DROP TABLE library_gone; ALTER TABLE library_items ADD COLUMN deleted_at INTEGER;"
        "CREATE UNIQUE INDEX library_path ON library_items(workspace_id, path COLLATE NOCASE) WHERE deleted_at IS NULL; PRAGMA user_version = 51;"
    )
    c.execute(
        "UPDATE library_items SET deleted_at = 5 WHERE id IN (?, ?)", (items["mine.png"]["id"], items["note.txt"]["id"])
    )
    c.commit()
    c.close()
    client = start_app()
    assert names(client.call("GET", "/api/library")["items"]) == ["both.png"] and on_disk(tmp_path) == (1, 0)
    c = sqlite3.connect(tmp_path / "chat.db")
    assert (
        c.execute("SELECT count(*) FROM library_gone").fetchone()[0] == 0
        and c.execute("SELECT count(*) FROM library_versions").fetchone()[0] == 1
    )
    c.close()
