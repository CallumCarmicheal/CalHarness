"""The user's own words for what a plugin or an MCP server tells the model: something before or after a text, or another one in its place.

They are kept in the database and never in the files of the plugin, so a new version meets no changed file. Each is kept with the original it was written
for. When that changes later, both are there to compare and to merge. Which texts there are is a fixed list: what a plugin says about itself, the notes of
a server, and the descriptions of tools and their arguments. Names, types and permissions are not among them."""

from __future__ import annotations

import copy
import dataclasses
import difflib
from typing import Any

from . import store
from .store import Invalid
from .tools import CHARS_PER_TOKEN, Tool

HOW = ("before", "after", "replace")
LONGEST = 200_000
KEPT = 10  # Earlier versions of each.
KEY = "own_texts"  # In the table of settings: source -> key -> {"how", "text", "base", "at", "earlier": [{"how", "text", "at"}]}


def plain(text: str) -> str:
    """What is left of a text when only spaces and line ends differ."""
    return "\n".join(line.rstrip() for line in text.strip().splitlines())


def joined(own: dict[str, Any] | None, original: str) -> str:
    if not own or not own["how"]:  # Back to the original, and only its earlier versions are kept.
        return original
    if own["how"] == "replace":
        return own["text"]
    parts = [own["text"].strip("\n"), original.strip("\n")]
    return "\n\n".join(p for p in (parts if own["how"] == "before" else reversed(parts)) if p)


def changes(before: str, after: str) -> str:
    return "\n".join(list(difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=2))[2:])


@dataclasses.dataclass
class Region:
    """A place where a text is not the same in all three versions."""

    kind: str  # mine: only the user changed it. new: only the original did. same: both, alike. conflict: both, differently.
    line: int  # Where it starts in the original the user's text was written for, from 1.
    old: list[str]
    mine: list[str]
    new: list[str]


def regions(base: str, mine: str, new: str) -> tuple[list[str], list[Region]]:
    """A three-way comparison: the lines of the old original, and every place where one side or both changed it."""
    old, sides = base.splitlines(), [mine.splitlines(), new.splitlines()]
    edits = sorted(
        (
            (a, b, side, lines[c:d])
            for side, lines in enumerate(sides)
            for tag, a, b, c, d in difflib.SequenceMatcher(None, old, lines, autojunk=False).get_opcodes()
            if tag != "equal"
        ),
        key=lambda e: e[:3],
    )
    groups: list[list[tuple[int, int, int, list[str]]]] = []
    end = -1
    for edit in edits:
        if groups and edit[0] <= end:  # Also when they only touch: nobody can say in which order they belong.
            groups[-1].append(edit)
        else:
            groups.append([edit])
        end = max(end, edit[1]) if len(groups[-1]) > 1 else edit[1]
    out = []
    for group in groups:
        first, last = group[0][0], max(e[1] for e in group)
        texts = []
        for side in (0, 1):
            lines, at = [], first
            for a, b, whose, now in group:
                if whose == side:
                    lines += [*old[at:a], *now]
                    at = b
            texts.append(lines + old[at:last])
        who = {e[2] for e in group}
        kind = ("mine" if who == {0} else "new") if len(who) == 1 else "same" if texts[0] == texts[1] else "conflict"
        out.append(Region(kind, first + 1, old[first:last], *texts))
    return old, out


def merged(base: str, mine: str, new: str, conflicts: str | None = None) -> str | None:
    """Both changes in one text. Where they touch the same lines `conflicts` says whose count, "mine" or "new". Without it there is no such text then."""
    old, found = regions(base, mine, new)
    out, at = [], 0
    for r in found:
        if r.kind == "conflict" and not conflicts:
            return None
        out += [
            *old[at : r.line - 1],
            *(r.new if r.kind == "new" or r.kind == "conflict" and conflicts == "new" else r.mine),
        ]
        at = r.line - 1 + len(r.old)
    return "\n".join(out + old[at:])


def of_tools(tools: list[Tool]) -> dict[str, str]:
    """The texts of tools, by their keys."""
    out = {}
    for t in tools:
        out[f"tool/{t.name}"] = t.description
        fields = t.schema.get("properties")
        out |= {
            f"tool/{t.name}/{name}": str(f.get("description") or "")
            for name, f in (fields if isinstance(fields, dict) else {}).items()
            if isinstance(f, dict)
        }
    return out


