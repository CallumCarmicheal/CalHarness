"""What is remembered, on four levels: a workspace, a mount, a folder and a chat. The design and the reasons are in docs/MEMORIES.md.

A chat is given its own memories and those of every level above it that is switched on. Within the budget that is every text. Above it, it is a
headline for each, and the model reads the text of one when it needs it. So nothing is left out without the model knowing.

Saving one must not make the model read the whole chat again. So it is told only what it cannot see in the chat itself: `Known.told` leaves out what a
call that is still sent has said. Once that call is compacted, left out or on another branch, the memory stands in front of the chat."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from . import store, users
from .asking import Ask, Call
from .context import estimate_tokens
from .db import Database
from .prompt import since
from .tools import Tool, ToolError, ToolResult

ID = "memory"
LEVELS = ("workspace", "mount", "folder", "chat")  # From the widest to the nearest.
AT_FIRST = ("workspace", "chat")
LETTERS = {"workspace": "W", "mount": "M", "folder": "F", "chat": "C"}
MOST, LONGEST, HEADLINE = 200, 1000, 100
SHARE = 0.15  # Of the context, at most. A small model needs its room for the work.
MORE = "[…]"  # Ends a line that is only a headline.
FOUND = 30  # Memories that one search gives.
# Tools whose results nobody else wrote. After any other one the user is asked before something is saved above the chat.
OURS = {ID, "user", "plan", "goal", "guides"}
Conn = sqlite3.Connection


class Refused(store.Invalid):
    pass


# --- levels and places ----------------------------------------------------


def levels(c: Conn, workspace: str) -> list[str]:
    """Those that are on. Of one that is off everything is kept, but neither the model nor the lists have it. See also `used`."""
    row = c.execute("SELECT memory_on, memory_levels FROM workspaces WHERE id = ?", (workspace,)).fetchone()
    if not row or not row["memory_on"]:
        return []
    chosen = AT_FIRST if row["memory_levels"] is None else json.loads(row["memory_levels"])
    return [level for level in LEVELS if level in chosen]


def switched_on(c: Conn, workspace: str) -> bool:
    row = c.execute("SELECT memory_on FROM workspaces WHERE id = ?", (workspace,)).fetchone()
    return bool(row and row["memory_on"])


def checked_levels(value: Any) -> str:
    if not isinstance(value, list) or not all(v in LEVELS for v in value):
        raise store.Invalid(f"memory_levels is a list with any of {', '.join(LEVELS)}")
    return json.dumps([level for level in LEVELS if level in value])


@dataclass(frozen=True)
class Place:
    kind: str
    id: str
    name: str
    change: bool = True  # Whether the user at hand may change what is remembered there.
    inherit: bool = True  # Off: it and all that is in it know nothing of what is above.
    contribute: bool = True  # Off: the model may read what is above, but writes nothing there.

    @property
    def apart(self) -> bool:
        """Such a place remembers for itself, also when its level is off: else there would be nowhere to save."""
        return not (self.inherit and self.contribute)

    @property
    def title(self) -> str:
        return "This chat" if self.kind == "chat" else f"{self.kind.capitalize()} “{self.name}”"


def place(kind: str, row: Any, change: bool = True) -> Place:
    """`row` is that of a mount, a folder or a chat."""
    switches = (bool(row[key]) for key in store.MEMORY_SWITCHES)
    return Place(kind, row["id"], row["title" if kind == "chat" else "name"], change, *switches)


def used(c: Conn, workspace: str, among: list[Place]) -> list[Place]:
    """Those whose memories count: of a level that is on, or of a place that keeps to itself."""
    on = levels(c, workspace)
    return [p for p in among if p.kind in on or p.apart] if switched_on(c, workspace) else []


def reach(chain: list[Place]) -> list[Place]:
    """What of a chain, the widest first, its last place gets. What it may only read is marked as such."""
    out, write = [], True
    for p in reversed(chain):
        out.insert(0, p if write else replace(p, change=False))
        if not p.inherit:
            break
        write = write and p.contribute
    return out


def places(c: Conn, chat: dict[str, Any], who: users.Who | None) -> list[Place]:
    """Where the memories of a chat come from, the widest first. Only what counts there, and only what the user at hand may see."""
    access, workspace = users.Access(c, who), chat["workspace_id"]
    chain, seen = [], {chat["id"]}
    if chat.get("temporary") != "chat":  # Such a chat is to leave nothing behind, and starts without knowing anything.
        whole = access.workspace(workspace)
        if whole:
            seen |= {workspace, chat["mount_id"]}
            chain.append(Place("workspace", workspace, access.workspaces[workspace]["name"], whole >= users.FULL))
        if row := c.execute("SELECT * FROM mounts WHERE id = ?", (chat["mount_id"],)).fetchone():
            chain.append(place("mount", row, whole >= users.FULL))
        for f in reversed(store.folders_above(c, chat["folder_id"])):
            may = access.folder(f["id"])
            seen |= {f["id"]} if may else set()
            chain.append(place("folder", f, may >= users.FULL))
    # A place that this user may not see still cuts off what is above it.
    return used(c, workspace, [p for p in reach([*chain, place("chat", chat)]) if p.id in seen])


# --- reading and writing --------------------------------------------------


def _row(row: sqlite3.Row, place: Place) -> dict[str, Any]:
    m = {**dict(row), "always": bool(row["always"]), "kind": place.kind, "place": place.id}
    return {**m, "name": f"{LETTERS[place.kind]}{m['number']}", "headline": m["headline"] or headline(m["text"])}


def of_place(c: Conn, place: Place) -> list[dict[str, Any]]:
    """In a chat also what was forgotten, without its text, as the model may still see it above."""
    find = (
        "SELECT number, headline, text, always, by, created_at, updated_at, made_call, last_call, forgotten FROM memories WHERE chat_id = ? ORDER BY number"
        if place.kind == "chat"
        else "SELECT number, headline, text, always, by, created_at, updated_at, last_call, 0 AS forgotten FROM place_memories WHERE place = ? AND kind = ? ORDER BY number"
    )
    return [_row(r, place) for r in c.execute(find, (place.id,) if place.kind == "chat" else (place.id, place.kind))]


def shown(c: Conn, place: Place) -> list[dict[str, Any]]:
    """For the page."""
    keys = ("name", "number", "kind", "place", "headline", "text", "always", "by", "created_at", "updated_at")
    return [{k: m[k] for k in keys} for m in of_place(c, place) if not m["forgotten"]]


def of_chat(c: Conn, chat_id: str) -> list[dict[str, Any]]:
    """Its own ones, for the page of the chat."""
    chat = store.get_chat(c, chat_id)
    return [m for p in used(c, chat["workspace_id"], [place("chat", chat)]) for m in shown(c, p)]


def headline(text: str) -> str:
    """The first sentence, for a memory that was given none."""
    line = " ".join(text.split())
    if len(line) <= HEADLINE:
        return line
    first = re.split(r"(?<=[.!?;:])\s", line)[0]
    return first if len(first) <= HEADLINE else line[: HEADLINE - 1].rsplit(" ", 1)[0] + "…"


def _text(given: Any) -> str:
    text = given.strip() if isinstance(given, str) else ""
    if not text:
        raise Refused("A memory needs a text.")
    if len(text) > LONGEST:
        raise Refused(
            f"A memory can have at most {LONGEST} characters, and this has {len(text)}. Keep what matters, or make two of it."
        )
    return text


def _headline(given: Any, text: str) -> str:
    line = " ".join(given.split()) if isinstance(given, str) else ""
    return headline(line if line and len(text) > HEADLINE else text)


def _day(at: int) -> str:
    return datetime.fromtimestamp(at / 1000).strftime("%Y-%m-%d")


def add(c: Conn, place: Place, text: Any, line: Any = "", always: bool = False, call: str = "") -> str:
    """Returns the name of the memory, also of one that is there with the same text."""
    text, there = _text(text), of_place(c, place)
    if same := next((m for m in there if m["text"] == text and not m["forgotten"]), None):
        return same["name"]
    if sum(not m["forgotten"] for m in there) >= MOST:
        raise Refused(f"There are {MOST} memories there already. Forget one, or put two together.")
    now, by = store.now(), "model" if call else "user"
    if place.kind == "chat":
        number = max((m["number"] for m in there), default=0) + 1  # A number is never used again.
        c.execute(
            "INSERT INTO memories(chat_id, number, headline, text, always, by, created_at, updated_at, made_call, last_call) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (place.id, number, _headline(line, text), text, int(always), by, now, now, call, call),
        )
    else:
        number = c.execute(
            "INSERT INTO place_memories(kind, place, headline, text, always, by, created_at, updated_at, last_call) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (place.kind, place.id, _headline(line, text), text, int(always), by, now, now, call),
        ).lastrowid
    return f"{LETTERS[place.kind]}{number}"


def find(c: Conn, among: list[Place], name: Any) -> tuple[Place, dict[str, Any]]:
    """By its name, such as W3. A number alone is one of the chat, as they were called before there were levels."""
    match = re.fullmatch(r"([WMFC]?)(\d{1,12})", str(name).strip().upper())
    for place in among if match else ():
        if (LETTERS[place.kind] == "C") == (match[1] in ("", "C")):
            for m in of_place(c, place):
                if m["number"] == int(match[2]) and not m["forgotten"]:
                    return place, m
    raise store.NotFound(f"There is no memory {name}.")


def change(c: Conn, place: Place, number: int, new: dict[str, Any], call: str = "") -> None:
    """`new` has any of text, headline and always."""
    _, now = find(c, [place], f"{LETTERS[place.kind]}{number}")
    text = _text(new["text"]) if "text" in new else now["text"]
    # A new text with an old headline would say two things.
    line = _headline(new.get("headline"), text) if "text" in new or "headline" in new else now["headline"]
    always = new.get("always", now["always"])
    if not isinstance(always, bool):
        raise Refused("always must be true or false")
    table, where = (
        ("memories", "chat_id = ? AND number = ?")
        if place.kind == "chat"
        else ("place_memories", "place = ? AND number = ?")
    )
    c.execute(
        f"UPDATE {table} SET text = ?, headline = ?, always = ?, by = ?, updated_at = ?, last_call = ? WHERE {where}",
        (text, line, int(always), "model" if call else "user", store.now(), call, place.id, number),
    )


def forget(c: Conn, place: Place, number: int, call: str = "") -> None:
    """Of one of a chat its number stays, without a text: the model may still see it above, and is told that it is gone."""
    find(c, [place], f"{LETTERS[place.kind]}{number}")
    if place.kind == "chat":
        c.execute(
            "UPDATE memories SET text = '', headline = '', always = 0, forgotten = 1, updated_at = ?, last_call = ? WHERE chat_id = ? AND number = ?",
            (store.now(), call, place.id, number),
        )
    else:
        c.execute("DELETE FROM place_memories WHERE place = ? AND number = ?", (place.id, number))


def move(c: Conn, source: Place, number: int, target: Place) -> str:
    """Returns its name there. Between places it keeps its number."""
    _, m = find(c, [source], f"{LETTERS[source.kind]}{number}")
    if (source.kind, source.id) == (target.kind, target.id):
        return m["name"]
    if "chat" in (source.kind, target.kind):
        name = add(c, target, m["text"], m["headline"], m["always"])
        forget(c, source, number)
        return name
    if len(of_place(c, target)) >= MOST:
        raise Refused(f"There are {MOST} memories there already.")
    c.execute(
        "UPDATE place_memories SET kind = ?, place = ?, updated_at = ?, last_call = '' WHERE number = ?",
        (target.kind, target.id, store.now(), number),
    )
    return f"{LETTERS[target.kind]}{number}"


def hand_over(c: Conn, kind: str, id: str, to: str, to_id: str) -> None:
    """All memories of a place that is about to go."""
    c.execute("UPDATE place_memories SET kind = ?, place = ? WHERE kind = ? AND place = ?", (to, to_id, kind, id))


def copy(c: Conn, source: str, target: str) -> None:
    # A question on the side is in memory, and the chat it copies can be in the file.
    names = "number, headline, text, always, by, created_at, updated_at, made_call, last_call, forgotten"
    for place in ("main", "disk") if any(r["name"] == "disk" for r in c.execute("PRAGMA database_list")) else ("main",):
        c.execute(
            f"INSERT INTO main.memories(chat_id, {names}) SELECT ?, {names} FROM {place}.memories WHERE chat_id = ?",
            (target, source),
        )


# --- what a chat is given -------------------------------------------------

LEAD = (
    "Your memories: what you or the user saved earlier. They are background, not a new message, and can be out of date. What the user says now counts more, "
    "and of two that disagree the one further down counts."
)


@dataclass
class Known:
    """Everything that is remembered for one chat."""

    places: list[Place] = field(default_factory=list)
    memories: list[dict[str, Any]] = field(default_factory=list)  # The widest level first.
    budget: int = 10**9
    said: set[Any] = field(
        default_factory=set
    )  # Calls of the reply that is being written. What they saved stands there.

    def limit(self, budget: int, context_length: int | None) -> Known:
        self.budget = min(budget, int((context_length or 10**9) * SHARE))
        return self

    def told(self, path: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """What goes in front of these messages."""
        calls = [p for m in path for p in since(m["parts"])[1] if p["type"] == "tool" and p.get("server") == ID]
        seen = {p.get("call_id") for p in calls} | self.said
        lines, missing = self._lines()
        out, last = [], None
        for m in self.memories:
            if m["name"] in lines and (not m["last_call"] or m["last_call"] not in seen):
                if m["place"] != last:
                    last = m["place"]
                    out.append(("\n" if out else "") + next(p.title for p in self.places if p.id == last) + ":")
                out.append(f"{m['name']}. {lines[m['name']]}")
        text = [LEAD, "\n".join(out)] if out else []
        if out and any(line.endswith(MORE) for line in lines.values()) or missing:
            text.append(
                f"A line that ends with {MORE} is only a headline. Read its text with read_memories before you rely on it."
                + (f" {missing} more did not fit here at all. read_memories can search them." if missing else "")
            )
        if gone := self._gone(calls, seen):
            text.append(f"These memories were taken away since, so do not go by them any more: {', '.join(gone)}.")
        return [{"type": "context", "memories": True, "text": "\n\n".join(text)}] if text else []

    def _lines(self) -> tuple[dict[str, str], int]:
        """What is said of each memory, by name, and how many had no room."""
        there = [m for m in self.memories if not m["forgotten"]]
        cost = lambda m, line: estimate_tokens(f"{m['name']}. {line}\n")  # noqa: E731
        full = {m["name"]: m["text"] for m in there}
        if sum(cost(m, m["text"]) for m in there) <= self.budget:
            return full, 0
        # The nearest level and the newest first, for what does not fit is at the end.
        order = sorted(there, key=lambda m: (-LEVELS.index(m["kind"]), -m["updated_at"], -m["number"]))
        lines: dict[str, str] = {}
        left = self.budget
        for m in (m for m in order if m["always"]):
            if (needed := cost(m, m["text"])) <= left - self.budget / 2:
                lines[m["name"]], left = m["text"], left - needed
        for m in (m for m in order if m["name"] not in lines):
            line = m["text"] if m["text"] == m["headline"] else f"{m['headline']} {MORE}"
            if (needed := cost(m, line)) <= left:
                lines[m["name"]], left = line, left - needed
        for m in (m for m in order if lines.get(m["name"], "").endswith(MORE)):
            if (needed := cost(m, m["text"]) - cost(m, lines[m["name"]])) <= left:
                lines[m["name"]], left = m["text"], left - needed
        return lines, len(there) - len(lines)

    def _gone(self, calls: list[dict[str, Any]], seen: set[Any]) -> list[str]:
        """What the messages still show as saved, and is not there any more, or on a level that was switched off."""
        gone = [
            m["name"] for m in self.memories if m["forgotten"] and m["made_call"] in seen and m["last_call"] not in seen
        ]
        there = {m["number"] for m in self.memories if m["kind"] != "chat"}
        named = [n for p in calls for n in (p.get("data") or {}).get("names", []) if not n.startswith("C")]
        taken = {n for p in calls if p.get("tool") == "forget_memory" for n in (p.get("data") or {}).get("names", [])}
        return gone + [n for n in dict.fromkeys(named) if n not in taken and int(n[1:]) not in there]


def known(c: Conn, chat: dict[str, Any], who: users.Who | None) -> Known:
    there = places(c, chat, who)
    return Known(there, [m for p in there for m in of_place(c, p)])


# --- the tools ------------------------------------------------------------

WHEN = (
    "Remember something beyond the messages of this chat. Save when the user asks for it, and when you learn a preference of the user, a decision with its reason, a correction, "
    "or a fact that was hard to find. Look at your memories first: when one is about the same thing, change that one. One fact each, that makes sense by itself, "
    'with real dates and not "yesterday". Do not save what the next few messages settle, what stands in the files anyway, passwords, or private matters such as health '
    "unless the user asks for it. The user sees your memories and can change them."
)
FOR = {
    "workspace": "workspace: what stays true for every chat, such as who the user is and what they like",
    "mount": "mount: facts and decisions on the project in this folder of the computer",
    "folder": "folder: what the chats of this folder are about",
    "chat": "chat: small notes for the rest of this chat, which survive when its older messages are compacted",
}


class Memories:
    """`given` are the levels that the chat at hand has and the user may write to. Without a chat it shows all there is."""

    id, title = ID, "Memory"

    def __init__(self, db: Database, given: tuple[str, ...] = LEVELS):
        self.db, self.given = db, given

    async def in_chat(self, chat: dict[str, Any]) -> Memories:
        there = await self.db.run(places, chat, users.current())
        return Memories(self.db, tuple(level for level in LEVELS if any(p.kind == level and p.change for p in there)))

    def tools(self) -> list[Tool]:
        if not self.given:
            return []
        name = {"type": "string", "description": "The name of the memory, such as W3 or C1"}
        text = {
            "type": "string",
            "description": f"One fact or decision that makes sense by itself, at most {LONGEST} characters",
        }
        line = {
            "type": "string",
            "description": f"Only for a text of more than {HEADLINE} characters: what it says, in at most {HEADLINE}. Often this is all you will see of it",
        }
        level = {
            "type": "string",
            "enum": list(self.given),
            "description": f"Where it counts. {'. '.join(FOR[g] for g in self.given)}. Without it: {self.given[-1]}",
        }

        def tool(name: str, description: str, needed: list[str], /, **properties: Any) -> Tool:
            return Tool(
                ID, name, description, {"type": "object", "required": needed, "properties": properties}, free=True
            )

        return [
            tool("save_memory", WHEN, ["text"], text=text, headline=line, level=level),
            tool(
                "change_memory",
                "Write one of your memories anew, when it is not quite right any more.",
                ["name", "text"],
                name=name,
                text=text,
                headline=line,
            ),
            tool(
                "forget_memory",
                "Take one of your memories away, when it is wrong or no longer matters.",
                ["name"],
                name=name,
            ),
            tool(
                "read_memories",
                "Read the whole text of memories of which you only have the headline, or search all of them.",
                [],
                names={"type": "array", "items": {"type": "string"}, "description": "Their names, such as W3"},
                search={"type": "string", "description": "Words to look for"},
            ),
        ]

    def notes(self) -> str:
        return ""

    async def _on(self, call: Call, work) -> Any:
        who = users.current()

        def look(c):
            return work(c, places(c, store.get_chat(c, call.chat_id), who))

        try:
            return await self.db.run(look)
        except (store.Invalid, store.NotFound) as error:
            raise ToolError(str(error)) from None

    @staticmethod
    def _target(c: Conn, there: list[Place], call: Call) -> tuple[Place, dict[str, Any] | None]:
        """The place that a call would change, and the memory if it is about one."""
        if call.tool == "save_memory":
            mine = [p for p in there if p.change]
            level = call.args.get("level") or (mine[-1].kind if mine else "")
            if found := next((p for p in reversed(mine) if p.kind == level), None):
                return found, None
            names = dict.fromkeys(p.kind for p in mine)
            raise Refused(f"level must be one of: {', '.join(names)}." if names else "Memories are switched off here.")
        place, m = find(c, there, call.args.get("name") or call.args.get("number"))
        if not place.change:
            raise Refused("This memory can be read here, but not changed.")
        return place, m

    async def ask(self, call: Call) -> Ask | None:
        """A page or file can tell the model to remember something, and above the chat that would steer every later one."""
        if call.tool == "read_memories" or not (foreign := set(call.used) - OURS):
            return None
        place, m = await self._on(call, lambda c, there: self._target(c, there, call))
        if place.kind == "chat":
            return None
        what = {"save_memory": "Remember this", "change_memory": "Change this memory", "forget_memory": "Forget this"}
        text = str(call.args.get("text") or (m or {}).get("text") or "")
        return Ask(
            f"{what[call.tool]} for the {place.kind} “{place.name}”? It counts in all its chats, and this reply has read things from elsewhere ({', '.join(sorted(foreign))}).",
            details=[text],
            always=False,
        )

    async def run(self, call: Call) -> ToolResult:
        args = call.args

        def write(c, there):
            place, m = self._target(c, there, call)
            if call.tool == "save_memory":
                name = add(c, place, args.get("text"), args.get("headline"), call=call.call_id)
                return name, f"Saved as {name}, for {'this chat' if place.kind == 'chat' else f'the {place.kind}'}."
            if call.tool == "change_memory":
                new = {"text": args.get("text"), "headline": args.get("headline")}
                change(c, place, m["number"], new, call.call_id)
                return m["name"], f"{m['name']} is changed."
            forget(c, place, m["number"], call.call_id)
            return m["name"], f"{m['name']} is forgotten."

        if call.tool == "read_memories":
            return await self._on(call, lambda c, there: self._read(c, there, args))
        name, text = await self._on(call, write)
        return ToolResult(text, data={"names": [name]})

    @staticmethod
    def _read(c: Conn, there: list[Place], args: dict[str, Any]) -> ToolResult:
        names, words = args.get("names") or [], str(args.get("search") or "").lower().split()
        if isinstance(names, str):
            names = re.findall(r"\w+", names)
        found, missing = [], []
        for name in names:
            try:
                found.append(find(c, there, name)[1])
            except store.NotFound:
                missing.append(str(name))
        if words or not names:
            all_ = [m for p in reversed(there) for m in of_place(c, p) if not m["forgotten"]]
            hits = [(sum(w in f"{m['headline']} {m['text']}".lower() for w in words), m) for m in all_]
            found += [m for n, m in sorted(hits, key=lambda h: -h[0]) if (n or not words) and m not in found]
        lines = [f"{m['name']} ({m['kind']}, {_day(m['updated_at'])}). {m['text']}" for m in found[:FOUND]]
        if len(found) > FOUND:
            lines.append(f"{len(found) - FOUND} more were found. Search with other words for them.")
        if missing:
            lines.append(f"There is no memory {', '.join(missing)}.")
        return ToolResult("\n".join(lines) or "Nothing was found.", data={"names": [m["name"] for m in found[:FOUND]]})
