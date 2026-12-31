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
    return text if len(text) <= most else text[: most - 1] + "…"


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
        self.commands: list[dict[str, Any]] = []  # Those that run in the background.
        self.running: str | None = None
        self.compacting: dict[str, Any] | None = None  # The notes that are being written.
        self._by_id: dict[str, Message] = {}

    @property
    def path(self) -> list[Message]:
        return path_of(self.messages, self.info.get("active_leaf_id"))

    def take(self, event: dict[str, Any]) -> tuple[str, Message | None]:
        kind = event.get("type")
        if kind == "state":
            self.info, self.messages, self.queue = event["chat"], event["messages"], event["queue"]
            self.running, self.compacting = event["running"], event.get("compacting")
            self.commands = event.get("commands") or []
            self._by_id = {m["id"]: m for m in self.messages}
            for change in event.get("changes") or []:  # Files, at the message that changed them.
                if message := self._by_id.get(change["message_id"]):
                    message.setdefault("changes", []).append(change)
            for message in [m for m in self.path if m.get("compact")][:-1]:
                message["old_notes"] = True
            return "all", None
        message = self._by_id.get(event.get("message_id", ""))
        if kind == "notes":
            if notes := self.compacting:
                what, text = event["kind"], event.get("text") or ""
                if what == "reading":
                    notes["reading"] = event.get("reading")
                elif what == "retag":
                    notes["thought"], notes["text"] = notes["thought"] + notes["text"], ""
                else:
                    notes["phase"] = "writing" if what == "text" else "thinking"
                    notes["text" if what == "text" else "thought"] += text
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
        return (
            next((p for p in message["parts"] if p.get("type") == "tool" and p.get("status") == "approval"), None)
            if message
            else None
        )


def brief(input: Any) -> str:
    """What a call was given, on one line."""
    if not isinstance(input, dict):
        return one_line(input or "")
    said = (
        v
        if isinstance(v, str)
        else " · ".join(v)
        if isinstance(v, list) and all(isinstance(x, str) for x in v)
        else json.dumps(v, ensure_ascii=False)
        for v in input.values()
        if v not in ("", None)
    )
    return one_line(", ".join(said), 160)


def input_of(part: dict[str, Any]) -> Any:
    """What a call was given, with the title of another chat in place of its id."""
    input = part.get("input") or part.get("args") or {}
    about = part.get("about") or {}
    return {**input, "chat": about["title"]} if about.get("title") and isinstance(input, dict) else input


def duration(seconds: float | None) -> str:
    if seconds is None:
        return ""
    if seconds < 1:
        return "under 1 s"
    if seconds < 60:
        return f"{seconds:.0f} s"
    return f"{int(seconds // 60)} min {int(seconds % 60)} s"


def roughly(seconds: float) -> str:
    """In words, for something that is only guessed. The same as in web/src/lasts.ts."""
    minutes = int(seconds / 60 + 0.5)
    if minutes < 1:
        return "less than a minute"
    parts = ((minutes // 60, "hour"), (minutes % 60, "minute"))
    return "about " + " ".join(f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in parts if n)


def tokens(count: float) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    return f"{count:.0f}" if count < 1000 else f"{count / 1000:.1f}K" if count < 10_000 else f"{count / 1000:.0f}K"


# --- the plan and the goal ---

STATES = {" ": "todo", ">": "now", "x": "done"}
_STEP = re.compile(r"\s*(?:[-*]\s+)?(?:\d+[.)]\s+)?(?:\[([ xX>]?)\]\s*)?(.*?)\s*")


def plan_of(path: list[Message]) -> tuple[str, list[dict[str, Any]]] | None:
    """The plan as it stands, with its id: that of the last call that changed it, or what the user made of it since. The same as `planOf` in PlanBar.tsx."""
    for at in range(len(path) - 1, -1, -1):
        m = path[at]
        calls = [
            p
            for p in m["parts"]
            if p.get("type") == "tool" and p.get("server") == "plan" and (p.get("data") or {}).get("steps")
        ]
        own, last = m.get("plan"), calls[-1]["call_id"] if calls else ""
        found = (
            (f"user:{own['at']}", own["steps"])
            if own and own["after"] == last
            else (last, calls[-1]["data"]["steps"])
            if calls
            else None
        )
        if found:
            # A plan that was finished is over with the next question.
            over = all(s["state"] == "done" for s in found[1]) and any(x["role"] == "user" for x in path[at + 1 :])
            return None if over else found
    return None


def plan_text(steps: list[dict[str, Any]]) -> str:
    signs = {v: k for k, v in STATES.items()}
    return "\n".join(f"[{signs[s['state']]}] {one_line(s['text'], 300)}" for s in steps)


def read_plan(text: str, before: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One step for each line. A step keeps its number when its text is the same, or when only the texts of some were changed."""
    steps: list[dict[str, Any]] = []
    for line in text.split("\n"):
        found = _STEP.fullmatch(line)
        if found and found[2]:
            steps.append({"id": 0, "text": found[2], "state": STATES.get((found[1] or " ").lower(), "todo")})
    left = list(before)
    for s in steps:
        if same := next((b for b in left if one_line(b["text"], 300) == s["text"]), None):
            s["id"] = same["id"]
            left.remove(same)
    new = [s for s in steps if not s["id"]]
    if len(new) == len(left):
        for s, b in zip(new, left):
            s["id"] = b["id"]
    return steps


_PAUSED = {
    "user": "Paused",
    "stopped": "Paused, as you stopped the reply",
    "error": "Paused, as the last turn failed",
    "restart": "Paused, as CalHarness was restarted",
    "stuck": "Paused, as it does not get on",
}


def goal_state(goal: dict[str, Any], running: bool) -> str:
    state = goal["state"]
    if state == "on":
        return "Checks the goal" if not running else "At the limit, sums up" if goal.get("last") else "Working on it"
    if state == "paused":
        return _PAUSED.get(goal.get("why") or "", "Paused")
    return {"done": "Reached", "blocked": "Needs you"}.get(state, f"Stopped at the limit of {goal.get('said')}")


def goes_with(messages: list[Message], message: Message) -> tuple[int, int]:
    """How many versions a message has, and how many messages there are with them and all below them."""
    gone = {m["id"] for m in messages if m["parent_id"] == message["parent_id"]}
    versions, before = len(gone), -1
    while before != len(gone):
        before = len(gone)
        gone |= {m["id"] for m in messages if m["parent_id"] in gone}
    return versions, len(gone)
