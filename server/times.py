"""How long pictures take, learned from the last ones with the same settings."""

from __future__ import annotations

import sqlite3
from statistics import fmean, median
from typing import Any

from .store import now

KEEP, IN_ALL = 20, 2000  # Of each profile, and of a plugin.
GUESS = 50  # So many of the last ones, of any kind, for a kind that was never made.


def note(c: sqlite3.Connection, plugin: str, profile: str, seconds: float) -> None:
    c.execute(
        "INSERT INTO made_times(plugin, profile, seconds, at) VALUES (?, ?, ?, ?)", (plugin, profile, seconds, now())
    )
    for where, given, keep in (("profile = ?", (profile,), KEEP), ("1", (), IN_ALL)):
        c.execute(
            f"DELETE FROM made_times WHERE plugin = ? AND {where} AND id NOT IN (SELECT id FROM made_times WHERE plugin = ? AND {where} ORDER BY id DESC LIMIT ?)",
            (plugin, *given, plugin, *given, keep),
        )


def summary(seconds: list[float]) -> dict[str, Any] | None:
    """Average, shortest and longest, without what is far from the middle, such as one that had to load the model first."""
    if not seconds:
        return None
    middle = median(seconds)
    spread = 1.4826 * median(
        abs(s - middle) for s in seconds
    )  # Like a standard deviation, but odd ones do not widen it.
    room = max(3 * spread, 0.15 * middle)
    kept = [s for s in seconds if abs(s - middle) <= room]
    return {"avg": fmean(kept), "min": min(kept), "max": max(kept), "of": len(kept)}


def usual(c: sqlite3.Connection, plugin: str, profile: str) -> dict[str, Any] | None:
    """`rough`: nothing like it was made yet, so this is from all other kinds."""

    def last(where: str, given: tuple, limit: int) -> list[float]:
        return [
            r["seconds"]
            for r in c.execute(
                f"SELECT seconds FROM made_times WHERE plugin = ? AND {where} ORDER BY id DESC LIMIT ?",
                (plugin, *given, limit),
            )
        ]

    if same := summary(last("profile = ?", (profile,), KEEP)):
        return same
    other = summary(last("1", (), GUESS))
    return other and {**other, "rough": True}
