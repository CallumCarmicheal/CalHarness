"""Images that tools return, kept as files named after their content so messages stay small."""

from __future__ import annotations

import hashlib
import re
import sqlite3
import time
from pathlib import Path

from .images import TYPES

EXTENSIONS = {kind: ext for ext, kind in reversed(TYPES.items())}
LIMIT = 25 * 1024 * 1024
NAME = re.compile(r"[0-9a-f]{32}\.[a-z]+")


def sniff(data: bytes) -> str | None:
    """The image type by content."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:12] in (b"ftypavif", b"ftypavis"):
        return "image/avif"
    starts = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF8": "image/gif", b"BM": "image/bmp"}
    return next((kind for start, kind in starts.items() if data.startswith(start)), None)


def save(folder: Path, data: bytes, kind: str) -> str | None:
    """Its address in the app, or None if the browser could not show it."""
    extension = EXTENSIONS.get(kind.split(";")[0].strip().lower())
    if not extension or len(data) > LIMIT:
        return None
    path = folder / f"{hashlib.sha256(data).hexdigest()[:32]}{extension}"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return f"/api/media/{path.name}"


def find(folder: Path, name: str) -> tuple[Path, str] | None:
    path = folder / name
    return (path, TYPES[path.suffix]) if NAME.fullmatch(name) and path.suffix in TYPES and path.is_file() else None


def names_in_use(c: sqlite3.Connection) -> set[str]:
    rows = c.execute("SELECT parts || coalesce(undo, '') || coalesce(extras, '') AS text FROM messages WHERE text LIKE '%/api/media/%'"
                     " UNION ALL SELECT attachments FROM queue WHERE attachments LIKE '%/api/media/%'")
    return {name for row in rows for name in re.findall(r"/api/media/([0-9a-f]{32}\.[a-z]+)", row["text"])}


def remove_unused(folder: Path, used: set[str]) -> None:
    """Images of deleted chats. New ones are left alone, since a message being written may hold them."""
    for path in folder.glob("*") if folder.is_dir() else []:
        if NAME.fullmatch(path.name) and path.name not in used and path.stat().st_mtime < time.time() - 86400:
            path.unlink(missing_ok=True)
