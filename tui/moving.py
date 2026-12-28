"""Pictures that move: GIF, and WEBP, PNG and AVIF with more than one frame. A frame becomes text for the terminal the first time it is seen and is kept, so that going round again costs next to nothing.
Lines of the screen that are the same in the next frame are the same object, so that only the others are sent.
"""

from __future__ import annotations

import asyncio
import io
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageOps
from textual.strip import Strip

from . import sixel

LARGEST = 8_000_000  # Dots of a frame. Larger ones stand still.
FASTEST = 1 / 20  # Seconds between two frames. More would only be work.
KEEP_ONE, KEEP_ALL = 48_000_000, 96_000_000  # Bytes of what is kept, of one and of all.


def moves(data: bytes) -> bool:
    try:
        with Image.open(io.BytesIO(data)) as picture:
            return bool(getattr(picture, "is_animated", False)) and picture.width * picture.height <= LARGEST
    except Exception:  # noqa: BLE001 - Whatever is wrong with it, it stands still.
        return False


@dataclass
class Shot:
    """One frame."""

    plain: list[Strip]
    fine: list[Strip]
    lasts: float
    send: str = ""  # Kitty shows it wherever its marks are, once it was sent.


class Film:
    """One moving picture in one size."""

    def __init__(self, data: bytes, look: Any, way: str, ground: str, cell: tuple[int, int], wider: float, id: int = 0):
        self.data, self.look, self.way, self.ground, self.cell, self.wider, self.id = (
            data,
            look,
            way,
            ground,
            cell,
            wider,
            id,
        )
        self.picture: Image.Image | None = None
        self.count, self.rounds = 0, 0  # `rounds`: how many times it is shown, 0 for ever.
        self.shots: dict[int, Shot] = {}
        self.bytes, self.keeps = 0, True
        self.before: tuple[list[bytes], Shot] | None = None
        self.lock = threading.Lock()

    def _open(self) -> Image.Image:
        if self.picture is None:
            self.picture = picture = Image.open(io.BytesIO(self.data))
            self.count = getattr(picture, "n_frames", 1)
            loop = picture.info.get("loop")
            self.rounds = (
                1
                if loop is None and picture.format == "GIF"
                else loop + 1
                if loop and picture.format == "GIF"
                else loop or 0
            )
        return self.picture

    def _make(self, n: int) -> Shot | None:
        from .pictures import _MARKS, blocks, for_kitty, framed, kitty_piece, sixel_piece

        with self.lock:
            if found := self.shots.get(n):
                return found
            try:
                picture = self._open()
                picture.seek(n)
                lasts = picture.info.get("duration") or 0
                frame = ImageOps.exif_transpose(picture)
                frame = frame.convert("RGBA" if "A" in frame.getbands() or "transparency" in frame.info else "RGB")
                seen = framed(frame, self.look, self.cell, self.ground, self.wider)
            except Exception:  # noqa: BLE001 - A broken file ends where it is broken.
                self.count = min(self.count, n)
                return None
            cols, rows, high = self.look.cols, self.look.rows, self.cell[1]
            below = blocks(seen, cols, rows)
            # Browsers take the shortest times for a mistake too.
            shot = Shot([], [], max(FASTEST, (lasts if lasts > 10 else 100) / 1000))
            raws, marks = [], self.way == "kitty" and cols <= len(_MARKS) and rows <= len(_MARKS)
            for y in range(rows):
                part = seen.crop((0, y * high, seen.width, (y + 1) * high))
                raws.append(raw := part.tobytes())
                if self.before and self.before[0][y] == raw:
                    shot.plain.append(self.before[1].plain[y])
                    shot.fine.append(self.before[1].fine[y])
                    continue
                shot.plain.append(below[y])
                if self.way == "sixel":
                    said = sixel.line(part, quick=True)
                    self.bytes += len(said)
                    shot.fine.append(sixel_piece(said, below[y], self.ground))
                else:
                    shot.fine.append(kitty_piece(self.id, y, below[y]) if marks else below[y])
                self.bytes += cols * 60  # About what the blocks take.
            if marks:
                shot.send = for_kitty(seen, self.id, cols, rows)
                self.bytes += len(shot.send)
            self.before = raws, shot
            if self.bytes > KEEP_ONE:  # Too much to keep, so each frame is made whenever it comes.
                self.keeps = False
                self.shots.clear()
                self.bytes = 0
            if self.keeps:
                self.shots[n] = shot
            return shot

    async def shot(self, n: int) -> Shot | None:
        return self.shots.get(n) or await asyncio.to_thread(self._make, n)


class Films:
    """Those that were played last."""

    def __init__(self, store: Any):
        self.store = store
        self.all: OrderedDict[tuple[Any, ...], Film] = OrderedDict()
        self.moving: dict[str, bool] = {}
        self.chosen: dict[str, bool] = {}  # Those that the user started or stopped.

    def plays(self, url: str) -> bool:
        return self.moving.get(url, False) and self.chosen.get(url, bool(self.store.app.options["moving"]))

    def turn(self, url: str) -> None:
        self.chosen[url] = not self.plays(url)

    async def of(self, url: str, look: Any) -> Film:
        key = self.store.key(url, look)
        if key not in self.all:
            data = await self.store.file(url)
            if key not in self.all:
                way, ground, cell, wider = key[2:]
                id = 0
                if way == "kitty":
                    self.store.next = id = (self.store.next + 1) % (1 << 24) or 1
                self.all[key] = Film(data, look, way, ground, cell, wider, id)
        self.all.move_to_end(key)
        while len(self.all) > 1 and (len(self.all) > 24 or sum(f.bytes for f in self.all.values()) > KEEP_ALL):
            self._drop(self.all.popitem(last=False)[1])
        return self.all[key]

    def _drop(self, film: Film) -> None:
        if film.id:
            self.store._write(f"\x1b_Ga=d,d=I,i={film.id},q=2\x1b\\")

    def forget(self) -> None:
        for film in self.all.values():
            self._drop(film)
        for kept in (self.all, self.moving, self.chosen):
            kept.clear()
