"""Agents that work while their chat goes on, and commands (background_commands.py). Their result reaches the chat in the first of these ways that comes:

- between two steps of a reply that is being written (`Agent._give`),
- with the next message of the user (`Api._compose`),
- in a turn that starts by itself, when the chat waits for the user (`BackgroundAgents.deliver`).

A result belongs to the branch that started the work, and is given once.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from typing import Any

from . import background_commands, store, users
from .db import unsaved

log = logging.getLogger("calharness")
SOON = 2.0  # Seconds. What ends within them goes to the chat together, and as often it is looked whether the chat is ready.

FROM_AGENT = (
    "The agent “{title}” (id {id}), which you started in the background, {ended} This is not a message of the user."
)
BY_ITSELF = (
    "The user did not write anything. This turn began by itself because an agent or a command that you started has ended. "
    "Go on with what the user wanted, or tell them what came of it."
)
CUT_OFF = "[This is not from the agent. It was cut off at its limit of tool steps, so its work may not be complete.]"


def answer(message: dict[str, Any]) -> str:
    """What was written after the last tool."""
    last = max((i for i, p in enumerate(message["parts"]) if p["type"] == "tool"), default=-1)
    return "\n\n".join(
        p["text"].strip() for p in message["parts"][last + 1 :] if p["type"] == "text" and p["text"].strip()
    )


def outcome(reply: dict[str, Any]) -> tuple[str, bool]:
    """What the chat is told about a reply of an agent that has ended, and whether it worked."""
    text = answer(reply)
    if reply["status"] == "done" and text:
        limited = (reply["usage"] or {}).get("finish_reason") == "max_steps"
        return f"{text}\n\n{CUT_OFF}" if limited else text, True
    why = {
        "stopped": "The user stopped the agent.",
        "interrupted": "CalHarness closed while the agent worked.",
        "error": f"The agent failed: {(reply['error'] or '').split(': ', 1)[-1]}",
    }.get(reply["status"], "The agent ended without a result.")
    return why + (f" This is what it had so far:\n\n{text}" if text else ""), False


def add(c: sqlite3.Connection, reply: dict[str, Any], chat_id: str, message_id: str, hops: int) -> None:
    c.execute(
        "INSERT INTO background_agents(reply_id, chat_id, message_id, hops) VALUES (?, ?, ?, ?)",
        (reply["id"], chat_id, message_id, hops),
    )


def _branch(c: sqlite3.Connection, leaf: str | None) -> set[str]:
    return {m["id"] for m in store.path_to(c, leaf)} if leaf else set()


def _ended(c: sqlite3.Connection, chat_id: str, leaf: str | None) -> list[sqlite3.Row]:
    """The agents that ended and that this branch does not know of yet."""
    rows = c.execute(
        """SELECT b.* FROM background_agents b JOIN messages m ON m.id = b.reply_id
           WHERE b.chat_id = ? AND NOT b.told AND m.status != 'streaming' ORDER BY b.rowid""",
        (chat_id,),
    ).fetchall()
    branch = _branch(c, leaf) if rows else set()
    return [r for r in rows if r["message_id"] in branch]


def take(c: sqlite3.Connection, chat_id: str, leaf: str | None) -> list[dict[str, Any]]:
    """The results that this branch does not have yet, as parts of a message. After this they count as given."""
    out = []
    for row in _ended(c, chat_id, leaf):
        reply = store.get_message(c, row["reply_id"])
        agent = store.get_chat(c, reply["chat_id"])
        text, worked = outcome(reply)
        about = FROM_AGENT.format(title=agent["title"], id=agent["id"][:8], ended="has ended.")
        out.append(
            {
                "type": "context",
                "title": f"{'Result of' if worked else 'No result from'} “{agent['title']}”",
                "text": f"{about}\n\n{text}",
                "agent": {"id": agent["id"], "title": agent["title"], "worked": worked},
            }
        )
        c.execute("UPDATE background_agents SET told = 1 WHERE reply_id = ?", (row["reply_id"],))
    return out + [background_commands.as_part(c, r) for r in _commands(c, chat_id, leaf)]


def _commands(c: sqlite3.Connection, chat_id: str, leaf: str | None) -> list[dict[str, Any]]:
    return background_commands.ended(c, chat_id, _branch(c, leaf))


class BackgroundAgents:
    def __init__(self, agent, outbox):
        self.agent, self.db, self.outbox = agent, agent.db, outbox
        self.watching: set[asyncio.Task[None]] = set()

    def watch(self, chat_id: str, working: asyncio.Task[None]) -> None:
        """Brings the result to the chat once this reply of an agent, or this command, has ended."""
        task = asyncio.create_task(self._watch(chat_id, working))
        self.watching.add(task)
        task.add_done_callback(self.watching.discard)

    async def _watch(self, chat_id: str, working: asyncio.Task[None]) -> None:
        await asyncio.wait([working])
        try:
            while True:
                await asyncio.sleep(SOON)
                with unsaved(await self.db.is_unsaved(chat_id)):  # It can have been saved in the meantime.
                    if await self.deliver(chat_id):
                        return
        except store.NotFound:
            pass  # The chat was deleted.
        except Exception:
            log.exception("Could not give a result to its chat")

    async def deliver(self, chat_id: str) -> bool:
        """Starts a turn with what has ended. False when the chat is busy, so that it is worth looking again."""
        async with self.agent.locks[chat_id]:

            def work(c):
                chat = store.get_chat(c, chat_id)
                leaf = chat["active_leaf_id"]
                commands = [r for r in _commands(c, chat_id, leaf) if background_commands.starts_a_turn(r)]
                ended = [*_ended(c, chat_id, leaf), *commands]
                if not ended:
                    return True, None
                if chat_id in self.agent.runs or (chat["goal"] or {}).get("state") == "on":
                    return False, None
                if chat["queue_paused"]:
                    return True, None
                if self.agent.queue_of(c, chat_id):
                    return False, None
                # After a reply that was stopped or failed, the user speaks first and the result goes along.
                if store.get_message(c, chat["active_leaf_id"])["status"] != "done":
                    return True, None
                note = {
                    "type": "context",
                    "text": BY_ITSELF,
                    "quiet": True,
                    "from": {
                        "chat": chat_id,
                        "title": chat["title"],
                        "kind": "result",
                        "hops": max(r["hops"] for r in ended),
                    },
                }
                who = users.current()
                return True, self.outbox.compose(c, chat_id, "", [note], who.id if who else users.FIRST)

            settled, reply = await self.db.run(work)
            if reply:
                self.agent.start(reply)
                await self.agent.publish_state(chat_id)
            return settled

    async def close(self) -> None:
        for task in (tasks := list(self.watching)):
            task.cancel()
        if tasks:
            await asyncio.wait(tasks)
