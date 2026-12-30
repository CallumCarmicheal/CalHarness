"""The Library: files that belong to CalHarness itself, for the user and the model.

It is a file system in name only. The database holds names, folders and versions. Each version of a text is one compressed file
in data/library, and images stay in data/media. So nothing here can reach a folder of the user.

Each workspace has its own, and only the owner of the workspace sees it. Which one a function is about is said around it, with `on`.

What is in the folder ROOT belongs to the user and not to a workspace: its `workspace_id` is "all:" and their id, and it is there in each of their workspaces.
The path starts with ROOT there too, so reading needs to know nothing of it, and moving something there is moving it. `spot(path)` says where a path is kept.

Changing a text keeps the version before. Deleting is for good: `remove` takes out the item with its versions, and `clean_up` their files.
These functions take a connection and run on the database's thread. `folder` is always data/library.
"""

from __future__ import annotations

import gzip
import json
import re
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any

import regex

from . import media, store, tags
from .attachments import TEXT_LIMIT, shorten
from .store import Invalid, NotFound, now

Conn = sqlite3.Connection
ATTACHED = "Attachments"  # Where files of messages go. An item that was moved out of it counts as one the user keeps.
ROOT = "All workspaces"
NAME = re.compile(r"[0-9a-f]{32}")
START, ABOUT, DEEPEST, LONGEST = 160, 300, 12, 400
SECONDS = 6  # For a search through everything.


# --- whose ----------------------------------------------------------------


@contextmanager
def on(c: Conn, workspace: str, shared: bool = True) -> Iterator[None]:
    """What happens in here is about the Library of this workspace, or of every one with "*". `shared`: also what is in ROOT."""
    before, c.shelf, c.shared = (c.shelf, c.shared), workspace, _shared(c, workspace) if shared else None
    try:
        yield
    finally:
        c.shelf, c.shared = before


def shelf_of(user: str) -> str:
    return f"all:{user}"


def _shared(c: Conn, workspace: str) -> str | None:
    if workspace.startswith("all:"):
        return workspace
    row = c.execute("SELECT user_id FROM workspaces WHERE id = ? AND shared_library", (workspace,)).fetchone()
    return shelf_of(row["user_id"]) if row else None


def in_shared(path: str) -> bool:
    return (path + "/").lower().startswith(ROOT.lower() + "/")


def may(c: Conn, path: str) -> str:
    """Before something is put there. The folder itself is always there and stays as it is."""
    if in_shared(path) and not c.shared:
        raise Invalid(f"“{ROOT}” is turned off in this workspace")
    if path == ROOT:
        raise Invalid(
            f"“{ROOT}” is there in every workspace, so it cannot be changed and nothing else can have this name"
        )
    if not in_shared(path) and c.shelf == c.shared:
        raise Invalid("Open it in a workspace first, to put it there")
    return path


def within(c: Conn, workspace: str, work: Callable[..., Any], *args: Any) -> Any:
    with on(c, workspace):
        return work(c, *args)


def owner_of(c: Conn, workspace: str) -> str | None:
    if workspace.startswith("all:"):
        return workspace.removeprefix("all:")
    row = c.execute("SELECT user_id FROM workspaces WHERE id = ?", (workspace,)).fetchone()
    return row["user_id"] if row else None


def both(c: Conn, workspace: str) -> tuple[str, str]:
    """Where things of this workspace are, and what its owner has in ROOT, also where that is turned off."""
    return workspace, shelf_of(owner_of(c, workspace) or "")


def place_of(c: Conn, chat_id: str) -> str:
    return store.get_chat(c, chat_id)["workspace_id"]


def open_to(c: Conn, chat_id: str, user: str) -> str:
    """The Library that this user can use in this chat. In a chat of someone else there is none, whatever is shared."""
    workspace = place_of(c, chat_id)
    if owner_of(c, workspace) != user:
        raise NotFound("The Library of this workspace is only for its owner")
    return workspace


def _known(c: Conn, id: str, chat_id: str) -> bool:
    """Whether there is an item with this id that belongs to the owner of this chat. An id can be made up, so it proves nothing."""
    row = c.execute("SELECT workspace_id FROM library_items WHERE id = ?", (id,)).fetchone()
    return bool(row) and owner_of(c, row["workspace_id"]) == owner_of(c, place_of(c, chat_id))


# --- names ----------------------------------------------------------------


def clean_path(path: Any, empty: bool = False) -> str:
    if not isinstance(path, str):
        raise Invalid("A name must be text")
    parts = [" ".join(p.split()) for p in path.replace("\\", "/").split("/")]
    parts = [p for p in parts if p and p != "."]
    if ".." in parts or any(ord(ch) < 32 for ch in path) or len(parts) > DEEPEST or sum(map(len, parts)) > LONGEST:
        raise Invalid("This name cannot be used. Give folders and a name, such as notes/plan.md")
    if not parts and not empty:
        raise Invalid("A name is needed")
    if parts and parts[0].lower() == ROOT.lower():
        parts[0] = ROOT
    return "/".join(parts)


def _taken(c: Conn, path: str, besides: str = "") -> bool:
    return bool(
        c.execute(
            "SELECT 1 FROM library_items WHERE on_shelf(workspace_id) AND path = ? COLLATE NOCASE AND id <> ?",
            (path, besides),
        ).fetchone()
    )


def _free(c: Conn, path: str, besides: str = "") -> str:
    """This name, or with a number when there is one already."""
    p, n, tried = PurePosixPath(path), 2, path
    while _taken(c, tried, besides):
        tried = str(p.with_name(f"{p.stem} ({n}){p.suffix}"))
        n += 1
    return tried


def _below(folder: str) -> tuple[str, tuple]:
    """A condition for the paths in a folder, at any depth. LIKE would read _ and % in the name as more than themselves."""
    return ("substr(path, 1, ?) = ? COLLATE NOCASE", (len(folder) + 1, folder + "/")) if folder else ("1", ())


