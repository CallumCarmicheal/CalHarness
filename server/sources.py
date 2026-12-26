"""All tool sources in one place. A new kind of tool, such as file reading, is added to `builtin`."""

from __future__ import annotations

from typing import Any

from . import mcp_config, store
from .builtin import LocalImages
from .config import Config
from .db import Database
from .mcp_host import McpHost
from .tools import Options, Source, api_names, definition, size


class Sources:
    def __init__(self, db: Database, config: Config):
        self.db = db
        self.host = McpHost(db, config.mcp_path)
        self.builtin: dict[str, Source] = {s.id: s for s in (LocalImages(self._image_folders, config.media_dir),)}

    async def _image_folders(self) -> list[str]:
        return (await self.db.run(store.get_settings))["image_folders"]

    def get(self, id: str) -> Source | None:
        return self.builtin.get(id) or self.host.servers.get(id)

    def for_chat(self, options: dict[str, Any], chat: dict[str, Any]) -> list[tuple[Source, Options]]:
        """The sources a chat uses: its own choice, or else those on by default."""
        chosen, out = chat.get("servers"), []
        for id, source in {**self.builtin, **self.host.servers}.items():
            mine = Options.of(options.get(id))
            if mine.enabled and (mine.by_default if chosen is None else id in chosen):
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
        options, permissions = await self.db.run(lambda c: (store.server_options(c), store.permissions(c)))
        rows = []
        for id in [*self.builtin, *self.host.config]:
            mine, source = Options.of(options.get(id)), self.get(id)
            config = self.host.config.get(id)
            running = self.host.servers.get(id)
            invalid = self.host.invalid(id) if config is not None else ""
            tools = source.tools() if source else []
            on = [t for t in tools if permissions.get((id, t.name)) != "deny"]
            names = {(t.source, t.name): n for n, t in api_names(tools).items()}
            rows.append({
                "id": id,
                "title": source.title if source else id,
                "kind": "builtin" if id in self.builtin else "mcp",
                "status": "invalid" if invalid else "off" if not mine.enabled else running.status if running else "ready",
                "error": invalid or (running.error if running else ""),
                "output": running.error_output() if running else "",
                "config": self._masked(config),
                "enabled": mine.enabled,
                "by_default": mine.by_default,
                "use_notes": mine.notes,
                "loading": mine.loading,
                "notes": source.notes() if source else "",
                "tokens": size([definition(names[(t.source, t.name)], t) for t in on]) if on else 0,  # Of those that are on.
                "tools": [{"name": t.name, "description": t.description, "policy": permissions.get((id, t.name), "ask")} for t in tools],
            })
        return {"servers": rows, "problem": self.host.problem, "file": str(self.host.path)}
