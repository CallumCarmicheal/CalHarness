"""Taking back what the model changed in files.

**No copies of files are kept.** For each change the database gets the lines that were replaced, compressed, and two hashes: of the file before and after.
Going back takes the file as it is on the disk and puts those lines in again. When the hash is not the one the change left, something else has changed the
file since, and it is not touched.

- One row for one change, written once. All rows together have a limit (`undo_mb`), above which the oldest go. They go with their chat, too.
- Going back over many changes is worked out in memory. Each file is written once at most, however often it was changed.
- After going back the row holds the other direction, so that it can be done again. That takes the place of what was there.
- What a command changed is not known here.
"""

from __future__ import annotations

import difflib
import json
import os
import shutil
import sqlite3
import struct
import threading
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import store

Conn = sqlite3.Connection
MOST = 2_000_000  # Bytes of one change, compressed.
FINE = 3000  # Lines that are compared one by one. More are kept in one piece.
READ_MOST = 20_000_000
# Two changes of files at the same time would each see half of the other.
writing = threading.RLock()


def _lines(data: bytes) -> list[bytes]:
    return data.split(b"\n")


def difference(source: bytes, target: bytes) -> bytes:
    """What turns the source into the target. Works on bytes, so that encodings and line ends come back as they were."""
    a, b = _lines(source), _lines(target)
    start = 0
    while start < min(len(a), len(b)) and a[start] == b[start]:
        start += 1
    end = 0
    while end < min(len(a), len(b)) - start and a[-1 - end] == b[-1 - end]:
        end += 1
    mid_a, mid_b = a[start : len(a) - end], b[start : len(b) - end]
    if len(mid_a) + len(mid_b) > FINE:
        spots = [(0, len(mid_a), 0, len(mid_b))]
    else:
        spots = [
            (i, j, k, m)
            for tag, i, j, k, m in difflib.SequenceMatcher(None, mid_a, mid_b, autojunk=False).get_opcodes()
            if tag != "equal"
        ]
    head = json.dumps(
        [[start + i, start + j, sum(map(len, mid_b[k:m])) + max(0, m - k - 1), m - k] for i, j, k, m in spots]
    ).encode()
    return zlib.compress(
        struct.pack("<I", len(head)) + head + b"".join(b"\n".join(mid_b[k:m]) for _, _, k, m in spots), 9
    )


def patched(source: bytes, change: bytes) -> bytes:
    raw = zlib.decompress(change)
    size = struct.unpack("<I", raw[:4])[0]
    spots, at = json.loads(raw[4 : 4 + size]), 4 + size
    a, out, cursor = _lines(source), [], 0
    for i, j, length, count in spots:
        out += a[cursor:i]
        if count:
            out += _lines(raw[at : at + length])
        at += length
        cursor = j
    return b"\n".join(out + a[cursor:])


@dataclass(frozen=True)
class Done:
    """One change of one file. None stands for no file."""

    path: str
    shown: str
    before: bytes | None
    after: bytes | None
    came_from: str = ""  # Where it was before, when it was moved as well.


def prepare(changes: list[Done], mark) -> list[tuple]:
    """Blocking. The rows, without where they belong. Apart from `keep`, because comparing must not hold up the database."""
    backs = [None if d.before is None else difference(d.after or b"", d.before) for d in changes]
    return [
        (d.path, d.shown, d.came_from, mark(d.before), mark(d.after), back, len(back or b""))
        for d, back in zip(changes, backs)
    ]


