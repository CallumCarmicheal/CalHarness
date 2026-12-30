"""Workspaces, the folders of this computer that belong to them, and folders that sort chats.

A workspace is a set of chats that know of each other. A *mount* is a real folder that its chats can work in, see files.py.
A *folder* is only a name that chats are sorted under. What the model may do in a mount are three flags: r, w and x. Those of
the mount are what a new chat in it starts with, and each chat then has its own. Everywhere else a chat starts with nothing
and asks for it, see files.py. What it was given is kept in the same place, by the path when the folder is not a mount.
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import stat
import string
import subprocess
import sys
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import library, memories, store, users
from .db import unsaved
from .store import Invalid, NotFound

Conn = sqlite3.Connection
FIRST = "default"
DEEP = 8


def _name(value: Any) -> str:
    name = " ".join(value.split()) if isinstance(value, str) else ""
    if not name or len(name) > 100:
        raise Invalid("A name needs 1 to 100 characters")
    return name


def _get(c: Conn, table: str, id: Any) -> dict[str, Any]:
    row = c.execute(f"SELECT * FROM {table} WHERE id = ?", (id,)).fetchone()
    if not row:
        raise NotFound(
            {
                "workspaces": "There is no such workspace",
                "mounts": "This mount is not part of a workspace any more",
                "folders": "There is no such folder",
            }[table]
        )
    return dict(row)


def _next(c: Conn, table: str) -> int:
    return c.execute(f"SELECT coalesce(max(position), -1) + 1 FROM {table}").fetchone()[0]


def every(c: Conn) -> list[dict[str, Any]]:
    out = [
        {**dict(r), "mounts": [], "folders": []}
        for r in c.execute("SELECT * FROM workspaces ORDER BY position, created_at")
    ]
    by_id = {w["id"]: w for w in out}
    for table in ("mounts", "folders"):
        for row in c.execute(f"SELECT * FROM {table} ORDER BY position"):
            if row["workspace_id"] in by_id:
                by_id[row["workspace_id"]][table].append(dict(row))
    return out


def of_chat(c: Conn, chat: dict[str, Any]) -> str:
    """The workspace may have gone while the chat was only in memory."""
    if c.execute("SELECT 1 FROM workspaces WHERE id = ?", (chat["workspace_id"],)).fetchone():
        return chat["workspace_id"]
    return c.execute(
        "SELECT id FROM workspaces WHERE user_id = ? ORDER BY position LIMIT 1", (chat.get("made_by") or users.FIRST,)
    ).fetchone()["id"]


def mounts_of(c: Conn, chat: dict[str, Any]) -> list[dict[str, Any]]:
    """The mounts it can work in or ask for, and other folders that were opened to it. The one it is sorted under comes first."""
    found = [
        {**dict(r), "access": chat["access"].get(r["id"], place_access(c, chat) if r["id"] == chat["mount_id"] else "")}
        for r in c.execute("SELECT * FROM mounts WHERE workspace_id = ? ORDER BY position", (of_chat(c, chat),))
    ]
    for path, access in chat["access"].items():
        if os.path.isabs(path):
            found.append(own_folder(found, path, access))
    if chat["parent_id"] and c.execute("SELECT 1 FROM chats WHERE id = ?", (chat["parent_id"],)).fetchone():
        above = {m["id"]: m["access"] for m in mounts_of(c, store.get_chat(c, chat["parent_id"]))}
        found = [
            {**m, "access": "".join(f for f in m["access"] if f in above.get(m["id"], ""))} for m in found
        ]  # An agent never has more than its chat.
    return sorted(found, key=lambda m: m["id"] != chat["mount_id"])


def own_folder(others: list[dict[str, Any]], path: str, access: str = "") -> dict[str, Any]:
    """A folder that is not mounted, in the shape of a mount. Its name is one that the others do not have."""
    name, taken = os.path.basename(path) or path[:1], {m["name"].lower() for m in others}
    return {
        "id": path,
        "name": next(n for i in range(1, 1000) if (n := name if i == 1 else f"{name} {i}").lower() not in taken),
        "path": path,
        "access": access,
    }


# --- workspaces -----------------------------------------------------------


def add(c: Conn, name: Any, user: str = users.FIRST) -> dict[str, Any]:
    id = store.new_id()
    c.execute(
        "INSERT INTO workspaces(id, name, position, created_at, user_id) VALUES (?, ?, ?, ?, ?)",
        (id, _name(name), _next(c, "workspaces"), store.now(), user),
    )
    return _get(c, "workspaces", id)


def change(c: Conn, id: str, body: dict[str, Any]) -> None:
    _get(c, "workspaces", id)
    if "name" in body:
        c.execute("UPDATE workspaces SET name = ? WHERE id = ?", (_name(body["name"]), id))
    if "system_prompt" in body:
        c.execute("UPDATE workspaces SET system_prompt = ? WHERE id = ?", (_prompt(body["system_prompt"]), id))
    if "defaults" in body:
        c.execute("UPDATE workspaces SET defaults = ? WHERE id = ?", (_defaults(body["defaults"]), id))
    if "shared_library" in body:
        c.execute("UPDATE workspaces SET shared_library = ? WHERE id = ?", (int(body["shared_library"] is True), id))
    if "knowledge_off" in body:
        c.execute("UPDATE workspaces SET knowledge_off = ? WHERE id = ?", (_off(body["knowledge_off"]), id))
    if "memory_on" in body:
        c.execute("UPDATE workspaces SET memory_on = ? WHERE id = ?", (int(body["memory_on"] is True), id))
    if "memory_levels" in body:
        levels = memories.checked_levels(body["memory_levels"])
        c.execute("UPDATE workspaces SET memory_levels = ? WHERE id = ?", (levels, id))


def _off(value: Any) -> str | None:
    """Knowledge Bases of "All workspaces" that are not for this one."""
    if not isinstance(value, list) or len(value) > 1000:
        raise Invalid("knowledge_off is a list of folders")
    paths = list(dict.fromkeys(p for p in map(library.clean_path, value) if library.in_shared(p)))
    return json.dumps(paths, ensure_ascii=False) if paths else None


def _fixed(c: Conn, who: users.Who, body: dict[str, Any]) -> None:
    if body.get("system_prompt") is not None:
        store.may_set(c, who.id, ["system_prompt"])


def _defaults(value: Any) -> str | None:
    """The model and the presets for its chats. Which settings of a plugin count is decided where they are read, in `Plugins.values`."""
    name = lambda v: isinstance(v, str) and len(v) <= 500  # noqa: E731
    given = value if value is not None else {}
    plugins = given.get("plugins", {}) if isinstance(given, dict) and set(given) <= {"model", "plugins"} else None
    if (
        not isinstance(plugins, dict)
        or len(plugins) > 100
        or not name(given.get("model") or "")
        or not all(
            name(id) and isinstance(own, dict) and len(own) <= 50 and all(name(k) and name(v) for k, v in own.items())
            for id, own in plugins.items()
        )
    ):
        raise Invalid("defaults is a model and the presets of plugins")
    plugins = {id: kept for id, own in plugins.items() if (kept := {k: v for k, v in own.items() if v})}
    out = {**({"model": given["model"]} if given.get("model") else {}), **({"plugins": plugins} if plugins else {})}
    return json.dumps(out, ensure_ascii=False) if out else None


# What is remembered in a workspace, its mounts and its folders.
_REMEMBERED = "place = :id OR place IN (SELECT id FROM mounts WHERE workspace_id = :id UNION SELECT id FROM folders WHERE workspace_id = :id)"


def holds(c: Conn, id: str) -> dict[str, int]:
    """What goes or moves when it is deleted."""
    count = lambda sql: c.execute(f"SELECT count(*) FROM {sql}", {"id": id}).fetchone()[0]  # noqa: E731
    return {
        "chats": count("chats WHERE workspace_id = :id AND parent_id IS NULL"),
        "folders": count("folders WHERE workspace_id = :id"),
        "files": count("library_items WHERE workspace_id = :id"),
        "knowledge": count("knowledge WHERE workspace_id = :id"),
        "memories": count(f"place_memories WHERE {_REMEMBERED}"),
        "chat_links": count("links WHERE kind = 'chat' AND target IN (SELECT id FROM chats WHERE workspace_id = :id)"),
        "file_links": count(
            "links WHERE kind = 'file' AND target IN (SELECT id FROM library_items WHERE workspace_id = :id)"
        ),
    }


def may_go(c: Conn, id: str, to: Any = None) -> str:
    """Where what is kept moves to: `to`, or else the first workspace of the owner."""
    first = c.execute(
        "SELECT id FROM workspaces WHERE user_id = ? ORDER BY position, created_at LIMIT 1",
        (_get(c, "workspaces", id)["user_id"],),
    ).fetchone()["id"]
    if id in (FIRST, first):
        raise Invalid("This workspace is where chats go when another one is removed, so it stays")
    if to is not None and (to == id or _get(c, "workspaces", to)["user_id"] != _get(c, "workspaces", id)["user_id"]):
        raise Invalid("Choose another workspace of yours")
    return to or first


def _has_chats(c: Conn, id: str) -> bool:
    return c.execute("SELECT 1 FROM chats WHERE workspace_id = ?", (id,)).fetchone() is not None


def _in_use(c: Conn, item: str) -> bool:
    return (
        c.execute(
            "SELECT 1 FROM messages WHERE instr(parts, ?1) UNION ALL SELECT 1 FROM queue WHERE instr(attachments, ?1) LIMIT 1",
            (item,),
        ).fetchone()
        is not None
    )


def remove(
    c: Conn, id: str, files: str = "move", to: Any = None, keep_memories: bool = True
) -> tuple[list[str], set[str]]:
    """The chats that are still in it move, with the folders they are sorted in. `files`, the Library: "move", "shared" for a folder in "All workspaces", or "delete".
    A file that came with a message which is still there moves in any case, as the message needs it. Nothing on the disk of the user changes.
    Returns the versions whose files can go, and the names of pictures that may be unused now."""
    place = _get(c, "workspaces", id)
    owner, first, gone, names = place["user_id"], may_go(c, id, to), [], set()
    # Folders that move with their chats take theirs along. The rest goes with its place, see migration 056.
    staying = "SELECT id FROM folders WHERE workspace_id = :id AND mount_id IS NULL" if _has_chats(c, id) else "NULL"
    if keep_memories:
        c.execute(
            f"UPDATE place_memories SET kind = 'workspace', place = :to WHERE ({_REMEMBERED}) AND place NOT IN ({staying})",
            {"id": id, "to": first},
        )
    c.execute(
        "DELETE FROM shares WHERE kind = 'workspace' AND target = ?1 OR kind = 'folder' AND target IN (SELECT id FROM folders WHERE workspace_id = ?1)",
        (id,),
    )
    if _has_chats(c, id):
        c.execute("UPDATE folders SET workspace_id = ? WHERE workspace_id = ? AND mount_id IS NULL", (first, id))
        c.execute(
            "UPDATE chats SET workspace_id = ?1, mount_id = NULL, folder_id = CASE WHEN mount_id IS NULL THEN folder_id END WHERE workspace_id = ?2",
            (first, id),
        )
    with library.on(c, id, shared=False):
        if files == "delete":
            items = [i["id"] for i in library.listed(c) if not _in_use(c, i["id"])]
            names = {
                v["media"]
                for i in items
                for v in c.execute("SELECT media FROM library_versions WHERE item_id = ? AND media IS NOT NULL", (i,))
            }
            gone = library.remove(c, items)
            for table in ("library_folders", "knowledge", "library_places"):
                c.execute(f"DELETE FROM {table} WHERE workspace_id = ?", (id,))
            library.transfer(c, first, everything=True)
        elif files == "shared":
            shelf = library.shelf_of(owner)
            name = f"{library.ROOT}/{library.plain(place['name']) or 'Workspace'}"
            with library.on(c, shelf):
                name = library.free_folder(c, name)
            library.transfer(c, shelf, everything=True, into=name)
        else:
            library.transfer(c, first, everything=True)
    for table, column in (
        ("mounts", "workspace_id"),
        ("folders", "workspace_id"),
        ("library_order", "workspace_id"),
        ("workspaces", "id"),
    ):
        c.execute(f"DELETE FROM {table} WHERE {column} = ?", (id,))
    return gone, names


# --- mounts ---------------------------------------------------------------


def flags(value: Any) -> str:
    if not isinstance(value, str) or set(value) - set("rwx"):
        raise Invalid("Access is any of the letters r (read), w (write) and x (execute)")
    return "".join(f for f in "rwx" if f in value)


def place_access(c: Conn, chat: dict[str, Any]) -> str:
    """What a new chat may do in the mount it is in: as its folder says, or the nearest one around it that does, or else the mount."""
    for folder in store.folders_above(c, chat["folder_id"]):
        if folder["access"] is not None:
            return folder["access"]
    return _get(c, "mounts", chat["mount_id"])["access"]


def _prompt(value: Any) -> str | None:
    if value is not None and not isinstance(value, str):
        raise Invalid("system_prompt must be text")
    return value


def start_access(c: Conn, chat_id: str) -> None:
    """Gives a chat the flags of the place it is in, if it has none there yet. Changing the place later only counts for new chats."""
    chat = store.get_chat(c, chat_id)
    if chat["mount_id"] and not chat["access"].get(chat["mount_id"]):
        c.execute(
            "UPDATE chats SET access = ? WHERE id = ?",
            (json.dumps({**chat["access"], chat["mount_id"]: place_access(c, chat)}), chat_id),
        )


def _moved(c: Conn, chat_id: str, mount_id: str | None) -> None:
    """It leaves behind what it could do in the mount it was in. `mount_id` is that one."""
    chat = store.get_chat(c, chat_id)
    if chat["mount_id"] != mount_id:
        if mount_id:
            c.execute(
                "UPDATE chats SET access = ? WHERE id = ?",
                (json.dumps({k: v for k, v in chat["access"].items() if k != mount_id}), chat_id),
            )
        start_access(c, chat_id)
        # What the old project said does not count here. This makes the next reply look for what the new one says, see project.py.
        c.execute(
            "INSERT OR REPLACE INTO project_notes(chat_id, path, shown, mark, text, below) VALUES (?, '', '', '', '', 'moved')",
            (chat_id,),
        )


def set_access(c: Conn, chat_id: str, given: Any) -> None:
    """What the user changed for this chat alone."""
    if not isinstance(given, dict):
        raise Invalid("access must be an object")
    chat = store.get_chat(c, chat_id)
    known = {r["id"] for r in c.execute("SELECT id FROM mounts WHERE workspace_id = ?", (of_chat(c, chat),))}
    access = dict(chat["access"])
    for id, value in given.items():
        if id in known:
            access[id] = flags(value)
        elif not os.path.isabs(id):
            raise NotFound("This mount is not part of the workspace of this chat")
        elif flags(value):
            access[id if id in access else _path(id)] = flags(value)
        else:
            access.pop(id, None)
    c.execute("UPDATE chats SET access = ? WHERE id = ?", (json.dumps(access), chat_id))


def _path(value: Any) -> str:
    text = value.strip().strip('"') if isinstance(value, str) else ""
    # Only looking at a network path can already send credentials to another machine.
    if "\0" in text or not os.path.isabs(text) or text.startswith(("\\\\", "//")):
        raise Invalid("Give the full path of a folder on this computer")
    real = os.path.realpath(text)
    if real.startswith(("\\\\", "//")):
        raise Invalid("This folder is on another computer, which is not possible")
    if not os.path.isdir(real):
        raise Invalid(f"There is no folder at {text}")
    return real


def mount(c: Conn, workspace: str, path: Any, name: Any = None, access: Any = "r") -> dict[str, Any]:
    _get(c, "workspaces", workspace)
    path, access = _path(path), flags(access)
    if any(
        os.path.normcase(r["path"]) == os.path.normcase(path)
        for r in c.execute("SELECT path FROM mounts WHERE workspace_id = ?", (workspace,))
    ):
        raise Invalid("This folder is mounted in this workspace already")
    id = store.new_id()
    c.execute(
        "INSERT INTO mounts(id, workspace_id, name, path, access, position) VALUES (?, ?, ?, ?, ?, ?)",
        (
            id,
            workspace,
            _free(c, workspace, name or os.path.basename(path) or path[:1]),
            path,
            access,
            _next(c, "mounts"),
        ),
    )
    return _get(c, "mounts", id)


def _free(c: Conn, workspace: str, name: Any, but: str = "") -> str:
    """The model writes paths as name/file, so a name is one word of a path and only there once."""
    name = " ".join("".join(ch if ch not in '\\/:*?"<>|' else " " for ch in _name(name)).split()).strip(".") or "Folder"
    taken = {
        r["name"].lower()
        for r in c.execute("SELECT name FROM mounts WHERE workspace_id = ? AND id != ?", (workspace, but))
    }
    return next(n for i in range(1, 1000) if (n := name if i == 1 else f"{name} {i}").lower() not in taken)


def _switch_memories(c: Conn, table: str, id: str, body: dict[str, Any]) -> None:
    for key in store.MEMORY_SWITCHES:
        if key in body:
            if not isinstance(body[key], bool):
                raise Invalid(f"{key} must be true or false")
            c.execute(f"UPDATE {table} SET {key} = ? WHERE id = ?", (body[key], id))


def change_mount(c: Conn, id: str, body: dict[str, Any]) -> None:
    now = _get(c, "mounts", id)
    if "name" in body:
        c.execute("UPDATE mounts SET name = ? WHERE id = ?", (_free(c, now["workspace_id"], body["name"], id), id))
    if "access" in body:
        c.execute("UPDATE mounts SET access = ? WHERE id = ?", (flags(body["access"]), id))
    if "system_prompt" in body:
        c.execute("UPDATE mounts SET system_prompt = ? WHERE id = ?", (_prompt(body["system_prompt"]), id))
    _switch_memories(c, "mounts", id, body)


def unmount(c: Conn, id: str) -> None:
    """Its chats and their folders go to the ordinary ones, and what is remembered there to the workspace."""
    memories.hand_over(c, "mount", id, "workspace", _get(c, "mounts", id)["workspace_id"])
    for table in ("chats", "folders"):
        if table == "folders":  # What they gave was meant for this mount.
            c.execute("UPDATE folders SET access = NULL WHERE mount_id = ?", (id,))
        c.execute(f"UPDATE {table} SET mount_id = NULL WHERE mount_id = ?", (id,))
    c.execute("DELETE FROM mounts WHERE id = ?", (id,))


# --- folders for chats ----------------------------------------------------


def _above(c: Conn, id: str | None) -> list[str]:
    out: list[str] = []
    while id and id not in out:
        out.append(id)
        id = _get(c, "folders", id)["parent_id"]
    return out


def _within(c: Conn, id: str) -> list[str]:
    return [
        r["id"]
        for r in c.execute(
            "WITH RECURSIVE down(id) AS (SELECT ? UNION SELECT f.id FROM folders f JOIN down ON f.parent_id = down.id) SELECT id FROM down",
            (id,),
        )
    ]


def add_folder(
    c: Conn, workspace: str, name: Any, mount_id: str | None = None, parent_id: str | None = None
) -> dict[str, Any]:
    _get(c, "workspaces", workspace)
    if parent_id:
        parent = _get(c, "folders", parent_id)
        workspace, mount_id = parent["workspace_id"], parent["mount_id"]
        if len(_above(c, parent_id)) >= DEEP:
            raise Invalid(f"Folders can be at most {DEEP} deep")
    elif mount_id and _get(c, "mounts", mount_id)["workspace_id"] != workspace:
        raise Invalid("That mount belongs to another workspace")
    id = store.new_id()
    c.execute(
        "INSERT INTO folders(id, workspace_id, mount_id, parent_id, name, position) VALUES (?, ?, ?, ?, ?, ?)",
        (id, workspace, mount_id, parent_id, _name(name), _next(c, "folders")),
    )
    return _get(c, "folders", id)


def change_folder(c: Conn, id: str, body: dict[str, Any]) -> None:
    """Moving it takes all that is in it along."""
    now = _get(c, "folders", id)
    if "name" in body:
        c.execute("UPDATE folders SET name = ? WHERE id = ?", (_name(body["name"]), id))
    if "system_prompt" in body:
        c.execute("UPDATE folders SET system_prompt = ? WHERE id = ?", (_prompt(body["system_prompt"]), id))
    _switch_memories(c, "folders", id, body)
    if "access" in body:
        if body["access"] is not None and not now["mount_id"]:
            raise Invalid("Only a folder in a mount can give access to it")
        c.execute(
            "UPDATE folders SET access = ? WHERE id = ?",
            (None if body["access"] is None else flags(body["access"]), id),
        )
    if "parent_id" in body or "mount_id" in body:
        inside, parent = _within(c, id), body.get("parent_id")
        if parent in inside:
            raise Invalid("A folder cannot be moved into itself")
        place = _place(c, now["workspace_id"], body.get("mount_id"), parent)
        if place["workspace_id"] != now["workspace_id"]:
            raise Invalid("That folder belongs to another workspace")
        c.execute("UPDATE folders SET parent_id = ? WHERE id = ?", (parent, id))
        marks = ", ".join("?" * len(inside))
        if place["mount_id"] != now["mount_id"]:  # What they gave was meant for the mount they leave.
            c.execute(f"UPDATE folders SET access = NULL WHERE id IN ({marks})", inside)
        c.execute(f"UPDATE folders SET mount_id = ? WHERE id IN ({marks})", (place["mount_id"], *inside))
        chats = c.execute(f"SELECT id, mount_id FROM chats WHERE folder_id IN ({marks})", inside).fetchall()
        c.execute(f"UPDATE chats SET mount_id = ? WHERE folder_id IN ({marks})", (place["mount_id"], *inside))
        for row in chats:
            _moved(c, row["id"], row["mount_id"])


def remove_folder(c: Conn, id: str, keep_memories: bool = True) -> None:
    """What is in it goes one level up."""
    folder = _get(c, "folders", id)
    parent = folder["parent_id"]
    if keep_memories:
        above = next((k, folder[f"{k}_id"]) for k in ("parent", "mount", "workspace") if folder[f"{k}_id"])
        memories.hand_over(c, "folder", id, "folder" if above[0] == "parent" else above[0], above[1])
    c.execute("UPDATE folders SET parent_id = ? WHERE parent_id = ?", (parent, id))
    c.execute("UPDATE chats SET folder_id = ? WHERE folder_id = ?", (parent, id))
    c.execute("DELETE FROM folders WHERE id = ?", (id,))


# --- where a chat is ------------------------------------------------------

KEYS = ("workspace_id", "mount_id", "folder_id")


def _place(c: Conn, workspace: str, mount_id: str | None, folder_id: str | None) -> dict[str, Any]:
    """The most exact one counts, so that the three always agree."""
    if folder_id:
        folder = _get(c, "folders", folder_id)
        return {"workspace_id": folder["workspace_id"], "mount_id": folder["mount_id"], "folder_id": folder_id}
    if mount_id:
        return {"workspace_id": _get(c, "mounts", mount_id)["workspace_id"], "mount_id": mount_id, "folder_id": None}
    return {"workspace_id": _get(c, "workspaces", workspace)["id"], "mount_id": None, "folder_id": None}


def take(body: dict[str, Any]) -> dict[str, Any]:
    """Takes the place out of what the page sent for a chat."""
    given = {k: body.pop(k) for k in KEYS if k in body}
    if not all(v is None or isinstance(v, str) for v in given.values()):
        raise Invalid("Wrong type for a place")
    return given


def may_put(c: Conn, who: users.Who, given: dict[str, Any], chat_id: str = "") -> None:
    """Whether this user may put something in this place."""
    access = users.Access(c, who)
    if given.get("folder_id"):
        access.need("folder", given["folder_id"], users.FULL)
    elif given.get("mount_id"):
        access.need("mount", given["mount_id"], users.FULL)
    else:
        access.need(
            "workspace",
            given.get("workspace_id") or (store.get_chat(c, chat_id)["workspace_id"] if chat_id else None),
            users.FULL,
        )
    if chat_id:
        chat = store.get_chat(c, chat_id)
        place = _place(
            c, given.get("workspace_id") or chat["workspace_id"], given.get("mount_id"), given.get("folder_id")
        )
        owner = lambda id: access.workspaces.get(id, {}).get("user_id")  # noqa: E731
        if owner(chat["workspace_id"]) != owner(place["workspace_id"]):
            access.need("chat", chat_id, users.OWN)  # Giving it away, or taking it, is up to its owner.


def put(c: Conn, chat_id: str, given: dict[str, Any]) -> None:
    """Agents go where their chat goes."""
    if not given:
        return
    place = _place(
        c,
        given.get("workspace_id") or store.get_chat(c, chat_id)["workspace_id"],
        given.get("mount_id"),
        given.get("folder_id"),
    )
    before = c.execute("SELECT id, mount_id FROM chats WHERE id = ? OR parent_id = ?", (chat_id, chat_id)).fetchall()
    c.execute(
        "UPDATE chats SET workspace_id = ?, mount_id = ?, folder_id = ? WHERE id = ? OR parent_id = ?",
        (*place.values(), chat_id, chat_id),
    )
    for row in before:
        _moved(c, row["id"], row["mount_id"])


# --- routes ---------------------------------------------------------------

# --- looking for a folder -------------------------------------------------

HIDDEN = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0) | getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 0)
SHOWN = 2000


def _drives() -> list[dict[str, Any]]:
    if sys.platform != "win32":
        return [{"name": "Computer", "path": "/"}]
    names = (
        os.listdrives()
        if hasattr(os, "listdrives")
        else [f"{x}:\\" for x in string.ascii_uppercase if os.path.exists(f"{x}:\\")]
    )
    return [{"name": n, "path": n} for n in names]


def browse(path: str) -> dict[str, Any]:
    """The folders in one folder, for the user to choose from. Without a path: the drives and the user's own folder."""
    if not path:
        home = Path.home()
        usual = [home, *(home / n for n in ("Desktop", "Documents", "Downloads"))]
        return {
            "path": "",
            "above": [],
            "folders": [*({"name": p.name, "path": str(p), "home": True} for p in usual if p.is_dir()), *_drives()],
            "more": False,
        }
    here = _path(path)
    found = []
    try:
        with os.scandir(here) as entries:
            for e in entries:
                try:
                    if e.is_dir() and not (getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0) & HIDDEN):
                        found.append({"name": e.name, "path": os.path.join(here, e.name)})
                except OSError:
                    continue
    except OSError as error:
        raise Invalid(f"This folder cannot be opened: {error.strerror or error}") from error
    found.sort(key=lambda f: (f["name"].startswith("."), f["name"].lower()))
    at = Path(here)
    above = [{"name": p.name or str(p), "path": str(p)} for p in [*reversed(at.parents), at]]
    return {"path": here, "above": above, "folders": found[:SHOWN], "more": len(found) > SHOWN}