# --- reading --------------------------------------------------------------

COLUMNS = """SELECT i.*, v.id AS version, v.media, v.size, v.start, v.by, (SELECT count(*) FROM library_versions WHERE item_id = i.id) AS versions
    FROM library_items i JOIN library_versions v ON v.seq = (SELECT max(seq) FROM library_versions WHERE item_id = i.id)"""


def _item(row: sqlite3.Row) -> dict[str, Any]:
    out = dict(row)
    media = out.pop("media")
    out["made"] = json.loads(out["made"]) if out["made"] else None
    return {**out, "url": f"/api/media/{media}" if media else None}


def find(c: Conn, item: Any) -> dict[str, Any]:
    """By id or by path."""
    wanted = str(item or "").strip()
    row = c.execute(f"{COLUMNS} WHERE on_shelf(i.workspace_id) AND i.id = ?", (wanted,)).fetchone()
    if not row and wanted:
        row = c.execute(
            f"{COLUMNS} WHERE on_shelf(i.workspace_id) AND i.path = ? COLLATE NOCASE", (clean_path(wanted),)
        ).fetchone()
    if not row:
        raise NotFound(f"There is nothing called {wanted} in the Library")
    return _item(row)


def _order(c: Conn) -> Any:
    """A key to sort paths by: what was put in an order by hand comes first in its folder, the rest by name."""
    places = {
        (r["folder"].lower(), r["name"].lower()): r["position"]
        for r in c.execute("SELECT * FROM library_order WHERE on_shelf(workspace_id)")
    }

    def key(path: str) -> list[tuple[float, str]]:
        parts = path.lower().split("/")
        return [
            (-1.0 if i == 0 and part == ROOT.lower() else places.get(("/".join(parts[:i]), part), float("inf")), part)
            for i, part in enumerate(parts)
        ]

    return key


def listed(c: Conn, folder: str = "") -> list[dict[str, Any]]:
    where, values = _below(folder)
    items = [_item(r) for r in c.execute(f"{COLUMNS} WHERE on_shelf(i.workspace_id) AND {where}", values)]
    key = _order(c)
    return sorted(items, key=lambda i: key(i["path"]))


def files_of(c: Conn) -> dict[str, list[tuple[str, str | None]]]:
    """All versions of each item, as their id and the picture they are, if they are one."""
    out: dict[str, list[tuple[str, str | None]]] = {}
    for r in c.execute(
        "SELECT v.item_id, v.id, v.media FROM library_versions v JOIN library_items i ON i.id = v.item_id WHERE on_shelf(i.workspace_id)"
    ):
        out.setdefault(r["item_id"], []).append((r["id"], r["media"]))
    return out


def on_disk(folder: Path, media_dir: Path, files: list[tuple[str, str | None]]) -> int:
    """The bytes that these versions take on the drive, as they lie there: texts are compressed, pictures may be."""
    total, pictures = 0, set()
    for version, name in files:
        try:
            if not name:
                total += file_of(folder, version).stat().st_size
            elif name not in pictures and (there := media.find(media_dir, name)):
                pictures.add(name)
                total += there[0].stat().st_size
        except OSError:
            pass  # Gone since. It is listed under "Clean up".
    return total


def folders(c: Conn) -> list[str]:
    """All of them, also the empty ones."""
    out = {
        r["path"].lower(): r["path"] for r in c.execute("SELECT path FROM library_folders WHERE on_shelf(workspace_id)")
    }
    for row in c.execute("SELECT path FROM library_items WHERE on_shelf(workspace_id)"):
        for parent in PurePosixPath(row["path"]).parents:
            if str(parent) != ".":
                out.setdefault(str(parent).lower(), str(parent))
    for path in list(out.values()):  # Those above a folder made by hand.
        for parent in PurePosixPath(path).parents:
            if str(parent) != ".":
                out.setdefault(str(parent).lower(), str(parent))
    return sorted(out.values(), key=_order(c))


def _give_ids(c: Conn, path: str, itself: bool = False) -> None:
    """Every folder on the way to this path has an id from the start, so that nothing has to be written when one is only looked at."""
    for folder in ([path] if itself else []) + [str(p) for p in PurePosixPath(path).parents if str(p) != "."]:
        if not c.execute(
            "SELECT 1 FROM library_places WHERE workspace_id = spot(path) AND path = ?", (folder,)
        ).fetchone():
            c.execute(
                "INSERT INTO library_places(id, workspace_id, path) VALUES (?1, spot(?2), ?2)",
                (uuid.uuid4().hex[:12], folder),
            )


def place_ids(c: Conn) -> dict[str, str]:
    """The id of each folder, by its path in small letters. Also of folders that are gone."""
    return {
        r["path"].lower(): r["id"]
        for r in c.execute("SELECT id, path FROM library_places WHERE on_shelf(workspace_id) ORDER BY rowid DESC")
    }


def place(c: Conn, id: str) -> str | None:
    """Where the folder with this id is now, if it is still there."""
    row = c.execute("SELECT path FROM library_places WHERE on_shelf(workspace_id) AND id = ?", (id,)).fetchone()
    return next((f for f in folders(c) if f.lower() == row["path"].lower()), None) if row else None


def inside(c: Conn, folder: str) -> tuple[list[tuple[str, int]], list[dict[str, Any]]]:
    """What a folder shows when it is opened: the folders in it, each with how many items it holds, and its own items."""
    items, depth = listed(c, folder), len(folder.split("/")) if folder else 0
    here = [
        f
        for f in folders(c)
        if len(f.split("/")) == depth + 1 and (not folder or f.lower().startswith(folder.lower() + "/"))
    ]
    return [(f, sum(i["path"].lower().startswith(f.lower() + "/") for i in items)) for f in here], [
        i for i in items if len(i["path"].split("/")) == depth + 1
    ]


