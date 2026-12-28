"""All tool sources in one place. A new kind of tool, such as file reading, is added to `builtin`."""

from __future__ import annotations

from typing import Any

from . import library, mcp_config, store, tags, users
from .builtin import AskUser, LocalImages
from .config import Config
from .db import Database
from .files import Files
from .guides import Guides
from .knowledge import Knowledge
from .library_tools import LibraryTools
from .mcp_host import McpHost
from .memories import Memories
from .plan import Plan
from .texts import Texts, of_tools
from .tools import Options, Source, api_names, definition, size
from .web import Web


class Sources:
    def __init__(self, db: Database, config: Config):
        self.db = db
        self.host = McpHost(db, config.mcp_path)
        self.texts = Texts(db)
        self.builtin: dict[str, Source] = {
            s.id: s
            for s in (
                LocalImages(
                    self._image_folders,
                    self._allow_folders,
                    config.media_dir,
                    lambda names: self.visible(names),
                    self._pictures,
                ),
                AskUser(),
                Plan(),
                Memories(db),
                Guides(db),
                LibraryTools(db, config.library_dir, config.media_dir),
                Knowledge(db, config.library_dir),
                Files(db),
                Web(db),
            )
        }

    async def _image_folders(self, chat_id: str) -> list[str]:
        return await self.db.run(store.image_folders, chat_id)

    async def _allow_folders(self, chat_id: str, folders: list[str]) -> None:
        await self.db.run(store.allow_folders, chat_id, folders)

    async def _pictures(self, chat_id: str, ids: list[str]) -> dict[str, list[dict[str, Any]]]:
        """What ids of pictures stand for in this chat, with what is kept of how each was made."""
        who = users.current()

        def look(c):
            out: dict[str, list[dict[str, Any]]] = {}
            for id in ids:
                if id.startswith("#lib:"):
                    try:
                        with library.on(c, library.open_to(c, chat_id, who.id if who else "")):
                            item = library.find(c, id.removeprefix("#lib:"))
                        out[id] = (
                            [{"id": id, "label": item["path"], "url": item["url"], "how": library.how_made(item)}]
                            if item["url"]
                            else []
                        )
                    except store.NotFound:
                        continue
                    continue
                for m in tags.meant(c, chat_id, id):
                    kept = library.made_of(c, chat_id, [url for _, url in m["images"]])
                    out[id] = [
                        {
                            "id": f"#{tag}",
                            "label": m["extra"]["label"],
                            "url": url,
                            "how": library.how_made({"made": kept.get(url)}),
                        }
                        for tag, url in m["images"]
                    ]
            return out

        return await self.db.run(look)

    async def visible(self, names: set[str]) -> set[str]:
        """Which of these pictures the user at hand may see. The app puts its own check here."""
        return set()

    def get(self, id: str) -> Source | None:
        return self.builtin.get(id) or self.host.servers.get(id)

    def originals(self, id: str) -> dict[str, str]:
        """What an MCP server tells the model, as it says it."""
        server = self.host.servers.get(id)
        return {"notes": server.notes(), **of_tools(server.tools())} if server else {}

    def _options(self, options: dict[str, Any], id: str) -> Options:
        """What the user chose for a source. One that reaches out of this computer is off until they turn it on."""
        off = getattr(self.builtin.get(id), "off_at_first", False)
        return Options.of({**({"enabled": False} if off else {}), **options.get(id, {})})

    def default(self, server: str | None, tool: str | None) -> str:
        """Whether a tool asks before it runs, as long as the user has not chosen."""
        source = self.builtin.get(server or "")
        return "allow" if source and any(t.name == tool and t.free for t in source.tools()) else "ask"

    def policy(self, permissions: dict[tuple[str, str], str], chat: dict[str, Any], server: str, tool: str) -> str:
        """ "ask", "allow" or "deny" (the tool is not offered): what the user chose for this chat, else in general."""
        return (
            chat["overrides"].get("tool_policy", {}).get(server, {}).get(tool)
            or permissions.get((server, tool))
            or self.default(server, tool)
        )

    async def offers(self, chat: dict[str, Any], source: str, tool: str) -> bool:
        """Whether this chat may use this tool."""
        options, permissions = await self.db.run(lambda c: (store.server_options(c), store.permissions(c)))
        return (
            any(s.id == source for s, _ in self.for_chat(options, chat))
            and self.policy(permissions, chat, source, tool) != "deny"
        )

    def for_chat(self, options: dict[str, Any], chat: dict[str, Any]) -> list[tuple[Source, Options]]:
        """The sources a chat uses: its own choice, or else those on by default. Only those that the user at hand may use."""
        chosen, out, who = chat.get("servers"), [], users.current()
        for id, source in {**self.builtin, **self.host.servers}.items():
            mine = self._options(options, id)
            if mine.enabled and who and who.may_use(id) and (mine.by_default if chosen is None else id in chosen):
                out.append((source, mine))
        return out

    @staticmethod
    def _masked(config: Any) -> dict[str, Any] | None:
        try:
            return mcp_config.mask(config) if isinstance(config, dict) else None
        except (TypeError, ValueError, AttributeError):
            return None  # Too broken to know what is secret in it.

    async def describe(self) -> dict[str, Any]:
        """Everything the settings page shows. Secrets are masked here, on the server."""
        await self.host.refresh()
        options, permissions, limits = await self.db.run(
            lambda c: (store.server_options(c), store.permissions(c), store.get_settings(c)["answer_limits"])
        )
        rows = []
        for id in [*self.builtin, *self.host.config]:
            mine, source = self._options(options, id), self.get(id)
            config = self.host.config.get(id)
            running = self.host.servers.get(id)
            invalid = self.host.invalid(id) if config is not None else ""
            tools = source.tools() if source else []
            on = [t for t in tools if permissions.get((id, t.name)) != "deny"]
            names = {(t.source, t.name): n for n, t in api_names(tools).items()}
            rows.append(
                {
                    "id": id,
                    "title": source.title if source else id,
                    "kind": "builtin" if id in self.builtin else "mcp",
                    "status": "invalid"
                    if invalid
                    else "off"
                    if not mine.enabled
                    else running.status
                    if running
                    else "ready",
                    "error": invalid or (running.error if running else ""),
                    "output": running.error_output() if running else "",
                    "config": self._masked(config),
                    "enabled": mine.enabled,
                    "by_default": mine.by_default,
                    "use_notes": mine.notes,
                    "loading": mine.loading,
                    "notes": source.notes() if source else "",
                    "texts": self.texts.state(id, self.originals(id)),
                    "tokens": size([definition(names[(t.source, t.name)], self.texts.tool(t)) for t in on])
                    if on
                    else 0,  # Of those that are on.
                    "tools": [
                        {
                            "name": t.name,
                            "description": t.description,
                            "policy": permissions.get((id, t.name)) or ("allow" if t.free else "ask"),
                            "limit": limits.get(f"{id}/{t.name}"),
                        }
                        for t in tools
                    ],
                }
            )
        return {"servers": rows, "problem": self.host.problem, "file": str(self.host.path)}
