"""Work that goes on beside the chat: its sub-agents, and everything CalHarness does by itself. As AgentsView.tsx and TasksView.tsx of the page."""

from __future__ import annotations

import time
from typing import Any

from .acting import counted
from .chat import one_line
from .client import Failed
from .commands import Command
from .forms import Form
from .pages import ago
from .places import at_least, memory_switches
from .windows import Write

STATE = {"done": "Done", "stopped": "Stopped", "interrupted": "Cut off", "error": "Failed"}
GROUPS = (
    ("running", "Running"),
    ("failed", "Did not work"),
    ("waiting", "Waiting"),
    ("out", "Left out"),
    ("finished", "Finished"),
)


def bar(share: float, width: int, plain: bool) -> str:
    """How far something is, as a line."""
    full = round(max(0.0, min(1.0, share)) * width)
    return ("#" if plain else "━") * full + ("-" if plain else "─") * (width - full) + f"  {share:.0%}"


class Agents(Form):
    """The sub-agents of a chat. Each is a chat of its own, which the model started for a part of the work."""

    EVERY = 3.0

    def __init__(self, place: str, chat: str):
        super().__init__("Sub-agents", place)
        self.chat = chat
        self.list: list[dict[str, Any]] | None = None

    async def fetch(self) -> None:
        self.list = await self.get(f"/chats/{self.chat}/agents")

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        signs, mother = app.signs, next((c for c in app.chats if c["id"] == self.chat), None)
        if self.list is None:
            return []
        out: list[dict[str, Any]] = [
            {
                "kind": "link",
                "name": "mother",
                "label": (mother or {}).get("title") or "The chat they work for",
                "value": "The chat they work for",
                "sign": (signs["run"] if app.chat_id == self.chat else " ", "$accent"),
                "run": lambda: app.go_to_chat(self.chat),
            }
        ]
        may = at_least((mother or {}).get("level") or "own", "full")
        for a in self.list:
            bad = a["status"] == "error" and not a["running"]
            state = (
                "Needs your answer"
                if a["needs_answer"]
                else "At work"
                if a["running"]
                else STATE.get(a["status"], "Not started")
            )
            sign = (
                (signs["ask"], "$accent bold")
                if a["needs_answer"]
                else (signs["run"], "$accent")
                if a["running"]
                else (signs["bad"], "$danger")
                if bad
                else (signs["done"], "$good")
                if a["status"] == "done"
                else (signs["wait"], "$muted")
            )
            facts = f"  {signs['sep']}  ".join(
                filter(
                    None,
                    [
                        state,
                        "" if a["running"] else ago(a["updated_at"] / 1000),
                        counted(a["tools"], "tool call") if a["tools"] else "",
                        app.name_of(a["model"]) if a["model"] else "",
                    ],
                )
            )
            menu = [
                Command(
                    "started",
                    one_line(a["title"], 60),
                    "Go to where it was started",
                    lambda a=a: self.where(a["id"]),
                    keys="G",
                )
            ]
            if may and a["running"]:
                menu.append(
                    Command(
                        "stop",
                        one_line(a["title"], 60),
                        "Stop it",
                        lambda a=a: self.act("POST", f"/chats/{a['id']}/stop", said="It is stopped"),
                        keys="S",
                    )
                )
            elif may:
                menu.append(
                    Command(
                        "delete",
                        one_line(a["title"], 60),
                        "Delete it…",
                        lambda a=a: app.sure(
                            "Delete this sub-agent?",
                            f"“{one_line(a['title'], 80)}” and all it wrote are deleted. What it gave back stays in the chat.",
                            "Delete it",
                            lambda: self.act("DELETE", f"/chats/{a['id']}", said="It is deleted"),
                        ),
                        keys="X",
                    )
                )
            out.append(
                {
                    "kind": "link",
                    "name": a["id"],
                    "label": a["title"],
                    "sign": sign,
                    "tone": "bad" if bad else "",
                    "under": [facts, *([a["result"]] if a["result"] and not a["running"] else [])],
                    "run": lambda a=a: app.go_to_chat(a["id"]),
                    "menu": menu,
                }
            )
        if not self.list:
            out.append(
                {
                    "kind": "text",
                    "text": "The model can give a part of its work to a sub-agent, when “Chats and agents” is on under Tools. Each one shows up here, as a chat of its own.",
                    "tone": "muted",
                }
            )
        return out

    def where(self, agent: str) -> None:
        """The reply that started it."""
        app: Any = self.app

        async def go() -> None:
            try:
                all = await self.get(f"/chats/{self.chat}")
            except Failed as error:
                return app.tell(error, bad=True)
            for m in all.get("messages") or []:
                if any(
                    ((p.get("data") or {}).get("chat") or {}).get("id") == agent
                    for p in m["parts"]
                    if p.get("type") == "tool"
                ):
                    return app.go_to(self.chat, m["id"])
            app.tell("It is not known any more which reply started it.")
            return None

        app.run_worker(go())


