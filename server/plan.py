"""Lets the model keep a list of the steps of its work, which the user sees above the message box.

The list is kept with the call that changed it last (`data` of the tool part), so each branch of a chat has its own. What the user makes of it is kept with the
last message there is then (`plan` of the message), together with the call it comes after. The next call builds on it, and then that one counts again.
The model hears of the user's change once: with the next message, or with the next result of a tool while it works. Those have `plan_at`, the time of that change.
"""

from __future__ import annotations

from contextlib import suppress
from typing import Any

from .asking import Call
from .tools import Tool, ToolError, ToolResult

ID = "plan"
MOST, LONGEST = 40, 300
STATES = ("todo", "now", "done")


def clean(data: Any) -> dict[str, Any] | None:
    """A plan that came from outside, if it is one."""
    steps = data.get("steps") if isinstance(data, dict) else None
    if not isinstance(steps, list) or not 0 < len(steps) <= MOST:
        return None
    good = [
        {"id": s["id"], "text": s["text"][:LONGEST], "state": s["state"]}
        for s in steps
        if isinstance(s, dict)
        and type(s.get("id")) is int
        and isinstance(s.get("text"), str)
        and s.get("state") in STATES
    ]
    return {"steps": good} if len(good) == len(steps) and len({s["id"] for s in good}) == len(good) else None


def told(plan: dict[str, Any]) -> str:
    steps = plan["steps"]
    done = sum(s["state"] == "done" for s in steps)
    marks = {"todo": "[ ]", "now": "[now]", "done": "[done]"}
    return f"The plan, {done} of {len(steps)} done:\n" + "\n".join(
        f"{s['id']}. {marks[s['state']]} {s['text']}" for s in steps
    )


def by_user(given: Any, at: int, after: str) -> dict[str, Any]:
    """What the page sends, as it is kept. New steps have no number yet. No steps: the plan was thrown away."""
    if not isinstance(given, list) or len(given) > MOST:
        raise ToolError(f"A plan can have at most {MOST} steps.")
    steps, top = [], max((s["id"] for s in given if isinstance(s, dict) and type(s.get("id")) is int), default=0)
    for s in given:
        text = " ".join(s["text"].split())[:LONGEST] if isinstance(s, dict) and isinstance(s.get("text"), str) else ""
        if not text or s.get("state") not in STATES:
            raise ToolError("Each step needs a text and a state.")
        if type(s.get("id")) is int and s["id"] > 0 and s["id"] not in {x["id"] for x in steps}:
            id = s["id"]
        else:
            id = top = top + 1
        steps.append({"id": id, "text": text, "state": s["state"]})
    return {"at": at, "after": after, "steps": steps}


def kept(given: Any) -> dict[str, Any] | None:
    """A change of the user from an exported chat."""
    if not isinstance(given, dict) or type(given.get("at")) is not int or not isinstance(given.get("after"), str):
        return None
    with suppress(ToolError):
        return by_user(given.get("steps"), given["at"], given["after"])
    return None


def last_call(message: dict[str, Any]) -> dict[str, Any] | None:
    return next(
        (
            p
            for p in reversed(message["parts"])
            if p["type"] == "tool" and p.get("server") == ID and clean(p.get("data"))
        ),
        None,
    )


def standing(path: list[dict[str, Any]]) -> tuple[str, dict[str, Any]] | None:
    """The plan at the end of these messages with its id, as the page has it: that of the last call, or what the user made of it since."""
    for m in reversed(path):
        call, own = last_call(m), m.get("plan")
        if own and own["after"] == (call["call_id"] if call else ""):
            return f"user:{own['at']}", own
        if call:
            return call["call_id"], call["data"]
    return None


def news(path: list[dict[str, Any]]) -> tuple[int, str] | None:
    """What the user changed and the model was not told yet, and when that was."""
    if not (now := standing(path)) or not now[0].startswith("user:"):
        return None
    at = now[1]["at"]
    if any(p.get("plan_at") == at for m in path for p in m["parts"]):
        return None
    if not now[1]["steps"]:
        return (
            at,
            "The user has thrown the plan away. Do not go on with it, and do not write it again unless they ask for it.",
        )
    return (
        at,
        f"The user has changed the plan. It is now as below, so go by this one, and do not put back what they took out.\n\n{told(now[1])}",
    )


def _texts(given: Any, name: str) -> list[str]:
    given = [given] if isinstance(given, str) else given or []
    if not isinstance(given, list):
        raise ToolError(f"{name} must be a list of short texts.")
    return [
        text[:LONGEST]
        for one in given
        if (text := " ".join(str(one.get("text", "") if isinstance(one, dict) else one).split()))
    ]


