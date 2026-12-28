"""Which chats use what is in the Library, and what is left over: files that no chat uses, and files on the disk that nothing knows.

Nothing of this is kept anywhere. It is read from the messages each time, so it cannot be wrong. A chat uses an item when a message holds the
file or the picture, names it with #lib:, or has a tool call that wrote or read it. That a list of the Library named it does not count.
"""

from __future__ import annotations

import gzip
import re
import sqlite3
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from . import knowledge, library, media, store

Conn = sqlite3.Connection
USED = re.compile(r'/api/media/([0-9a-f]{32}\.[a-z]+)|(?<!\\)"id": ?"([0-9a-f]{12})"|\blib:([0-9a-f]{12})\b')
FRESH = 3600  # Seconds. A file that is younger may belong to a message that is just being written.
START = 4000  # Characters of a text to look at.


def read(c: Conn) -> dict[str, set[str]]:
    """The chats of each id of an item and each name of a picture. An agent counts as the chat it works for."""
    above = {r["id"]: r["parent_id"] for r in c.execute("SELECT id, parent_id FROM chats")}

    def top(chat: str) -> str:
        seen = set()
        while above.get(chat) and chat not in seen:
            seen.add(chat)
            chat = above[chat]
        return chat

    out: dict[str, set[str]] = {}
    for row in c.execute(
        "SELECT chat_id, parts || coalesce(undo, '') || coalesce(extras, '') AS text FROM messages UNION ALL SELECT chat_id, attachments FROM queue"
    ):
        found = {a or b or d for a, b, d in USED.findall(row["text"] or "")}
        if found:
            chat = top(row["chat_id"])
            for one in found:
                out.setdefault(one, set()).add(chat)
    return out


def pictures(c: Conn, ids: Iterable[str]) -> dict[str, set[str]]:
    """The names of all pictures that these items have, with their older versions."""
    out: dict[str, set[str]] = {id: set() for id in ids}
    for row in c.execute("SELECT item_id, media FROM library_versions WHERE media IS NOT NULL"):
        if row["item_id"] in out:
            out[row["item_id"]].add(row["media"])
    return out


def of(c: Conn, items: list[dict[str, Any]]) -> dict[str, set[str]]:
    """The chats that use each of these items."""
    used, names = read(c), pictures(c, (i["id"] for i in items))
    return {i["id"]: used.get(i["id"], set()).union(*(used.get(n, set()) for n in names[i["id"]])) for i in items}


def titles(c: Conn, access: Any, chats: set[str]) -> dict[str, str]:
    """Those that this user can open now. The others are only counted."""
    rows = [store.get_chat(c, r["id"]) for r in c.execute("SELECT id FROM chats") if r["id"] in chats]
    return {chat["id"]: chat["title"] for chat in rows if access.seen(chat)}


def chosen(item: dict[str, Any], bases: list[dict[str, Any]]) -> str:
    """Why this stays although no chat uses it: the user did something with it. "" if they did nothing."""
    if item["always"] or knowledge.of(item["path"], bases):
        return "In a Knowledge Base"
    if not item["chat_id"]:
        return "You added it to the Library"
    made = item["made"] or {}
    home = (
        library.ATTACHED
        if item["origin"] == "attached"
        else str(made["plugin"]).capitalize()
        if made.get("plugin")
        else ""
    )
    if home and not item["path"].lower().startswith(home.lower() + "/"):
        return "You moved it"
    if item["about"] and item["origin"] == "attached" or item["versions"] > 1 and item["by"] == "user":
        return "You changed it"
    return ""


def unused(c: Conn) -> list[dict[str, Any]]:
    """What no chat uses, with why it would better stay."""
    items, bases = library.listed(c), knowledge.bases(c)
    used = of(c, items)
    left = [{**i, "keep": chosen(i, bases)} for i in items if not used[i["id"]]]
    return [i for i in left if i["keep"] != "In a Knowledge Base"]


def of_chat(c: Conn, chat_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, set[str]]]:
    """What this chat has in the Library: what can go with it, what stays and why, and the other chats that use each."""
    items, bases = library.listed(c), knowledge.bases(c)
    used, go, stay = of(c, items), [], []
    inside = {chat_id, *_agents(c, chat_id)}
    for item in items:
        chats = used[item["id"]]
        if chat_id not in chats and item["chat_id"] not in inside:
            continue
        others = used[item["id"]] = chats - {chat_id}
        why = "Used in other chats" if others else chosen(item, bases)
        (stay if why else go).append({**item, "keep": why})
    return go, stay, used


def _agents(c: Conn, chat_id: str) -> set[str]:
    return {
        r["id"]
        for r in c.execute(
            "WITH RECURSIVE below(id) AS (SELECT id FROM chats WHERE parent_id = ? UNION SELECT c.id FROM chats c JOIN below b ON c.parent_id = b.id) SELECT id FROM below",
            (chat_id,),
        )
    }


def drop(c: Conn, ids: Iterable[str], only_unused: bool = False) -> tuple[list[str], set[str], int]:
    """Takes these out of the Library for good. The versions whose files can go, the names of pictures that may be unused now, and how many it were.
    `only_unused`: what a chat uses by now stays."""
    items = [library.find(c, id) for id in dict.fromkeys(ids)]
    if only_unused:
        used = of(c, items)
        items = [i for i in items if not used[i["id"]]]
    ids = [i["id"] for i in items]
    names = set().union(*pictures(c, ids).values())
    return library.remove(c, ids), names, len(ids)


# --- the disk -------------------------------------------------------------


def versions(c: Conn) -> set[str]:
    return {r["id"] for r in c.execute("SELECT id FROM library_versions WHERE media IS NULL")}


def strays(
    library_dir: Path, media_dir: Path, known: set[str], used: set[str], age: float = FRESH
) -> list[dict[str, Any]]:
    """Files of ours that nothing in the database knows. What has another name was put there by someone else, and is left out."""
    before, out = time.time() - age, []

    def add(path: Path, kind: str, name: str) -> None:
        try:
            stat = path.stat()
        except OSError:
            return
        if stat.st_mtime < before:
            out.append({"name": name, "kind": kind, "size": stat.st_size, "changed": int(stat.st_mtime * 1000)})

    for path in media_dir.glob("*") if media_dir.is_dir() else []:
        name = media.name_in(path)
        if media.NAME.fullmatch(name) and name not in used:
            add(path, "image", name)
    for path in library_dir.glob("??/*.gz") if library_dir.is_dir() else []:
        if library.NAME.fullmatch(path.stem) and path.stem not in known:
            add(path, "text", path.stem)
    return sorted(out, key=lambda f: -f["changed"])


def missing(library_dir: Path, media_dir: Path, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Items whose file is not on the disk any more."""

    def there(item: dict[str, Any]) -> bool:
        return (
            media.find(media_dir, item["url"].removeprefix("/api/media/")) is not None
            if item["url"]
            else library.has(library_dir, item["version"])
        )

    return [i for i in items if not there(i)]


def start_of(library_dir: Path, version: str) -> str:
    """How a text begins that nothing knows any more."""
    try:
        with gzip.open(library.file_of(library_dir, version), "rt", encoding="utf-8", errors="replace") as file:
            return file.read(START)
    except (OSError, EOFError):
        return ""
