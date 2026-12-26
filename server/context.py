"""What the model is told besides the chat itself. The reasons are in docs/CONTEXT.md.

The baseline is the system message. It must come out identical for the same settings, because one
changed character makes the model reread everything after it. So nothing that varies by itself, such
as the time, may go in it. Those facts belong in the turn context, on the newest user message.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import Any

from .config import ROOT

PROMPTS = ROOT / "server" / "prompts"
TIME_EVERY = 60 * 60  # Seconds in a chat before the time is worth repeating.
CHARS_PER_TOKEN = 3.7

MODES = {
    "auto": (
        "Write normal markdown for ordinary answers. Use an openui-lang block when a table, chart, image set, "
        "form or similar shows the answer better than text, or when the user asks for one. You may write "
        "markdown before and after a block. Do not use a block for conversation, stories or plain code."
    ),
    "always": (
        "Write every final reply as exactly one openui-lang block, with nothing before or after it. "
        "Put ordinary prose in TextContent."
    ),
}
BASICS = (
    "You are the assistant in a chat app on the user's own computer. The app may put a <context> block at the "
    "start of a user message. The user did not type it. Use it when it helps, and do not mention it."
)


@dataclass
class Source:
    """Everything a section may depend on."""

    settings: dict[str, Any]
    chat: dict[str, Any]

    @property
    def ui_mode(self) -> str:
        return self.chat.get("ui_mode") or self.settings["ui_mode"]

    @property
    def user_prompt(self) -> str:
        own = self.chat.get("system_prompt")
        return own if own is not None else self.settings["system_prompt"]


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    text: str


@cache
def _prompt_file(size: str) -> str:
    return (PROMPTS / f"openui-{size}.txt").read_text(encoding="utf-8").strip()


def _basics(source: Source) -> str:
    return BASICS if source.settings["turn_context"] else ""


def _openui(source: Source) -> str:
    if source.ui_mode == "off":
        return ""
    return _prompt_file(source.settings["openui_prompt"]).replace("{{MODE}}", MODES[source.ui_mode])


# Order matters: the user's own prompt goes last, closest to the chat. A new feature adds a line here.
SECTIONS: list[tuple[str, str, Callable[[Source], str]]] = [
    ("basics", "App basics", _basics),
    ("openui", "OpenUI instructions", _openui),
    ("user", "Your system prompt", lambda source: source.user_prompt.strip()),
]


def baseline(source: Source) -> list[Section]:
    return [Section(id, title, text) for id, title, render in SECTIONS if (text := render(source))]


def system_text(sections: list[Section]) -> str:
    """With only the user's prompt in play, it is sent exactly as written."""
    texts = [s.text for s in sections]
    if len(sections) > 1 and sections[-1].id == "user":
        texts[-1] = f"## Instructions from the user\n\n{texts[-1]}"
    return "\n\n".join(texts)


def fingerprint(sections: list[Section]) -> dict[str, str]:
    return {s.id: hashlib.sha256(s.text.encode()).hexdigest()[:16] for s in sections}


def changed_sections(old: dict[str, str], sections: list[Section]) -> list[str]:
    """Titles of the sections that were added, removed or edited since the last request."""
    new = fingerprint(sections)
    return [title for id, title, _ in SECTIONS if old.get(id) != new.get(id)]


# --- turn context ---------------------------------------------------------

def time_fact(at: datetime) -> str:
    offset = at.strftime("%z")
    return f"Date and time: {at:%A} {at.day} {at:%B %Y, %H:%M} (UTC{offset[:3]}:{offset[3:5]})"


def turn_context(settings: dict[str, Any], path: list[dict], at: datetime | None = None) -> list[dict]:
    """The context part for a new user message below this path, or nothing if no fact is news."""
    if not settings["turn_context"]:
        return []
    at = at or datetime.now().astimezone()
    for message in reversed(path):
        for part in message["parts"]:
            if part["type"] == "context" and part.get("at"):
                last = datetime.fromtimestamp(part["at"], at.tzinfo)
                if last.date() == at.date() and 0 <= at.timestamp() - part["at"] < TIME_EVERY:
                    return []
                return [_part(at)]
    return [_part(at)]


def _part(at: datetime) -> dict[str, Any]:
    return {"type": "context", "at": int(at.timestamp()), "text": time_fact(at)}


# --- sizes ----------------------------------------------------------------

def estimate_tokens(text: str) -> int:
    return round(len(text) / CHARS_PER_TOKEN)