class Plan:
    id, title = ID, "Plan"

    def tools(self) -> list[Tool]:
        numbers = {"type": "array", "items": {"type": "integer"}}
        return [
            Tool(
                self.id,
                "set_plan",
                (
                    "Write down the steps of a longer piece of work before you start it. The user sees them as a list that is ticked off as you go. "
                    "Use it for work with three or more steps, not for a question you can answer right away. It replaces the plan there was. The first step counts as started."
                ),
                {
                    "type": "object",
                    "required": ["steps"],
                    "properties": {
                        "steps": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 1,
                            "maxItems": MOST,
                            "description": 'Short and in order, such as "Compare the two versions"',
                        },
                    },
                },
                free=True,
            ),
            Tool(
                self.id,
                "update_plan",
                (
                    "Keep the plan up to date. Tick off a step as soon as it is really done, before you go on with the next one, which then counts as started. "
                    "Add steps you find out about, and remove those that are not needed any more. A step keeps its number."
                ),
                {
                    "type": "object",
                    "properties": {
                        "done": {**numbers, "description": "Numbers of the steps that are done"},
                        "start": {
                            "type": "integer",
                            "description": "Number of the step you work on now, if it is not simply the next one",
                        },
                        "add": {"type": "array", "items": {"type": "string"}, "description": "New steps"},
                        "after": {
                            "type": "integer",
                            "description": "Number of the step the new ones come after. Default: at the end.",
                        },
                        "remove": {**numbers, "description": "Numbers of the steps to take off the list"},
                        "undo": {
                            **numbers,
                            "description": "Numbers of steps that were ticked off but are not done after all",
                        },
                    },
                },
                free=True,
            ),
        ]

    def notes(self) -> str:
        return ""

    async def run(self, call: Call) -> ToolResult:
        plan = self._new(call.args) if call.tool == "set_plan" else self._changed(clean(call.data), call.args)
        if not any(s["state"] == "now" for s in plan["steps"]):
            if following := next((s for s in plan["steps"] if s["state"] == "todo"), None):
                following["state"] = "now"
        return ToolResult(told(plan), data=plan)

    @staticmethod
    def _new(args: dict[str, Any]) -> dict[str, Any]:
        texts = _texts(args.get("steps"), "steps")
        if not 0 < len(texts) <= MOST:
            raise ToolError(f"steps must hold 1 to {MOST} short texts.")
        return {"steps": [{"id": i, "text": text, "state": "todo"} for i, text in enumerate(texts, 1)]}

    @staticmethod
    def _changed(plan: dict[str, Any] | None, args: dict[str, Any]) -> dict[str, Any]:
        if not plan:
            raise ToolError("There is no plan yet. Start one with set_plan.")
        steps = [dict(s) for s in plan["steps"]]

        def numbers(name: str) -> set[int]:
            given = args.get(name)
            given = [] if given is None else given if isinstance(given, list) else [given]
            try:
                wanted = {int(n) for n in given}
            except (TypeError, ValueError):
                raise ToolError(f"{name} must be the numbers of steps.") from None
            if unknown := wanted - {s["id"] for s in steps}:
                raise ToolError(f"There is no step {min(unknown)}. " + told({"steps": steps}))
            return wanted

        done, undo, start, remove, after = (numbers(n) for n in ("done", "undo", "start", "remove", "after"))
        added = _texts(args.get("add"), "add")
        if not (done or undo or start or remove or added):
            raise ToolError("Say what changes: done, start, add, remove or undo.")
        for s in steps:
            if s["id"] in done:
                s["state"] = "done"
            elif s["id"] in undo or (start and s["state"] == "now"):
                s["state"] = "todo"
            if s["id"] in start:
                s["state"] = "now"
        at = next((i + 1 for i, s in enumerate(steps) if s["id"] in after), len(steps))
        # The highest number stays known as long as its step does. One that is used again only ever follows a removed step.
        top = max(s["id"] for s in steps)
        steps[at:at] = [{"id": top + i, "text": text, "state": "todo"} for i, text in enumerate(added, 1)]
        steps = [s for s in steps if s["id"] not in remove]
        if not steps:
            raise ToolError("A plan needs at least one step. To start over, use set_plan.")
        if len(steps) > MOST:
            raise ToolError(f"A plan can have at most {MOST} steps.")
        return {"steps": steps}
