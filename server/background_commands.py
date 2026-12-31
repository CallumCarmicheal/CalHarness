"""Commands that go on while the chat does: a server, a watcher, a long build.

A command belongs to the chat that started it. It ends by itself, when somebody stops it, when its chat is deleted, or with CalHarness.
What it wrote then reaches the chat as the result of an agent in the background does, see background_agents.py. The user or the model can look at it before that.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import uuid
from dataclasses import dataclass, field
from typing import Any

from . import files, store
from .asking import Call
from .db import Database, unsaved
from .tools import ToolError, ToolResult

log = logging.getLogger("calharness")
AT_ONCE = 8  # For each chat.
FIRST = (
    2.0  # Seconds the call waits. What fails at once is told at once, and a server has often said where it is by then.
)
WAIT_MOST = 120
SHOWN = 6000  # Characters of the output that the chat gets by itself.
TURNS = 10  # So often in a row a command may start a turn. After that its result waits for the user.

ENDS = {
    "stopped": "It was stopped.",
    "interrupted": "It was cut off, because CalHarness closed.",
    "late": "It was stopped, because its time was up.",
}


def title(command: str) -> str:
    line = next((x.strip() for x in command.splitlines() if x.strip()), "")
    return line if len(line) <= 60 else line[:59] + "…"


def tail(text: str, limit: int) -> str:
    left = len(text) - limit
    return f"[{left:,} characters before this are left out]\n{text[left:]}" if left > 0 else text or "(no output)"


def how(row: dict[str, Any]) -> str:
    if row["state"] == "running":
        return f"It has been running for {_took(row)}."
    end = ENDS.get(row["state"]) or f"Exit code {row['code']}."
    return f"{end} It ran for {_took(row)}."


def _took(row: dict[str, Any]) -> str:
    seconds = ((row["ended_at"] or store.now()) - row["started_at"]) / 1000
    return f"{seconds:.1f} s" if seconds < 60 else f"{seconds / 60:.0f} min"


def worked(row: dict[str, Any]) -> bool:
    return row["state"] == "ended" and row["code"] == 0


def ended(c: sqlite3.Connection, chat_id: str, branch: set[str]) -> list[dict[str, Any]]:
    """Those that ended and that this branch does not know of yet."""
    rows = c.execute(
        "SELECT * FROM commands WHERE chat_id = ? AND NOT told AND state != 'running' ORDER BY rowid", (chat_id,)
    )
    return [dict(r) for r in rows if r["message_id"] in branch]


def starts_a_turn(row: dict[str, Any]) -> bool:
    """Not one that the user stopped: they know, and the model hears of it with their next message."""
    return row["state"] in ("ended", "late") and row["hops"] <= TURNS


def as_part(c: sqlite3.Connection, row: dict[str, Any]) -> dict[str, Any]:
    """The result as part of a message. After this it counts as given."""
    c.execute("UPDATE commands SET told = 1 WHERE id = ?", (row["id"],))
    name = title(row["command"])
    said = {"stopped": "was stopped", "interrupted": "was cut off", "late": "was stopped at its limit"}
    end = said.get(row["state"]) or ("has ended" if worked(row) else f"failed with exit code {row['code']}")
    return {
        "type": "context",
        "title": f"“{name}” {end}",
        "text": f"The command “{name}” (id {row['id'][:8]}), which you started in the background, does not run any more. {how(row)} "
        f"This is not a message of the user. Its output:\n\n{tail(row['output'], SHOWN)}",
        "command": {"id": row["id"], "title": name, "end": end, "worked": worked(row)},
    }


def mark_interrupted(c: sqlite3.Connection) -> None:
    """At the start: what a CalHarness that did not close properly left behind."""
    c.execute("UPDATE commands SET state = 'interrupted', ended_at = started_at WHERE state = 'running'")


@dataclass
class Job:
    row: dict[str, Any]
    process: files.Running
    task: asyncio.Task[None] = field(init=False)
    why: str = "stopped"  # What it says when it is cancelled.


class BackgroundCommands:
    def __init__(self, agent, watch):
        self.agent, self.watch, self.jobs = agent, watch, {}
        self.db: Database = agent.db

    # --- the tools --------------------------------------------------------

    async def start(self, call: Call, place: files.Place, text: str, seconds: int | None) -> ToolResult:
        if len(self.of(call.chat_id)) >= AT_ONCE:
            raise ToolError(f"{AT_ONCE} commands run in the background of this chat already. Stop one first.")
        process = await files.start_command(place, text)
        row = {
            "id": uuid.uuid4().hex,
            "chat_id": call.chat_id,
            "message_id": call.message_id,
            "command": text,
            "folder": place.shown,
            "state": "running",
            "code": None,
            "started_at": store.now(),
            "ended_at": None,
        }
        job = self.jobs[row["id"]] = Job(row, process)

        def add(c):
            chat = store.get_chat(c, call.chat_id)
            row["hops"] = store.origin(c, call.message_id).get("hops", 0) + 1
            names = ("id", "chat_id", "message_id", "command", "folder", "hops", "started_at")
            c.execute(
                f"INSERT INTO commands({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
                [row[n] for n in names],
            )
            return chat["parent_id"]

        try:
            of_agent = await self.db.run(add)
        except BaseException:
            self.jobs.pop(row["id"], None)
            await process.stop()
            raise
        job.task = asyncio.create_task(self._work(job, seconds))
        await self.agent.publish_state(call.chat_id)
        await asyncio.wait({job.task}, timeout=FIRST)
        if job.task.done():
            await self.db.run(_told, row["id"])
            return ToolResult(f"{how(row)}\n\n{process.output() or '(no output)'}", error=not worked(row))
        if not of_agent:
            self.watch(call.chat_id, job.task)
        later = (
            "It is stopped when you end your reply, since you are an agent."
            if of_agent
            else "You get its output by itself when it ends, also after this reply. Do not wait for that: go on with other work, or end your reply."
        )
        return ToolResult(
            f"The command runs on in the background. Its id is {row['id'][:8]}, for the tool `commands`. {later}\n\nIts output so far:\n\n{tail(process.output(), SHOWN)}",
            data={"command": {"id": row["id"], "title": title(text)}},
        )

    async def look(self, call: Call, limit: int) -> ToolResult:
        """The tool `commands`: how they stand, the output of one, or stop it."""
        rows = await self.db.run(_all, call.chat_id)
        id = str(call.args.get("id") or "").strip().lower()
        if not id:
            lines = [f"- {title(r['command'])} (id {r['id'][:8]}): {how(r)}" for r in rows[-20:]]
            return ToolResult("\n".join(lines) or "This chat had no commands in the background yet.")
        found = [r for r in rows if r["id"].startswith(id)] if len(id) >= 8 else []
        if len(found) != 1:
            raise ToolError(f"This chat has no command with the id {id}. Leave it out to see all of them.")
        job, wait = self.jobs.get(found[0]["id"]), call.args.get("wait")
        if job and call.args.get("stop") is True:
            await self.stop(job.row["id"])
        elif job and isinstance(wait, int) and wait > 0:
            await asyncio.wait({job.task}, timeout=min(wait, WAIT_MOST))
        row = await self.read(call.chat_id, found[0]["id"])
        if row["state"] != "running":
            await self.db.run(_told, row["id"])
        return ToolResult(f"{how(row)}\n\n{tail(row['output'], max(1000, limit - 200))}")

    # --- for the page -----------------------------------------------------

    def of(self, chat_id: str) -> list[dict[str, Any]]:
        """Those of a chat that run."""
        return [
            {"id": j.row["id"], "title": title(j.row["command"]), "since": j.row["started_at"]}
            for j in self.jobs.values()
            if j.row["chat_id"] == chat_id
        ]

    async def read(self, chat_id: str, id: str) -> dict[str, Any]:
        """One command with its output, as far as it is."""
        if job := self.jobs.get(id):
            if job.row["chat_id"] == chat_id:
                return {**job.row, "output": job.process.output()}
        return await self.db.run(_one, chat_id, id)

    # --- the work ---------------------------------------------------------

    async def _work(self, job: Job, seconds: int | None) -> None:
        row, process = job.row, job.process
        try:
            await process.wait(seconds)
            state = "late" if process.late else "ended"
        except asyncio.CancelledError:
            state = job.why
        row.update(state=state, code=process.code, ended_at=store.now())

        def save(c):
            c.execute(
                "UPDATE commands SET state = ?, code = ?, output = ?, ended_at = ? WHERE id = ?",
                (state, row["code"], process.output(), row["ended_at"], row["id"]),
            )

        try:
            # The chat can have been saved in the meantime.
            with unsaved(await self.db.is_unsaved(row["chat_id"])):
                await self.db.run(save)
                self.jobs.pop(row["id"], None)
                await self.agent.publish_state(row["chat_id"])
        except store.NotFound:
            pass  # The chat was deleted.
        except Exception:
            log.exception("Could not save the output of a command")
        finally:
            self.jobs.pop(row["id"], None)

    async def stop(self, id: str, why: str = "stopped") -> bool:
        if not (job := self.jobs.get(id)):
            return False
        job.why = why
        job.task.cancel()
        await asyncio.wait({job.task})
        return True

    async def stop_all(self, chat_id: str | None = None, why: str = "stopped") -> None:
        """Those of a chat, or all when CalHarness closes."""
        await asyncio.gather(
            *(self.stop(id, why) for id, j in list(self.jobs.items()) if chat_id in (None, j.row["chat_id"]))
        )


def _told(c: sqlite3.Connection, id: str) -> None:
    c.execute("UPDATE commands SET told = 1 WHERE id = ?", (id,))


def _all(c: sqlite3.Connection, chat_id: str) -> list[dict[str, Any]]:
    return [dict(r) for r in c.execute("SELECT * FROM commands WHERE chat_id = ? ORDER BY rowid", (chat_id,))]


def _one(c: sqlite3.Connection, chat_id: str, id: str) -> dict[str, Any]:
    row = c.execute("SELECT * FROM commands WHERE chat_id = ? AND id = ?", (chat_id, id)).fetchone()
    if not row:
        raise store.NotFound("This command is not known any more")
    return dict(row)
