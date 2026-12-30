"""Queued messages. Each one goes into the reply that is being written, at its next step, or is sent when that reply is done, whether or not a page is open.

A reply that was stopped or that failed pauses the queue, so nothing is sent on top of a chat that went wrong.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
import sqlite3
import time
from collections.abc import Callable
from typing import Any

from . import store, tags, users
from .agent import Agent, Busy

log = logging.getLogger("calharness")
EDIT_SECONDS = 25  # The page says again and again that a message is being edited. A closed page stops doing so.

# (c, chat_id, text, files) -> the reply to start.
Compose = Callable[
    [sqlite3.Connection, str, str, list[dict[str, Any]], str], dict[str, Any]
]  # The last one is who wrote it.


def _row(row: sqlite3.Row) -> dict[str, Any]:
    return {**dict(row), "attachments": json.loads(row["attachments"])}


def listed(c: sqlite3.Connection, chat_id: str) -> list[dict[str, Any]]:
    return [
        _row(r)
        for r in c.execute(
            "SELECT id, text, attachments, created_at, user_id FROM queue WHERE chat_id = ? ORDER BY position",
            (chat_id,),
        )
    ]


def early(c: sqlite3.Connection, chat_id: str) -> list[dict[str, Any]]:
    """The first messages, as far as they can go into a reply that is being written. One with files, or that names something, needs a turn of its own,
    and none goes before it."""
    if store.settings_for(c, chat_id)["during_reply"] != "step" or store.get_chat(c, chat_id)["queue_paused"]:
        return []
    return list(
        itertools.takewhile(lambda r: not r["attachments"] and not tags.TAG.search(r["text"]), listed(c, chat_id))
    )


def shown(c: sqlite3.Connection, chat_id: str) -> list[dict[str, Any]]:
    """For the page. What the app itself added to a message is not a file, and says at most where it came from."""
    soon = {r["id"] for r in early(c, chat_id)}
    return [
        {
            **r,
            "attachments": [_seen(c, p) for p in r["attachments"] if p["type"] != "context"],
            "from": next((p["from"] for p in r["attachments"] if p.get("from")), None),
            "soon": r["id"] in soon,
        }
        for r in listed(c, chat_id)
    ]


def result(c: sqlite3.Connection, part: dict[str, Any]) -> dict[str, Any] | None:
    """What a plugin made or still makes, which a message goes with."""
    try:
        return next(
            (e for e in store.get_message(c, part["message"])["extras"] or [] if e["id"] == part["extra"]), None
        )
    except store.NotFound:
        return None


def _seen(c: sqlite3.Connection, part: dict[str, Any]) -> dict[str, Any]:
    if part["type"] != "made":
        return part
    found = result(c, part) or {"status": "error", "images": []}
    return {**part, "status": found["status"], "images": found["images"]}


def state_of(c: sqlite3.Connection, files: list[dict[str, Any]]) -> str:
    """`running` while something a message goes with is not finished, `lost` when it never will be. With what there is of it, the user first says so (`as_is`)."""
    found = [(p, result(c, p) or {"status": "error"}) for p in files if p["type"] == "made"]
    states = ["" if p.get("as_is") and e.get("partial") else e["status"] for p, e in found]
    return "running" if "running" in states else "lost" if "error" in states else ""


def _get(c: sqlite3.Connection, item: str) -> dict[str, Any]:
    row = c.execute("SELECT * FROM queue WHERE id = ?", (item,)).fetchone()
    if not row:
        raise store.NotFound("This message was already sent or removed")
    return _row(row)


def _order(c: sqlite3.Connection, ids: list[str]) -> None:
    c.executemany("UPDATE queue SET position = ? WHERE id = ?", list(enumerate(ids)))


def _pause(c: sqlite3.Connection, chat_id: str, why: str) -> None:
    c.execute("UPDATE chats SET queue_paused = ? WHERE id = ?", (why, chat_id))


def _remove(c: sqlite3.Connection, chat_id: str, item: str) -> None:
    c.execute("DELETE FROM queue WHERE id = ?", (item,))
    if not c.execute("SELECT 1 FROM queue WHERE chat_id = ?", (chat_id,)).fetchone():
        _pause(c, chat_id, "")  # The next queue starts fresh.


class Outbox:
    def __init__(self, agent: Agent, compose: Compose):
        self.agent, self.db, self.compose = agent, agent.db, compose
        self.who: Callable[[str | None], users.Who | None] = lambda id: users.current()  # Set by the app.
        self.editing: dict[str, float] = {}  # Until when, by message.
        self.jumping: set[str] = set()  # Chats whose reply is stopped for a message that is sent now.
        self._timers: dict[str, asyncio.Task] = {}

    async def add(self, chat_id: str, text: str, files: list[dict[str, Any]]) -> None:
        """The caller holds the chat's lock."""
        who = users.current()

        def work(c):
            store.get_chat(c, chat_id)
            last = c.execute("SELECT coalesce(max(position), -1) FROM queue WHERE chat_id = ?", (chat_id,)).fetchone()[
                0
            ]
            c.execute(
                "INSERT INTO queue(id, chat_id, position, text, attachments, created_at, user_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    store.new_id(),
                    chat_id,
                    last + 1,
                    text,
                    json.dumps(files, ensure_ascii=False),
                    store.now(),
                    who.id if who else None,
                ),
            )

        await self.db.run(work)
        await self.agent.publish_state(chat_id)

    async def change(
        self,
        item: str,
        text: str | None,
        files: list[dict[str, Any]] | None,
        before: str | None,
        move: bool,
        editing: bool | None,
    ) -> None:
        def work(c):
            row = _get(c, item)
            new_text, new_files = (
                row["text"] if text is None else text,
                row["attachments"]
                if files is None
                else [*(p for p in row["attachments"] if p["type"] == "context"), *files],
            )
            if not new_text.strip() and not new_files:
                raise store.Invalid("A queued message needs text or a file")
            c.execute(
                "UPDATE queue SET text = ?, attachments = ? WHERE id = ?",
                (new_text, json.dumps(new_files, ensure_ascii=False), item),
            )
            if move:
                ids = [r["id"] for r in listed(c, row["chat_id"]) if r["id"] != item]
                if before is not None and before not in ids:
                    raise store.NotFound("The queue has changed")
                ids.insert(ids.index(before) if before is not None else len(ids), item)
                _order(c, ids)
            return row["chat_id"]

        chat_id = await self.db.run(work)
        if editing is not None:
            if editing:
                self.editing[item] = time.monotonic() + EDIT_SECONDS
            else:
                self.editing.pop(item, None)
        if editing is not True or move or text is not None or files is not None:
            await self.agent.publish_state(chat_id)
        await self.go_on(chat_id)

    async def remove(self, item: str) -> None:
        def work(c):
            chat_id = _get(c, item)["chat_id"]
            _remove(c, chat_id, item)
            return chat_id

        chat_id = await self.db.run(work)
        self.editing.pop(item, None)
        await self.agent.publish_state(chat_id)
        await self.go_on(chat_id)

    async def pause(self, chat_id: str, paused: bool) -> None:
        def work(c):
            store.get_chat(c, chat_id)
            if (
                not paused
                and store.get_chat(c, chat_id)["queue_paused"] == "made"
                and (first := next(iter(listed(c, chat_id)), None))
            ):
                # The user knows that the picture is not finished, and goes on with what there is of it, or without it.
                left = [
                    {**p, "as_is": True} if p["type"] == "made" and (result(c, p) or {}).get("partial") else p
                    for p in first["attachments"]
                ]
                left = [p for p in left if state_of(c, [p]) != "lost"]
                if left or first["text"].strip():
                    c.execute(
                        "UPDATE queue SET attachments = ? WHERE id = ?",
                        (json.dumps(left, ensure_ascii=False), first["id"]),
                    )
                else:
                    _remove(c, chat_id, first["id"])  # It was only the picture.
            _pause(c, chat_id, "user" if paused and listed(c, chat_id) else "")

        await self.db.run(work)
        await self.agent.publish_state(chat_id)
        await self.go_on(chat_id)

    async def picture_again(self, chat_id: str) -> None:
        """What a message lost is being made again, so the queue goes back to waiting for it."""

        def work(c):
            if store.get_chat(c, chat_id)["queue_paused"] == "made":
                _pause(c, chat_id, "")

        await self.db.run(work)
        await self.agent.publish_state(chat_id)

    async def send_now(self, item: str) -> None:
        """This one next, also from a paused queue, which stays paused. A reply that is being written is stopped, and keeps what it has.
        Once this one is answered the others go on: the user stopped the reply to be heard, not to end the queue."""

        def ready(c):
            row = _get(c, item)
            if state_of(c, row["attachments"]) == "running":
                raise store.Invalid(
                    "The picture for this message is not finished. The message is sent as soon as it is."
                )
            return row["chat_id"]

        chat_id = await self.db.run(ready)
        if chat_id in self.agent.runs:
            self.jumping.add(chat_id)
            try:
                # When it ends by itself just now, the next one of the queue may have started.
                while chat_id in self.agent.runs:
                    await self.agent.stop(chat_id)
                    await asyncio.sleep(0)
                    await self.db.run(_get, item)  # Unless it was this one that started.
            finally:
                self.jumping.discard(chat_id)
        async with self.agent.locks[chat_id]:
            self.agent.ensure_idle(chat_id)
            await self._send(chat_id, item)

    def give(self, c: sqlite3.Connection, chat_id: str, user: str) -> list[dict[str, Any]]:
        """What this user wrote since the last step, as parts of the reply that is being written. It leaves the queue."""
        out = []
        for row in early(c, chat_id):
            if (row["user_id"] or users.FIRST) != user or self.editing.get(row["id"], 0) > time.monotonic():
                break
            _remove(c, chat_id, row["id"])
            out.append({"type": "context", "said": True, "given": True, "text": row["text"]})
        return out

    async def after_reply(self, chat_id: str, status: str) -> bool:
        """True when the next message is on its way."""
        if status != "done":
            if status == "stopped" and chat_id in self.jumping:
                return False
            if status in ("stopped", "error"):  # A closing server notes it itself when it starts again.

                def work(c):
                    if listed(c, chat_id) and not store.get_chat(c, chat_id)["queue_paused"]:
                        _pause(c, chat_id, status)

                await self.db.run(work)
            return False
        return await self.go_on(chat_id)

    async def go_on(self, chat_id: str) -> bool:
        """Sends the first message, if nothing speaks against it."""
        async with self.agent.locks[chat_id]:
            if chat_id in self.agent.runs:
                return False

            def work(c):
                paused = store.get_chat(c, chat_id)["queue_paused"]
                first = None if paused else next(iter(listed(c, chat_id)), None)
                state = state_of(c, first["attachments"]) if first else ""
                if state == "lost":
                    _pause(c, chat_id, "made")
                return None if state else first, state

            first, state = await self.db.run(work)
            if state == "lost":
                await self.agent.publish_state(chat_id)
            if not first:
                return False
            left = self.editing.get(first["id"], 0) - time.monotonic()
            if left > 0:
                self._later(chat_id, left)
                return False
            await self._send(chat_id, first["id"])
            return True

    async def _send(self, chat_id: str, item: str) -> None:
        def work(c):
            row = _get(c, item)
            _remove(c, chat_id, item)
            return self.compose(c, chat_id, row["text"], row["attachments"], row["user_id"] or users.FIRST), row[
                "user_id"
            ]

        reply, sender = await self.db.run(work)
        self.editing.pop(item, None)
        with users.acting(
            self.who(sender)
        ):  # The reply is for whoever wrote the message, not for whoever wrote the one before it.
            self.agent.start(reply)
        await self.agent.publish_state(chat_id)

    def _later(self, chat_id: str, seconds: float) -> None:
        async def wait():
            await asyncio.sleep(seconds + 0.1)
            self._timers.pop(chat_id, None)
            try:
                await self.go_on(chat_id)
            except (store.NotFound, Busy):
                pass
            except Exception:
                log.exception("Could not send a queued message")

        if chat_id not in self._timers:
            self._timers[chat_id] = asyncio.create_task(wait())

    async def close(self) -> None:
        for task in (timers := list(self._timers.values())):
            task.cancel()
        if timers:
            await asyncio.wait(timers)
