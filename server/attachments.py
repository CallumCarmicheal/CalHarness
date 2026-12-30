"""Files the user adds to a message. Images are kept in the media folder, text goes into the message itself."""

from __future__ import annotations

import base64
import binascii
import re
import uuid
from pathlib import Path
from typing import Any

from . import documents, media, picture_info, pictures

TEXT_LIMIT = 5_000_000
PROMPT_LIMIT = 20_000  # Characters of how a picture was made.
START = 4000  # Characters of a long text that go into the message.
COUNT_LIMIT = 20
ID = re.compile(r"[0-9a-f]{12}")
MODEL_TYPES = {"image/png", "image/jpeg", "image/webp"}  # What LM Studio reads. The page converts the rest.


def with_id(part: dict[str, Any], id: Any = None) -> dict[str, Any]:
    """The id stays with a file for good, so that it can be referred to."""
    return {**part, "id": id if isinstance(id, str) and ID.fullmatch(id) else uuid.uuid4().hex[:12]}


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
        return with_id({"type": "image", "url": url, "name": name})
    try:
        text = documents.read(data)
    except documents.Unreadable as error:
        raise Rejected(f"{name} {error}.") from None
    if text is None:
        text = decode(data)
    else:
        name += ".txt" if data[:1024].lstrip().startswith(b"%PDF-") else ".md"  # It is only its text from now on.
    if text is None:
        raise Rejected(f"{name} is not a text file or an image this app can read.")
    if not text.strip():
        raise Rejected(f"{name} is empty.")
    if len(text) > TEXT_LIMIT:
        raise Rejected(f"{name} has {len(text):,} characters. The most that can be attached is {TEXT_LIMIT:,}.")
    return with_id({"type": "file", "name": name, "text": text})


def with_prompt(folder: Path, part: dict[str, Any]) -> dict[str, Any]:
    """An uploaded picture with how it was made, when its file says so. The model only gets that once the user turns it on (`told`)."""
    if part["type"] != "image" or not (there := media.find(folder, part["url"].removeprefix("/api/media/"))):
        return part
    found = picture_info.read(there[0])
    return {**part, "prompt": picture_info.brief(found)} if found else part


def _prompt(part: dict[str, Any]) -> dict[str, Any]:
    said = part.get("prompt")
    if not isinstance(said, str) or not said.strip():
        return {}
    return {"prompt": said[:PROMPT_LIMIT], **({"told": True} if part.get("told") is True else {})}


def shorten(part: dict[str, Any], limit: int) -> dict[str, Any]:
    """Only the start of a long text, for one that is kept whole in the Library. `size` says how long it is there."""
    if part.get("type") != "file" or part.get("whole") or part.get("size") or len(part["text"]) <= max(limit, START):
        return part
    start = part["text"][:START]
    end = max(start.rfind("\n", START // 2), start.rfind(". ", START // 2) + 1)
    return {**part, "text": start[:end] if end > 0 else start, "size": len(part["text"])}


def title(part: dict[str, Any]) -> str:
    return str(part.get("name") or str(part.get("path") or "file").rsplit("/", 1)[-1])


def _flags(part: dict[str, Any]) -> dict[str, Any]:
    keep = part.get("keep") is True
    return {**({"whole": True} if keep or part.get("whole") is True else {}), **({"keep": True} if keep else {})}


def clean(folder: Path, part: Any) -> dict[str, Any]:
    """Checks a part that came from outside: a sent message or an imported chat."""
    if isinstance(part, dict) and isinstance(part.get("name", ""), str):
        name = part.get("name", "")[:200]
        if part.get("type") == "file" and isinstance(part.get("text"), str) and len(part["text"]) <= TEXT_LIMIT:
            return with_id(
                {"type": "file", "name": name or "file", "text": part["text"], **_flags(part)}, part.get("id")
            )
        if (
            part.get("type") == "whole" and isinstance(part.get("id"), str) and ID.fullmatch(part["id"])
        ):  # For a file that the text names.
            return {"type": "whole", "id": part["id"], "name": name, **_flags({**part, "whole": True})}
        if part.get("type") == "image" and isinstance(part.get("url"), str):
            if media.find(folder, part["url"].removeprefix("/api/media/")):
                return with_id({"type": "image", "url": part["url"], "name": name, **_prompt(part)}, part.get("id"))
    raise Rejected("An attachment is damaged. Remove it and add it again.")


def data_url(folder: Path, url: str, side: int) -> str | None:
    """The image itself, for the model."""
    found = media.find(folder, url.removeprefix("/api/media/"))
    return pictures.data_url(found[0], side) if found else None
