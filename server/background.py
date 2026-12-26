"""Small questions to a model that are not part of a chat: titles and summaries.

One task per chat, started after a reply. A new reply stops it, since that comes first; what is missing is
made up for after the next one.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from . import compaction, store, suggestions, summaries, titles
from .llm import LLMError

if TYPE_CHECKING:
    from .agent import Agent

log = logging.getLogger("calharness")
SECONDS = 90


class Background:
    def __init__(self, agent: Agent):
        self.agent, self.db = agent, agent.db
        self.tasks: dict[str, asyncio.Task] = {}  # By chat.

    def start(self, chat_id: str, message_id: str) -> None:
        self.stop(chat_id)
        self.tasks[chat_id] = task = asyncio.create_task(self._work(chat_id, message_id))
        task.add_done_callback(lambda t: self.tasks.pop(chat_id) if self.tasks.get(chat_id) is t else None)

    def stop(self, chat_id: str) -> None:
        if task := self.tasks.pop(chat_id, None):
            task.cancel()

    async def _work(self, chat_id: str, message_id: str) -> None:
        for job in (self._title, self._suggest, self._compact, self._summaries):  # Those that need the chat in the model's cache come first.
            try:
                await job(chat_id, message_id)
            except (LLMError, TimeoutError, store.NotFound, compaction.Failed) as error:
                log.info("%s stopped: %s", job.__name__, error)
            except Exception:
                log.exception("%s failed", job.__name__)

    async def _compact(self, chat_id: str, message_id: str) -> None:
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
                    return
            except (LLMError, TimeoutError, store.NotFound, compaction.Failed) as error:
                text = f"The chat was not shortened. {error or 'The model took too long.'}"
            except Exception:
                log.exception("Could not shorten a chat")
                text = "The chat was not shortened. See the server window."
            self.agent.publish(chat_id, {"type": "notice", "message_id": path[-1]["id"], "text": text})

        self.stop(chat_id)
        self.tasks[chat_id] = task = asyncio.create_task(work())
        task.add_done_callback(lambda t: self.tasks.pop(chat_id) if self.tasks.get(chat_id) is t else None)
        return True

    # --- asking -----------------------------------------------------------

    async def _limits(self, settings: dict[str, Any], model: str, tokens: int) -> dict[str, Any]:
        """Without thinking where the model allows it. Otherwise it needs room to think first."""
        if (await self.agent.model(settings, model)).get("can_skip_thinking"):
            return {"max_tokens": tokens, "reasoning_effort": "none"}
        return {"max_tokens": 1500}

    async def _ask(self, settings: dict[str, Any], model: str, messages: list[dict[str, str]], tokens: int, what: str) -> str:
        body = {"model": model, "messages": messages, "temperature": 0.3, **await self._limits(settings, model, tokens)}
        text = ""
        async with asyncio.timeout(SECONDS):
            async for kind, value in self.agent.llm.stream(settings["lmstudio_url"], body, what):
                text += value if kind == "text" else ""
        return text

    async def _ask_about(self, settings: dict[str, Any], chat: dict[str, Any], path: list[dict[str, Any]], question: str, apart: list[dict[str, str]], what: str) -> str:
        """Asks something about a chat, the cheapest way. Nothing is saved.

        If the chat runs without thinking, it is one more question at its end: the model has just read the rest.
        If the chat thinks, that would take longer than the reply did. Turning thinking off for the question makes
        LM Studio read the whole chat into a second copy, since models write that setting at the start of the prompt.
        So then it is `apart`: a small request of its own without thinking, that costs the same however long the chat is.
        """
        model = path[-1]["model"]
        request, _ = await self.agent.prepare(settings, chat, path, model)
        if (await self.agent.model(settings, model)).get("can_skip_thinking") and request.body.get("reasoning_effort") != "none":
            return await self._ask(settings, model, apart, 200, what)
        await self.agent.fit(request, [])
        body, text = {**request.body, "max_tokens": 1500, "messages": [*request.history, {"role": "user", "content": question}]}, ""
        async with asyncio.timeout(SECONDS):
            async for kind, value in self.agent.llm.stream(request.url, body, what):
                text += value if kind == "text" else ""
        return text

    # --- titles -----------------------------------------------------------

    async def _title(self, chat_id: str, message_id: str) -> None:
        def read(c):
            return store.settings_for(c, chat_id), store.get_chat(c, chat_id), store.path_to(c, message_id), store.wants_title(c, chat_id)

        settings, chat, path, wanted = await self.db.run(read)
        if not wanted or not settings["smart_titles"] or len(path) > titles.LATEST:
            return
        if title := titles.clean(await self._ask_about(settings, chat, path, titles.ASK, titles.ask_about(path, []), "Title")):
            await self.db.run(store.smart_title, chat_id, title)
            await self.agent.publish_state(chat_id)

    async def _suggest(self, chat_id: str, message_id: str) -> None:
        def read(c):
            return store.settings_for(c, chat_id), store.get_chat(c, chat_id), store.path_to(c, message_id)

        settings, chat, path = await self.db.run(read)
        follow_ups, recap = settings["suggestions"] and suggestions.wanted(path[-1]), settings["recaps"] and suggestions.answered(path[-1])
        if not follow_ups and not recap:
            return
        what = suggestions.task(follow_ups, recap)
        text = await self._ask_about(settings, chat, path, f"{what} {suggestions.END}", suggestions.ask_about(path, what), "Suggestions" if follow_ups else "Recap")
        about, rest = suggestions.split(text)
        if recap and not follow_ups:
            about = about or summaries.clean(text, 320)
        fields = {**({"recap": about} if recap and about else {}), **({"suggestions": found} if follow_ups and (found := suggestions.clean(rest)) else {})}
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
            model = settings["summary_model"] or next((m["model"] for m in reversed(path) if m["model"]), None) or await self.agent.pick_model(settings, path)
            messages = titles.ask_about(path, avoid)
            yield {"type": "ask", "model": model, "messages": messages}
            body, text = {"model": model, "messages": messages, "temperature": 0.7, **await self._limits(settings, model, 60)}, ""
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

    async def _summaries(self, chat_id: str, message_id: str) -> None:
        def read(c):
            return store.settings_for(c, chat_id), store.path_to(c, message_id)

        settings, path = await self.db.run(read)
        if not settings["summaries"]:
            return
        replies = [i for i, m in enumerate(path) if m["role"] == "assistant" and m["status"] != "streaming"]
        for i in reversed(replies[-summaries.MESSAGES:]):
            await self._summarise(settings, path[i], self._question(path[:i]))

    @staticmethod
    def _question(path: list[dict[str, Any]]) -> str:
        asked = next((m for m in reversed(path) if m["role"] == "user"), None)
        return "".join(p["text"] for p in asked["parts"] if p["type"] == "text") if asked else ""

    async def _summarise(self, settings: dict[str, Any], message: dict[str, Any], question: str) -> None:
        model, parts = settings["summary_model"] or message["model"], message["parts"]
        if not model:
            return
        budget = settings["summary_tokens"]
        if length := (await self.agent.model(settings, model)).get("context_length"):
            budget = min(budget, length // 2)

        async def save(index: int, **found: Any) -> None:
            if await self.db.run(store.put_summary, message["id"], index, parts[index], found):
                parts[index].update(found)
                await self.agent.publish_state(message["chat_id"])

        left = summaries.SECTIONS
        for index, part in enumerate(parts):
            if part["type"] != "reasoning" or part.get("summary") or len(part["text"].strip()) <= settings["summary_min"]:
                continue
            if not left:
                break
            left -= 1
            text = await self._ask(settings, model, summaries.ask_thought(question, part["text"], budget), 120, "Summary")
            if summary := summaries.clean(text, 400):
                await save(index, summary=summary)
        for start, end in summaries.runs(parts):
            steps = parts[start:end]
            # A continued reply can have more steps than the summary knows.
            if not summaries.is_work(steps) or (steps[0].get("worked") or {}).get("steps") == len(steps):
                continue
            text = await self._ask(settings, model, summaries.ask_work(question, steps, budget), 60, "Summary")
            if summary := summaries.clean(text, 160):
                await save(start, worked={"text": summary.rstrip("."), "steps": len(steps)})

    async def again(self, message_id: str) -> None:
        """Throws the summaries of one reply away and makes new ones, also when they are turned off."""
        def read(c):
            store.drop_summaries(c, message_id)
            message = store.get_message(c, message_id)
            return store.settings_for(c, message["chat_id"]), message, store.path_to(c, message["parent_id"])

        settings, message, above = await self.db.run(read)
        chat_id = message["chat_id"]

        async def work() -> None:
            try:
                await self._summarise(settings, message, self._question(above))
            except (LLMError, TimeoutError, store.NotFound) as error:
                log.info("No summary was made: %s", error)
                self.agent.publish(chat_id, {"type": "notice", "message_id": message_id, "text": f"No summary was made. {error}"})
            except Exception:
                log.exception("Could not make a summary")

        await self.agent.publish_state(chat_id)
        self.stop(chat_id)
        self.tasks[chat_id] = task = asyncio.create_task(work())
        task.add_done_callback(lambda t: self.tasks.pop(chat_id) if self.tasks.get(chat_id) is t else None)