def arrange(c: Conn, folder: str, names: list[Any]) -> list[str]:
    """These first, in this order, and then the others as they were. Without names: all by name again. Returns the new order."""
    folder = known_folder(c, folder) if clean_path(folder, empty=True) else ""
    below, items = inside(c, folder)
    there = [PurePosixPath(p).name for p in (*(f for f, _ in below), *(i["path"] for i in items))]
    known = {n.lower(): n for n in there} | {i["id"]: PurePosixPath(i["path"]).name for i in items}
    first: list[str] = []
    for given in names:
        name = str(given).strip().rstrip("/")
        found = (
            known.get(name)
            or known.get(name.lower())
            or (
                known.get(PurePosixPath(name).name.lower())
                if "/" in name and str(PurePosixPath(name).parent).lower() == folder.lower()
                else None
            )
        )
        if not found:
            raise NotFound(f"There is nothing called {name} in {folder or 'the top folder'}")
        if found not in first:
            first.append(found)
    if folder != ROOT:
        may(c, folder)
    c.execute("DELETE FROM library_order WHERE workspace_id = spot(folder) AND folder = ?", (folder,))
    out = [*first, *(n for n in there if n not in first)] if first else sorted(there, key=str.lower)
    if first:
        c.executemany(
            "INSERT INTO library_order(workspace_id, folder, name, position) VALUES (spot(?1), ?1, ?2, ?3)",
            [(folder, name, n) for n, name in enumerate(out)],
        )
    return out


def _moved_in_order(c: Conn, old: str, new: str) -> None:
    """Under a new name it keeps its place. In another folder it has none yet."""
    (was, name), (at, now_) = (
        ("" if (p := str(PurePosixPath(x).parent)) == "." else p, PurePosixPath(x).name) for x in (old, new)
    )
    if was.lower() == at.lower():
        c.execute(
            "UPDATE OR REPLACE library_order SET name = ? WHERE workspace_id = spot(folder) AND folder = ? AND name = ?",
            (now_, was, name),
        )
    else:
        c.execute(
            "DELETE FROM library_order WHERE workspace_id = spot(folder) AND folder = ? AND name = ?", (was, name)
        )


def versions(c: Conn, id: str) -> list[dict[str, Any]]:
    return [
        {k: r[k] for k in ("id", "size", "by", "created_at")}
        for r in c.execute("SELECT * FROM library_versions WHERE item_id = ? ORDER BY seq DESC", (id,))
    ]


def has(folder: Path, version: str) -> bool:
    return file_of(folder, version).is_file()


def file_of(folder: Path, version: str) -> Path:
    if not NAME.fullmatch(version):
        raise NotFound("There is no such version")
    return folder / version[:2] / f"{version}.gz"


def read(folder: Path, version: str) -> str:
    try:
        return gzip.decompress(file_of(folder, version).read_bytes()).decode()
    except (OSError, EOFError, ValueError):
        raise NotFound("The file of this item is missing or damaged") from None


# --- writing --------------------------------------------------------------


def _keep(c: Conn, folder: Path, item: str, text: str | None, media: str | None, size: int, by: str) -> None:
    version = uuid.uuid4().hex
    if text is not None:
        path = file_of(folder, version)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_bytes(gzip.compress(text.encode(), 6))
        part.replace(path)
    c.execute(
        "INSERT INTO library_versions(id, item_id, media, size, start, by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (version, item, media, size, " ".join((text or "")[: START * 3].split())[:START], by, now()),
    )


def _checked(text: Any) -> str:
    if not isinstance(text, str):
        raise Invalid("The text must be text")
    if len(text) > TEXT_LIMIT:
        raise Invalid(f"A text can have at most {TEXT_LIMIT:,} characters. This one has {len(text):,}.")
    return text.encode("utf-8", "replace").decode()  # Half a surrogate pair cannot be stored.


def _about(about: Any) -> str:
    return " ".join(str(about or "").split())[:ABOUT]


def add(
    c: Conn,
    folder: Path,
    path: str,
    *,
    text: str | None = None,
    media: str | None = None,
    size: int = 0,
    about: Any = "",
    origin: str = "user",
    chat_id: str | None = None,
    id: str | None = None,
) -> dict[str, Any]:
    """A new item. When its name is taken, it gets a number."""
    path, id, at = _free(c, may(c, clean_path(path))), id or uuid.uuid4().hex[:12], now()
    if text is not None:
        text = _checked(text)
        size = len(text)
    c.execute(
        "INSERT INTO library_items(workspace_id, id, path, kind, about, origin, chat_id, created_at, updated_at) VALUES (spot(?2), ?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)",
        (id, path, "text" if text is not None else "image", _about(about), origin, chat_id, at, at),
    )
    _give_ids(c, path)
    _keep(c, folder, id, text, media, size, "model" if origin == "model" else "user")
    return find(c, id)


def write(c: Conn, folder: Path, item: str, text: str, by: str) -> dict[str, Any]:
    """A new version of a text. The one before is kept."""
    old = find(c, item)
    if old["kind"] != "text":
        raise Invalid(f"{old['path']} is an image, so no text can be written to it")
    text = _checked(text)
    if text != read(folder, old["version"]):
        _keep(c, folder, old["id"], text, None, len(text), by)
        c.execute("UPDATE library_items SET updated_at = ? WHERE id = ?", (now(), old["id"]))
    return find(c, old["id"])


def go_back(c: Conn, folder: Path, item: str, version: str, by: str) -> dict[str, Any]:
    """An older version becomes the newest one, as a copy, so nothing is lost by it."""
    old = find(c, item)
    if version not in [v["id"] for v in versions(c, old["id"])] or old["kind"] != "text":
        raise NotFound("There is no such version")
    return write(c, folder, old["id"], read(folder, version), by)


def describe(c: Conn, item: str, about: Any) -> dict[str, Any]:
    old = find(c, item)
    c.execute("UPDATE library_items SET about = ? WHERE id = ?", (_about(about), old["id"]))
    return find(c, old["id"])


