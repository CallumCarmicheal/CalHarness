"""Guides: longer instructions that are not in the system prompt. The model sees one line about each topic, and looks up what it needs.

Any part of the app can offer some. Add a function to `providers` that gets the settings and the chat and returns its guides, only where they are of use.
A result of a tool leaves the start of the request as it is, so the model does not have to read the whole chat again.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

from . import store
from .asking import Call
from .db import Database
from .tools import Tool, ToolError, ToolResult

ID, READ = "guides", "read"


@dataclass(frozen=True)
class Guide:
    id: str
    about: str  # One line that lets the model decide.
    text: str


Provider = Callable[[dict[str, Any], dict[str, Any]], list[Guide]]


@cache
def _visual() -> list[Guide]:
    """Made by web/scripts/build-prompts.mjs: what the full instructions have and the compact ones do not."""
    made = json.loads((Path(__file__).with_name("prompts") / "openui-guides.json").read_text(encoding="utf-8"))
    return [
        Guide(f"visual-{g['id']}", f"Visual replies: {g['about'][0].lower()}{g['about'][1:]}", g["text"]) for g in made
    ]


def visual(settings: dict[str, Any], chat: dict[str, Any]) -> list[Guide]:
    chat = store.as_allowed(chat, settings)
    off = (chat.get("ui_mode") or settings["ui_mode"]) == "off" or settings["openui_prompt"] != "compact"
    return [] if off else _visual()


@dataclass
class Guides:
    db: Database
    providers: list[Provider] = field(default_factory=lambda: [visual])
    here: list[Guide] | None = None  # Those of one chat.
    id: str = ID
    title: str = "Guides"

    async def in_chat(self, chat: dict[str, Any]) -> Guides:
        settings = await self.db.run(store.settings_for, chat["id"])
        return Guides(self.db, self.providers, [g for give in self.providers for g in give(settings, chat)])

    def tools(self) -> list[Tool]:
        known = _visual() if self.here is None else self.here  # The settings show it without a chat.
        if not known:
            return []
        topics = "\n".join(f"- {g.id}: {g.about}" for g in known)
        return [
            Tool(
                ID,
                READ,
                f"Read a detailed guide before you write something it is about. Ask for all you need at once. One that you still see in this chat need not be read again. Topics:\n{topics}",
                {
                    "type": "object",
                    "required": ["topics"],
                    "properties": {
                        "topics": {
                            "type": "array",
                            "items": {"type": "string", "enum": [g.id for g in known]},
                            "description": "One or more topics",
                        }
                    },
                },
                free=True,
            )
        ]

    def notes(self) -> str:
        return ""

    async def run(self, call: Call) -> ToolResult:
        here = await self.in_chat(await self.db.run(store.get_chat, call.chat_id))
        known, asked = {g.id: g for g in here.here or []}, call.args.get("topics")
        asked = [asked] if isinstance(asked, str) else asked
        found = (
            [known[t] for t in dict.fromkeys(asked) if t in known]
            if isinstance(asked, list) and all(isinstance(t, str) for t in asked)
            else []
        )
        if not found:
            raise ToolError(f"There is no such guide. Topics: {', '.join(known) or 'none in this chat'}.")
        return ToolResult(
            "\n\n".join(f"# {g.id}\n\n{g.text}" for g in found),
            whole=True,
            again=f"guide: {', '.join(g.id for g in found)}",
        )