class Memories(Form):
    """What is remembered in a chat, by the model or the user. Both can change it. As MemoriesList.tsx."""

    EVERY = 5.0

    def __init__(self, place: str, chat: str):
        super().__init__("Memories", place)
        self.chat = chat
        self.list: list[dict[str, Any]] | None = None
        self.of: dict[str, Any] = {}

    async def fetch(self) -> None:
        state = await self.get(f"/chats/{self.chat}")
        self.list, self.of = state.get("memories") or [], state["chat"]

    def keep(self, key: str) -> Any:
        return lambda v: self.app.ask("PATCH", f"/chats/{self.chat}", {key: v})  # type: ignore[attr-defined]

    def write(self, m: dict[str, Any] | None) -> None:
        path = f"/chats/{self.chat}/memories"

        def check(text):
            return f"At most 1,000 letters, and this has {len(text):,}." if len(text) > 1000 else ""

        self.app.push_screen(
            Write(
                "Change this memory" if m else "Add a memory", m["text"] if m else "", [("save", "Save")], check=check
            ),
            lambda got: (
                self.act("PATCH" if m else "POST", f"{path}/{m['number']}" if m else path, {"text": got[1].strip()})
                if got and got[1].strip()
                else None
            ),
        )

    def parts(self) -> list[dict[str, Any]]:
        if self.list is None:
            return []
        out: list[dict[str, Any]] = [
            {
                "kind": "text",
                "text": "What is remembered in this chat, also when it gets too long for the model. You and the model can both change it.",
                "tone": "muted",
            }
        ]
        out += [
            {
                "kind": "link",
                "name": str(m["number"]),
                "label": m["text"],
                "does": "change",
                "run": lambda m=m: self.write(m),
                "menu": [
                    Command(
                        "forget",
                        one_line(m["text"], 60),
                        "Forget it",
                        lambda m=m: self.act(
                            "DELETE", f"/chats/{self.chat}/memories/{m['number']}", said="It is forgotten"
                        ),
                        keys="X",
                    )
                ],
            }
            for m in self.list
        ]
        return [
            *out,
            {"kind": "button", "id": "add", "label": "Add a memory…", "key": "a", "run": lambda: self.write(None)},
            *([] if self.of.get("temporary") else memory_switches(self.of, "chat", "", self.keep)),
        ]