def move(c: Conn, item: str, to: str, number: bool = False) -> dict[str, Any]:
    """`number`: a name that is taken gets a number."""
    old, into = find(c, item), isinstance(to, str) and to.rstrip().endswith(("/", "\\"))
    path = clean_path(to, empty=into)
    if into or path.lower() in {f.lower() for f in folders(c)}:
        path = "/".join(p for p in (path, PurePosixPath(old["path"]).name) if p)
    path = may(c, clean_path(path))
    if number:
        path = _free(c, path, old["id"])
    if _taken(c, path, old["id"]):
        raise Invalid(f"There is already something called {path}")
    c.execute("UPDATE library_items SET path = ?1, workspace_id = spot(?1) WHERE id = ?2", (path, old["id"]))
    _give_ids(c, path)
    _moved_in_order(c, old["path"], path)
    return find(c, old["id"])


def make_folder(c: Conn, path: str) -> str:
    path = may(c, clean_path(path))
    if _taken(c, path):
        raise Invalid(f"There is already a file called {path}")
    c.execute("INSERT OR IGNORE INTO library_folders(workspace_id, path) VALUES (spot(?1), ?1)", (path,))
    _give_ids(c, path, itself=True)
    return path


def known_folder(c: Conn, path: str) -> str:
    path = clean_path(path)
    if path == ROOT and c.shared:  # Also while it is empty.
        return ROOT
    found = next((f for f in folders(c) if f.lower() == path.lower()), None)
    if not found:
        raise NotFound(f"There is no folder called {path} in the Library")
    return found


def free_folder(c: Conn, path: str) -> str:
    """This name for a folder, or with a number when there is one already."""
    path = may(c, clean_path(path))
    there, n, tried = {f.lower() for f in folders(c)}, 2, path
    while tried.lower() in there or _taken(c, tried):
        tried, n = f"{path} ({n})", n + 1
    return tried


def copy(c: Conn, files: Path, to: str, *, item: str = "", folder: str = "") -> int:
    """New items with the newest version of each. A name that is taken gets a number, so nothing that is there changes."""
    to = may(c, clean_path(to))
    if item:
        todo = [(find(c, item), to)]
    else:
        folder = may(c, known_folder(c, folder))
        if in_folder(to, folder):
            raise Invalid("A folder cannot be copied into itself")
        todo = [(i, to + i["path"][len(folder) :]) for i in listed(c, folder)]
        where, values = _below(folder)
        for row in c.execute(
            f"SELECT path FROM library_folders WHERE workspace_id = spot(path) AND ({where} OR path = ?)",
            (*values, folder),
        ).fetchall():
            make_folder(c, to + row["path"][len(folder) :])
        for row in c.execute(
            f"SELECT * FROM knowledge WHERE workspace_id = spot(path) AND ({where} OR path = ?)", (*values, folder)
        ).fetchall():
            c.execute(
                "INSERT OR IGNORE INTO knowledge(workspace_id, path, about, listed, created_at) VALUES (spot(?1), ?1, ?2, ?3, ?4)",
                (to + row["path"][len(folder) :], row["about"], row["listed"], now()),
            )
    for old, path in todo:
        new = add(
            c,
            files,
            path,
            text=read(files, old["version"]) if old["kind"] == "text" else None,
            media=old["url"].removeprefix("/api/media/") if old["url"] else None,
            size=old["size"],
            about=old["about"],
            origin=old["origin"],
        )
        # Not its chat: that may be in a workspace with a password, and what a chat takes along when it is deleted is only its own.
        c.execute(
            "UPDATE library_items SET (summary, tags, made, always) = (SELECT summary, tags, made, always FROM library_items WHERE id = ?), summary_of = ? WHERE id = ?",
            (old["id"], new["version"] if old["summary_of"] == old["version"] else None, new["id"]),
        )
    return len(todo)


def in_folder(path: str, folder: str) -> bool:
    """Whether it is this folder, or somewhere in it."""
    return (path + "/").lower().startswith((folder + "/").lower())


def _still_off(c: Conn, old: str, new: str) -> None:
    """A Knowledge Base that a workspace does not use stays off under its new name."""
    for w in c.execute(
        "SELECT id, knowledge_off FROM workspaces WHERE knowledge_off IS NOT NULL AND user_id = ?",
        (owner_of(c, c.shared),),
    ).fetchall():
        paths = json.loads(w["knowledge_off"])
        after = [new + p[len(old) :] if in_folder(p, old) else p for p in paths]
        if (after := [p for p in after if in_shared(p)]) != paths:  # In a workspace of its own it is used again.
            c.execute(
                "UPDATE workspaces SET knowledge_off = ? WHERE id = ?",
                (json.dumps(after, ensure_ascii=False) if after else None, w["id"]),
            )


