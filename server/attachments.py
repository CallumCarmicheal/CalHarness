"""Files the user adds to a message. Images are kept in the media folder, text goes into the message itself."""

from __future__ import annotations

import base64
import binascii
from pathlib import Path
from typing import Any

from . import media

TEXT_LIMIT = 500_000
COUNT_LIMIT = 20
MODEL_TYPES = {"image/png", "image/jpeg", "image/webp"}  # What LM Studio reads. The page converts the rest.


class Rejected(Exception):
    """A file that cannot be attached. The text says why."""


def decode(data: bytes) -> str | None:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ["utf-16"]
    elif b"\0" in data:
        return None
    else:
        encodings = ["utf-8-sig", "cp1252"]
    for encoding in encodings:
        try:
            return data.decode(encoding).replace("\r\n", "\n")
        except UnicodeDecodeError:
            continue
    return None


def receive(folder: Path, name: str, encoded: str) -> dict[str, Any]:
    """Turns an uploaded file into a message part."""
    name = " ".join(name.replace("\\", "/").rsplit("/", 1)[-1].split())[:200] or "file"
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise Rejected(f"{name} did not arrive in one piece. Try again.") from None
    kind = media.sniff(data)
    if kind in MODEL_TYPES:
        url = media.save(folder, data, kind)
        if not url:
            raise Rejected(f"{name} is too large.")
        return {"type": "image", "url": url, "name": name}
    text = decode(data)
    if text is None:
        raise Rejected(f"{name} is not a text file or an image this app can read.")
    if not text.strip():
        raise Rejected(f"{name} is empty.")
    if len(text) > TEXT_LIMIT:
        raise Rejected(f"{name} has {len(text):,} characters. The most that can be attached is {TEXT_LIMIT:,}.")
    return {"type": "file", "name": name, "text": text}


def clean(folder: Path, part: Any) -> dict[str, Any]:
    """Checks a part that came from outside: a sent message or an imported chat."""
    if isinstance(part, dict) and isinstance(part.get("name", ""), str):
        name = part.get("name", "")[:200]
        if part.get("type") == "file" and isinstance(part.get("text"), str) and len(part["text"]) <= TEXT_LIMIT:
            return {"type": "file", "name": name or "file", "text": part["text"]}
        if part.get("type") == "image" and isinstance(part.get("url"), str):
            if media.find(folder, part["url"].removeprefix("/api/media/")):
                return {"type": "image", "url": part["url"], "name": name}
    raise Rejected("An attachment is damaged. Remove it and add it again.")


def data_url(folder: Path, url: str) -> str | None:
    """The image itself, for the model."""
    found = media.find(folder, url.removeprefix("/api/media/"))
    if not found or found[1] not in MODEL_TYPES:
        return None
    return f"data:{found[1]};base64,{base64.b64encode(found[0].read_bytes()).decode()}"
