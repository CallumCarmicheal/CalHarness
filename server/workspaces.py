"""Workspaces, the folders of this computer that belong to them, and folders that sort chats.

A workspace is a set of chats that know of each other. A mount is a real folder that its chats can work in, see files.py.
A folder here is only a name that chats are sorted under.
"""

from __future__ import annotations

import os
import sqlite3
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import store
from .store import Invalid, NotFound

Conn = sqlite3.Connection
FIRST = "default"
ACCESS = ("read", "write", "run")  # Each includes those before it.
DEEP = 8


def _name(value: Any) -> str:
    name = " ".join(value.split()) if isinstance(value, str) else ""
    if not name or len(name) > 100:
        raise Invalid("A name needs 1 to 100 characters")
    return name


def _get(c: Conn, table: str, id: Any) -> dict[str, Any]:
    row = c.execute(f"SELECT * FROM {table} WHERE id = ?", (id,)).fetchone()
    if not row:
        raise NotFound({"workspaces": "There is no such workspace", "mounts": "This folder is not part of a workspace any more", "folders": "There is no such folder"}[table])
    return dict(row)


def _next(c: Conn, table: str) -> int:
    return c.execute(f"SELECT coalesce(max(position), -1) + 1 FROM {table}").fetchone()[0]


def every(c: Conn) -> list[dict[str, Any]]:
    out = [{**dict(r), "mounts": [], "folders": []} for r in c.execute("SELECT * FROM workspaces ORDER BY position, created_at")]
    by_id = {w["id"]: w for w in out}
    for table in ("mounts", "folders"):
        for row in c.execute(f"SELECT * FROM {table} ORDER BY position"):
            if row["workspace_id"] in by_id:
                by_id[row["workspace_id"]][table].append(dict(row))
    return out


def of_chat(c: Conn, chat: dict[str, Any]) -> str:
    """The workspace may have gone while the chat was only in memory."""
    return chat["workspace_id"] if c.execute("SELECT 1 FROM workspaces WHERE id = ?", (chat["workspace_id"],)).fetchone() else FIRST


def mounts_of(c: Conn, chat: dict[str, Any]) -> list[dict[str, Any]]:
    """What this chat can work in. The one it is sorted under comes first."""
    found = [dict(r) for r in c.execute("SELECT * FROM mounts WHERE workspace_id = ? ORDER BY position", (of_chat(c, chat),))]
    return sorted(found, key=lambda m: m["id"] != chat["mount_id"])


# --- workspaces -----------------------------------------------------------

def add(c: Conn, name: Any) -> dict[str, Any]:
    id = store.new_id()
    c.execute("INSERT INTO workspaces(id, name, position, created_at) VALUES (?, ?, ?, ?)", (id, _name(name), _next(c, "workspaces"), store.now()))
    return _get(c, "workspaces", id)


def change(c: Conn, id: str, body: dict[str, Any]) -> None:
    _get(c, "workspaces", id)
    if "name" in body:
        c.execute("UPDATE workspaces SET name = ? WHERE id = ?", (_name(body["name"]), id))
    if "system_prompt" in body:
        prompt = body["system_prompt"]
        if prompt is not None and not isinstance(prompt, str):
            raise Invalid("system_prompt must be text")
        c.execute("UPDATE workspaces SET system_prompt = ? WHERE id = ?", (prompt, id))


def remove(c: Conn, id: str) -> None:
    """Its chats go to the first workspace that is left. Nothing on the disk changes."""
    _get(c, "workspaces", id)
    if id == FIRST:
        raise Invalid("This workspace is where chats go when another one is removed, so it stays")
    c.execute("UPDATE chats SET workspace_id = ?, mount_id = NULL, folder_id = NULL WHERE workspace_id = ?", (FIRST, id))
    for table, column in (("mounts", "workspace_id"), ("folders", "workspace_id"), ("workspaces", "id")):
        c.execute(f"DELETE FROM {table} WHERE {column} = ?", (id,))


# --- mounts ---------------------------------------------------------------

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


def mount(c: Conn, workspace: str, path: Any, name: Any = None, access: Any = "read") -> dict[str, Any]:
    _get(c, "workspaces", workspace)
    path = _path(path)
    if access not in ACCESS:
        raise Invalid("Unknown access")
    if any(os.path.normcase(r["path"]) == os.path.normcase(path) for r in c.execute("SELECT path FROM mounts WHERE workspace_id = ?", (workspace,))):
        raise Invalid("This folder is in this workspace already")
    id = store.new_id()
    c.execute("INSERT INTO mounts(id, workspace_id, name, path, access, position) VALUES (?, ?, ?, ?, ?, ?)",
              (id, workspace, _free(c, workspace, name or os.path.basename(path) or path[:1]), path, access, _next(c, "mounts")))
    return _get(c, "mounts", id)


def _free(c: Conn, workspace: str, name: Any, but: str = "") -> str:
    """The model writes paths as name/file, so a name is one word of a path and only there once."""
    name = " ".join("".join(ch if ch not in '\\/:*?"<>|' else " " for ch in _name(name)).split()).strip(".") or "Folder"
    taken = {r["name"].lower() for r in c.execute("SELECT name FROM mounts WHERE workspace_id = ? AND id != ?", (workspace, but))}
    return next(n for i in range(1, 1000) if (n := name if i == 1 else f"{name} {i}").lower() not in taken)


