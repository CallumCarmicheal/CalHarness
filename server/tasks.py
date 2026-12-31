"""Everything CalHarness does by itself or that nobody waits for, in one list: what a chat still lacks, summaries of the Library, jobs of plugins,
replies in other chats and messages that wait. Each kind of work stays where it is; this only asks how it stands, and passes on "start" and "stop".

A user sees the work of chats and files they see. Work of others is only "other work"."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import background, background_commands, library, store, users
from .db import unsaved

SHOWN = 60  # Files of the Library that are listed. The rest is counted.
KEPT = 60
WHAT = {
    "title": "title",
    "suggest": "recap and follow-ups",
    "summaries": "summaries",
    "redo": "summaries you asked for",
    "all": "title, recap and summaries of all replies",
    "": "notes of the chat",
}
PAUSED = {
    "user": "The queue is paused.",
    "stopped": "The reply before it was stopped.",
    "error": "The reply before it failed.",
    "restart": "CalHarness was restarted.",
    "made": "What it goes with was not made.",
}


def words(kinds: list[str]) -> str:
    parts = list(dict.fromkeys(WHAT[k.partition(":")[0]] for k in kinds))
    text = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])}, and {parts[-1]}"
    return text[:1].upper() + text[1:]


class Tasks:
    def __init__(self, db, agent, describer, plugins, body_of: Callable[[Request], Awaitable[dict[str, Any]]]):
        self.db, self.agent, self.describer, self.plugins, self.body_of = db, agent, describer, plugins, body_of
        self.log: deque[dict[str, Any]] = deque(maxlen=KEPT)  # What is finished since the start.
        self.count = 0
        agent.background.last, agent.background.over = lambda: describer.last, self.chat_done
        describer.over, plugins.over = self.file_done, self.job_done

    # --- what is finished ---

    def _keep(self, **row: Any) -> None:
        self.count += 1
        self.log.appendleft({"id": f"done:{self.count}", "at": store.now(), **row})

    def chat_done(self, chat: str, what: str, started: float, error: str = "") -> None:
        self._keep(kind="chat", chat=chat, what=words([what]), seconds=round(time.time() - started, 1), error=error)

    def file_done(self, item: dict[str, Any], started: float, error: str = "") -> None:
        self._keep(
            kind="library",
            item=item["id"],
            path=item["path"],
            workspace=item["workspace_id"],
            what="Summary",
            seconds=round(time.time() - started, 1),
            error=error,
        )

    def forget_job(self, extra: str) -> None:
        """What went wrong with it is no news any more: the user took it away, or it was run again."""
        for row in [r for r in self.log if r["error"] and r.get("extra") == extra]:
            self.log.remove(row)

    def job_done(self, chat: str, message: str, extra: dict[str, Any]) -> None:
        self.forget_job(extra["id"])
        self._keep(
            kind="job",
            extra=extra["id"],
            chat=chat,
            message=message,
            what=f"{extra['title']}: {extra['label']}",
            seconds=extra.get("seconds"),
            error="" if extra["status"] == "done" else extra["note"],
        )

    # --- how it stands ---

    def _others(self) -> str:
        """What everything else waits for, or nothing."""
        return "a reply is written" if self.agent.runs else "other work is done" if self.agent.background.tasks else ""

    def _why_chat(self, chat: str, asked: bool, later: bool, tries: int, error: str) -> str:
        work = self.agent.background
        if self.agent.runs or any(t != chat for t in work.tasks):
            return f"Goes on when {'the reply is written' if chat in self.agent.runs else 'a reply elsewhere is written' if self.agent.runs else 'other work is done'}."
        if time.monotonic() < work.pause:
            return f"{work.why} It is tried again in a minute."
        if asked:
            return "It is next."
        if later:
            return f"You stopped it. It goes on after {round(work.later / 60)} quiet minutes."
        return (
            f"It did not work: {error} " if tries and error else ""
        ) + "Goes on once CalHarness was quiet for a minute."

    def _look(
        self, c, who: users.Who, jobs: dict[str, tuple[str, dict[str, Any]]], done: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """The work of the chats in one database."""
        access, work, runs = users.Access(c, who), self.agent.background, self.agent.runs
        seen: dict[str, dict[str, Any] | None] = {}

        def chat(id: str) -> dict[str, Any] | None:
            if id not in seen:
                try:
                    seen[id] = access.seen(store.get_chat(c, id))
                except store.NotFound:
                    seen[id] = None  # Of the other database, or deleted.
            return seen[id]

        def item(
            kind: str, id: str, of: dict[str, Any], state: str, what: str, *can: str, **more: Any
        ) -> dict[str, Any]:
            return {
                "id": f"{kind}:{id}",
                "kind": kind,
                "state": state,
                "what": what,
                "chat": {"id": of["id"], "title": of["title"], "agent": bool(of["parent_id"])},
                "can": list(can),
                **more,
            }

        out = []
        for id, run in runs.items():
            if of := chat(id):
                asks = bool(self.agent.waits_for(id))
                out.append(
                    item(
                        "reply",
                        id,
                        of,
                        "running",
                        "Agent at work" if of["parent_id"] else "Writing a reply",
                        *(["stop"] if of["level"] != "read" else []),
                        message=run.message_id,
                        why="It needs your answer." if asks else "",
                    )
                )
        for id, job in self.agent.commands.jobs.items():
            if of := chat(job.row["chat_id"]):
                out.append(
                    item(
                        "command",
                        id,
                        of,
                        "running",
                        background_commands.title(job.row["command"]),
                        *(["stop"] if of["level"] != "read" else []),
                        message=job.row["message_id"],
                        since=job.row["started_at"],
                    )
                )
        rows: dict[str, list[dict[str, Any]]] = {}
        for row in background.left(c):
            rows.setdefault(row["chat_id"], []).append(row)
        busy = [id for id in {*work.doing, *work.behind, *work.resumed, *self.agent.compactor.active} if id not in runs]
        for id in dict.fromkeys([*busy, *rows]):
            if not (of := chat(id)):
                continue
            mine, may = rows.get(id, []), of["level"] in ("full", "own")
            opened = background.open_(mine)
            what = words([r["kind"] for r in opened or mine]) if mine else "Work for this chat"
            if id in self.agent.compactor.active:
                out.append(
                    item(
                        "notes",
                        id,
                        of,
                        "running",
                        "Notes in place of older messages",
                        *(["stop"] if may and id not in runs else []),
                    )
                )
            if id in busy and id in work.tasks and id not in self.agent.compactor.active:
                steps = work.behind.get(id) or {}
                out.append(
                    item(
                        "chat",
                        id,
                        of,
                        "running",
                        what,
                        *(["stop"] if may else []),
                        why=work.doing.get(id, ""),
                        **({"done": steps["done"], "total": steps["total"]} if steps.get("total") else {}),
                    )
                )
            elif mine:
                last = max(mine, key=lambda r: r["tries"])
                why = (
                    self._why_chat(id, id in work.asked, any(r["later"] for r in opened), last["tries"], last["error"])
                    if opened
                    else last["error"]
                )
                out.append(
                    item(
                        "chat",
                        id,
                        of,
                        "waiting" if opened else "failed",
                        what,
                        *(["start", "drop"] if may else []),
                        why=why,
                        since=min(r["created_at"] for r in mine),
                    )
                )
        for extra, (message, told) in jobs.items():
            found = c.execute("SELECT chat_id FROM messages WHERE id = ?", (message,)).fetchone()
            of = found and chat(found["chat_id"])
            made = of and next((e for e in store.get_message(c, message)["extras"] or [] if e["id"] == extra), None)
            if made:
                share = told.get("share")
                out.append(
                    item(
                        "job",
                        extra,
                        of,
                        "running",
                        f"{made['title']}: {made['label']}",
                        *(["stop"] if of["level"] != "read" else []),
                        message=message,
                        why=str(told.get("note") or ""),
                        since=made.get("started"),
                        **({"share": min(1.0, max(0.0, share))} if isinstance(share, (int, float)) else {}),
                    )
                )
        for row in c.execute("SELECT chat_id, count(*) AS n, min(created_at) AS since FROM queue GROUP BY chat_id"):
            if of := chat(row["chat_id"]):
                why = (
                    PAUSED.get(of["queue_paused"], "")
                    if of["queue_paused"]
                    else "Sent after the reply that is written now."
                    if row["chat_id"] in runs
                    else "Sent when it is their turn."
                )
                out.append(
                    item(
                        "queue",
                        of["id"],
                        of,
                        "waiting",
                        f"{row['n']} message{'s' if row['n'] > 1 else ''} in the queue",
                        why=why,
                        since=row["since"],
                    )
                )
        for row in done:
            if of := row["kind"] != "library" and chat(row["chat"]):
                out.append(
                    {
                        **row,
                        "state": "failed" if row["error"] else "finished",
                        "why": row["error"],
                        "chat": {"id": of["id"], "title": of["title"], "agent": bool(of["parent_id"])},
                        "can": ["dismiss"] if row["error"] and of["level"] != "read" else [],
                    }
                )
        return out

    def _shelves(self, c, who: users.Who) -> list[str]:
        access = users.Access(c, who)
        return [
            w["id"] for w in access.workspaces.values() if w["user_id"] == who.id and not access.locked(w["id"])
        ] + [library.shelf_of(who.id)]

    def _lacking(self, c, shelf: str) -> list[dict[str, Any]]:
        with library.on(
            c, shelf, shared=shelf.startswith("all:")
        ):  # Else what is in "All workspaces" would come once for each of them.
            return self.describer.lacking(c)

    def _library(self, c, who: users.Who, brief: bool) -> dict[str, Any]:
        d, settings, items, total = self.describer, store.get_settings(c), [], 0
        held, later, changes = (
            set(store.get_value(c, "library_held", [])),
            set(store.get_value(c, "library_later", [])),
            not who.looking,
        )
        shelves = self._shelves(c, who)
        quiet = d.quiet_left(settings)
        others, asked = self._others(), set(d.wanted)

        def row(i: dict[str, Any], state: str, why: str, *can: str) -> dict[str, Any]:
            return {
                "id": f"library:{i['id']}",
                "kind": "library",
                "state": state,
                "what": "Summary",
                "path": i["path"],
                "item": i["id"],
                "workspace": i["workspace_id"],
                "why": why,
                "can": list(can) if changes else [],
            }

        if d.item and d.item["workspace_id"] in shelves:
            items.append(row(d.item, "running", "", "stop"))
        if brief:
            return {"items": items}
        for shelf in shelves:
            for i in self._lacking(c, shelf):
                state = "out" if i["id"] in held else "failed" if i["failed"] else "waiting"
                if (
                    d.item
                    and i["id"] == d.item["id"]
                    or not settings["library_summaries"]
                    and i["id"] not in asked
                    and state == "waiting"
                ):
                    continue
                total += 1
                if total > SHOWN:
                    continue
                if state == "waiting":
                    why = (
                        f"Goes on when {others}."
                        if others
                        else d.why
                        if time.monotonic() < d.pause and d.why
                        else "It is next."
                        if i["id"] in asked
                        else "You stopped it, so it comes after all others."
                        if i["id"] in later
                        else f"Starts after {quiet} more quiet minute{'s' if quiet > 1 else ''}."
                        if quiet
                        else "It has its turn soon."
                    )
                    items.append(row(i, state, why, "start", "drop"))
                else:
                    items.append(
                        row(
                            i,
                            state,
                            "You left it out." if state == "out" else "The model could not describe it.",
                            *(["start"] if state == "out" else ["start", "drop"]),
                        )
                    )
        return {"items": items, "more": max(0, total - SHOWN), "off": not settings["library_summaries"]}

    async def view(self, request: Request) -> Response:
        who, brief = users.current(), "brief" in request.query_params
        jobs, done = dict(self.plugins.running), [] if brief else list(self.log)
        saved, in_memory = await self.db.run_both(self._look, who, jobs, done)
        shelf = await self.db.run(self._library, who, brief)
        items = [*saved, *in_memory, *shelf["items"]]
        headers = {"Cache-Control": "no-store"}
        if brief:
            return JSONResponse(
                {
                    "working": sum(i["state"] == "running" and i["kind"] != "reply" for i in items),
                    "failed": sum(i["state"] == "failed" for i in items),
                },
                headers=headers,
            )
        mine = await self.db.run(self._shelves, who)
        items += [
            {
                **r,
                "state": "failed" if r["error"] else "finished",
                "why": r["error"],
                "can": ["dismiss"] if r["error"] else [],
            }
            for r in done
            if r["kind"] == "library" and r["workspace"] in mine
        ]
        return JSONResponse({"items": items, "more": shelf["more"], "off": shelf["off"]}, headers=headers)

    # --- what is asked for ---

    async def _need(self, kind: str, id: str, level: int) -> None:
        who = users.current()
        await self.db.run(lambda c: users.Access(c, who).need(kind, id, level))

    async def act(self, request: Request) -> Response:
        body = await self.body_of(request)
        do, given = body.get("do"), str(body.get("id"))
        if do not in ("start", "stop", "drop", "dismiss"):
            raise store.Invalid("do is start, stop, drop or dismiss")
        if do == "dismiss":
            await self._dismiss(given)
        elif given == "all":
            if do == "drop":
                raise store.Invalid("Only one can be left out at a time")
            view = await self._mine(do)
            for id in view:
                await self._one(id, do)
        else:
            await self._one(given, do)
        return JSONResponse({"ok": True})

    async def _dismiss(self, given: str) -> None:
        """Takes what did not work out of the list: one of them, or "all" that this user sees. The chat keeps what it has."""
        who = users.current()
        saved, in_memory = await self.db.run_both(self._look, who, {}, list(self.log))
        shelves = await self.db.run(self._shelves, who)
        mine = {i["id"] for i in [*saved, *in_memory] if "dismiss" in i["can"]} | {
            r["id"] for r in self.log if r["error"] and r["kind"] == "library" and r["workspace"] in shelves
        }
        if given != "all" and given not in mine:
            raise store.NotFound("This is not in the list any more")
        for row in [r for r in self.log if r["id"] in mine and given in ("all", r["id"])]:
            self.log.remove(row)

    async def _mine(self, do: str) -> list[str]:
        """What this user can start or stop. Replies and jobs they started themselves are not "work in the background"."""
        who = users.current()
        saved, in_memory = await self.db.run_both(self._look, who, {}, [])
        chats = [i["id"] for i in [*saved, *in_memory] if i["kind"] in ("chat", "notes") and do in i["can"]]
        if do == "stop":
            return [
                *chats,
                *(
                    [f"library:{self.describer.item['id']}"]
                    if self.describer.item
                    and self.describer.item["workspace_id"] in await self.db.run(self._shelves, who)
                    else []
                ),
            ]

        def files(c):
            settings, held = store.get_settings(c), store.get_value(c, "library_held", [])
            if not settings["library_summaries"]:
                return list(self.describer.wanted)
            return [i["id"] for shelf in self._shelves(c, who) for i in self._lacking(c, shelf) if i["id"] not in held]

        # The one asked for last comes last. The newest first, as when it goes by itself.
        return [*chats, *(f"library:{i}" for i in await self.db.run(files))]

    async def _one(self, given: str, do: str) -> None:
        kind, _, id = given.partition(":")
        if kind == "library":
            who = users.current()

            def shelf(c) -> bool:
                item = library.within(c, "*", library.find, id)
                return item["workspace_id"] in self._shelves(c, who)

            if not await self.db.run(shelf):
                raise store.NotFound("There is no such file in the Library")
            return await (
                self.describer.start_now(id) if do == "start" else self.describer.put_off(id, out=do == "drop")
            )
        if kind == "command":
            if (job := self.agent.commands.jobs.get(id)) and do == "stop":
                chat = job.row["chat_id"]
                with unsaved(await self.db.is_unsaved(chat)):
                    await self._need("chat", chat, users.INTERACT)
                await self.agent.commands.stop(id)
            return None
        if kind == "job":
            message = self.plugins.running.get(id, ("", {}))[0]
            if message and do == "stop":
                with unsaved(await self.db.is_unsaved(message)):
                    await self._need("message", message, users.INTERACT)
                self.plugins.stop(message, id)
            return None
        if kind not in ("chat", "notes", "reply"):
            raise store.NotFound("There is no such work")
        with unsaved(await self.db.is_unsaved(id)):
            await self._need("chat", id, users.INTERACT if kind == "reply" else users.FULL)
            work = self.agent.background
            if kind == "reply":
                if do == "stop":
                    await self.agent.stop(id)
            elif kind == "notes":
                if do == "stop" and id in self.agent.compactor.active and id not in self.agent.runs:
                    work.stop(id)
            elif do == "start":
                await work.start_now(id)
            elif do == "stop":
                await work.give_up(id)
            else:
                await work.give_up(id)
                await self.db.run(lambda c: c.execute("DELETE FROM chat_work WHERE chat_id = ?", (id,)) and None)
        return None

    def routes(self) -> list[Route]:
        return [Route("/api/tasks", self.view), Route("/api/tasks", self.act, methods=["POST"])]


# --- agents of a chat ---------------------------------------------------------


def agents(c, chat_id: str) -> list[dict[str, Any]]:
    """The agents of a chat from first to last: what each was given to do, how it went, and what it came to."""
    out, under = [], store.owners(c)
    for row in c.execute("SELECT * FROM chats WHERE parent_id = ? ORDER BY created_at, rowid", (chat_id,)).fetchall():
        chat = store.get_chat(c, row["id"])
        path = store.path_to(c, chat["active_leaf_id"]) if chat["active_leaf_id"] else []
        said = lambda m: " ".join(" ".join(p["text"] for p in m["parts"] if p["type"] == "text").split())  # noqa: E731
        last = path[-1] if path else None
        out.append(
            {
                "id": chat["id"],
                "under": under.get(chat["id"]),  # The agent that asked, when it was not the chat itself.
                "title": chat["title"],
                "created_at": chat["created_at"],
                "updated_at": chat["updated_at"],
                "messages": len(path),
                "model": last and last["model"],
                "status": last["status"] if last and last["role"] == "assistant" else "",
                "result": said(last)[:300] if last and last["role"] == "assistant" else "",
                "tools": sum(p["type"] == "tool" for m in path for p in m["parts"]),
            }
        )
    return out
