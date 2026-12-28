"""The pictures of a chat, of a workspace or of a Library, for the page that shows them (web/src/GalleryPage.tsx).

All three come in one shape, so the page does not ask where a picture is from. Small versions are made when they are asked for and are only
kept by the browser: there is no second file that would have to be deleted with a picture."""

from __future__ import annotations

import asyncio
import io
import threading
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Any

from PIL import Image, ImageOps

from . import library, media, picture_info, store, tags
from .library import Conn
from .picture_prompts import as_made

SMALL = 560  # The longer side.
AT_ONCE = threading.Semaphore(4)  # Decoding takes a core each.


@lru_cache(maxsize=20_000)
def _size(path: str) -> tuple[int, int] | None:
    """Only reads the head of the file. What a name stands for never changes."""
    try:
        with Image.open(path) as image:
            w, h = image.size
            return (h, w) if image.getexif().get(0x0112, 1) >= 5 else (w, h)  # Lying on its side.
    except Exception:  # noqa: BLE001 - a damaged file only has no size
        return None


@lru_cache(maxsize=300)
def _made(path: str) -> dict[str, Any] | None:
    found = picture_info.read(Path(path))
    return as_made(found) if found else None


async def how_made(path: Path) -> dict[str, Any] | None:
    """What the file itself says, in the form in which the Library keeps it."""
    return await asyncio.to_thread(_made, str(path))


def _shrunk(path: Path) -> bytes:
    with AT_ONCE, Image.open(path) as image:
        image.draft("RGB", (SMALL, SMALL))
        image = ImageOps.exif_transpose(image)
        clear = "A" in image.getbands() or "transparency" in image.info
        image = image.convert("RGBA" if clear else "RGB")
        image.thumbnail((SMALL, SMALL))
        out = io.BytesIO()
        image.save(out, "WEBP", quality=80)
        return out.getvalue()


async def small(path: Path) -> bytes | None:
    """None for what cannot be made smaller, such as a damaged file."""
    try:
        return await asyncio.to_thread(_shrunk, path)
    except Exception:  # noqa: BLE001 - then the whole one is shown
        return None


def _matches(words: str, *texts: Any) -> bool:
    text = " ".join(str(t) for t in texts if t).casefold()
    return all(w in text for w in words.casefold().split())


def _said(made: dict[str, Any] | None) -> str:
    return " ".join(
        str(x)
        for x in ((made or {}).get("prompt"), (made or {}).get("label"), *((made or {}).get("data") or {}).values())
        if x
    )


def of_chats(c: Conn, chats: list[dict[str, Any]], words: str) -> list[dict[str, Any]]:
    """What plugins made in these chats, newest first, each picture by itself."""
    out, prompts = [], {}
    if words:
        for row in c.execute(
            "SELECT v.media, i.made FROM library_items i JOIN library_versions v ON v.item_id = i.id WHERE i.made IS NOT NULL AND i.chat_id IN (SELECT value FROM json_each(?))",
            (store._dump([chat["id"] for chat in chats]),),
        ):
            prompts[f"/api/media/{row['media']}"] = row["made"]
    for extra in store.made(c, chats, 1_000_000)["items"]:
        if not tags.usable(extra):
            continue
        for n, url in enumerate(extra["images"]):
            if words and not _matches(
                words,
                extra.get("label"),
                extra.get("tag"),
                extra["chat_title"],
                *(extra.get("data") or {}).values(),
                prompts.get(url),
            ):
                continue
            out.append(
                {
                    "url": url,
                    "name": extra.get("label") or "Picture",
                    "at": int(extra.get("started") or 0),
                    "chat": {"id": extra["chat_id"], "title": extra["chat_title"]},
                    "folder": None,
                    "item": None,
                    "message": extra["message"],
                    "extra": extra["id"],
                    "partial": bool(extra.get("partial")),
                    "tag": extra.get("tag"),
                    "number": n,
                    "made": {
                        k: extra[k]
                        for k in ("title", "label", "data", "seconds", "tag", "from", "note")
                        if extra.get(k)
                    },
                }
            )
    return out


def of_library(c: Conn, items: list[dict[str, Any]], words: str) -> list[dict[str, Any]]:
    """`items` as the Library lists them, with the titles of their chats."""
    return [
        {
            "url": i["url"],
            "name": PurePosixPath(i["path"]).name,
            "at": i["created_at"],
            "chat": {"id": i["chat_id"], "title": i["chat_title"]} if i["chat_title"] is not None else None,
            "folder": "" if (up := str(PurePosixPath(i["path"]).parent)) == "." else up,
            "item": i["id"],
            "message": None,
            "extra": None,
            "partial": bool((i["made"] or {}).get("partial")),
            "tag": None,
            "number": 0,
            "made": i["made"],
            "about": i["about"] or i["summary"],
            "tags": i["tags"],
        }
        for i in sorted(items, key=lambda i: i["created_at"], reverse=True)
        if i["kind"] == "image"
        and i["url"]
        and (not words or _matches(words, i["path"], i["about"], i["summary"], i["tags"], _said(i["made"])))
    ]


def page(folder: Path, found: list[dict[str, Any]], limit: int) -> dict[str, Any]:
    """The first of them, with how large they are, so that nothing on the page moves when they arrive."""
    items = []
    for one in found[:limit]:
        there = media.find(folder, one["url"].removeprefix("/api/media/"))
        if size := _size(str(there[0])) if there else None:
            items.append({**one, "w": size[0], "h": size[1]})
    return {"items": items, "more": len(found) > limit, "all": len(found)}


def asked(params: Any) -> tuple[str, int]:
    """(the words to look for, how many)."""
    given = params.get("limit", "120")
    return params.get("q", "")[:200].strip(), min(max(int(given), 1), 5000) if given.isdecimal() else 120
