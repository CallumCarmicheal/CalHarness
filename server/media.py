"""Images that tools return, kept as files named after their content so messages stay small."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .images import TYPES

EXTENSIONS = {kind: ext for ext, kind in reversed(TYPES.items())}
LIMIT = 25 * 1024 * 1024
NAME = re.compile(r"[0-9a-f]{32}\.[a-z]+")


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