def move_folder(c: Conn, path: str, to: str, merge: bool = False) -> str:
    """`merge`: when both folders have a file of the same name, the one that comes gets a number. Else that is refused."""
    path, to = may(c, known_folder(c, path)), clean_path(to)
    may(c, to)
    if (to + "/").lower().startswith((path + "/").lower()) and to.lower() != path.lower():
        raise Invalid("A folder cannot be moved into itself")
    moved = [(i["id"], to + i["path"][len(path) :]) for i in listed(c, path)]
    ids = {id for id, _ in moved}
    for _, new in moved:
        row = c.execute(
            "SELECT id FROM library_items WHERE on_shelf(workspace_id) AND path = ? COLLATE NOCASE", (new,)
        ).fetchone()
        if row and row["id"] not in ids and not merge:
            raise Invalid(f"There is already something called {new}")
    clean_path(max((new for _, new in moved), key=len, default=to))
    for id, new in moved:
        new = _free(c, new, id) if merge else new
        c.execute("UPDATE library_items SET path = ?1, workspace_id = spot(?1) WHERE id = ?2", (new, id))
    _moved_in_order(c, path, to)
    for row in c.execute("SELECT DISTINCT folder FROM library_order WHERE on_shelf(workspace_id)").fetchall():
        if (row["folder"] + "/").lower().startswith((path + "/").lower()):
            c.execute(
                "UPDATE OR REPLACE library_order SET folder = ?1, workspace_id = spot(?1) WHERE workspace_id = spot(folder) AND folder = ?2",
                (to + row["folder"][len(path) :], row["folder"]),
            )
    where, values = _below(path)
    c.execute(
        f"UPDATE library_places SET path = ? || substr(path, ?), workspace_id = spot(?) WHERE workspace_id = spot(path) AND ({where} OR path = ?)",
        (to, len(path) + 1, to, *values, path),
    )
    _give_ids(c, to, itself=True)
    for row in c.execute(
        f"SELECT path FROM library_folders WHERE workspace_id = spot(path) AND ({where} OR path = ?)", (*values, path)
    ).fetchall():
        c.execute("DELETE FROM library_folders WHERE workspace_id = spot(path) AND path = ?", (row["path"],))
        c.execute(
            "INSERT OR IGNORE INTO library_folders(workspace_id, path) VALUES (spot(?1), ?1)",
            (to + row["path"][len(path) :],),
        )
    for row in c.execute(
        f"SELECT path FROM knowledge WHERE workspace_id = spot(path) AND ({where} OR path = ?)", (*values, path)
    ).fetchall():
        if not c.execute(
            "UPDATE OR IGNORE knowledge SET path = ?1, workspace_id = spot(?1) WHERE workspace_id = spot(path) AND path = ?2",
            (to + row["path"][len(path) :], row["path"]),
        ).rowcount:
            c.execute(
                "DELETE FROM knowledge WHERE workspace_id = spot(path) AND path = ?", (row["path"],)
            )  # The one that was there keeps what it says.
    if in_shared(path):
        _still_off(c, path, to)
    return to


def transfer(
    c: Conn,
    to: str,
    *,
    item: str = "",
    folder: str = "",
    everything: bool = False,
    into: str = "",
    number: bool = False,
) -> int:
    """Puts an item, a folder or all there is into the Library of another workspace. Names that are taken there get a number.
    What was in ROOT is not there any more, so its path begins after that.
    `into`: everything goes into this folder there. `number`: a folder whose name is taken there gets a number, and is not merged with the other one."""
    skip = len(ROOT) + 1 if in_shared(find(c, item)["path"] if item else folder) else 0
    if to == c.shelf and not skip:
        raise Invalid("It is there already")
    before = ""  # In front of what is left of each path.
    if item:
        items, folder = [find(c, item)], ""
    else:
        folder = folder if everything else may(c, known_folder(c, folder))
        items = listed(c, folder)
        if into or number:
            with on(c, to):
                if into and items:
                    _give_ids(c, into, itself=True)
                before, skip = f"{into}/" if into else free_folder(c, folder[skip:]), 0 if into else len(folder)
        if in_shared(folder) and not everything:
            _still_off(c, folder, "")
        clean_path(max((before + i["path"][skip:] for i in items), key=len, default="x"))
        where, values = _below(folder)
        c.execute(
            f"UPDATE library_places SET workspace_id = ?, path = ? || substr(path, ?) WHERE workspace_id = spot(path) AND ({where} OR path = ?)",
            (to, before, skip + 1, *values, folder),
        )
        for table in ("library_folders", "knowledge"):
            c.execute(
                f"UPDATE OR IGNORE {table} SET workspace_id = ?, path = ? || substr(path, ?) WHERE workspace_id = spot(path) AND ({where} OR path = ?)",
                (to, before, skip + 1, *values, folder),
            )
            c.execute(
                f"DELETE FROM {table} WHERE workspace_id = spot(path) AND ({where} OR path = ?)", (*values, folder)
            )
    for one in items:
        with on(c, to):
            path = before + one["path"][skip:]
            path = _free(c, path)
            _give_ids(c, path)
        c.execute("UPDATE library_items SET workspace_id = ?, path = ? WHERE id = ?", (to, path, one["id"]))
    return len(items)


def give_up(c: Conn, user: str, workspace: str) -> None:
    """The user is removed, so what they had in ROOT goes into one of their workspaces."""
    mine = shelf_of(user)
    for table in ("library_places", "library_folders", "knowledge"):
        c.execute(f"DELETE FROM {table} WHERE workspace_id = ? AND path = ?", (mine, ROOT))
    with on(c, mine):
        transfer(c, workspace, folder=ROOT, everything=True)
    for table in ("library_places", "library_folders", "knowledge", "library_order"):
        c.execute(f"DELETE FROM {table} WHERE workspace_id = ?", (mine,))


# --- for good -------------------------------------------------------------


def drop_folder(c: Conn, path: str) -> list[str]:
    """Forgets a folder with those in it, and returns the ids of what is in them, for `usage.drop`."""
    path = may(c, known_folder(c, path))
    where, values = _below(path)
    for table in ("library_folders", "knowledge", "library_places"):
        c.execute(f"DELETE FROM {table} WHERE workspace_id = spot(path) AND ({where} OR path = ?)", (*values, path))
    return [i["id"] for i in listed(c, path)]


def remove(c: Conn, ids: list[str]) -> list[str]:
    """Returns the versions whose files can go, for `clean_up` once this is saved."""
    out = []
    for id in ids:
        out += [
            r["id"] for r in c.execute("SELECT id FROM library_versions WHERE item_id = ? AND media IS NULL", (id,))
        ]
        c.execute("DELETE FROM library_items WHERE id = ?", (id,))
        c.execute("DELETE FROM links WHERE kind = 'file' AND target = ?", (id,))
        for table in (
            "library_drafts",
            "knowledge_indexed",
            "knowledge_sections",
        ):  # What was written about it or taken from it.
            c.execute(f"DELETE FROM {table} WHERE item_id = ?", (id,))
    if ids:
        c.execute(
            "DELETE FROM picture_info WHERE media NOT IN (SELECT media FROM library_versions WHERE media IS NOT NULL)"
        )
    return out


