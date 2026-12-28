"""The cards of plugins in a message, as data: which there are, what the user changed in them, and their buttons. The shapes are in panels.py.

What was changed goes into the same `form_state` as on the page, under the same names, so both show the same card.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from . import media, panels, pictures, store, users
from .panels import Panel, Pressed, View, Wrong
from .plugins import Plugin, PluginError, Plugins, PluginTools, blocks_in

log = logging.getLogger("calharness")

LIMIT = 2  # Seconds for `panel` of a plugin, which only works something out.
PRESS_LIMIT = 30  # For a `press` that is not async, and so asks nobody.
MOST = 40  # Cards of one message.


class TooMuch(Exception):
    """The state of a card would become too large."""


@dataclass
class Card:
    id: str
    plugin: Plugin
    part: int
    block: int
    label: str
    text: str

    @property
    def scope(self) -> str:
        """What stands before the `source` of everything this card starts."""
        return f"{self.id}/"


def block_id(label: str, text: str) -> str:
    """The name under which the page keeps what was typed in a block, see `blockId` in pluginUi.ts."""
    hash = 5381
    for c in text.strip():
        hash = (hash * 33 ^ ord(c)) & 0xFFFFFFFF
    out = ""
    while hash:
        hash, digit = divmod(hash, 36)
        out = "0123456789abcdefghijklmnopqrstuvwxyz"[digit] + out
    return f"{label.lower()}:{out or '0'}"


def _may_save() -> bool:
    who = users.current()
    return bool(who and who.admin)


class Cards:
    def __init__(self, plugins: Plugins, beside: Callable[[str, str, str], Awaitable[str]], most: int):
        self.plugins, self.db, self.beside, self.most = plugins, plugins.db, beside, most

    def _of(self, label: str, chat: dict[str, Any]) -> Plugin | None:
        return next((p for p in self.plugins.all.values() if label.lower() in ((p.manifest.get("panels") or {}).get("labels") or []) and self.plugins.ready(p, chat)), None)

    def _cards(self, message: dict[str, Any], chat: dict[str, Any]) -> list[Card]:
        if message["role"] != "assistant" or message["status"] == "streaming":
            return []
        out = []
        for n, part in enumerate(message["parts"]):
            shown = (part.get("data") or {}).get("show") if part["type"] == "tool" else None
            if part["type"] == "text":
                out += [Card(block_id(b.label, b.text), p, n, i, b.label, b.text) for i, b in enumerate(blocks_in(part["text"])) if (p := self._of(b.label, chat))]
            elif isinstance(shown, dict) and (p := self._of(str(shown.get("label")), chat)):
                out.append(Card(str(shown.get("id")), p, n, 0, str(shown["label"]), str(shown.get("text") or "")))
        return out[:MOST]

    def _read(self, c, message_id: str, may_save: bool) -> tuple[dict[str, Any], dict[str, Any], list[tuple[Card, View]]]:
        message = store.get_message(c, message_id)
        chat, out, there = store.get_chat(c, message["chat_id"]), [], {}
        for card in self._cards(message, chat):
            plugin = card.plugin
            if plugin.id not in there:
                _, done, _, all_ = PluginTools(self.plugins, plugin).read(c, chat["id"])
                own = {tag: e for e in done for tag in e["ids"]}
                there[plugin.id] = [{**p, "run": own[p["tag"]]["tag"] if p["tag"] in own else p["tag"].partition(".")[0], "data": own[p["tag"]].get("data") or {} if p["tag"] in own else {}} for p in all_]
            made = [{**e, "source": e["source"].removeprefix(card.scope)} for e in message["extras"] or [] if e["plugin"] == plugin.id and str(e.get("source") or "").startswith(card.scope)]
            out.append((card, View(card.label, card.text, panels.opened((message["form_state"] or {}).get(card.id)), self.plugins.values(plugin, chat), there[plugin.id], made, self.plugins.lists.get(plugin.id, {}), measure=self._measure(there[plugin.id]), may_save=may_save)))
        return message, chat, out

    async def _look(self, message_id: str) -> tuple[dict[str, Any], dict[str, Any], list[tuple[Card, View]]]:
        return await self.db.run(self._read, message_id, _may_save())

    def _measure(self, there: list[dict[str, Any]]) -> Callable[[str], tuple[int, int] | None]:
        def measure(tag: str) -> tuple[int, int] | None:
            url = next((p["url"] for p in there if p["tag"] == tag), "")
            found = media.find(self.plugins.config.media_dir, url.removeprefix("/api/media/")) if url else None
            return pictures.size_of(found[0]) if found else None

        return measure

    async def _panel(self, card: Card, view: View) -> Panel | None:
        make = getattr(card.plugin.module, "panel", None)
        if not callable(make):
            raise PluginError("This plugin has no panel function.")
        async with asyncio.timeout(LIMIT):
            return await asyncio.to_thread(make, view)

    async def _one(self, card: Card, view: View) -> dict[str, Any] | None:
        """The card as a client gets it. None: the plugin leaves this block as it is. What goes wrong in one does not take the others with it."""
        out = {"id": card.id, "plugin": card.plugin.id, "part": card.part, "block": card.block, "scope": card.scope}
        try:
            panel = await self._panel(card, view)
            return None if panel is None else {**out, "source": card.scope + panel.title, "panel": panels.shaped(panel)}
        except TimeoutError:
            error = "The plugin took too long to show this."
        except (Wrong, PluginError) as problem:
            error = f"The plugin could not show this: {problem}" if isinstance(problem, Wrong) else str(problem)
        except Exception as problem:  # Any code can be in there.
            log.exception("Plugin %s could not show a card", card.plugin.id)
            error = f"The plugin could not show this: {type(problem).__name__}"
        return {**out, "source": card.scope, "panel": None, "error": error}

    async def all(self, message_id: str) -> list[dict[str, Any]]:
        _, _, found = await self._look(message_id)
        return [one for one in await asyncio.gather(*(self._one(*pair) for pair in found)) if one]

    async def _find(self, message_id: str, id: str) -> tuple[dict[str, Any], dict[str, Any], Card, View, Panel]:
        message, chat, found = await self._look(message_id)
        card, view = next((pair for pair in found if pair[0].id == id), (None, None))
        if not card:
            raise store.NotFound("This card is not there")
        try:
            panel = await self._panel(card, view)
            if panel is not None:
                panels.shaped(panel)
        except TimeoutError:
            raise PluginError("The plugin took too long to show this.") from None
        except Wrong as error:
            raise PluginError(f"The plugin could not show this: {error}") from None
        except PluginError:
            raise
        except Exception as error:
            log.exception("Plugin %s could not show a card", card.plugin.id)
            raise PluginError(f"The plugin could not show this: {type(error).__name__}") from None
        if panel is None:
            raise store.NotFound("This card is not there")
        return message, chat, card, view, panel

    async def _keep(self, message_id: str, id: str, news: dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        """Only what is named changes, whatever else was typed meanwhile."""
        def save(c):
            kept = (store.get_message(c, message_id)["form_state"] or {}).get(id)
            state = panels.merged(kept, news(panels.opened(kept)) if callable(news) else news)
            if len(json.dumps(state)) > self.most:
                raise TooMuch
            store.save_form_state(c, message_id, id, state)

        await self.db.run(save)

    async def _now(self, message_id: str, id: str) -> dict[str, Any] | None:
        _, _, found = await self._look(message_id)
        pair = next((p for p in found if p[0].id == id), None)
        return await self._one(*pair) if pair else None

    async def change(self, message_id: str, id: str, state: Any) -> dict[str, Any] | None:
        *_, panel = await self._find(message_id, id)
        try:
            news = panels.changes(panel, state)
        except Wrong as error:
            raise PluginError(str(error)) from None
        await self._keep(message_id, id, news)
        return await self._now(message_id, id)

    async def press(self, message_id: str, id: str, action: str, said: str = "") -> dict[str, Any]:
        """The plugin works out what comes of it from the card as it is kept. The client cannot say more than which button it was."""
        message, chat, card, view, panel = await self._find(message_id, id)
        wanted = next((a for a in panel.actions if a.id == action), None)
        if not wanted:
            raise PluginError("This card has no such button.")
        if wanted.off or panel.problem:
            raise PluginError(wanted.off or panel.problem)
        if wanted.asks and not said.strip():
            raise PluginError(f"{wanted.asks}: this needs a text.")
        work = getattr(card.plugin.module, "press", None)
        if not callable(work):
            raise PluginError("This plugin has no press function.")
        view.said, view.ask = said, lambda system, text: self.beside(chat["id"], system, text)
        if inspect.iscoroutinefunction(work):
            result = await work(view, action)
        else:
            async with asyncio.timeout(PRESS_LIMIT):
                result = await asyncio.to_thread(work, view, action)
        if not isinstance(result, Pressed):
            raise PluginError("The plugin did not say what comes of this.")
        if result.save and not _may_save():
            raise PluginError("Only an administrator can change the settings of a plugin.")
        started, refused, note = [], "", result.note
        for one in result.start:
            try:
                started.append(await self.plugins.component(message["id"], card.plugin.id, one.action, one.text, one.title[:200], card.scope + (one.source or one.title)[:200], one.data, one.pictures))
            except PluginError as error:  # The others can still be right, as on the page.
                refused = refused or str(error)
        if refused and not started:
            raise PluginError(refused)
        if refused:
            note = f"{len(started)} of {len(result.start)} were started. {refused}"
        if result.state:
            await self._keep(message_id, id, result.state)
        if result.save:
            await self.plugins.change(card.plugin.id, {"settings": result.save})
        return {"started": started, "write": result.write, "send": list(result.send) if result.send else None, "note": note, "panel": await self._now(message_id, id)}
