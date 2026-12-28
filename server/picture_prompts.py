"""Looks through every picture that comes into the Library for how it was made, see picture_info.py. In the background, so no upload waits for it.

What is found stands in `library_items.made`, where it also is for pictures that were made here. So the page, the search and the model have it without more."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from . import media, picture_info
from .db import Database
from .library import Conn

log = logging.getLogger("calharness")

AT_ONCE = 20


def as_made(found: dict[str, Any]) -> dict[str, Any]:
    """In the form in which the Library keeps how a picture was made."""
    data = {**({"Negative prompt": found["negative"][:20_000]} if found["negative"] else {}), **found["settings"]}
    return {
        "title": found["program"],
        "read": True,
        **({"graph": True} if found.get("graph") else {}),
        "prompt": found["prompt"][:20_000],
        "data": data,
    }


def _new(c: Conn) -> list[str]:
    return [
        r["media"]
        for r in c.execute(
            """SELECT DISTINCT v.media FROM library_items i JOIN library_versions v ON v.item_id = i.id
        WHERE i.made IS NULL AND v.media IS NOT NULL AND v.media NOT IN (SELECT media FROM picture_info) ORDER BY i.created_at DESC LIMIT ?""",
            (AT_ONCE,),
        )
    ]


def _known(c: Conn) -> None:
    """The same picture once more, for which nothing has to be read."""
    for row in c.execute("""SELECT i.id, p.found FROM library_items i JOIN library_versions v ON v.item_id = i.id JOIN picture_info p ON p.media = v.media
        WHERE i.made IS NULL AND p.found IS NOT NULL""").fetchall():
        c.execute("UPDATE library_items SET made = ? WHERE id = ?", (row["found"], row["id"]))


class PicturePrompts:
    def __init__(self, db: Database, media_dir: Path):
        self.db, self.media_dir = db, media_dir
        self.tick = 5.0
        self.loop: asyncio.Task | None = None

    def start(self) -> None:
        self.loop = asyncio.create_task(self._loop())

    async def close(self) -> None:
        if self.loop:
            self.loop.cancel()
            await asyncio.wait([self.loop])

    async def _loop(self) -> None:
        while True:
            try:
                while await self.look():
                    await asyncio.sleep(0)
            except Exception:
                log.exception("Could not look through the pictures of the Library")
            await asyncio.sleep(self.tick)

    async def look(self) -> int:
        """Reads those that are new, some at a time. How many there were."""
        names = await self.db.run(_new)
        for name in names:
            there = media.find(self.media_dir, name)
            found = await asyncio.to_thread(picture_info.read, there[0]) if there else None
            text = json.dumps(as_made(found), ensure_ascii=False) if found else None
            await self.db.run(
                lambda c, name=name, text=text: (
                    c.execute("INSERT OR REPLACE INTO picture_info(media, found) VALUES (?, ?)", (name, text)) and None
                )
            )
        await self.db.run(_known)
        return len(names)
