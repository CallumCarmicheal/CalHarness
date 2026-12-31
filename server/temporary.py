"""Chats that are not saved: temporary ones, and questions on the side of another chat (/aside).

They live in a second database in memory, see db.py, and are gone when CalHarness closes. Everything else works as for other chats.
These functions take the connection of that database.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from . import store

TITLE = "Temporary chat"
ASIDES = 10  # As many are kept. Older ones make room.
NOTE = (
    "This is a question on the side about the chat so far. Answer just this question, briefly, and do not go on with the work above. "
    "Nothing of this becomes part of that chat."
)


def create(c: sqlite3.Connection, fields: dict[str, Any]) -> dict[str, Any]:
    return store.create_chat(c, **{"title": TITLE, **fields})  # A given title is never replaced by one the model finds.


def aside(c: sqlite3.Connection, source: dict[str, Any], path: list[dict[str, Any]]) -> dict[str, Any]:
    """A copy of the chat as it is now, so the model has it in its cache and knows all of it."""
    chat = store.copy_chat(c, source, path, f"{source['title']} (aside)")
    c.execute(
        "UPDATE chats SET temporary = 'aside', origin = ?, starts_after = ? WHERE id = ?",
        (source["id"], chat["active_leaf_id"], chat["id"]),
    )
    return store.get_chat(c, chat["id"])


def asides(c: sqlite3.Connection, origin: str | None = None) -> list[str]:
    """Oldest first, of one chat or of all."""
    return [
        r["id"]
        for r in c.execute(
            "SELECT id FROM chats WHERE temporary = 'aside' AND (? IS NULL OR origin = ?) ORDER BY rowid",
            (origin, origin),
        )
    ]


def all_ids(c: sqlite3.Connection) -> list[str]:
    return [r["id"] for r in c.execute("SELECT id FROM chats")]


def keep(c: sqlite3.Connection, chat_id: str) -> None:
    """Moves a chat to the saved ones. It stays the same chat, with the same ids."""
    chat = store.get_chat(c, chat_id)

    def move(table: str, where: str, leave_out: tuple[str, ...] = ()) -> None:
        names = ", ".join(
            r["name"] for r in c.execute(f"PRAGMA disk.table_info({table})") if r["name"] not in leave_out
        )
        order = " ORDER BY seq" if table == "messages" else ""
        c.execute(
            f"INSERT INTO disk.{table}({names}) SELECT {names} FROM main.{table} WHERE {where} = ?{order}", (chat_id,)
        )

    move("chats", "id")
    move("messages", "chat_id", ("seq",))
    move("queue", "chat_id")
    move("background_agents", "chat_id")
    move("commands", "chat_id")
    move("chat_work", "chat_id")
    move("file_changes", "chat_id", ("seq",))
    move("project_notes", "chat_id")
    move("picture_numbers", "chat_id")
    move("chat_pages", "chat_id")
    move("memories", "chat_id")
    move("rewrite_items", "chat_id")
    if chat["title"] == TITLE:  # Named after its first question, and the model may still find a better one.
        first = c.execute(
            "SELECT parts FROM main.messages WHERE chat_id = ? ORDER BY seq LIMIT 1", (chat_id,)
        ).fetchone()
        text = " ".join(p["text"] for p in json.loads(first["parts"]) if p["type"] == "text") if first else ""
        title = " ".join(text.split())
        c.execute(
            "UPDATE disk.chats SET title = ?, title_auto = ? WHERE id = ?",
            (store.short_title(title) or "New chat", 2 if title else 1, chat_id),
        )
    c.execute("DELETE FROM main.chats WHERE id = ?", (chat_id,))
    for agent in c.execute("SELECT id FROM main.chats WHERE parent_id = ?", (chat_id,)).fetchall():
        keep(c, agent["id"])