def keep(c: Conn, chat_id: str, message_id: str, call_id: str, prepared: list[tuple], limit: int) -> list[int]:
    """Writes down how to go back. Called before the files are written, so that no change is without it. Gives the rows."""
    rows = []
    if limit <= 0:
        return rows
    for row in prepared:
        if row[-1] > min(MOST, limit):
            continue
        rows.append(
            c.execute(
                "INSERT INTO file_changes(chat_id, message_id, call_id, path, shown, came_from, before_mark, after_mark, change, size) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (chat_id, message_id, call_id, *row),
            ).lastrowid
        )
    total = c.execute("SELECT coalesce(sum(size), 0) FROM file_changes").fetchone()[0]
    while total > limit and (
        oldest := c.execute("SELECT seq, size FROM file_changes WHERE size > 0 ORDER BY seq LIMIT 1").fetchone()
    ):
        c.execute("DELETE FROM file_changes WHERE seq = ?", (oldest["seq"],))
        total -= oldest["size"]
    return rows


def forget(c: Conn, rows: list[int]) -> None:
    c.executemany("DELETE FROM file_changes WHERE seq = ?", [(r,) for r in rows])


def _agents(messages: list[dict[str, Any]]) -> dict[str, str]:
    """The chats of agents, and the message that started each."""
    return {
        p["data"]["chat"]["id"]: m["id"]
        for m in messages
        for p in m["parts"]
        if p["type"] == "tool" and isinstance(p.get("data"), dict) and (p["data"].get("chat") or {}).get("agent")
    }