def clean_up(folder: Path, gone: list[str]) -> None:
    for version in gone:
        file_of(folder, version).unlink(missing_ok=True)


# --- files of messages ----------------------------------------------------


def _files_in(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [p for p in parts if p.get("type") in ("file", "image") and p.get("id")]


def adopt(c: Conn, folder: Path, media_dir: Path, parts: list[dict[str, Any]], chat_id: str) -> None:
    """Files of a message that was just written also go to the Library of its workspace. The message keeps its own copy, so it always stays as it was sent."""
    with on(c, place_of(c, chat_id)):
        _adopt(c, folder, media_dir, parts, chat_id)


def plain(text: Any) -> str:
    """A name is any text. In the Library, a slash would make folders of it."""
    return " ".join(re.sub(r"[/\\\x00-\x1f]", " ", str(text or "")).split()).strip(".")[:200]


def _facts(extra: dict[str, Any], prompt: str) -> str:
    """How a picture was made, to keep beside it. Its chat can be deleted."""
    kept = {
        k: extra[k]
        for k in ("plugin", "title", "label", "data", "seconds", "tag", "partial", "stopped")
        if extra.get(k)
    }
    if extra.get("from"):
        kept["from"] = [{"tag": p["tag"]} for p in extra["from"]]
    known = prompt.strip() in map(str, (extra.get("data") or {}).values())
    return json.dumps(
        {
            **kept,
            **({"prompt": prompt.strip()[:20_000]} if prompt.strip() and not known else {}),
            **({"note": extra["note"]} if extra.get("partial") and extra.get("note") else {}),
        },
        ensure_ascii=False,
    )


def note_facts(c: Conn) -> None:
    """For pictures from before this was kept."""
    for row in c.execute("SELECT extras FROM messages WHERE extras IS NOT NULL").fetchall():
        for extra in json.loads(row["extras"]) or []:
            for url in extra["images"] if tags.usable(extra) else []:
                c.execute(
                    "UPDATE library_items SET made = ? WHERE made IS NULL AND id IN (SELECT item_id FROM library_versions WHERE media = ?)",
                    (_facts(extra, ""), url.removeprefix("/api/media/")),
                )


def how_made(item: dict[str, Any]) -> str:
    """The same in words, for the model."""
    if not (made := item.get("made")):
        return ""
    by = (
        f"Its file says that it was made with {made.get('title')}"
        + (", worked out from a graph of nodes, so it can be incomplete" if made.get("graph") else "")
        if made.get("read")
        else f"Made with {made.get('title') or 'a plugin'}"
    )
    said = [
        f"{by}.",
        tags.unfinished(made),
        *tags.facts(made),
        f"Its prompt:\n{made['prompt']}" if made.get("prompt") else "",
    ]
    return "\n".join(line for line in said if line)


def made_of(c: Conn, chat_id: str, urls: list[str]) -> dict[str, dict[str, Any]]:
    """What the Library of this chat's workspace keeps of how these pictures were made."""
    if not urls:
        return {}
    rows = c.execute(
        """SELECT v.media, i.made FROM library_items i JOIN library_versions v ON v.item_id = i.id WHERE v.media IN (SELECT value FROM json_each(?)) AND i.workspace_id IN (?, ?) AND i.made IS NOT NULL ORDER BY v.seq DESC""",
        (json.dumps([url.removeprefix("/api/media/") for url in urls]), *both(c, place_of(c, chat_id))),
    )
    return {f"/api/media/{r['media']}": json.loads(r["made"]) for r in rows}


def _filled(c: Conn, template: str, chat: dict[str, Any]) -> str:
    """The folder that `template` means for a chat. What there is nothing for, such as the mount of a chat in none, is left out."""
    mount = c.execute("SELECT name FROM mounts WHERE id = ?", (chat["mount_id"],)).fetchone()
    names = {
        "chat": plain(chat["title"])[:60],
        "slug": chat["id"][:6],
        "mount": plain(mount["name"]) if mount else "",
        "folder": "/".join(plain(f["name"]) for f in reversed(store.folders_above(c, chat["folder_id"]))),
    }
    path = re.sub(r"\{(\w+)\}", lambda m: names.get(m[1].lower(), m[0]), template)
    return "/".join(part.strip(" -_") for part in path.replace("\\", "/").split("/"))


def made_in(c: Conn, chat_id: str, extra: dict[str, Any]) -> tuple[str, str]:
    """The folder for a picture that a plugin made, and the chat it is kept for. A chat stays with its folder, also when either gets another name."""
    plugin = extra.get("plugin") or "generated"
    chat = store.get_chat(c, chat_id)
    chat = store.get_chat(c, chat["parent_id"]) if chat["parent_id"] else chat  # Those of a sub-agent stand with them.
    if not (template := extra.get("folder")):
        return plugin.capitalize(), chat["id"]
    row = c.execute(
        "SELECT place FROM made_folders WHERE chat_id = ? AND plugin = ? AND template = ?",
        (chat["id"], plugin, template),
    ).fetchone()
    if row and (there := place(c, row["place"])):
        return there, chat["id"]
    try:
        path = may(c, clean_path(_filled(c, template, chat)))
        clean_path(f"{path}/{'x' * 210}")  # The name of a picture still has to fit.
    except Invalid:
        return plugin.capitalize(), chat["id"]
    return path, chat["id"]


def file_made(c: Conn, folder: Path, media_dir: Path, chat_id: str, extra: dict[str, Any], prompt: str = "") -> None:
    """Pictures that a plugin made go in a folder of the Library, see `made_in`. A model describes them later from what it sees:
    the prompt is what was wanted, and stays with the facts."""
    if store.get_chat(c, chat_id)["temporary"]:
        return
    with on(c, place_of(c, chat_id)):
        for url in extra["images"]:
            name_, there = url.removeprefix("/api/media/"), media.find(media_dir, url.removeprefix("/api/media/"))
            if there and not _with_picture(c, name_):
                inside, whose = made_in(c, chat_id, extra)
                name = (plain(extra.get("label")) or "Picture") + (" (not finished)" if extra.get("partial") else "")
                item = add(
                    c,
                    folder,
                    f"{inside}/{name}{PurePosixPath(name_).suffix}",
                    media=name_,
                    size=there[0].stat().st_size,
                    chat_id=chat_id,
                )
                if extra.get("folder"):
                    at = place_ids(c)[str(PurePosixPath(item["path"]).parent).lower()]
                    c.execute(
                        "INSERT OR REPLACE INTO made_folders(chat_id, plugin, template, place) VALUES (?, ?, ?, ?)",
                        (whose, extra["plugin"], extra["folder"], at),
                    )
                # One that was stopped halfway is not worth describing.
                c.execute(
                    "UPDATE library_items SET made = ?, summary_of = ? WHERE id = ?",
                    (_facts(extra, prompt), item["version"] if extra.get("partial") else None, item["id"]),
                )


def drop_prompts(c: Conn) -> None:
    """Made pictures once had their prompt as the line about them, and so were never described. What the user wrote there stays."""
    said: dict[str, str] = {}
    for row in c.execute(
        "SELECT id, chat_id, path, about, made FROM library_items WHERE made IS NOT NULL AND summary = ''"
    ).fetchall():
        made, about = json.loads(row["made"]), row["about"]
        name = PurePosixPath(row["path"]).stem
        known = {
            _about(x)
            for x in (
                made.get("prompt"),
                made.get("label"),
                plain(made.get("label")),
                name,
                f"{plain(made.get('label'))} (not finished)",
                *(made.get("data") or {}).values(),
            )
            if x
        }
        if (
            about and about not in known and not made.get("prompt") and row["chat_id"]
        ):  # From before the prompt was kept. It stands in its chat.
            if row["chat_id"] not in said:
                parts = (
                    p
                    for r in c.execute("SELECT parts FROM messages WHERE chat_id = ?", (row["chat_id"],))
                    for p in json.loads(r["parts"]) or []
                )
                said[row["chat_id"]] = _about_all(
                    json.dumps([p.get("text") or p.get("args") or "" for p in parts], ensure_ascii=False)
                )
            if _about_all(json.dumps(about, ensure_ascii=False)[1:-1]) in said[row["chat_id"]]:
                made["prompt"], known = about, {about}
        c.execute(
            "UPDATE library_items SET about = ?, made = ?, summary_of = CASE WHEN ? THEN summary_of END WHERE id = ?",
            (
                "" if about in known else about,
                json.dumps(made, ensure_ascii=False),
                bool(made.get("partial")),
                row["id"],
            ),
        )


def _about_all(text: str) -> str:
    return " ".join(text.replace("\\n", " ").replace("\\r", " ").replace("\\t", " ").split())


def file_all_made(c: Conn, folder: Path, media_dir: Path, chat_id: str | None = None) -> None:
    for row in c.execute(
        "SELECT chat_id, extras FROM messages WHERE extras IS NOT NULL AND (?1 IS NULL OR chat_id = ?1) ORDER BY seq",
        (chat_id,),
    ).fetchall():
        for extra in json.loads(row["extras"]) or []:
            if tags.usable(extra) and extra["images"]:
                file_made(c, folder, media_dir, row["chat_id"], extra)


def _with_picture(c: Conn, name: str) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in c.execute(
            "SELECT i.id, i.chat_id FROM library_items i WHERE on_shelf(i.workspace_id) AND EXISTS (SELECT 1 FROM library_versions v WHERE v.item_id = i.id AND v.media = ?)",
            (name,),
        )
    ]


