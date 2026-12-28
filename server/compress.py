"""Pictures as JPG instead of PNG, often a fifth of the size or less (NOTES.md has numbers).

The address of a picture never changes: `/api/media/<hash>.png` stands in messages, versions, links and texts. Only the file behind it does, from `<hash>.png` to
`<hash>.png.jpg`, and `media.find` says which is there. What generators wrote into the PNG goes along: the prompt as other programs read it from a JPG (EXIF
UserComment), and every text of the PNG in a comment for ourselves, see `picture_info.read`. If that does not read the same afterwards, the PNG stays.

By itself this is only done when the user switched it on, for what plugins made, and some time after it was made. Blocking parts run in a thread."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import Image

from . import media, picture_info, store, users
from .db import Database, unsaved

log = logging.getLogger("calharness")
WORTH = 0.75  # A JPG that is not smaller than this share of the PNG is not worth it. So are drawings and screenshots.
SMALL = 60_000  # Bytes. Below that nothing is won.
ROOM = 65_000  # The most that a JPG can hold in one place.
LET_GO = 10.0  # Seconds until the PNG goes, for a page that is just loading it.


class Kept(Exception):
    """The PNG stays. The text says why."""


def _opaque(image: Image.Image) -> Image.Image:
    if getattr(image, "is_animated", False):
        raise Kept("It is moving.")
    if image.mode == "RGBA" and image.getchannel("A").getextrema()[0] >= 254:  # Some hide a text in the last bit of it.
        return image.convert("RGB")
    if image.has_transparency_data:
        raise Kept("It has transparent parts, which a JPG cannot have.")
    if image.mode not in ("RGB", "L", "P"):
        raise Kept("It has more colours than a JPG can hold.")
    return image.convert("L" if image.mode == "L" else "RGB")


def as_jpg(path: Path, quality: int) -> bytes:
    """The same picture as a JPG, with all that was written into it."""
    before = path.stat().st_size
    if before < SMALL:
        raise Kept("It is small already.")
    said = picture_info.read(path)
    try:
        with Image.open(path) as image:
            image.load()
            plain = _opaque(image)
            texts = {k: str(v) for k, v in image.info.items() if isinstance(v, str)}
            if said and not texts and (secret := picture_info.hidden(image)):
                texts = picture_info.as_texts(secret)
            exif, icc = image.getexif(), image.info.get("icc_profile")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise Kept("It could not be read.") from error
    if parameters := texts.get("parameters"):
        exif.get_ifd(0x8769)[0x9286] = b"UNICODE\0" + parameters.encode("utf-16-be")
    comment = picture_info.packed(texts) if texts else b""
    if len(comment) > ROOM or len(exif.tobytes()) > ROOM:
        raise Kept("How it was made is too long for a JPG.")
    out = io.BytesIO()
    plain.save(
        out,
        "JPEG",
        quality=quality,
        subsampling=0,
        optimize=True,
        exif=exif,
        **({"icc_profile": icc} if icc else {}),
        **({"comment": comment} if comment else {}),
    )
    if out.tell() > before * WORTH:
        raise Kept("As a JPG it would not be much smaller.")
    if picture_info.read_bytes(out.getvalue()) != said:
        raise Kept("How it was made would not be the same afterwards.")
    return out.getvalue()


def replace(folder: Path, name: str, quality: int) -> tuple[int, int]:
    """Puts the JPG beside the PNG, which is not used from then on. (size before, size now)"""
    path = folder / name
    if not media.NAME.fullmatch(name) or not media.find(folder, name):
        raise Kept("The file of this picture is missing.")
    if media.is_smaller(media.find(folder, name)[0]):
        raise Kept("It is compressed already.")
    if path.suffix != ".png":
        raise Kept("Only a PNG is worth compressing.")
    data, looked = as_jpg(path, quality), path.stat()
    half = folder / f"{name}.half"
    half.write_bytes(data)
    os.utime(half, (looked.st_atime, looked.st_mtime))  # As old as it was, for what tidies up.
    with media.LOCK:
        if not path.is_file():  # Deleted meanwhile.
            half.unlink(missing_ok=True)
            raise Kept("The file of this picture is missing.")
        os.replace(half, media.smaller(path))
    return looked.st_size, len(data)


class Compressor:
    def __init__(self, db: Database, folder: Path, quiet: Callable[[], float], busy: Callable[[], bool]):
        self.db, self.folder, self.quiet, self.busy = (
            db,
            folder,
            quiet,
            busy,
        )  # `quiet`: seconds since somebody did something.
        self.tick, self.hour, self.calm = 30.0, 3600.0, 120.0  # Tests are in more of a hurry.
        self.loop: asyncio.Task | None = None
        self.going: dict[str, asyncio.TimerHandle] = {}
        self.one = asyncio.Lock()
        self.all: asyncio.Task | None = None  # Every one there is, because an administrator said so.
        self.saved = self.done = 0

    def start(self) -> None:
        self.loop = asyncio.create_task(self._loop())

    async def close(self) -> None:
        for task in (self.loop, self.all):
            if task and not task.done():
                task.cancel()
                await asyncio.wait([task])
        for timer in self.going.values():
            timer.cancel()
        await asyncio.to_thread(media.settle, self.folder)

    def _let_go(self, name: str) -> None:
        self.going.pop(name, None)
        media.drop_png(self.folder, name)

    async def compress(self, name: str) -> tuple[int, int]:
        async with self.one:
            settings = await self.db.run(store.get_settings)
            before, after = await asyncio.to_thread(replace, self.folder, name, settings["compress_quality"])
            await self.db.run(
                lambda c: c.execute("UPDATE library_versions SET size = ? WHERE media = ?", (after, name)) and None
            )
        self.going[name] = asyncio.get_running_loop().call_later(LET_GO, self._let_go, name)
        return before, after

    async def state(self) -> dict[str, Any]:
        """What there still is to do, and what the last press of "Compress them now" brought."""
        names, kept = await self.db.run(_made), set(await self.db.run(store.get_value, "pictures_kept", []))
        found = await asyncio.to_thread(
            lambda: [f for n in names if n not in kept and (f := about(self.folder, n)) and not f["compressed"]]
        )
        return {
            "count": len(found),
            "size": sum(f["size"] for f in found),
            "running": bool(self.all and not self.all.done()),
            "done": self.done,
            "saved": self.saved,
        }

    def start_all(self) -> None:
        if not self.all or self.all.done():
            self.saved = self.done = 0
            self.all = asyncio.create_task(self._all())

    def stop_all(self) -> None:
        if self.all:
            self.all.cancel()

    async def _all(self) -> None:
        kept = set(await self.db.run(store.get_value, "pictures_kept", []))
        for name in await self.db.run(_made):
            if name not in kept and not media.smaller(self.folder / name).exists():
                await self._try(name, kept)

    async def _try(self, name: str, kept: set[str]) -> bool:
        try:
            before, after = await self.compress(name)
        except Kept as why:
            log.info("A picture stays as it is: %s", why)
            kept.add(name)
            await self.db.run(store.put_value, "pictures_kept", sorted(kept))
            return False
        except OSError as error:  # Such as a full disk. It is tried again another time.
            log.warning("A picture could not be compressed: %s", error)
            return False
        self.done, self.saved = self.done + 1, self.saved + before - after
        return True

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self.tick)
            try:
                await self.look()
            except Exception:
                log.exception("Could not compress the pictures")

    async def look(self) -> int:
        """Those whose time has come, while nobody is here. How many were done."""
        settings = await self.db.run(store.get_settings)
        if not settings["compress_pictures"]:
            return 0
        kept, done = set(await self.db.run(store.get_value, "pictures_kept", [])), 0
        for name in await self.db.run(_made):
            path = self.folder / name
            if name in kept or media.smaller(path).exists():
                continue
            try:
                young = path.stat().st_mtime > time.time() - settings["compress_after"] * self.hour
            except OSError:
                continue
            if young:
                continue
            if self.busy() or self.quiet() < self.calm:
                break
            done += await self._try(name, kept)
        return done


def _made(c) -> list[str]:
    """Pictures that a plugin made. What the user brought is only compressed when they say so."""
    return [
        r["media"]
        for r in c.execute("""SELECT DISTINCT v.media FROM library_versions v JOIN library_items i ON i.id = v.item_id
        WHERE v.media LIKE '%.png' AND json_extract(i.made, '$.plugin') IS NOT NULL ORDER BY v.seq""")
    ]


async def is_theirs(db: Database, name: str) -> bool:
    """Whether everything this picture is in belongs to the user at hand. The file is the same one for all."""
    who = users.current()

    def look(c, everywhere: bool) -> list[bool]:
        access = users.Access(c, who)
        places = (
            [
                r["workspace_id"]
                for r in c.execute(
                    "SELECT DISTINCT i.workspace_id FROM library_versions v JOIN library_items i ON i.id = v.item_id WHERE v.media = ?",
                    (name,),
                )
            ]
            if everywhere
            else []
        )
        chats = [
            store.get_chat(c, r["chat_id"])
            for r in c.execute(
                "SELECT DISTINCT chat_id FROM messages WHERE instr(parts, ?1) OR instr(coalesce(extras, ''), ?1) UNION SELECT chat_id FROM queue WHERE instr(attachments, ?1)",
                (name,),
            )
        ]
        return [
            *(access.workspace(p) == users.OWN and not access.locked(p) for p in places),
            *(access.chat(chat) == users.OWN and not access.locked(chat["workspace_id"]) for chat in chats),
        ]

    with unsaved(False):
        found = await db.run(look, True)
    with unsaved():
        found += await db.run(look, False)
    return bool(found) and all(found)


def about(folder: Path, name: str) -> dict[str, Any] | None:
    if not (found := media.find(folder, name)):
        return None
    return {"size": found[0].stat().st_size, "compressed": media.is_smaller(found[0])}
