"""Tools and where they come from. The agent loop only knows this file, never MCP."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol

NAME_LIMIT = 64  # The API's limit for a function name.
NOTES_LIMIT = 2000
LINE_LIMIT = 140
CHARS_PER_TOKEN = 3.7


class ToolError(Exception):
    """A failure the model should be told about. `data` is kept with the call, as `ToolResult.data` is."""

    def __init__(self, text: str = "", data: Any = None):
        super().__init__(text)
        self.data = data


@dataclass(frozen=True)
class Tool:
    source: str
    name: str
    description: str
    schema: dict[str, Any]
    needs_vision: bool = False  # Only offered to models that can see.
    free: bool = False  # Runs without asking until the user says otherwise. Only for tools of the app itself that can do no harm.


@dataclass
class ToolResult:
    text: str
    images: list[tuple[bytes, str]] = field(default_factory=list)  # Data and media type.
    error: bool = False
    captioned: bool = False  # The text already says what each image is.
    whole: bool = False  # The source has made sure that it fits, so it is not cut to the limit in the settings.
    again: str = ""  # What this is, such as "guide: visual-cards", if the model can get the same at any time. Notes that replace old messages then only name it, see compaction.py.
    data: Any = None  # Kept with the call for the page, and given to the next call of this source as `Call.data`.


class Source(Protocol):
    """Anything that offers tools: an MCP server, or part of the app itself."""

    id: str
    title: str

    # `patient = True` leaves out the limit for how long a tool may take, for one that waits for the model itself.

    def tools(self) -> list[Tool]: ...
    def notes(self) -> str: ...
    async def call(self, tool: str, args: dict[str, Any]) -> ToolResult: ...


@dataclass
class Options:
    """What the user chose for one source."""

    enabled: bool = True
    by_default: bool = True  # Used by chats that have not made their own choice.
    notes: bool = True
    loading: str = "auto"  # auto, always or demand

    @classmethod
    def of(cls, stored: dict[str, Any] | None) -> Options:
        return cls(**{k: v for k, v in (stored or {}).items() if k in cls.__dataclass_fields__})


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", text).lower()).strip("_") or "x"


def api_names(tools: Iterable[Tool]) -> dict[str, Tool]:
    """Names for the API, in a fixed order. LM Studio turns names into snake_case, so they start that way."""
    out: dict[str, Tool] = {}
    for tool in sorted(tools, key=lambda t: (t.source, t.name)):
        name = f"{_slug(tool.source)}__{_slug(tool.name)}"
        if len(name) > NAME_LIMIT or name in out:
            tag = hashlib.sha256(f"{tool.source}\0{tool.name}".encode()).hexdigest()[:6]
            name = f"{name[:NAME_LIMIT - 7]}_{tag}"
        out[name] = tool
    return dict(sorted(out.items()))


def definition(name: str, tool: Tool) -> dict[str, Any]:
    schema = tool.schema if tool.schema.get("type") == "object" else {"type": "object", "properties": {}}
    # Sorted keys, so a server that shuffles them does not make the model reread the chat.
    schema = json.loads(json.dumps(schema, sort_keys=True))
    return {"type": "function", "function": {"name": name, "description": tool.description, "parameters": schema}}


def size(definitions: list[dict]) -> int:
    return round(len(json.dumps(definitions, ensure_ascii=False)) / CHARS_PER_TOKEN)


# --- on demand ------------------------------------------------------------

DESCRIBE = {"type": "function", "function": {
    "name": "describe_tools",
    "description": "Get the full description and arguments of tools from the on-demand list. Do this before use_tool.",
    "parameters": {"type": "object", "required": ["names"], "properties": {
        "names": {"type": "array", "items": {"type": "string"}, "description": "Tool names from the list"}}},
}}
USE = {"type": "function", "function": {
    "name": "use_tool",
    "description": "Run a tool from the on-demand list. Call describe_tools first to learn its arguments.",
    "parameters": {"type": "object", "required": ["name", "arguments"], "properties": {
        "name": {"type": "string", "description": "Tool name from the list"},
        "arguments": {"type": "object", "description": "The arguments that tool describes"}}},
}}


@dataclass(frozen=True)
class SourceView:
    id: str
    title: str
    notes: str
    loading: str
    names: dict[str, Tool]


class Toolbox:
    """The tools of one chat, split into those sent in full and those listed by name."""

    def __init__(self, sources: list[tuple[Source, Options]], denied: set[tuple[str, str]], context_length: int | None, vision: bool = True):
        chosen = [(s, o, [t for t in s.tools() if (s.id, t.name) not in denied and (vision or not t.needs_vision)]) for s, o in sources]
        self.all = api_names(t for _, _, tools in chosen for t in tools)
        views = {}
        for source, options, tools in chosen:
            if tools:
                names = {n: t for n, t in self.all.items() if t.source == source.id}
                # Third-party text must not be able to close its own block and pose as the app.
                notes = re.sub(r"</?\s*server", "", source.notes(), flags=re.I).strip()[:getattr(source, "notes_limit", NOTES_LIMIT)] if options.notes else ""
                views[source.id] = SourceView(source.id, source.title, notes, options.loading, names)
        self.views = [views[key] for key in sorted(views)]
        self.on_demand = self._pick_on_demand(context_length)

    def _pick_on_demand(self, context_length: int | None) -> set[str]:
        """Explicit choices, then the largest sources until the rest fits in a tenth of the context."""
        sizes = {v.id: size([definition(n, t) for n, t in v.names.items()]) for v in self.views}
        picked = {v.id for v in self.views if v.loading == "demand"}
        budget = (context_length or 32768) // 10
        for view in sorted(self.views, key=lambda v: (-sizes[v.id], v.id)):
            if sum(n for id, n in sizes.items() if id not in picked) <= budget:
                break
            if view.loading == "auto":
                picked.add(view.id)
        return picked

    def definitions(self) -> list[dict[str, Any]]:
        full = [definition(n, t) for n, t in self.all.items() if t.source not in self.on_demand]
        return full + ([DESCRIBE, USE] if self.on_demand else [])

    def notes(self) -> str:
        return "\n\n".join(f'<server name="{v.title}">\n{v.notes}\n</server>' for v in self.views if v.notes)

    def catalogue(self) -> str:
        blocks = []
        for view in self.views:
            if view.id in self.on_demand:
                lines = [f"{view.title}:"]
                for name, tool in view.names.items():
                    first = (tool.description.strip().splitlines() or [""])[0]
                    lines.append(f"- {name}: {first[:LINE_LIMIT]}")
                blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    def describe(self, names: Any) -> str:
        names = [names] if isinstance(names, str) else names
        if not isinstance(names, list) or not names:
            raise ToolError("names must be a list of tool names from the on-demand list.")
        out = []
        for name in names:
            tool = self.all.get(str(name))
            out.append(definition(name, tool)["function"] if tool else {"name": str(name), "error": "There is no such tool."})
        return json.dumps(out, ensure_ascii=False)

    def resolve(self, name: str, args: dict[str, Any]) -> tuple[Tool, dict[str, Any]]:
        """The real tool and arguments behind a call, also when it went through use_tool."""
        if name == "use_tool" and self.on_demand:
            name, args = str(args.get("name", "")), args.get("arguments", {})
            args = parse_args(args) if isinstance(args, str) else args
            if not isinstance(args, dict):
                raise ToolError("arguments must be an object.")
        tool = self.all.get(name)
        if not tool:
            raise ToolError(f"There is no tool called {name!r}.")
        return tool, args


def parse_args(raw: str) -> dict[str, Any]:
    if not raw.strip():
        return {}
    try:
        value = json.loads(raw)
    except ValueError as error:
        raise ToolError(f"The arguments are not valid JSON ({error}). Send them again as one JSON object.") from None
    if not isinstance(value, dict):
        raise ToolError("The arguments must be one JSON object.")
    return value


def cut(text: str, limit: int) -> tuple[str, int | None]:
    """The text the model gets, and the full length if some was left out."""
    if len(text) <= limit:
        return text, None
    return f"{text[:limit]}\n\n[Cut here: this is the first {limit:,} of {len(text):,} characters.]", len(text)
