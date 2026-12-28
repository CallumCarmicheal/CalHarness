"""Images that tools return, kept as files named after their content so messages stay small.

`<hash>.png` can have been made smaller: then there is `<hash>.png.jpg` in its place, see compress.py. Its name and address stay the same everywhere, so
nobody but this file may look for a picture by its name in the folder: `find` does."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

from .images import TYPES

EXTENSIONS = {kind: ext for ext, kind in reversed(TYPES.items())}
LIMIT = 25 * 1024 * 1024
LOCK = threading.Lock()  # Between saving a file and deleting it.
NAME = re.compile(r"[0-9a-f]{32}\.[a-z]+")


def sniff(data: bytes) -> str | None:
    """The image type by content."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:12] in (b"ftypavif", b"ftypavis"):
        return "image/avif"
    starts = {
        b"\x89PNG\r\n\x1a\n": "image/png",
        b"\xff\xd8\xff": "image/jpeg",
        b"GIF8": "image/gif",
        b"BM": "image/bmp",
    }
    return next((kind for start, kind in starts.items() if data.startswith(start)), None)


def smaller(path: Path) -> Path:
    return path.with_name(path.name + ".jpg")


def is_smaller(path: Path) -> bool:
    """Whether this is a PNG that was made a JPG."""
    return path.name.endswith(".png.jpg")


def name_in(path: Path) -> str:
    """The name under which the app knows this file."""
    return path.name.removesuffix(".jpg") if is_smaller(path) else path.name


def saved_as(name: str, path: Path) -> str:
    """A name for a download that fits what is in the file."""
    return f"{name[:-4]}.jpg" if is_smaller(path) and name.lower().endswith(".png") else name


def name_of(data: bytes, kind: str) -> str:
    return f"{hashlib.sha256(data).hexdigest()[:32]}{EXTENSIONS[kind]}"


def save(folder: Path, data: bytes, kind: str) -> str | None:
    """Its address in the app, or None if the browser could not show it."""
    extension = EXTENSIONS.get(kind.split(";")[0].strip().lower())
    if not extension or len(data) > LIMIT:
        return None
    path = folder / name_of(data, kind.split(";")[0].strip().lower())
    with LOCK:
        if there := next((p for p in (smaller(path), path) if p.exists()), None):
            os.utime(there)  # In use again, so it is not the moment to delete it.
        else:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    return f"/api/media/{path.name}"


def find(folder: Path, name: str) -> tuple[Path, str] | None:
    path = folder / name
    if not NAME.fullmatch(name) or path.suffix not in TYPES:
        return None
    return next(
        ((p, TYPES[p.suffix]) for p in ([smaller(path), path] if path.suffix == ".png" else [path]) if p.is_file()),
        None,
    )


def compressed(folder: Path) -> set[str]:
    return {name_in(p) for p in folder.glob("*.png.jpg")}


def drop_png(folder: Path, name: str) -> None:
    """Of a picture that has its JPG. One that is just being read stays until the next time."""
    with LOCK:
        if smaller(folder / name).is_file():
            try:
                (folder / name).unlink(missing_ok=True)
            except OSError:
                pass


def settle(folder: Path) -> None:
    """What was left when the app closed in the middle of it."""
    for path in folder.glob("*.png.jpg") if folder.is_dir() else []:
        drop_png(folder, name_in(path))
    for path in folder.glob("*.half") if folder.is_dir() else []:
        path.unlink(missing_ok=True)


def names_in_use(c: sqlite3.Connection) -> set[str]:
    rows = c.execute(
        "SELECT parts || coalesce(undo, '') || coalesce(extras, '') AS text FROM messages WHERE text LIKE '%/api/media/%'"
        " UNION ALL SELECT attachments FROM queue WHERE attachments LIKE '%/api/media/%'"
        " UNION ALL SELECT coalesce(about, data) AS said FROM links WHERE said LIKE '%/api/media/%'"
        " UNION ALL SELECT '/api/media/' || media FROM library_versions WHERE media IS NOT NULL"
    )
    return {name for row in rows for name in names_in(row["text"])}


def names_in(text: str) -> set[str]:
    return set(re.findall(r"/api/media/([0-9a-f]{32}\.[a-z]+)", text))


def shown_in(parts: list[dict], extras: list[dict] | None = None) -> set[str]:
    """Pictures that really belong to a message. An address that only stands in its text can be written by anyone."""
    urls = [p["url"] for p in parts if p.get("type") == "image" and isinstance(p.get("url"), str)]
    urls += [
        u
        for one in (*parts, *(extras or []))
        if isinstance(one.get("images"), list)
        for u in one["images"]
        if isinstance(u, str)
    ]
    urls += [p["url"] for e in extras or [] for p in e.get("from") or [] if p.get("url")]
    urls += [e[key] for e in extras or [] for key in ("preview", "sheet") if isinstance(e.get(key), str)]
    return names_in("\n".join(urls))


def names_of_chat(c: sqlite3.Connection, chat_id: str) -> set[str]:
    rows = c.execute(
        "SELECT parts || coalesce(undo, '') || coalesce(extras, '') AS text FROM messages WHERE chat_id = ?"
        " UNION ALL SELECT attachments FROM queue WHERE chat_id = ?",
        (chat_id, chat_id),
    )
    return {name for row in rows for name in names_in(row["text"])}


def remove(folder: Path, names: set[str], before: float) -> None:
    """Files that nothing uses any more. One that was saved again after `before` is left alone."""
    for name in names:
        with LOCK:
            there = [p for p in (folder / name, smaller(folder / name)) if NAME.fullmatch(name) and p.is_file()]
            if all(p.stat().st_mtime < before for p in there):
                for path in there:
                    path.unlink(missing_ok=True)


def remove_unused(folder: Path, used: set[str]) -> None:
    """Images of deleted chats. New ones are left alone, since a message being written may hold them."""
    for path in folder.glob("*") if folder.is_dir() else []:
        if NAME.fullmatch(name_in(path)) and name_in(path) not in used and path.stat().st_mtime < time.time() - 86400:
            path.unlink(missing_ok=True)
