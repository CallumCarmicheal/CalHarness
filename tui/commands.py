"""Finding commands, for the palette and for what begins with a slash. The same order as commands.ts and slash.ts of the page."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from typing import Any

MODES = {
    "": "Everything but messages",
    ">": "Commands",
    "@": "Chats, by title",
    "#": "Messages, in all chats",
    "?": "This list",
}


@dataclass
class Command:
    id: str
    group: str
    title: str
    run: Callable[[], Any] | None = None
    hint: str = ""
    keys: str = ""
    words: str = ""
    slash: list[str] = field(default_factory=list)
    on: bool | None = None
    switch: bool = False  # It is turned on and off. Otherwise `on` marks what is chosen now.
    off: str = ""  # Why it cannot be used now.
    quiet: bool = False  # Only when something is typed.
    list: Callable[[], list[Command]] | None = None  # A second list.
    ask: Callable[[str], Awaitable[Any]] | None = None  # Needs a text first.
    placeholder: str = ""
    empty: bool = False  # Also runs with no text.
    files: bool = False  # What goes along with a message can go along with it.
    mark: str = ""  # A colour in front of it.
    insert: str = ""  # Not a command: what is written for it after a # or an @.


def plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def fit(command: Command, words: list[str]) -> float | None:
    """Lower is better, None is not at all. Every word has to be in it."""
    title, rest, total = plain(command.title), plain(f"{command.group} {command.words} {command.hint}"), 0.0
    for word in words:
        at = title.find(word)
        if at == 0:
            continue
        if at > 0:
            total += 2 if title[at - 1].isalnum() else 1
        elif word in rest:
            total += 4
        else:
            return None
    return total + len(title) / 1000


def find(
    commands: list[Command], query: str, recent: list[str] | None = None, most: int = 7
) -> list[tuple[str, list[Command]]]:
    recent = recent or []
    words, groups = plain(query).split(), {}

    def add(name: str, c: Command) -> None:
        if len(groups.setdefault(name, [])) < most:
            groups[name].append(c)

    if not words:
        used = [c for id in recent for c in commands if c.id == id and not c.off][:4]
        for c in used:
            add("Used last", c)
        for c in commands:
            if not c.quiet and c not in used:
                add(c.group, c)
    else:
        rated = [
            (at - 0.5 * (c.id in recent) + 3 * bool(c.off) + 1.5 * c.quiet, i, c)
            for i, c in enumerate(commands)
            if (at := fit(c, words)) is not None
        ]
        for *_, c in sorted(rated, key=lambda r: r[:2]):
            add(c.group, c)
    return list(groups.items())


def in_mode(commands: list[Command], mode: str) -> list[Command]:
    if mode == "@":
        return [replace(c, quiet=False) for c in commands if c.group == "Chats"]
    if mode == ">":
        return [c for c in commands if c.group != "Chats"]
    return [] if mode in "#?" and mode else commands


def matching(commands: list[Command], query: str) -> list[Command]:
    """Best first: the name, another name for it, then words of what it does."""
    q = plain(query)

    def rank(c: Command) -> int:
        name, *others = c.slash
        if name == q:
            return 0
        if q in others or q and name.partition(":")[2] == q:
            return 1
        if name.startswith(q):
            return 2
        if any(o.startswith(q) for o in others):
            return 3
        return 4 if len(q) > 1 and any(w.startswith(q) for w in re.split(r"\W+", plain(f"{c.title} {c.words}"))) else 9

    rated = [(rank(c), i, c) for i, c in enumerate(commands) if c.slash]
    return [c for at, _, c in sorted(rated, key=lambda r: r[:2]) if at < 9]


_SLASH = re.compile(r"/([^\W\d][\w-]*(?::[\w-]*)?|)(\s[\s\S]*)?")


def read_slash(text: str) -> tuple[str, str | None] | None:
    """The name and what follows it. None for a message: `/usr/bin`, `and/or`, or with a space before it. A slash and a word is never a message, also when there is no such command."""
    found = _SLASH.fullmatch(text)
    if not found or not found[1] and found[2]:
        return None
    return found[1], None if found[2] is None else found[2][1:]
