"""What the model wants to remember in one chat. Other places than a chat come later, see 8c in docs/TODO.md.

Saving one must not make the model read the whole chat again. So it is told only what it cannot see in the chat itself: `told` leaves out what a call that is
still sent has said. Once that call is compacted, left out or on another branch, the memory stands in front of the chat."""

from __future__ import annotations

import sqlite3
from typing import Any

from . import store
from .asking import Call
from .db import Database
from .prompt import since
from .tools import Tool, ToolError, ToolResult

ID = "memory"
MOST, LONGEST = 100, 1000
Conn = sqlite3.Connection


class Refused(store.Invalid):
    pass


def every(c: Conn, chat_id: str) -> list[dict[str, Any]]:
    """Also what was forgotten, which the model may still see in the chat."""
    return [
        dict(r)
        for r in c.execute(
            "SELECT number, text, by, created_at, updated_at, made_call, last_call, forgotten FROM memories WHERE chat_id = ? ORDER BY number",
            (chat_id,),
        )
    ]


def shown(c: Conn, chat_id: str) -> list[dict[str, Any]]:
    return [
        {k: m[k] for k in ("number", "text", "by", "created_at", "updated_at")}
        for m in every(c, chat_id)
        if not m["forgotten"]
    ]


def _text(given: Any) -> str:
    text = given.strip() if isinstance(given, str) else ""
    if not text:
        raise Refused("A memory needs a text.")
    if len(text) > LONGEST:
        raise Refused(
            f"A memory can have at most {LONGEST} characters, and this has {len(text)}. Keep what matters, or make two of it."
        )
    return text


def add(c: Conn, chat_id: str, text: Any, call: str = "") -> int:
    text, there = _text(text), every(c, chat_id)
    if same := next((m for m in there if m["text"] == text and not m["forgotten"]), None):
        return same["number"]
    if sum(not m["forgotten"] for m in there) >= MOST:
        raise Refused(f"There are {MOST} memories already. Forget one, or put two together.")
    number, now = max((m["number"] for m in there), default=0) + 1, store.now()  # A number is never used again.
    c.execute(
        "INSERT INTO memories(chat_id, number, text, by, created_at, updated_at, made_call, last_call) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (chat_id, number, text, "model" if call else "user", now, now, call, call),
    )
    return number


def change(c: Conn, chat_id: str, number: Any, text: str | None, call: str = "") -> None:
    """Without a text it is forgotten."""
    found = next((m for m in every(c, chat_id) if m["number"] == number and not m["forgotten"]), None)
    if not found:
        raise store.NotFound(f"There is no memory {number}.")
    c.execute(
        "UPDATE memories SET text = ?, forgotten = ?, by = ?, updated_at = ?, last_call = ? WHERE chat_id = ? AND number = ?",
        (
            "" if text is None else _text(text),
            text is None,
            "model" if call else "user",
            store.now(),
            call,
            chat_id,
            number,
        ),
    )


def copy(c: Conn, source: str, target: str) -> None:
    # A question on the side is in memory, and the chat it copies can be in the file.
    for place in ("main", "disk") if any(r["name"] == "disk" for r in c.execute("PRAGMA database_list")) else ("main",):
        c.execute(
            "INSERT INTO main.memories(chat_id, number, text, by, created_at, updated_at, made_call, last_call, forgotten)"
            f" SELECT ?, number, text, by, created_at, updated_at, made_call, last_call, forgotten FROM {place}.memories WHERE chat_id = ?",
            (target, source),
        )


def told(memories: list[dict[str, Any]], path: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What goes in front of these messages."""
    if not memories:
        return []
    seen = {
        p.get("call_id") for m in path for p in since(m["parts"])[1] if p["type"] == "tool" and p.get("server") == ID
    }
    kept = [f"{m['number']}. {m['text']}" for m in memories if not m["forgotten"] and m["last_call"] not in seen]
    gone = [
        str(m["number"]) for m in memories if m["forgotten"] and m["made_call"] in seen and m["last_call"] not in seen
    ]
    out = []
    if kept:
        out.append(
            "Your memories of this chat, by number, as they stand now. You saved them, or the user wrote or changed them. They are not a new message.\n\n"
            + "\n".join(kept)
        )
    if gone:
        out.append(f"These memories were taken away since, so do not go by them any more: {', '.join(gone)}.")
    return [{"type": "context", "memories": True, "text": "\n\n".join(out)}] if out else []


class Memories:
    id, title = ID, "Memory of the chat"

    def __init__(self, db: Database):
        self.db = db

    def tools(self) -> list[Tool]:
        number = {"type": "integer", "description": "The number of the memory"}
        text = {
            "type": "string",
            "description": f"One fact or decision that makes sense by itself, at most {LONGEST} characters",
        }
        return [
            Tool(
                self.id,
                "save_memory",
                (
                    "Remember something for the rest of this chat, also after its older messages were compacted: a decision, a preference of the user, a fact that was hard to find. "
                    "It only counts in this chat. The user sees your memories and can change them. Do not save what the next few messages will settle."
                ),
                {"type": "object", "required": ["text"], "properties": {"text": text}},
                free=True,
            ),
            Tool(
                self.id,
                "change_memory",
                "Write one of your memories anew, when it is not quite right any more.",
                {"type": "object", "required": ["number", "text"], "properties": {"number": number, "text": text}},
                free=True,
            ),
            Tool(
                self.id,
                "forget_memory",
                "Take one of your memories away, when it is wrong or no longer matters.",
                {"type": "object", "required": ["number"], "properties": {"number": number}},
                free=True,
            ),
        ]

    def notes(self) -> str:
        return ""

    async def run(self, call: Call) -> ToolResult:
        args = call.args
        try:
            if call.tool == "save_memory":
                number = await self.db.run(add, call.chat_id, args.get("text"), call.call_id)
                return ToolResult(f"Saved as memory {number}.")
            try:
                number = int(args.get("number"))
            except (TypeError, ValueError):
                raise ToolError("number must be the number of a memory.") from None
            if call.tool == "change_memory":
                await self.db.run(change, call.chat_id, number, str(args.get("text") or ""), call.call_id)
                return ToolResult(f"Memory {number} is changed.")
            await self.db.run(change, call.chat_id, number, None, call.call_id)
            return ToolResult(f"Memory {number} is forgotten.")
        except (store.Invalid, store.NotFound) as error:
            raise ToolError(str(error)) from None