def remove_pictures(c: Conn, chat_id: str, urls: set[str], user: str) -> list[str]:
    """For good. Someone who is not the owner of the Library only reaches what came from this chat."""
    place = place_of(c, chat_id)
    ids = [
        r["id"]
        for url in urls
        for r in c.execute(
            "SELECT DISTINCT i.id FROM library_items i JOIN library_versions v ON v.item_id = i.id WHERE i.workspace_id IN (?, ?) AND v.media = ? AND (i.chat_id = ? OR ?)",
            (*both(c, place), url.removeprefix("/api/media/"), chat_id, owner_of(c, place) == user),
        )
    ]
    return remove(c, ids)


def _adopt(c: Conn, folder: Path, media_dir: Path, parts: list[dict[str, Any]], chat_id: str) -> None:
    for part in _files_in(parts):
        if _known(c, part["id"], chat_id):
            continue
        if c.execute("SELECT 1 FROM library_items WHERE id = ?", (part["id"],)).fetchone():
            part["id"] = uuid.uuid4().hex[:12]  # That one is someone else's.
        if part.get("made") and (there := _with_picture(c, str(part.get("url")).removeprefix("/api/media/"))):
            part["id"] = there[0]["id"]  # It was filed when it was made.
            continue
        name = plain(part.get("name"))
        if part["type"] == "file":
            add(
                c,
                folder,
                f"{ATTACHED}/{name or 'Text.txt'}",
                text=part["text"][:TEXT_LIMIT],
                origin="attached",
                chat_id=chat_id,
                id=part["id"],
            )
        elif isinstance(part.get("url"), str) and (
            there := media.find(media_dir, own := part["url"].removeprefix("/api/media/"))
        ):
            add(
                c,
                folder,
                f"{ATTACHED}/{name or 'Image' + PurePosixPath(own).suffix}",
                media=own,
                size=there[0].stat().st_size,
                origin="attached",
                chat_id=chat_id,
                id=part["id"],
            )


