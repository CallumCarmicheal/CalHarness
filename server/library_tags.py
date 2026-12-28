"""`#lib:<id>` and `#kb:<id>` in a message: a file, a folder or a Knowledge Base of the Library, by the id it keeps for good.

The user sees and writes its name, see `web/src/named.ts`. What is meant goes with the message as it is when it is sent, as with an attached file.
`tags.py` has the same for what plugins made.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path, PurePosixPath
from typing import Any

from . import knowledge, library, store, tags

LISTED = 30


def _folder(c: sqlite3.Connection, tag: str, path: str, chat: dict[str, Any]) -> str:
    base = next((b for b in knowledge.for_chat(c, chat) if b["path"].lower() == path.lower()), None)
    if base:
        return (
            f"#{tag} is the Knowledge Base “{base['path']}”"
            + (f", about: {base['about']}" if base["about"] else "")
            + f". The user wants you to use it for this, so search it first (base: {base['path']})."
        )
    items = library.listed(c, path)
    lines = [f"- {i['path']} (id {i['id']})" for i in items[:LISTED]]
    if len(items) > LISTED:
        lines.append(f"- and {len(items) - LISTED} more")
    return f"#{tag} is the folder “{path}” in the Library. " + (
        "It holds these, which you can read by their id with the tools of the Library:\n" + "\n".join(lines)
        if items
        else "It is empty."
    )


def _one(c: sqlite3.Connection, folder: Path, chat: dict[str, Any], tag: str) -> list[dict[str, Any]]:
    id = tag.split(":")[1]

    def said(title: str, text: str) -> dict[str, Any]:
        return {
            "type": "context",
            "text": text,
            "tag": tag,
            "about": {"message": "", "title": title[:200], "text": f"#{tag}"},
        }

    row = c.execute(f"{library.COLUMNS} WHERE on_shelf(i.workspace_id) AND i.id = ?", (id,)).fetchone()
    if not row:
        path = library.place(c, id)
        return (
            [said(PurePosixPath(path).name, _folder(c, tag, path, chat))]
            if path
            else [said("", f"#{tag} is something that is not in the Library any more.")]
        )
    item = library._item(row)
    name = PurePosixPath(item["path"]).name
    try:
        part = (
            {"type": "image", "url": item["url"]}
            if item["kind"] == "image"
            else {"type": "file", "text": library.read(folder, item["version"])}
        )
    except store.NotFound:
        return [said(name, f"#{tag} is “{item['path']}” in the Library, but its file is missing or damaged.")]
    return [
        said(
            name,
            f"#{tag} is “{item['path']}” in the Library, as it is now. Its id: {id}."
            + (f"\n{how}" if (how := library.how_made(item)) else ""),
        ),
        {**part, "name": name, "id": id, "named": tag},
    ]


def parts(c: sqlite3.Connection, folder: Path, chat_id: str, text: str, user: str) -> list[dict[str, Any]]:
    """What goes with a message that names something. Only the owner of a Library can name what is in it, whoever else writes in the chat."""
    wanted = list(dict.fromkeys(f"{m[1]}:{m[2]}" for m in tags.TAG.finditer(text) if m[1] in tags.LIBRARY))
    if not wanted:
        return []
    try:
        shelf = library.open_to(c, chat_id, user)
    except store.NotFound:
        return []
    with library.on(c, shelf):
        return [p for tag in wanted for p in _one(c, folder, store.get_chat(c, chat_id), tag)]


def names(c: sqlite3.Connection) -> dict[str, Any]:
    """Everything that can be named, for the page."""
    marked = knowledge.bases(c)
    known = {b["path"].lower() for b in marked}
    items = [
        {
            **{k: i[k] for k in ("id", "path", "kind", "url", "size", "updated_at")},
            "base": bool(knowledge.of(i["path"], marked)),
        }
        for i in library.listed(c)
    ]
    ids = library.place_ids(c)
    places = [
        {
            "id": id,
            "path": f,
            "kind": "folder",
            "url": None,
            "size": 0,
            "updated_at": 0,
            "base": f.lower() in known or bool(knowledge.of(f, marked)),
        }
        for f in library.folders(c)
        if (id := ids.get(f.lower()))
    ]
    return {"items": [*places, *items]}