class Tasks(Form):
    """What runs, what comes next and why it waits, and what went wrong."""

    EVERY = 1.5

    def __init__(self, place: str):
        super().__init__("Tasks", place)
        self.all_: dict[str, Any] | None = None

    async def fetch(self) -> None:
        self.all_ = await self.get("/tasks")

    def do(self, id: str, what: str) -> None:
        self.act("POST", "/tasks", {"id": id, "do": what})

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        if self.all_ is None:
            return []
        signs, items = app.signs, self.all_["items"]
        out: list[dict[str, Any]] = [
            {
                "kind": "text",
                "text": "What CalHarness does by itself, one after another. A reply you wait for always comes first, and what it cuts off goes back in line.",
                "tone": "muted",
            }
        ]
        if any("start" in t["can"] and t["state"] != "out" for t in items):
            out.append(
                {
                    "kind": "button",
                    "id": "start",
                    "label": "Start all now",
                    "key": "a",
                    "run": lambda: self.do("all", "start"),
                }
            )
        if any("stop" in t["can"] and t["kind"] not in ("reply", "job") for t in items):
            out.append(
                {
                    "kind": "button",
                    "id": "stop",
                    "label": "Stop all for now",
                    "key": "p",
                    "run": lambda: self.do("all", "stop"),
                }
            )
        if sum("dismiss" in t["can"] for t in items) > 1:
            out.append(
                {
                    "kind": "button",
                    "id": "dismiss",
                    "label": "Dismiss all that did not work",
                    "key": "d",
                    "hint": "Takes them out of this list. The chats stay as they are.",
                    "run": lambda: self.do("all", "dismiss"),
                }
            )
        for state, title in GROUPS:
            some = [t for t in items if t["state"] == state]
            if state == "finished":
                some.sort(key=lambda t: -(t.get("at") or 0))
            more = self.all_["more"] if state == "waiting" else 0
            if some or more:
                out.append({"kind": "heading", "text": f"{title}  {len(some) + more}"})
            for n, t in enumerate(some):
                out.append(self.row(t, f"{state} {t.get('id') or n}", signs))
            if more:
                out.append(
                    {"kind": "text", "text": f"And {counted(more, 'more file')} of the Library.", "tone": "muted"}
                )
        if not items:
            out.append({"kind": "text", "text": "Nothing to do right now.", "tone": "muted"})
        if self.all_["off"]:
            out.append(
                {
                    "kind": "link",
                    "name": "summaries",
                    "label": "Files of the Library are not summed up by themselves",
                    "value": "Change that in the settings",
                    "run": lambda: app.open_section("Files", "library_summaries"),
                }
            )
        return out

    def row(self, t: dict[str, Any], name: str, signs: dict[str, str]) -> dict[str, Any]:
        app: Any = self.app
        share = t["done"] / t["total"] if t.get("total") and t.get("done") is not None else t.get("share")
        of = (t.get("chat") or {}).get("title") or (t.get("path") or "").split("/")[-1]
        took = (
            f"took {t['seconds']} s"
            if t.get("seconds") and t["seconds"] < 60
            else f"took {round(t['seconds'] / 60)} min"
            if t.get("seconds")
            else ""
        )
        since = t.get("since")
        under = [
            x
            for x in (
                t.get("why") or "",
                (
                    bar(share, 24, app.options["symbols"] == "ascii")
                    + (f"  {t['done']} of {t['total']}" if t.get("total") else "")
                )
                if share is not None
                else "",
                ", ".join(filter(None, [ago(t["at"] / 1000), took]))
                if t.get("at")
                else f"since {time.strftime('%H:%M', time.localtime(since / 1000))}"
                if since and t["state"] == "running"
                else "",
            )
            if x
        ]
        go = (
            (lambda: app.go_to(t["chat"]["id"], t["message"]) if t.get("message") else app.go_to_chat(t["chat"]["id"]))
            if t.get("chat")
            else (lambda: app.open_file(t["item"]))
            if t.get("item") and t.get("workspace") == self.place
            else None
        )
        words = {
            "start": ("Start it now", "S"),
            "stop": ("Stop it for now" if t["kind"] in ("chat", "library") else "Stop it", "T"),
            "drop": ("Leave it out", "X"),
            "dismiss": ("Take it out of this list", "D"),
        }
        return {
            "kind": "link",
            "name": name,
            "label": t["what"],
            "value": of,
            "tone": "bad" if t["state"] == "failed" else "",
            "under": under,
            "run": go,
            "hint": t.get("path") or "",
            "sign": {
                "running": (signs["run"], "$accent"),
                "failed": (signs["bad"], "$danger"),
                "finished": (signs["done"], "$good"),
            }.get(t["state"], (signs["wait"], "$muted")),
            "menu": [
                Command(w, one_line(t["what"], 60), words[w][0], lambda w=w: self.do(t["id"], w), keys=words[w][1])
                for w in words
                if w in t["can"]
            ],
        }