def set_always(c: Conn, id: str, on: Any) -> None:
    """Whether chats that use its Knowledge Base always get it in full."""
    item = find(c, id)
    if item["kind"] != "text":
        raise Invalid("Only a text can go along in full")
    c.execute("UPDATE library_items SET always = ? WHERE id = ?", (int(on is True), item["id"]))


def shortened(c: Conn, parts: list[dict[str, Any]], chat_id: str) -> list[dict[str, Any]]:
    """What is too long for a message is only in the Library from now on."""
    limit = store.settings_for(c, chat_id)["attach_limit"]
    return [shorten(p, limit) if p.get("id") and _known(c, p["id"], chat_id) else p for p in parts]


def whole(c: Conn, folder: Path, parts: list[dict[str, Any]], chat_id: str) -> None:
    """Puts the texts back that were shortened, for a file that has to stand alone."""
    for part in parts:
        if (
            part.get("type") == "file"
            and part.get("size")
            and (text := text_of(c, folder, part["id"], chat_id)) is not None
        ):
            part["text"] = text
            del part["size"]


def text_of(c: Conn, folder: Path, id: str, chat_id: str) -> str | None:
    """Of a file in a message of this chat. Also of an item that was deleted: a message still has it."""
    if not _known(c, id, chat_id):
        return None
    row = c.execute("SELECT id FROM library_versions WHERE item_id = ? ORDER BY seq DESC LIMIT 1", (id,)).fetchone()
    try:
        return read(folder, row["id"]) if row else None
    except NotFound:
        return None


def adopt_chat(c: Conn, folder: Path, media_dir: Path, chat_id: str | None = None) -> None:
    """The files of a chat that came as a whole, or of every chat there is."""
    rows = c.execute(
        "SELECT id, chat_id, parts FROM messages WHERE role = 'user' AND (?1 IS NULL OR chat_id = ?1) AND parts LIKE '%\"id\"%' ORDER BY seq",
        (chat_id,),
    ).fetchall()
    for row in rows:
        parts = json.loads(row["parts"])
        adopt(c, folder, media_dir, parts, row["chat_id"])
        if (less := shortened(c, parts, row["chat_id"])) != parts:
            c.execute("UPDATE messages SET parts = ? WHERE id = ?", (json.dumps(less, ensure_ascii=False), row["id"]))
    if chat_id:
        file_all_made(c, folder, media_dir, chat_id)


def ids_of_chat(c: Conn, chat_id: str) -> set[str]:
    rows = c.execute(
        "SELECT parts FROM messages WHERE chat_id = ?1 AND role = 'user' UNION ALL SELECT attachments FROM queue WHERE chat_id = ?1",
        (chat_id,),
    )
    return {p["id"] for row in rows for p in _files_in(json.loads(row["parts"]))}


def unwanted(c: Conn, ids: set[str]) -> list[str]:
    """Which of these came with a message, were never moved or changed since, and are in no message any more."""
    out = []
    for id in ids:
        row = c.execute(f"{COLUMNS} WHERE i.id = ? AND i.origin = 'attached'", (id,)).fetchone()
        if (
            row
            and row["versions"] == 1
            and row["path"].startswith(ATTACHED + "/")
            and not row["about"]
            and not c.execute(
                "SELECT 1 FROM messages WHERE instr(parts, ?1) UNION ALL SELECT 1 FROM queue WHERE instr(attachments, ?1) LIMIT 1",
                (id,),
            ).fetchone()
        ):
            out.append(id)
    return out


# --- search ---------------------------------------------------------------


def search(
    folder: Path, items: list[dict[str, Any]], words: str, pattern: bool = False, around: int = 0, most: int = 40
) -> tuple[list[dict[str, Any]], bool]:
    """Lines with this text, or that match this pattern, and items with it in their name or description. Not on the database's
    thread. Also says whether there may be more."""
    try:
        wanted = regex.compile(words if pattern else regex.escape(words), regex.IGNORECASE)
    except regex.error as error:
        raise Invalid(f"This pattern cannot be read: {error}") from None
    end, out, count = time.monotonic() + SECONDS, [], 0
    for item in items:
        named, lines, places = (
            bool(
                wanted.search(
                    f"{item['path']}\n{item['about']}\n{item['summary']}\n{item['tags']}\n{(item['made'] or {}).get('prompt') or ''}",
                    timeout=1,
                )
            ),
            [],
            0,
        )
        if item["kind"] == "text":
            try:
                text = read(folder, item["version"]).split("\n")
                shown = -1
                for i, line in enumerate(text):
                    # A pattern can be written so that it takes for ever, and a line can be the whole file.
                    left = end - time.monotonic()
                    if left <= 0:
                        raise TimeoutError
                    if not (hit := wanted.search(line, timeout=left)):
                        continue
                    if count == most:
                        return out + ([{"item": item, "lines": lines, "places": places}] if lines else []), True
                    count, places = count + 1, places + 1
                    for n in range(max(shown + 1, i - around), min(len(text), i + around + 1)):
                        lines.append(
                            {"line": n + 1, "hit": n == i, "text": _cut(text[n], hit.start() if n == i else 0)}
                        )
                        shown = n
                    if (known := next((x for x in reversed(lines) if x["line"] == i + 1), None)) and not known["hit"]:
                        known.update(
                            hit=True, text=_cut(line, hit.start())
                        )  # It was there already, as a line around the one before.
            except NotFound:
                pass
            except TimeoutError:
                return out + ([{"item": item, "lines": lines, "places": places}] if lines else []), True
        if named or lines:
            out.append({"item": item, "lines": lines, "places": places})
    return out, False


def _cut(line: str, at: int, room: int = 300) -> str:
    start = max(0, at - 80) if len(line) > room else 0
    return ("…" if start else "") + line[start : start + room] + ("…" if len(line) > start + room else "")
