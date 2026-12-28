"""Pages of plugins: what belongs to no single message, such as all saved sets of Forge. They are made of the same elements as cards, see panels.py and cards.py.

A page is about a chat or a workspace, as `of` in plugin.json says, and has steps below it, such as one of the sets. What was changed on it has a place of its own, `chat_pages` and `workspace_pages`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from . import panels, store
from .cards import Cards, TooMuch
from .panels import Page, PageView
from .plugins import Plugin, PluginError

STEPS, STEP = 8, 200  # How deep a path goes, and how long each step is.


class NoReply(Exception):
    """A page can only start something below a finished reply."""


class Pages:
    def __init__(self, cards: Cards):
        self.cards, self.plugins, self.db = cards, cards.plugins, cards.db

    async def _look(
        self, kind: str, id: str, plugin_id: str, page: str, path: Any
    ) -> tuple[Plugin, PageView, dict[str, Any] | None]:
        """(the plugin, what it gets to know, the last message of the chat)."""
        if (
            not isinstance(path, list)
            or len(path) > STEPS
            or not all(isinstance(s, str) and 0 < len(s) <= STEP for s in path)
        ):
            raise PluginError(f"A path has at most {STEPS} steps, each of at most {STEP} letters.")
        plugin = self.plugins.all.get(plugin_id)
        if not plugin or not any(p["id"] == page and p["of"] == kind for p in plugin.manifest.get("pages", [])):
            raise store.NotFound("This page is not there")

        def read(c):
            chat = store.get_chat(c, id) if kind == "chat" else {"usual": store.usual_in(c, id)}
            if not self.plugins.ready(plugin, chat):
                raise store.NotFound("This page is not there")
            there = self.cards.pictures_of(c, plugin, id) if kind == "chat" else []
            leaf = store.get_message(c, chat["active_leaf_id"]) if chat.get("active_leaf_id") else None
            return chat, there, leaf, panels.opened(_state(c, kind, id, plugin_id, page))

        chat, there, leaf, state = await self.db.run(read)
        return (
            plugin,
            PageView(
                page,
                path,
                state,
                self.plugins.values(plugin, chat),
                there,
                self.plugins.lists.get(plugin_id, {}),
                measure=self.cards.measure(there),
                may_save=self.cards.may_save(),
            ),
            leaf,
        )

    async def _page(self, plugin: Plugin, view: PageView) -> tuple[Page, dict[str, Any]]:
        """The page, and as a client gets it."""
        page = await self.cards.make(plugin, "page", view)
        if page is None:
            raise store.NotFound("This step is not there any more")
        if (
            not isinstance(page, Page)
            or len(page.path) != len(view.path)
            or not all(isinstance(n, str) and n for n in page.path)
        ):
            raise PluginError("The plugin could not show this: page has to return a Page with a name for each step")
        return page, self.cards.shape(page)

    async def show(self, kind: str, id: str, plugin: str, page: str, path: Any) -> dict[str, Any]:
        found, view, _ = await self._look(kind, id, plugin, page, path)
        return {"page": (await self._page(found, view))[1]}

    async def _keep(
        self,
        kind: str,
        id: str,
        plugin: str,
        page: str,
        news: dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]],
    ) -> None:
        def save(c):
            state = panels.changed(_state(c, kind, id, plugin, page), news)
            if len(text := json.dumps(state)) > self.cards.most:
                raise TooMuch
            c.execute(
                f"INSERT OR REPLACE INTO {kind}_pages({kind}_id, plugin, page, state) VALUES (?, ?, ?, ?)",
                (id, plugin, page, text),
            )

        await self.db.run(save)

    async def change(self, kind: str, id: str, plugin: str, page: str, path: Any, state: Any) -> dict[str, Any]:
        found, view, _ = await self._look(kind, id, plugin, page, path)
        now, _ = await self._page(found, view)
        await self._keep(kind, id, plugin, page, self.cards.checked(now, state))
        return await self.show(kind, id, plugin, page, path)

    async def press(
        self, kind: str, id: str, plugin: str, page: str, path: Any, action: str, row: str = "", said: str = ""
    ) -> dict[str, Any]:
        found, view, leaf = await self._look(kind, id, plugin, page, path)
        now, _ = await self._page(found, view)
        result = await self.cards.pressed(
            found, "press_page", view, now, action, row, said, id if kind == "chat" else None
        )
        if result.start and (
            kind != "chat" or not leaf or leaf["role"] != "assistant" or leaf["status"] == "streaming"
        ):
            raise NoReply(
                "What this makes goes below a finished reply, and there is none at the end of this chat."
                if kind == "chat"
                else "Only a page of a chat can start something."
            )
        started, note = (
            await self.cards.start(leaf["id"], found, result, f"page/{page}/") if result.start else ([], result.note)
        )
        if result.state:
            await self._keep(kind, id, plugin, page, result.state)
        if result.save:
            await self.plugins.change(plugin, {"settings": result.save})
        # The step that is shown next, or the nearest one above that is still there, such as after deleting it.
        path = list(result.go) if result.go is not None else path
        while True:
            try:
                shown = (await self.show(kind, id, plugin, page, path))["page"]
                break
            except store.NotFound:
                if not path:
                    raise
                path = path[:-1]
        return {
            "started": started,
            "write": result.write,
            "send": list(result.send) if result.send else None,
            "note": note,
            "go": path,
            "page": shown,
        }


def _state(c, kind: str, id: str, plugin: str, page: str) -> dict[str, Any]:
    row = c.execute(
        f"SELECT state FROM {kind}_pages WHERE {kind}_id = ? AND plugin = ? AND page = ?", (id, plugin, page)
    ).fetchone()
    return json.loads(row["state"]) if row else {}
