"""Plan first: the model looks at what it needs and writes a plan, and nothing is changed until the user accepts it.

It is the third way of `approval`, beside "ask" and "auto". What holds a call back is `verdict`, not what the model is told.
A plan is an ordinary reply. Accepting it changes `approval` and starts the turn that carries it out (`Api.accept_plan`).
"""

from __future__ import annotations

from typing import Any

from .tools import Tool

# Tools of the app that change nothing. "*": all of that source. A new tool is refused until it stands here.
LOOKS: dict[str, set[str]] = {
    "user": {"*"},
    "plan": {"*"},
    "goal": {"*"},
    "guides": {"*"},
    "images": {"*"},
    "internet": {"*"},
    "knowledge": {"*"},
    "files": {"list", "read", "search", "commands"},
    "library": {"list_items", "search_items", "view_item", "view_image"},
    "memory": {"read_memories"},
    "chats": {"find", "ask", "run_agent", "agents"},  # An agent has the ways of its chat, so it changes nothing either.
}

ON = (
    "Plan first is on. Look at whatever you need, but change nothing: tools that change something are refused until the user accepts a plan. "
    "Ask when something important is open. When you know enough, end your reply with the plan: what you will change and where, in order, and how you will check it. "
    "The user then accepts it or says what should be different. A question that needs no change is simply answered."
)
ON_AGENT = "Plan first is on in the chat you work for. Look at whatever you need, but change nothing: tools that change something are refused. Report what you found."
OFF = "Plan first is off again. You can make changes now."
ACCEPTED = (
    "The user has accepted your plan. Carry it out now, step by step. Tools that change something can be used again."
)
REFUSED = (
    "Plan first is on, so nothing is changed until the user accepts a plan, and this call was not run. "
    "Do not try another way. Look at what you still need, then end your reply with the plan."
)


def verdict(part: dict[str, Any], tool: Tool | None, of_app: bool) -> str:
    """What becomes of a call: "" as always, "ask" the user in any case, or "no"."""
    source, name = part.get("server") or "", part.get("tool") or ""
    if (
        not of_app
    ):  # Of a tool server or a plugin. Only one that says it changes nothing goes by the user's usual choice.
        return "" if tool and tool.looks else "ask"
    if source == "files" and name == "commands" and (part.get("input") or {}).get("stop"):
        return "no"
    known = LOOKS.get(source, set())
    return "" if "*" in known or name in known else "no"


def notes(settings: dict[str, Any], path: list[dict[str, Any]], agent: bool) -> list[dict[str, Any]]:
    """What the model is told with a new message: each time while it is on, and once when it is off again."""
    if settings["approval"] == "plan":
        return [{"type": "context", "text": ON_AGENT if agent else ON, "plan_first": "on", "quiet": True}]
    last = next((p["plan_first"] for m in reversed(path) for p in m["parts"] if p.get("plan_first")), "off")
    return [{"type": "context", "text": OFF, "plan_first": "off", "quiet": True}] if last == "on" else []


def accepted() -> dict[str, Any]:
    return {"type": "context", "title": "The plan is accepted", "text": ACCEPTED, "plan_first": "accepted"}