def show_in_explorer(path: str) -> None:
    """Opens the folder in the file manager of this computer. The path is always one of a mount, never one the page sent."""
    if not os.path.isdir(path):
        raise NotFound("This folder is not there right now")
    if sys.platform == "win32":
        os.startfile(path, "explore")
    else:
        subprocess.Popen(
            ["open" if sys.platform == "darwin" else "xdg-open", path],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


class WorkspacesApi:
    def __init__(self, db, body_of, delete_chat, library_dir, tidy):
        self.db, self.body_of, self.delete_chat, self.library_dir, self.tidy = (
            db,
            body_of,
            delete_chat,
            library_dir,
            tidy,
        )

    async def _all(self, status: int = 200, **more: Any) -> Response:
        who = users.current()
        return JSONResponse(
            {"workspaces": await self.db.run(lambda c: users.Access(c, who).listed()), **more}, status_code=status
        )

    async def all(self, request: Request) -> Response:
        return await self._all()

    async def add(self, request: Request) -> Response:
        body = await self.body_of(request)
        return await self._all(201, id=(await self.db.run(add, body.get("name"), users.current().id))["id"])

    async def add_mount(self, request: Request) -> Response:
        body = await self.body_of(request)
        return await self._all(
            201,
            id=(
                await self.db.run(
                    mount, request.path_params["id"], body.get("path"), body.get("name"), body.get("access", "r")
                )
            )["id"],
        )

    async def add_folder(self, request: Request) -> Response:
        body, who = await self.body_of(request), users.current()

        def work(c):
            # In a folder that was shared alone, the folder is what counts.
            users.Access(c, who).need(
                *(("folder", body["parent_id"]) if body.get("parent_id") else ("workspace", request.path_params["id"])),
                users.FULL,
            )
            return add_folder(
                c, request.path_params["id"], body.get("name"), body.get("mount_id"), body.get("parent_id")
            )

        return await self._all(201, id=(await self.db.run(work))["id"])

    async def change_folder(self, request: Request) -> Response:
        body, id, who = await self.body_of(request), request.path_params["id"], users.current()

        def work(c):
            if "access" in body:  # The same right as for changing the mount itself: this opens files of the computer.
                if not who.computer:
                    raise users.Forbidden("You may not use the files and programs of this computer.")
                users.Access(c, who).need("workspace", _get(c, "folders", id)["workspace_id"], users.OWN)
            if "parent_id" in body or "mount_id" in body:
                may_put(
                    c,
                    who,
                    {
                        "workspace_id": _get(c, "folders", id)["workspace_id"],
                        "mount_id": body.get("mount_id"),
                        "folder_id": body.get("parent_id"),
                    },
                )
            _fixed(c, who, body)
            change_folder(c, id, body)

        await self.db.run(work)
        return await self._all()

    async def remove_folder(self, request: Request) -> Response:
        """With `chats` all chats in it and in the folders below go as well, the same way as when each is deleted by itself."""
        id = request.path_params["id"]
        if (await self.body_of(request)).get("chats") is not True:
            await self.db.run(remove_folder, id)
            return await self._all()
        inside = await self.db.run(_within, id)
        marks = ", ".join("?" * len(inside))
        await self._delete_chats(f"folder_id IN ({marks})", inside)
        for folder in reversed(inside):  # A chat that came in meanwhile goes one level up.
            await self.db.run(remove_folder, folder, False)
        return await self._all()

    async def _delete_chats(self, where: str, values: list[str]) -> None:
        both = await self.db.run_both(
            lambda c: [
                r["id"] for r in c.execute(f"SELECT id FROM main.chats WHERE {where} AND parent_id IS NULL", values)
            ]
        )
        for in_memory, found in enumerate(both):
            for chat in found:
                try:
                    with unsaved(bool(in_memory)):
                        await self.delete_chat(chat)
                except NotFound:
                    pass  # Someone else was faster.

    async def browse(self, request: Request) -> Response:
        return JSONResponse(await asyncio.to_thread(browse, request.query_params.get("path", "").strip()))

    async def open(self, request: Request) -> Response:
        row = await self.db.run(_get, "mounts", request.path_params["id"])
        await asyncio.to_thread(show_in_explorer, row["path"])
        return JSONResponse({"ok": True})

    def _change(self, work):
        async def handle(request: Request) -> Response:
            body, who = await self.body_of(request), users.current()

            def one(c):
                _fixed(c, who, body)
                work(c, request.path_params["id"], body)

            await self.db.run(one)
            return await self._all()

        return handle

    async def change(self, request: Request) -> Response:
        body, id, who = await self.body_of(request), request.path_params["id"], users.current()

        def work(c):
            if {"shared_library", "knowledge_off", "memory_on", "memory_levels"} & body.keys():  # Up to its owner.
                users.Access(c, who).need("workspace", id, users.OWN)
            _fixed(c, who, body)
            change(c, id, body)

        await self.db.run(work)
        return await self._all()

    async def remove(self, request: Request) -> Response:
        """`chats` and `library` say what becomes of them, `to` where they move. Nothing said means that they are kept."""
        id, body, who = request.path_params["id"], await self.body_of(request), users.current()
        chats, files, to = body.get("chats", "move"), body.get("library", "move"), body.get("to")
        if (
            chats not in ("move", "delete")
            or files not in ("move", "shared", "delete")
            or not (to is None or isinstance(to, str))
        ):
            raise Invalid("chats is move or delete, library is move, shared or delete")

        def check(c):  # Before anything is deleted.
            may_go(c, id, to)
            if to:
                users.Access(c, who).need("workspace", to, users.OWN)

        await self.db.run(check)
        if chats == "delete":
            await self._delete_chats("workspace_id = ?", [id])
        gone, names = await self.db.run(remove, id, files, to, chats == "move")
        await asyncio.to_thread(library.clean_up, self.library_dir, gone)
        async with self.tidy(names=names):  # A picture stays while a message or another file still has it.
            pass
        return await self._all()

    async def holds(self, request: Request) -> Response:
        return JSONResponse(await self.db.run(holds, request.path_params["id"]))

    def _remove(self, work):
        async def handle(request: Request) -> Response:
            await self.db.run(work, request.path_params["id"])
            return await self._all()

        return handle

    def routes(self) -> list[Route]:
        return [
            Route("/api/workspaces", self.all),
            Route("/api/workspaces", self.add, methods=["POST"]),
            Route("/api/workspaces/{id}", self.change, methods=["PATCH"]),
            Route("/api/workspaces/{id}", self.remove, methods=["DELETE"]),
            Route("/api/workspaces/{id}/holds", self.holds),
            Route("/api/workspaces/{id}/mounts", self.add_mount, methods=["POST"]),
            Route("/api/workspaces/{id}/folders", self.add_folder, methods=["POST"]),
            Route("/api/mounts/{id}", self._change(change_mount), methods=["PATCH"]),
            Route("/api/mounts/{id}", self._remove(unmount), methods=["DELETE"]),
            Route("/api/mounts/{id}/open", self.open, methods=["POST"]),
            Route("/api/browse", self.browse),
            Route("/api/folders/{id}", self.change_folder, methods=["PATCH"]),
            Route("/api/folders/{id}", self.remove_folder, methods=["DELETE"]),
        ]
