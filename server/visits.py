"""Who opened a shared link, for its owner.

A request only notes it in memory; a moment later it is written. Whether two requests are the same visitor is decided with a hash of their address and browser
under a key that ends with this run of CalHarness. Neither of them is kept."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re
import secrets
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from starlette.requests import Request

from . import store, users
from .db import unsaved

log = logging.getLogger(__name__)
KINDS = ("open", "wrong", "download", "over", "preview")
SAME = 30 * 60_000  # Whoever comes back within this is still there.
KEPT = 30 * 86_400_000  # Then only the sums are left.
MOST = 300  # Entries of one link.
WAITING = 5000  # What is held in memory at most, so that nobody can fill it.
SOON = 1.0
DAYS = 30
CARDS = re.compile(
    r"(?<!cu)bot\b|crawler|spider|facebookexternalhit|whatsapp|preview", re.IGNORECASE
)  # Programs that draw a card for a link in a chat. CUBOT makes phones.


@dataclass
class Visit:
    token: str
    kind: str
    at: int
    last_at: int
    count: int
    user_id: str | None
    browser: str
    outside: bool
    id: int | None = None


class Visits:
    def __init__(self, db, people: users.Users):
        self.db, self.users = db, people
        self.key = secrets.token_bytes(32)
        self.recent: dict[tuple[str, str, bytes], Visit] = {}
        self.changed: dict[int, Visit] = {}
        self.sums: Counter[tuple[str, str, str]] = Counter()
        self.lock = asyncio.Lock()
        self.task: asyncio.Task | None = None

    def is_card(self, request: Request) -> bool:
        return bool(CARDS.search(request.headers.get("user-agent", "")))

    def note(self, request: Request, token: str, owner: str | None, kind: str) -> None:
        who = users.current()
        if who and (who.id == owner or who.looking):
            return
        if kind == "open" and self.is_card(request):
            kind = "preview"
        outside = bool(getattr(request.app.state, "outside", False))
        agent, headers = request.headers.get("user-agent", ""), request.headers
        # What a proxy says only tells visitors apart. A false one gives no more than another visitor.
        address = (
            headers.get("cf-connecting-ip")
            or headers.get("x-forwarded-for")
            or (request.client.host if request.client else "")
        )
        visitor = hmac.digest(
            self.key, f"{who.id if who else ''}\n{address}\n{agent}".encode("utf-8", "replace"), hashlib.sha256
        )
        now, key = store.now(), (token, kind, visitor)
        visit = self.recent.get(key)
        if visit and now - visit.last_at < SAME:
            visit.last_at = now
            again = kind not in ("open", "preview")  # Loading the page again is still the same visit.
            visit.count += again
        else:
            if len(self.recent) >= WAITING:
                return
            visit = self.recent[key] = Visit(
                token, kind, now, now, 1, who.id if who else None, users.browser_of(agent), outside
            )
            again = True
        if again:
            self.sums[(token, datetime.now().strftime("%Y-%m-%d"), kind)] += 1
        self.changed[id(visit)] = visit
        if not self.task or self.task.done():
            self.task = asyncio.create_task(self._later())

    async def _later(self) -> None:
        await asyncio.sleep(SOON)
        try:
            await self.write()
        except sqlite3.Error:
            log.exception("Visits of shared links could not be written")

    async def write(self) -> None:
        async with self.lock:
            now = store.now()
            changed, sums, self.changed, self.sums = list(self.changed.values()), self.sums, {}, Counter()
            self.recent = {k: v for k, v in self.recent.items() if now - v.last_at < SAME}
            if changed:
                with unsaved(False):
                    await self.db.run(self._write, changed, sums, now)

    @staticmethod
    def _write(c: sqlite3.Connection, changed: list[Visit], sums: Counter, now: int) -> None:
        there = {
            t for t in {v.token for v in changed} if c.execute("SELECT 1 FROM links WHERE token = ?", (t,)).fetchone()
        }
        for v in changed:
            if v.token not in there:
                continue
            if v.id is None:
                v.id = c.execute(
                    "INSERT INTO link_visits(token, kind, at, last_at, count, user_id, browser, outside) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (v.token, v.kind, v.at, v.last_at, v.count, v.user_id, v.browser, v.outside),
                ).lastrowid
            else:
                c.execute("UPDATE link_visits SET last_at = ?, count = ? WHERE id = ?", (v.last_at, v.count, v.id))
        for (token, day, kind), count in sums.items():
            if token in there:
                c.execute(
                    "INSERT INTO link_days VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE SET count = count + excluded.count",
                    (token, day, kind, count),
                )
        for token in there:
            c.execute(
                "DELETE FROM link_visits WHERE token = ?1 AND id NOT IN (SELECT id FROM link_visits WHERE token = ?1 ORDER BY id DESC LIMIT ?2)",
                (token, MOST),
            )
        forget(c, now)

    async def close(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        await self.write()

    # --- for the owner ---

    def _called(self, id: str | None) -> str | None:
        return self.users.rows.get(id, {}).get("name") or "Someone who is gone" if id else None

    def of(self, c: sqlite3.Connection, token: str) -> dict[str, Any]:
        """The sums, the last 30 days, and each visit of them."""
        sums = dict.fromkeys(KINDS, 0) | {
            r["kind"]: r["n"]
            for r in c.execute("SELECT kind, sum(count) AS n FROM link_days WHERE token = ? GROUP BY kind", (token,))
        }
        opened, today = (
            {
                r["day"]: r["count"]
                for r in c.execute("SELECT day, count FROM link_days WHERE token = ? AND kind = 'open'", (token,))
            },
            datetime.now().date(),
        )
        days = [
            {"day": (day := (today - timedelta(days=n)).isoformat()), "count": opened.get(day, 0)}
            for n in reversed(range(DAYS))
        ]
        rows = c.execute(
            "SELECT * FROM link_visits WHERE token = ? AND last_at > ? ORDER BY last_at DESC, id DESC",
            (token, store.now() - KEPT),
        )
        return {
            "sums": sums,
            "days": days,
            "visits": [
                {
                    **{k: r[k] for k in ("id", "kind", "at", "last_at", "count", "browser")},
                    "outside": bool(r["outside"]),
                    "user": self._called(r["user_id"]),
                }
                for r in rows
            ],
        }

    def news(self, c: sqlite3.Connection, who: users.Who) -> list[dict[str, Any]]:
        """Links that were opened since their owner looked, the newest first."""
        rows = c.execute(
            "SELECT l.token, l.kind, l.target, coalesce(ch.title, i.path) AS name, coalesce(ch.workspace_id, i.workspace_id) AS place, count(*) AS count, max(v.id) AS newest, max(v.at) AS at"
            " FROM links l JOIN link_visits v ON v.token = l.token AND v.kind = 'open' AND v.at > l.seen_at"
            " LEFT JOIN chats ch ON l.kind = 'chat' AND ch.id = l.target LEFT JOIN library_items i ON l.kind = 'file' AND i.id = l.target"
            " WHERE l.user_id = ? AND l.tell GROUP BY l.token ORDER BY at DESC",
            (who.id,),
        ).fetchall()
        if not rows:
            return []
        access, out = users.Access(c, who), []
        for r in rows:
            last = c.execute(
                "SELECT user_id, browser, outside FROM link_visits WHERE id = ?", (r["newest"],)
            ).fetchone()
            locked = access.locked(r["place"])
            out.append(
                {
                    **{k: r[k] for k in ("token", "kind", "target", "count", "newest", "at")},
                    "name": f"Something in “{access.workspaces[r['place']]['name']}”, which is locked"
                    if locked
                    else r["name"],
                    "locked": locked,
                    "user": self._called(last["user_id"]),
                    "browser": last["browser"],
                    "outside": bool(last["outside"]),
                }
            )
        return out


def forget(c: sqlite3.Connection, now: int) -> None:
    c.execute("DELETE FROM link_visits WHERE last_at < ?", (now - KEPT,))
