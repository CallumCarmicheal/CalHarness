"""Small questions to a model that are not part of a chat: titles and summaries.

One task per chat, started after a reply. A new reply stops it, since that comes first. What is left is written down in `chat_work`
until it is done, so nothing gets lost: it goes on after the next reply, or by itself when all has been quiet for a minute, also after
a restart. By itself it only uses a model that is loaded.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable
from typing import TYPE_CHECKING, Any

from . import compaction, language, store, suggestions, summaries, titles, users
from .db import unsaved
from .llm import LLMError

if TYPE_CHECKING:
    from .agent import Agent

log = logging.getLogger("calharness")
SECONDS = 90
TICK, QUIET, LATER, REST = (
    10.0,
    60.0,
    600.0,
    60.0,
)  # Seconds between looks, without anything else before it goes on by itself, the same for what the user stopped, and after something failed.
TRIES = 3
NOT_ITS_FAULT = ("no_model", "unreachable", "dropped")  # The model server is the matter then, not this work.
FIRST = "CASE kind WHEN 'title' THEN 0 WHEN 'suggest' THEN 1 WHEN 'summaries' THEN 2 ELSE 3 END, created_at DESC"


def note(c, chat_id: str, message_id: str, kind: str) -> None:
    """Writes down that this is still to do."""
    if kind in ("title", "suggest", "all"):  # Only the newest counts.
        c.execute(
            "DELETE FROM chat_work WHERE chat_id = ? AND kind = ? AND message_id <> ?", (chat_id, kind, message_id)
        )
    c.execute(
        "INSERT INTO chat_work(message_id, kind, chat_id, created_at) VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE SET later = 0",
        (message_id, kind, chat_id, store.now()),
    )


def left(c, chat_id: str | None = None) -> list[dict[str, Any]]:
    where = ("WHERE chat_id = ?", (chat_id,)) if chat_id else ("", ())
    return [dict(r) for r in c.execute(f"SELECT * FROM chat_work {where[0]} ORDER BY {FIRST}", where[1])]


def open_(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Those that go on by themselves."""
    return [r for r in rows if r["tries"] < TRIES]


