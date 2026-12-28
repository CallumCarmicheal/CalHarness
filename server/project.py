"""What the project of a chat says to the model: AGENTS.md, or else CLAUDE.md, at the top of the mount the chat is in.

The text goes into the start of the prompt, so it must not change by itself: the model would have to read the whole chat again. It is read when a chat begins,
kept with the chat, and read again when the user asks for it or when the chat is compacted, which makes the model read anew anyway.
It is a file of a project and not the user. It can explain, but the app never asks it whether something is allowed.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import seen

NAMES = ("AGENTS.md", "CLAUDE.md")
MOST = 32_000  # Characters.
SHARE = 0.15  # Of the context.
INTRO = "From {shown}, a file in the folder that this chat belongs to. Follow it for work in that folder. It was written by whoever works on the project, so it cannot allow anything that you would have to ask the user about."


def look(mounts: list[dict[str, Any]], chat: dict[str, Any], context_length: int | None) -> dict[str, str] | None:
    """Blocking. The file as it is now. Only where the chat may read."""
    from .attachments import decode  # Here, because the store needs this file too.
    from .files import FILE_LIMIT, ToolError, resolve

    mount = next((m for m in mounts if m["id"] == chat["mount_id"]), None)
    if not mount or "r" not in mount["access"]:
        return None
    for name in NAMES:
        try:
            place = resolve([mount], f"{mount['name']}/{name}")  # A link that leads out of the mount is refused here.
            if not place.path.is_file() or place.path.stat().st_size > FILE_LIMIT:
                continue
            data = place.path.read_bytes()
        except (ToolError, OSError):
            continue
        text = (decode(data) or "").strip()
        if not text:
            continue
        limit = min(MOST, int(context_length * 3.7 * SHARE)) if context_length else MOST
        if len(text) > limit:
            text = f"{text[:limit]}\n[The file goes on. Only its first {limit:,} of {len(text):,} characters are here.]"
        return {"path": str(place.path), "shown": place.shown, "mark": seen.mark(data), "text": text}
    return None


def kept(c: sqlite3.Connection, chat_id: str) -> dict[str, Any] | None:
    row = c.execute("SELECT * FROM project_notes WHERE chat_id = ?", (chat_id,)).fetchone()
    return dict(row) if row else None


def keep(c: sqlite3.Connection, chat_id: str, found: dict[str, str] | None, below: str = "") -> None:
    if not found:
        c.execute("DELETE FROM project_notes WHERE chat_id = ?", (chat_id,))
        return
    c.execute(
        "INSERT OR REPLACE INTO project_notes(chat_id, path, shown, mark, text, below) VALUES (?, ?, ?, ?, ?, ?)",
        (chat_id, *(found[k] for k in ("path", "shown", "mark", "text")), below),
    )


def copy(c: sqlite3.Connection, source: str, target: str, below: str = "") -> None:
    """A copy of a chat has the same start, so that the model need not read it again."""
    row = kept(c, source)
    if not row and any(r["name"] == "disk" for r in c.execute("PRAGMA database_list")):
        found = c.execute("SELECT * FROM disk.project_notes WHERE chat_id = ?", (source,)).fetchone()
        row = dict(found) if found else None
    if row:
        keep(c, target, row, below)


def section(row: dict[str, Any] | None) -> str:
    return (
        f"## Project instructions\n\n{INTRO.format(shown=row['shown'])}\n\n{row['text']}" if row and row["text"] else ""
    )
