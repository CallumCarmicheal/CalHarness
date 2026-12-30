"""Jobs of a plugin that go one after another, in an order that the user can change."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field


@dataclass
class Place:
    id: str  # Of the result.
    who: str  # The user it is for. Nobody else can move or pause it.
    profile: str = ""  # See times.py.
    rounds: int = 1  # How often the same is done in it.
    began: float = 0  # When the work on it began. Later again while the program is still busy with something else.
    ready: asyncio.Event = field(default_factory=asyncio.Event)


class Lines:
    def __init__(self) -> None:
        self.at: dict[str, Place] = {}  # What is being made, by line.
        self.waiting: dict[str, list[Place]] = {}
        self.paused: set[str] = set()  # Users who hold back what waits.

    @asynccontextmanager
    async def turn(self, line: str, place: Place, stopping: asyncio.Event) -> AsyncIterator[bool]:
        """Waits until it is the turn of this one. False when it was stopped before."""
        self.waiting.setdefault(line, []).append(place)
        self._next(line)
        either = [asyncio.create_task(e.wait()) for e in (place.ready, stopping)]
        try:
            await asyncio.wait(either, return_when=asyncio.FIRST_COMPLETED)
            place.began = time.monotonic()
            yield not stopping.is_set()
        finally:
            for one in either:
                one.cancel()
            if self.at.get(line) is place:
                del self.at[line]
            elif place in self.waiting.get(line, []):
                self.waiting[line].remove(place)
            self._next(line)

    def _next(self, line: str) -> None:
        rows = self.waiting.get(line, [])
        if line not in self.at and (place := next((p for p in rows if p.who not in self.paused), None)):
            rows.remove(place)
            self.at[line] = place
            place.ready.set()
        if not rows:
            self.waiting.pop(line, None)

    def pause(self, who: str, on: bool) -> None:
        (self.paused.add if on else self.paused.discard)(who)
        for line in list(self.waiting):
            self._next(line)

    def move(self, who: str, id: str, before: str | None) -> bool:
        """In front of another one, to the front (""), or to the end (None). It only changes places with others of this user, so nobody else waits longer."""
        for rows in self.waiting.values():
            spots = [i for i, p in enumerate(rows) if p.who == who]
            mine = [rows[i] for i in spots]
            if place := next((p for p in mine if p.id == id), None):
                mine.remove(place)
                there = next((i for i, p in enumerate(mine) if p.id == before), 0)  # Its turn may have come meanwhile.
                mine.insert(len(mine) if before is None else there, place)
                for i, p in zip(spots, mine, strict=True):
                    rows[i] = p
                return True
        return False

    def order(self) -> list[str]:
        """All that is being made or waits, as it comes. Kept in the database, so that it is the same after a restart."""
        return [p.id for line in {**self.at, **self.waiting} for p in self._row(line)]

    def _row(self, line: str) -> list[Place]:
        return [*([self.at[line]] if line in self.at else []), *self.waiting.get(line, [])]

    def before(self, id: str) -> int | None:
        """How many come before one that waits. None when it does not wait."""
        for line, rows in self.waiting.items():
            for n, p in enumerate(rows):
                if p.id == id:
                    return n + (line in self.at)
        return None