class Background:
    def __init__(self, agent: Agent):
        self.agent, self.db = agent, agent.db
        self.tasks: dict[str, asyncio.Task] = {}  # By chat.
        # Chats whose older replies are being worked through, and how far that is. A new reply only interrupts it.
        self.behind: dict[str, dict[str, int]] = {}
        self.doing: dict[str, str] = {}  # What the model is asked for right now, in words for the user.
        self.tick, self.quiet, self.later = TICK, QUIET, LATER  # Tests are in more of a hurry.
        self.last: Callable[[], float] = lambda: 0.0  # When something else happened. Set by the app.
        self.over: Callable[..., None] = lambda **_: None  # Told of what is finished. Set by the app.
        self.asked: list[str] = []  # Chats whose work the user started by hand, so without waiting for a quiet time.
        self.resumed: set[str] = set()  # Chats that are worked on after the fact. They give way to a reply in any chat.
        self.pause, self.why = 0.0, ""  # Until when nothing is tried, and the reason.
        self.loop: asyncio.Task | None = None
        self.woken = asyncio.Event()

    def begin(self) -> None:
        self.loop = asyncio.create_task(self._loop())

    async def close(self) -> None:
        if self.loop:
            self.loop.cancel()
            await asyncio.wait([self.loop])

    def start(self, chat_id: str, message_id: str) -> None:
        self.stop(chat_id)
        self.tasks[chat_id] = task = asyncio.create_task(self._work(chat_id, message_id))
        task.add_done_callback(lambda t: self._ended(chat_id, t))

    def stop(self, chat_id: str) -> None:
        if task := self.tasks.pop(chat_id, None):
            task.cancel()
        self._show(chat_id, "")

    def make_way(self) -> None:
        """A reply starts somewhere. What goes on after the fact is taken up again later."""
        for chat_id in list(self.resumed):
            self.stop(chat_id)

    def _ended(self, chat_id: str, task: asyncio.Task) -> None:
        if self.tasks.get(chat_id) is task:  # Else another one took its place.
            del self.tasks[chat_id]
            self._show(chat_id, "")

    def work_of(self, chat_id: str) -> dict[str, Any] | None:
        """What the page shows while the model works on something other than a reply."""
        what, behind = self.doing.get(chat_id, ""), self.behind.get(chat_id)
        return {"what": what, **(behind or {})} if what or behind else None

    def _show(self, chat_id: str, what: str) -> None:
        if self.doing.get(chat_id, "") != what:
            self.doing[chat_id] = what
            if not what:
                del self.doing[chat_id]
            self.agent.publish(chat_id, {"type": "working", "working": self.work_of(chat_id)})

    async def _work(self, chat_id: str, message_id: str) -> None:
        if (await self.db.run(store.get_chat, chat_id))["parent_id"]:
            return  # An agent. The chat it works for needs the model now.
        try:
            await self.db.run(self._note, chat_id, message_id)
        except store.NotFound:
            return
        # Those that need the chat in the model's cache come first.
        for kind, job in (
            ("title", self._title),
            ("suggest", self._suggest),
            ("", self._compact),
            ("summaries", self._summaries),
        ):
            await self._do(chat_id, kind, message_id, job(chat_id, message_id), save=kind in ("title", "suggest"))

    async def _do(self, chat_id: str, kind: str, message_id: str, work, save: bool = True) -> bool:
        """One piece of work. It is crossed off when it is done, and not when it is cut off. False when it failed."""
        started, problem, counts = time.time(), "", True
        try:
            await work
        except store.NotFound:
            pass  # Deleted meanwhile.
        except (LLMError, TimeoutError, compaction.Failed) as error:
            problem, counts = str(error) or "The model took too long.", getattr(error, "code", "") not in NOT_ITS_FAULT
            log.info("Work for a chat stopped (%s): %s", kind or "compaction", problem)
        except Exception:
            problem = "Something went wrong in CalHarness. See the server window."
            log.exception("Work for a chat failed (%s)", kind or "compaction")
        if not save:
            return not problem

        def write(c):
            if problem:
                c.execute(
                    "UPDATE chat_work SET tries = tries + ?, error = ? WHERE message_id = ? AND kind = ?",
                    (int(counts), problem[:300], message_id, kind),
                )
                return True
            return c.execute("DELETE FROM chat_work WHERE message_id = ? AND kind = ?", (message_id, kind)).rowcount > 0

        if await self.db.run(write):
            self.over(chat=chat_id, what=kind, started=started, error=problem)
        return not problem

    @staticmethod
    def _wants_title(c, settings: dict[str, Any], chat_id: str, path: list[dict[str, Any]]) -> bool:
        return bool(settings["smart_titles"]) and len(path) <= titles.LATEST and store.wants_title(c, chat_id)

    @staticmethod
    def _wants_more(settings: dict[str, Any], chat: dict[str, Any], path: list[dict[str, Any]]) -> tuple[bool, bool]:
        """Follow-ups, and a recap. Neither for one quick question."""
        if chat["temporary"] == "aside" or not path:
            return False, False
        return bool(settings["suggestions"]) and suggestions.wanted(path[-1]), bool(settings["recaps"]) and not chat[
            "temporary"
        ] and suggestions.answered(path[-1])  # That is for the chat list.

    def _note(self, c, chat_id: str, message_id: str) -> None:
        """What a chat needs after a new reply, with what earlier ones still lack."""
        settings, chat, path = store.settings_for(c, chat_id), store.get_chat(c, chat_id), store.path_to(c, message_id)
        c.execute("DELETE FROM chat_work WHERE chat_id = ? AND kind IN ('title', 'suggest')", (chat_id,))
        if self._wants_title(c, settings, chat_id, path):
            note(c, chat_id, message_id, "title")
        if any(self._wants_more(settings, chat, path)):
            note(c, chat_id, message_id, "suggest")
        if settings["summaries"]:
            for message in [m for m in path if m["role"] == "assistant"][-summaries.MESSAGES :]:
                if summaries.missing(message, settings["summary_min"]):
                    note(c, chat_id, message["id"], "summaries")

    # --- later --------------------------------------------------------------

    async def start_now(self, chat_id: str) -> None:
        """The user does not want to wait for a quiet time."""
        await self.db.run(
            lambda c: (
                c.execute("UPDATE chat_work SET later = 0, tries = 0, error = '' WHERE chat_id = ?", (chat_id,))
                and None
            )
        )
        self.asked = [*(i for i in self.asked if i != chat_id), chat_id]
        self.pause, self.why = 0.0, ""
        self.woken.set()

    def _busy(self) -> bool:
        return bool(
            self.agent.runs
            or self.tasks
            or any(c.what != "Library summary" for c in self.agent.llm.monitor.calls.values())
        )  # Those give way.

    async def _next(self) -> tuple[str, bool] | None:
        """The chat to go on with, and whether it is only in memory."""
        saved, in_memory = await self.db.run_both(left)
        rows = [*((r, False) for r in open_(saved)), *((r, True) for r in open_(in_memory))]
        known = {r["chat_id"]: ghost for r, ghost in rows}
        self.asked = [i for i in self.asked if i in known]
        if self.asked:
            return self.asked[0], known[self.asked[0]]
        quiet = time.monotonic() - self.last()
        rows = [r for r in rows if quiet >= (self.later if r[0]["later"] else self.quiet)]
        if not rows or await self.agent.llm.monitor.others():
            return None
        newest = max(rows, key=lambda r: (not r[0]["later"], r[0]["created_at"]))
        return newest[0]["chat_id"], newest[1]

    async def _loop(self) -> None:
        while True:
            try:
                await asyncio.wait_for(
                    self.woken.wait(), min(self.tick, 1) if self.asked else self.tick
                )  # The user waits for that.
            except TimeoutError:
                pass
            self.woken.clear()
            try:
                while not self._busy() and time.monotonic() >= self.pause and (found := await self._next()):
                    if self._busy():
                        break  # Meanwhile.
                    chat_id, ghost = found
                    with unsaved(ghost):
                        self.tasks[chat_id] = task = asyncio.create_task(self._resume(chat_id))
                    task.add_done_callback(lambda t, id=chat_id: self._ended(id, t))
                    self.resumed.add(chat_id)
                    try:
                        await asyncio.wait([task])
                    finally:
                        self.resumed.discard(chat_id)
                    if task.cancelled() or not task.result():
                        break
            except Exception:
                log.exception("Could not go on with the work for chats")
                self.pause = time.monotonic() + REST

    async def loaded(self, settings: dict[str, Any], *wanted: str | None) -> dict[str, Any] | None:
        """A model that is loaded: the one for summaries, one of these, the usual one, or any."""
        there = [m for m in await self.agent.list_models(settings) if m["loaded"] is not False]
        return next(
            (
                m
                for id in (settings["summary_model"], *wanted, settings["default_model"])
                for m in there
                if m["id"] == id
            ),
            None,
        ) or (there[0] if there else None)

    async def _resume(self, chat_id: str) -> bool:
        """Goes on with what a chat still lacks. False when it is better to wait."""

        def read(c):
            return store.settings_for(c, chat_id), open_(left(c, chat_id)), store.get_chat(c, chat_id)

        try:
            settings, rows, chat = await self.db.run(read)
            model = await self.loaded(settings, chat["model"])
        except store.NotFound:
            return True
        except LLMError as error:
            self.pause, self.why = time.monotonic() + REST, str(error)
            return False
        if not model:
            self.pause, self.why = time.monotonic() + REST, f"No model is loaded in {self.agent.llm.name}."
            return False
        self.why = ""
        settings = {**settings, "summary_model": model["id"]}
        for row in rows:
            id = row["message_id"]
            if row["kind"] == "all":
                self.behind.setdefault(chat_id, {"done": 0, "total": 0})
                work, save = self._catch_up(chat_id), False
            else:
                job = {"title": self._title, "suggest": self._suggest}.get(row["kind"])
                work, save = job(chat_id, id, model["id"]) if job else self._one(settings, id, row["kind"]), True
            if not await self._do(chat_id, row["kind"], id, work, save):
                self.pause, self.why = time.monotonic() + REST, "It did not work just now."
                return False
        self.asked = [i for i in self.asked if i != chat_id]
        return True

    async def _one(self, settings: dict[str, Any], message_id: str, kind: str = "summaries") -> None:
        def read(c):
            message = store.get_message(c, message_id)
            return message, store.path_to(c, message["parent_id"]) if message["parent_id"] else []

        message, above = await self.db.run(read)
        by_hand, _, part = kind.partition(":")
        await self._summarise(settings, message, self._question(above), int(part) if part else None, by_hand == "redo")

    async def _compact(self, chat_id: str, message_id: str) -> None:
        self._show(chat_id, "")  # It has a view of its own.
        await self.agent.compactor.after_reply(chat_id, message_id)

    async def compact_now(self, chat_id: str) -> bool:
        """When the user asks for it. False when there is nothing to shorten."""
        _, path, request = await self.agent.compactor.request_for(chat_id)
        if not self.agent.compactor.possible(request):
            return False

        async def work() -> None:
            text = "There is nothing worth shortening in this chat yet."
            try:
                if await self.agent.compactor.run(chat_id, path, request, auto=False):
                    await self.agent.compactor.more(chat_id, path[-1]["id"])
                    return
            except (LLMError, TimeoutError, store.NotFound, compaction.Failed) as error:
                text = f"The chat was not shortened. {error or 'The model took too long.'}"
            except Exception:
                log.exception("Could not shorten a chat")
                text = "The chat was not shortened. See the server window."
            self.agent.publish(chat_id, {"type": "notice", "message_id": path[-1]["id"], "text": text})

        self.stop(chat_id)
        self.tasks[chat_id] = task = asyncio.create_task(work())
        task.add_done_callback(lambda t: self._ended(chat_id, t))
        return True

    # --- asking -----------------------------------------------------------

    async def _limits(self, settings: dict[str, Any], model: str, tokens: int) -> dict[str, Any]:
        """Without thinking where the model allows it. Otherwise it needs room to think first."""
        if (await self.agent.model(settings, model)).get("can_skip_thinking"):
            return {"max_tokens": tokens, "reasoning_effort": "none"}
        return {"max_tokens": max(1500, tokens * 3)}

    async def _ask(
        self,
        settings: dict[str, Any],
        model: str,
        messages: list[dict[str, str]],
        tokens: int,
        what: str,
        seconds: int = SECONDS,
    ) -> str:
        messages = language.fill_in(messages, settings, model)
        body = {"model": model, "messages": messages, "temperature": 0.3, **await self._limits(settings, model, tokens)}
        text = ""
        async with asyncio.timeout(seconds):
            async for kind, value in self.agent.llm.stream(settings["lmstudio_url"], body, what):
                text += value if kind == "text" else ""
        return text

    async def beside(self, chat_id: str, system: str, text: str) -> str:
        """Asks the model of a chat something that has nothing to do with its messages. Nothing is saved."""
        settings, chat, path = await self.db.run(store.open_branch, chat_id)
        model = await self.agent.right_model(
            settings, path, chat.get("model") or next((m["model"] for m in reversed(path) if m["model"]), None)
        )
        return await self._ask(
            settings,
            model,
            [{"role": "system", "content": system}, {"role": "user", "content": text}],
            2000,
            "Plugin",
            180,
        )

    async def improvements(
        self, model: str, kind: str, name: str, diffs: dict[str, str], originals: list[str]
    ) -> list[str]:
        """What the user could ask for next, from what they have changed in the texts of a plugin or server."""
        who = users.current()
        settings = await self.db.run(store.get_settings, who.id if who else None)
        return suggestions.improvements(
            await self._ask(settings, model, suggestions.about_changes(kind, name, diffs), 300, "Suggestions"),
            originals,
        )

    async def _ask_about(
        self,
        settings: dict[str, Any],
        chat: dict[str, Any],
        path: list[dict[str, Any]],
        question: str,
        apart: list[dict[str, str]],
        what: str,
    ) -> str:
        """Asks something about a chat, the cheapest way. Nothing is saved.

        If the chat runs without thinking, it is one more question at its end: the model has just read the rest.
        If the chat thinks, that would take longer than the reply did. Turning thinking off for the question makes
        LM Studio read the whole chat into a second copy, since models write that setting at the start of the prompt.
        So then it is `apart`: a small request of its own without thinking, that costs the same however long the chat is.
        """
        model = path[-1]["model"]
        request, _ = await self.agent.prepare(settings, chat, path, model)
        if (await self.agent.model(settings, model)).get("can_skip_thinking") and request.body.get(
            "reasoning_effort"
        ) != "none":
            return await self._ask(settings, model, apart, 200, what)
        await self.agent.fit(request, [])
        body, text = (
            {
                **request.body,
                "max_tokens": 1500,
                "messages": [*request.history, {"role": "user", "content": language.fill(question, settings, model)}],
            },
            "",
        )
        async with asyncio.timeout(SECONDS):
            async for kind, value in self.agent.llm.stream(request.url, body, what):
                text += value if kind == "text" else ""
        return text

    # --- titles -----------------------------------------------------------

    async def _title(self, chat_id: str, message_id: str, later: str = "") -> None:
        """`later` is the model for it when the chat is no longer the last thing its own model has read."""

        def read(c):
            settings, path = store.settings_for(c, chat_id), store.path_to(c, message_id)
            return settings, store.get_chat(c, chat_id), path, self._wants_title(c, settings, chat_id, path)

        settings, chat, path, wanted = await self.db.run(read)
        if not wanted:
            return
        self._show(chat_id, "Finding a title")
        apart = titles.ask_about(path, [])
        if title := titles.clean(
            await (
                self._ask(settings, later, apart, 60, "Title")
                if later
                else self._ask_about(settings, chat, path, titles.ASK, apart, "Title")
            )
        ):
            await self.db.run(store.smart_title, chat_id, title)
            await self.agent.publish_state(chat_id)

    async def _suggest(self, chat_id: str, message_id: str, later: str = "") -> None:
        def read(c):
            return store.settings_for(c, chat_id), store.get_chat(c, chat_id), store.path_to(c, message_id)

        settings, chat, path = await self.db.run(read)
        follow_ups, recap = self._wants_more(settings, chat, path)
        if not follow_ups and not recap:
            return
        self._show(chat_id, "Thinking of what you could say next" if follow_ups else "Writing a recap")
        what = suggestions.task(follow_ups, recap)
        name, apart = "Suggestions" if follow_ups else "Recap", suggestions.ask_about(path, what)
        text = await (
            self._ask(settings, later, apart, 200, name)
            if later
            else self._ask_about(settings, chat, path, f"{what} {suggestions.END}", apart, name)
        )
        about, rest = suggestions.split(text)
        if recap and not follow_ups:
            about = about or summaries.clean(text, 320)
        fields = {
            **({"recap": about} if recap and about else {}),
            **({"suggestions": found} if follow_ups and (found := suggestions.clean(rest)) else {}),
        }
        if fields:
            await self.db.run(store.update_message, message_id, **fields)
            await self.agent.publish_state(chat_id)

    async def suggest_title(self, chat_id: str, avoid: list[str]) -> AsyncIterator[dict[str, Any]]:
        """Asks for a title in a chat of its own, and shows that chat while it goes. Nothing is saved."""

        def read(c):
            chat = store.get_chat(c, chat_id)
            return store.settings_for(c, chat_id), store.path_to(c, chat["active_leaf_id"])

        try:
            settings, path = await self.db.run(read)
            if not path:
                raise store.Invalid("This chat has no messages yet")
            model = await self.agent.right_model(
                settings,
                path,
                settings["summary_model"] or next((m["model"] for m in reversed(path) if m["model"]), None),
            )
            messages = language.fill_in(titles.ask_about(path, avoid), settings, model)
            yield {"type": "ask", "model": model, "messages": messages}
            body, text = (
                {"model": model, "messages": messages, "temperature": 0.7, **await self._limits(settings, model, 60)},
                "",
            )
            async with asyncio.timeout(SECONDS):
                async for kind, value in self.agent.llm.stream(settings["lmstudio_url"], body, "Title"):
                    if kind in ("text", "reasoning"):
                        text += value if kind == "text" else ""
                        yield {"type": "delta", "kind": kind, "text": value}
            if title := titles.clean(text):
                yield {"type": "title", "title": title}
            else:
                yield {"type": "error", "text": "The model did not answer with a title."}
        except TimeoutError:
            yield {"type": "error", "text": f"The model did not finish within {SECONDS} seconds."}
        except (LLMError, store.NotFound, store.Invalid) as error:
            yield {"type": "error", "text": str(error)}

    # --- summaries --------------------------------------------------------

    async def catch_up(self, chat_id: str) -> None:
        """The title, recap and summaries that a chat from elsewhere never got, for all its replies."""

        def begin(c):
            if leaf := store.get_chat(c, chat_id)["active_leaf_id"]:
                note(c, chat_id, leaf, "all")
                c.execute("UPDATE chat_work SET tries = 0, error = '' WHERE chat_id = ? AND kind = 'all'", (chat_id,))

        self.stop(chat_id)
        await self.db.run(begin)
        self.behind[chat_id] = {"done": 0, "total": 0}
        self.tasks[chat_id] = task = asyncio.create_task(self._catch_up(chat_id))
        task.add_done_callback(lambda t: self._ended(chat_id, t))

    async def give_up(self, chat_id: str) -> None:
        """The user stops it for now. It goes to the end of the line and is made later: when all is quiet for longer, after the next reply, or when they start it."""
        self.behind.pop(chat_id, None)
        self.asked = [i for i in self.asked if i != chat_id]
        await self.db.run(lambda c: c.execute("UPDATE chat_work SET later = 1 WHERE chat_id = ?", (chat_id,)) and None)
        if (chat_id in self.doing or chat_id in self.resumed) and chat_id not in self.agent.runs:
            self.stop(chat_id)
        await self.agent.publish_state(chat_id)

    async def _catch_up(self, chat_id: str) -> None:
        started, problem = time.time(), ""
        try:
            await self._make_up(chat_id)
        except (LLMError, TimeoutError) as error:
            problem = str(error) or "The model took too long."
            self.agent.publish(
                chat_id,
                {
                    "type": "notice",
                    "message_id": "",
                    "text": f"Post-processing stopped. {error or 'The model took too long.'}",
                },
            )
        except store.NotFound:
            pass  # Deleted meanwhile.
        except Exception:
            problem = "Something went wrong in CalHarness. See the server window."
            log.exception("Could not post-process a chat")
        # Only a cancelled one goes on by itself. The user was told of one that failed, and can start it again.
        self.behind.pop(chat_id, None)

        def write(c):
            if problem:
                c.execute(
                    "UPDATE chat_work SET tries = ?, error = ? WHERE chat_id = ? AND kind = 'all'",
                    (TRIES, problem[:300], chat_id),
                )
            else:  # That was all there is.
                c.execute("DELETE FROM chat_work WHERE chat_id = ? AND kind <> 'suggest'", (chat_id,))

        await self.db.run(write)
        self.over(chat=chat_id, what="all", started=started, error=problem)
        try:
            await self.agent.publish_state(chat_id)
        except store.NotFound:
            pass

    async def _make_up(self, chat_id: str) -> None:
        def read(c):
            chat = store.get_chat(c, chat_id)
            return (
                store.settings_for(c, chat_id),
                store.list_messages(c, chat_id),
                store.path_to(c, chat["active_leaf_id"]),
                store.wants_title(c, chat_id),
            )

        settings, messages, path, untitled = await self.db.run(read)
        shown, by_id = {m["id"] for m in path}, {m["id"]: m for m in messages}
        replies = [m for m in messages if m["role"] == "assistant" and m["status"] != "streaming"]
        # The versions on screen first, and of those the newest, which the reader sees.
        replies.reverse()
        replies.sort(key=lambda m: m["id"] not in shown)
        progress = self.behind.setdefault(chat_id, {"done": 0, "total": 0})
        progress.update(done=0, total=len(replies))
        await self.agent.publish_state(chat_id)
        if not replies:
            return
        # The chat may come from a model that is not here. Another one is not loaded just for this.
        model = await self.agent.right_model(settings, path, settings["summary_model"])
        settings = {**settings, "summary_model": model}
        if untitled:
            self._show(chat_id, "Finding a title")
        if untitled and (
            title := titles.clean(await self._ask(settings, model, titles.ask_about(path, []), 60, "Title"))
        ):
            await self.db.run(store.smart_title, chat_id, title)
            await self.agent.publish_state(chat_id)
        if path and suggestions.answered(path[-1]) and not path[-1]["recap"]:
            self._show(chat_id, "Writing a recap")
            about, rest = suggestions.split(
                await self._ask(
                    settings, model, suggestions.ask_about(path, suggestions.task(False, True)), 120, "Recap"
                )
            )
            if recap := about or summaries.clean(rest, 320):
                await self.db.run(store.update_message, path[-1]["id"], recap=recap)
        for message in replies:
            asked = by_id.get(message["parent_id"])
            await self._summarise(settings, message, self._question([asked] if asked else []))
            progress["done"] += 1
            await self.agent.publish_state(chat_id)

    async def _summaries(self, chat_id: str, message_id: str) -> None:
        if chat_id in self.behind:
            return await self._catch_up(chat_id)

        def read(c):
            return (
                store.settings_for(c, chat_id),
                [r for r in open_(left(c, chat_id)) if r["kind"] not in ("title", "suggest", "all")],
                [m["id"] for m in store.path_to(c, message_id)],
            )

        settings, rows, path = await self.db.run(read)
        for row in sorted(
            rows, key=lambda r: -path.index(r["message_id"]) if r["message_id"] in path else 1
        ):  # The newest first.
            await self._do(chat_id, row["kind"], row["message_id"], self._one(settings, row["message_id"], row["kind"]))
        return None

    @staticmethod
    def _question(path: list[dict[str, Any]]) -> str:
        asked = next((m for m in reversed(path) if m["role"] == "user"), None)
        return "".join(p["text"] for p in asked["parts"] if p["type"] == "text") if asked else ""

    async def _summarise(
        self,
        settings: dict[str, Any],
        message: dict[str, Any],
        question: str,
        only: int | None = None,
        any_length: bool = False,
    ) -> None:
        """What is missing. `only` is one thought. What the user asks for by hand is made of any length."""
        model, parts = settings["summary_model"] or message["model"], message["parts"]
        if not model:
            return
        model = await self.agent.right_model(settings, [message], model)
        budget = settings["summary_tokens"]
        if length := (await self.agent.model(settings, model)).get("context_length"):
            budget = min(budget, length // 2)

        async def save(index: int, **found: Any) -> None:
            if await self.db.run(store.put_summary, message["id"], index, parts[index], found):
                parts[index].update(found)
                await self.agent.publish_state(message["chat_id"])

        left = summaries.SECTIONS
        for index, part in enumerate(parts):
            if (
                part["type"] != "reasoning"
                or part.get("summary")
                or len(part["text"].strip()) <= (0 if any_length else settings["summary_min"])
                or only not in (None, index)
            ):
                continue
            if not left:
                break
            left -= 1
            self._show(message["chat_id"], "Summarising thoughts")
            text = await self._ask(
                settings, model, summaries.ask_thought(question, part["text"], budget), 120, "Summary"
            )
            if summary := summaries.clean(text, 400):
                await save(index, summary=summary)
        for start, end in summaries.runs(parts) if only is None else ():
            steps = parts[start:end]
            # A continued reply can have more steps than the summary knows.
            if not summaries.is_work(steps) or (steps[0].get("worked") or {}).get("steps") == len(steps):
                continue
            self._show(message["chat_id"], "Summarising the steps")
            text = await self._ask(settings, model, summaries.ask_work(question, steps, budget), 60, "Summary")
            if summary := summaries.clean(text, 160):
                await save(start, worked={"text": summary.rstrip("."), "steps": len(steps)})

    async def again(self, message_id: str, only: int | None = None) -> None:
        """Throws the summaries of one reply away, or that of one thought, and makes new ones, also when they are turned off."""
        kind = "redo" if only is None else f"redo:{only}"

        def read(c):
            store.drop_summaries(c, message_id, only)
            message = store.get_message(c, message_id)
            note(c, message["chat_id"], message_id, kind)
            return store.settings_for(c, message["chat_id"]), message

        settings, message = await self.db.run(read)
        chat_id = message["chat_id"]

        async def work() -> None:
            if not await self._do(chat_id, kind, message_id, self._one(settings, message_id, kind)):
                self.agent.publish(
                    chat_id,
                    {
                        "type": "notice",
                        "message_id": message_id,
                        "text": "No summary was made. The reason is under Tasks.",
                    },
                )

        await self.agent.publish_state(chat_id)
        self.stop(chat_id)
        self.tasks[chat_id] = task = asyncio.create_task(work())
        task.add_done_callback(lambda t: self._ended(chat_id, t))