def shown(c: Conn, chat_id: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """For the page: what can be taken back in this chat, by message and call. What agents changed belongs to the message that started them."""
    agents = _agents(messages)
    marks = ", ".join("?" * (1 + len(agents)))
    return [
        {
            "message_id": agents.get(r["chat_id"], r["message_id"]),
            "call_id": r["call_id"] if r["chat_id"] == chat_id else None,
            "path": r["shown"],
            "undone": bool(r["undone"]),
        }
        for r in c.execute(
            f"SELECT chat_id, message_id, call_id, shown, undone FROM file_changes WHERE chat_id IN ({marks}) ORDER BY seq",
            (chat_id, *agents),
        )
    ]


def chosen(c: Conn, message_id: str, call_id: str | None, below: bool, undone: bool) -> list[dict[str, Any]]:
    """The changes of a call, of a message, or of a message and everything below it. In the order to go through them."""
    message = store.get_message(c, message_id)
    ids = {message_id}
    if below:
        ids = {
            r["id"]
            for r in c.execute(
                "WITH RECURSIVE down(id) AS (SELECT ? UNION ALL SELECT m.id FROM messages m JOIN down ON m.parent_id = down.id) SELECT id FROM down",
                (message_id,),
            )
        }
    agents = (
        set(_agents([m for m in store.list_messages(c, message["chat_id"]) if m["id"] in ids]))
        if not call_id
        else set()
    )
    rows = c.execute(
        f"SELECT * FROM file_changes WHERE undone = ? ORDER BY seq {'ASC' if undone else 'DESC'}", (int(undone),)
    ).fetchall()
    return [
        dict(r)
        for r in rows
        if (r["message_id"] in ids or r["chat_id"] in agents) and (not call_id or r["call_id"] == call_id)
    ]


class _Files:
    """The files as they would be, without writing anything."""

    def __init__(self) -> None:
        self.first: dict[str, bytes | None] = {}
        self.now: dict[str, bytes | None] = {}
        self.wrong: dict[str, str] = {}

    def get(self, path: str) -> bytes | None:
        if path not in self.now:
            data = None
            try:
                if os.path.normcase(os.path.realpath(path)) != os.path.normcase(path):
                    self.wrong[path] = "its path leads somewhere else now"
                elif os.path.isdir(path):
                    self.wrong[path] = "there is a folder in its place now"
                elif os.path.exists(path):
                    if os.path.getsize(path) > READ_MOST:
                        self.wrong[path] = "it is too large now"
                    else:
                        data = Path(path).read_bytes()
            except OSError as error:
                self.wrong[path] = error.strerror or str(error)
            self.first[path] = self.now[path] = data
        return self.now[path]


def replace_file(path: Path, data: bytes) -> None:
    """Whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(data)
        if path.exists():
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def write_all(first: dict[str, bytes | None], now: dict[str, bytes | None]) -> None:
    """All of them, or none: when one cannot be written, those before it are put back."""
    done: list[str] = []
    try:
        for path, data in now.items():
            if data == first[path]:
                continue
            done.append(path)
            if data is None:
                os.unlink(path)
            else:
                replace_file(Path(path), data)
    except OSError:
        for path in reversed(done):
            try:
                if first[path] is None:
                    Path(path).unlink(missing_ok=True)
                elif not os.path.exists(path) or Path(path).read_bytes() != first[path]:
                    replace_file(Path(path), first[path])
            except OSError:
                pass  # The one that could not be written cannot be put back either, and need not be.
        raise


def go(rows: list[dict[str, Any]], mark, look_only: bool) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Blocking. Goes through these changes, and gives what happens to each file and the rows as they are afterwards."""
    with writing:
        files, after, left = _Files(), [], {}
        for r in rows:
            back = not r["undone"]
            # A move is undone from the new place to the old one.
            here, there = (r["path"], r["came_from"] or r["path"]) if back else (r["came_from"] or r["path"], r["path"])
            expected, wanted = (r["after_mark"], r["before_mark"]) if back else (r["before_mark"], r["after_mark"])
            data = files.get(here)
            other = files.get(there) if there != here else None
            why = (
                next((left[p] for p in (here, there) if p in left), None)
                or files.wrong.get(here)
                or files.wrong.get(there)
            )
            if not why and mark(data) != expected:
                why = "it is not there any more" if data is None else "it has been changed again since"
            if not why and other is not None:
                why = "there is another file in its old place"
            new = None
            if not why and wanted:
                try:
                    new = patched(data or b"", r["change"])
                except (zlib.error, ValueError, TypeError, struct.error):
                    new = None
                if mark(new) != wanted:
                    why = "what was kept of it does not fit"
            if why:
                left[here] = left[there] = why
                left.setdefault(f"shown {here}", r["shown"])
                continue
            if there != here:
                files.now[here] = None
            files.now[there] = new
            # The way back again takes the place of the one that was used.
            again = None if data is None else difference(new or b"", data)
            after.append(
                {
                    "seq": r["seq"],
                    "undone": int(back),
                    "change": again if len(again or b"") <= MOST else None,
                    "size": len(again or b"") if len(again or b"") <= MOST else 0,
                    "lost": len(again or b"") > MOST,
                }
            )
        names = {r["path"]: r["shown"] for r in rows}
        changed = [p for p in files.now if files.now[p] != files.first[p]]
        if not look_only:
            write_all(files.first, files.now)
        what = lambda p: "deleted" if files.now[p] is None else "comes back" if files.first[p] is None else "changed"  # noqa: E731
        return {
            "files": sorted(
                ({"path": names.get(p) or Path(p).as_posix(), "what": what(p)} for p in changed),
                key=lambda f: f["path"].lower(),
            ),
            "left": sorted(
                (
                    {"path": names.get(p) or left.get(f"shown {p}") or Path(p).as_posix(), "why": why}
                    for p, why in left.items()
                    if not p.startswith("shown ") and p in names
                ),
                key=lambda f: f["path"].lower(),
            ),
        }, after


def settle(c: Conn, rows: list[dict[str, Any]]) -> None:
    for r in rows:
        if r["lost"]:
            c.execute("DELETE FROM file_changes WHERE seq = ?", (r["seq"],))
        else:
            c.execute(
                "UPDATE file_changes SET undone = ?, change = ?, size = ? WHERE seq = ?",
                (r["undone"], r["change"], r["size"], r["seq"]),
            )


def forget_all(c: Conn) -> None:
    c.execute("DELETE FROM file_changes")


def used(c: Conn) -> dict[str, int]:
    row = c.execute("SELECT count(*) AS n, coalesce(sum(size), 0) AS size FROM file_changes").fetchone()
    return {"changes": row["n"], "bytes": row["size"]}