class Texts:
    def __init__(self, db):
        self.db = db
        self.own: dict[str, dict[str, dict[str, Any]]] = {}

    async def load(self) -> None:
        self.own = await self.db.run(store.get_value, KEY, {})

    # --- where they are used ---

    def of(self, source: str, key: str, original: str) -> str:
        return joined(self.own.get(source, {}).get(key), original)

    def in_tool(self, source: str, name: str, description: str, schema: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        mine = self.own.get(source)
        if not mine:
            return description, schema
        at = f"tool/{name}"
        fields = schema.get("properties")
        for field in fields if isinstance(fields, dict) else ():
            own = mine.get(f"{at}/{field}")
            if own and isinstance(fields[field], dict):
                schema = schema if schema.get("_own") else {**copy.deepcopy(schema), "_own": True}
                schema["properties"][field]["description"] = joined(own, str(fields[field].get("description") or ""))
        return joined(mine.get(at), description), {k: v for k, v in schema.items() if k != "_own"}

    def tool(self, tool: Tool) -> Tool:
        description, schema = self.in_tool(tool.source, tool.name, tool.description, tool.schema)
        return (
            tool
            if description == tool.description and schema is tool.schema
            else dataclasses.replace(tool, description=description, schema=schema)
        )

    def state(self, source: str, originals: dict[str, str]) -> dict[str, int]:
        """For the lists of plugins and servers."""
        return {
            "own": sum(own["how"] != "" for own in self.own.get(source, {}).values()),
            "changed": self.changed(source, originals),
        }

    # --- for the page ---

    def changed(self, source: str, originals: dict[str, str]) -> int:
        """How many of the user's texts were written for another original than there is now."""
        return sum(
            own["how"] != "" and key in originals and plain(own["base"]) != plain(originals[key])
            for key, own in self.own.get(source, {}).items()
        )

    def rows(self, source: str, originals: dict[str, str]) -> list[dict[str, Any]]:
        mine, out = self.own.get(source, {}), []
        for key in [*originals, *(k for k in mine if k not in originals and mine[k]["how"])]:
            own, now = mine.get(key), originals.get(key)
            text = joined(own, now or "")
            row = {
                "key": key,
                "original": now,
                "how": own["how"] if own else "",
                "text": own["text"] if own else "",
                "result": text,
                "tokens": round(len(text) / CHARS_PER_TOKEN),
                "earlier": own.get("earlier", []) if own else [],
            }
            if own and own["how"] and now is not None and plain(own["base"]) != plain(now):
                row |= {
                    "base": own["base"],
                    "changes": changes(own["base"], now),
                    "merged": merged(own["base"], own["text"], now) if own["how"] == "replace" else None,
                }
            out.append(row)
        return out

    async def save(self, source: str, key: str, original: str | None, how: Any, text: Any) -> None:
        """`how` empty: back to the original. The user's text is then among the earlier ones until another one is saved."""
        if how not in ("", *HOW):
            raise Invalid(f"how is one of {', '.join(HOW)}, or empty for the original")
        if how and (not isinstance(text, str) or not text.strip() or len(text) > LONGEST):
            raise Invalid(f"text is some text of at most {LONGEST} characters")
        if how and original is None:
            raise Invalid("The plugin or server has no such text any more")

        def write(c):
            all_ = store.get_value(c, KEY, {})
            before = all_.get(source, {}).get(key)
            earlier = (
                [{k: before[k] for k in ("how", "text", "at")}]
                if before and before["how"] and (before["how"], before["text"]) != (how, text)
                else []
            ) + (before.get("earlier", []) if before else [])
            mine = {**all_.get(source, {})}
            mine.pop(key, None)
            if how or earlier:
                mine[key] = {
                    "how": how,
                    "text": text if how else "",
                    "base": original or "",
                    "at": store.now(),
                    "earlier": earlier[:KEPT],
                }
            all_ = {**{s: v for s, v in all_.items() if s != source}, **({source: mine} if mine else {})}
            store.put_value(c, KEY, all_)
            return all_

        self.own = await self.db.run(write)

    async def seen(self, source: str, key: str, original: str) -> None:
        """The user knows the new original and leaves their own text as it is."""

        def write(c):
            all_ = store.get_value(c, KEY, {})
            if key in all_.get(source, {}):
                all_[source][key]["base"] = original
                store.put_value(c, KEY, all_)
            return all_

        self.own = await self.db.run(write)
