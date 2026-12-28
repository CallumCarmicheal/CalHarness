"""What a chat is, worked out from the events of the server. No screen in here. The same steps as useChat.ts and tree.ts of the page."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any

Message = dict[str, Any]
# Everything a terminal could take for a command, and marks that turn the direction of text around. Text of tools and models is not trusted.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def clean(text: Any) -> str:
    return _CONTROL.sub("", str(text).replace("\r\n", "\n").replace("\r", "\n")).replace("\t", "    ")


def one_line(text: Any, most: int = 200) -> str:
    text = " ".join(clean(text).split())
    return text if len(text) <= most else text[:most - 1] + "…"


def path_of(messages: list[Message], leaf: str | None) -> list[Message]:
    """From the first message down to the one that is open."""
    known, out, seen = {m["id"]: m for m in messages}, [], set()
    while leaf in known and leaf not in seen:
        seen.add(leaf)
        out.append(known[leaf])
        leaf = known[leaf]["parent_id"]
    return out[::-1]


def versions_of(messages: list[Message]) -> dict[str, list[str]]:
    beside: dict[str | None, list[str]] = defaultdict(list)
    for m in messages:
        beside[m["parent_id"]].append(m["id"])
    return {m["id"]: beside[m["parent_id"]] for m in messages}


def text_of(message: Message) -> str:
    return "\n\n".join(p["text"] for p in message["parts"] if p.get("type") == "text" and p.get("text"))


class Chat:
    """The open chat. `take` says what an event changed: everything, one message, or something around it."""

    def __init__(self) -> None:
        self.info: dict[str, Any] = {}
        self.messages: list[Message] = []
        self.queue: list[dict[str, Any]] = []
        self.running: str | None = None
        self.compacting: dict[str, Any] | None = None
        self._by_id: dict[str, Message] = {}

    @property
    def path(self) -> list[Message]:
        return path_of(self.messages, self.info.get("active_leaf_id"))

    def take(self, event: dict[str, Any]) -> tuple[str, Message | None]:
        kind = event.get("type")
        if kind == "state":
            self.info, self.messages, self.queue = event["chat"], event["messages"], event["queue"]
            self.running, self.compacting = event["running"], event.get("compacting")
            self._by_id = {m["id"]: m for m in self.messages}
            return "all", None
        message = self._by_id.get(event.get("message_id", ""))
        if kind == "notes":
            return "around", None
        if not message:
            return kind or "", None
        parts = message["parts"]
        if kind == "delta":
            at = event["index"]
            if at < len(parts) and parts[at].get("type") in ("text", "reasoning"):
                parts[at] = {**parts[at], "text": parts[at]["text"] + event["text"]}
            else:
                self._put(parts, at, {"type": event["kind"], "text": event["text"]})
            return "message", message
        if kind == "part":
            self._put(parts, event["index"], event["part"])
            return "message", message
        if kind == "phase":
            message["phase"], message["reading"] = event["phase"], event.get("reading")
            return "around", message
        if kind == "size":
            message["size"] = event["size"]
            return "around", message
        return kind or "", message

    @staticmethod
    def _put(parts: list[dict[str, Any]], at: int, part: dict[str, Any]) -> None:
        while len(parts) <= at:
            parts.append({"type": "text", "text": ""})
        parts[at] = part

    @property
    def waiting(self) -> dict[str, Any] | None:
        """The first call that waits for the user."""
        message = self._by_id.get(self.running or "")
        return next((p for p in message["parts"] if p.get("type") == "tool" and p.get("status") == "approval"), None) if message else None


def brief(input: Any) -> str:
    """What a call was given, on one line."""
    if not isinstance(input, dict):
        return one_line(input or "")
    said = (v if isinstance(v, str) else " · ".join(v) if isinstance(v, list) and all(isinstance(x, str) for x in v) else json.dumps(v, ensure_ascii=False) for v in input.values() if v not in ("", None))
    return one_line(", ".join(said), 160)


def duration(seconds: float | None) -> str:
    if seconds is None:
        return ""
    if seconds < 1:
        return "under 1 s"
    if seconds < 60:
        return f"{seconds:.0f} s"
    return f"{int(seconds // 60)} min {int(seconds % 60)} s"


def tokens(count: float) -> str:
    return f"{count:.0f}" if count < 1000 else f"{count / 1000:.1f}K" if count < 10_000 else f"{count / 1000:.0f}K"