def change_mount(c: Conn, id: str, body: dict[str, Any]) -> None:
    now = _get(c, "mounts", id)
    if "name" in body:
        c.execute("UPDATE mounts SET name = ? WHERE id = ?", (_free(c, now["workspace_id"], body["name"], id), id))
    if "access" in body:
        if body["access"] not in ACCESS:
            raise Invalid("Unknown access")
        c.execute("UPDATE mounts SET access = ? WHERE id = ?", (body["access"], id))


def unmount(c: Conn, id: str) -> None:
    """Its chats and their folders go to the ordinary ones."""
    _get(c, "mounts", id)
    for table in ("chats", "folders"):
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
    return [r["id"] for r in c.execute("WITH RECURSIVE down(id) AS (SELECT ? UNION SELECT f.id FROM folders f JOIN down ON f.parent_id = down.id) SELECT id FROM down", (id,))]


def add_folder(c: Conn, workspace: str, name: Any, mount_id: str | None = None, parent_id: str | None = None) -> dict[str, Any]:
    _get(c, "workspaces", workspace)
    if parent_id:
        parent = _get(c, "folders", parent_id)
        workspace, mount_id = parent["workspace_id"], parent["mount_id"]
        if len(_above(c, parent_id)) >= DEEP:
            raise Invalid(f"Folders can be at most {DEEP} deep")
    elif mount_id and _get(c, "mounts", mount_id)["workspace_id"] != workspace:
        raise Invalid("That folder belongs to another workspace")
    id = store.new_id()
    c.execute("INSERT INTO folders(id, workspace_id, mount_id, parent_id, name, position) VALUES (?, ?, ?, ?, ?, ?)", (id, workspace, mount_id, parent_id, _name(name), _next(c, "folders")))
    return _get(c, "folders", id)


def change_folder(c: Conn, id: str, body: dict[str, Any]) -> None:
    """Moving it takes all that is in it along."""
    now = _get(c, "folders", id)
    if "name" in body:
        c.execute("UPDATE folders SET name = ? WHERE id = ?", (_name(body["name"]), id))
    if "parent_id" in body or "mount_id" in body:
        inside, parent = _within(c, id), body.get("parent_id")
        if parent in inside:
            raise Invalid("A folder cannot be moved into itself")
        place = _place(c, now["workspace_id"], body.get("mount_id"), parent)
        if place["workspace_id"] != now["workspace_id"]:
            raise Invalid("That folder belongs to another workspace")
        c.execute("UPDATE folders SET parent_id = ? WHERE id = ?", (parent, id))
        marks = ", ".join("?" * len(inside))
        c.execute(f"UPDATE folders SET mount_id = ? WHERE id IN ({marks})", (place["mount_id"], *inside))
        c.execute(f"UPDATE chats SET mount_id = ? WHERE folder_id IN ({marks})", (place["mount_id"], *inside))


def remove_folder(c: Conn, id: str) -> None:
    """What is in it goes one level up."""
    parent = _get(c, "folders", id)["parent_id"]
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


def put(c: Conn, chat_id: str, given: dict[str, Any]) -> None:
    """Agents go where their chat goes."""
    if not given:
        return
    place = _place(c, given.get("workspace_id") or store.get_chat(c, chat_id)["workspace_id"], given.get("mount_id"), given.get("folder_id"))
    c.execute("UPDATE chats SET workspace_id = ?, mount_id = ?, folder_id = ? WHERE id = ? OR parent_id = ?", (*place.values(), chat_id, chat_id))


# --- routes ---------------------------------------------------------------

class WorkspacesApi:
    def __init__(self, db, body_of):
        self.db, self.body_of = db, body_of

    async def _all(self, status: int = 200, **more: Any) -> Response:
        return JSONResponse({"workspaces": await self.db.run(every), **more}, status_code=status)

    async def all(self, request: Request) -> Response:
        return await self._all()

    async def add(self, request: Request) -> Response:
        body = await self.body_of(request)
        return await self._all(201, id=(await self.db.run(add, body.get("name")))["id"])

    async def add_mount(self, request: Request) -> Response:
        body = await self.body_of(request)
        return await self._all(201, id=(await self.db.run(mount, request.path_params["id"], body.get("path"), body.get("name"), body.get("access") or "read"))["id"])

    async def add_folder(self, request: Request) -> Response:
        body = await self.body_of(request)
        return await self._all(201, id=(await self.db.run(add_folder, request.path_params["id"], body.get("name"), body.get("mount_id"), body.get("parent_id")))["id"])

    def _change(self, work):
        async def handle(request: Request) -> Response:
            await self.db.run(work, request.path_params["id"], await self.body_of(request))
            return await self._all()
        return handle

    def _remove(self, work):
        async def handle(request: Request) -> Response:
            await self.db.run(work, request.path_params["id"])
            return await self._all()
        return handle

    def routes(self) -> list[Route]:
        return [
            Route("/api/workspaces", self.all), Route("/api/workspaces", self.add, methods=["POST"]),
            Route("/api/workspaces/{id}", self._change(change), methods=["PATCH"]), Route("/api/workspaces/{id}", self._remove(remove), methods=["DELETE"]),
            Route("/api/workspaces/{id}/mounts", self.add_mount, methods=["POST"]), Route("/api/workspaces/{id}/folders", self.add_folder, methods=["POST"]),
            Route("/api/mounts/{id}", self._change(change_mount), methods=["PATCH"]), Route("/api/mounts/{id}", self._remove(unmount), methods=["DELETE"]),
            Route("/api/folders/{id}", self._change(change_folder), methods=["PATCH"]), Route("/api/folders/{id}", self._remove(remove_folder), methods=["DELETE"]),
        ]
