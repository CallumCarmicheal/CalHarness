"""A card for one of Forge's components in a visual reply. It looks and works as those in the chat (incard.py), and what is on it comes from mixing.py.

What is changed is kept with the block, as the fields of a form are, so the page shows the same.
"""

from __future__ import annotations

import random
import secrets
from typing import TYPE_CHECKING, Any

from .chat import clean, one_line
from .incard import InCard
from .mixing import About, asks_for, is_fresh, mixer_of, prompt_of, together_of
from .openui import Node

if TYPE_CHECKING:
    from .visual import Visual

PLUGIN = "forge"


def plugin_of(app: Any) -> dict[str, Any] | None:
    """Forge, when it can be used."""
    return next((p for p in app.plugins if p["id"] == PLUGIN and p.get("enabled") and p.get("ready")), None)


class PartCard(InCard):
    """One prompt, a mixer, or (with several nodes) what stands above the prompts of a set."""

    pages = False

    def __init__(self, visual: Visual, nodes: list[Node], small: bool = False):
        self.visual, self.nodes, self.small = visual, nodes, small
        self.known: dict[str, Any] = {}
        one = {"id": visual.block, "plugin": PLUGIN, "scope": "", "source": "", "panel": {"title": ""}}
        super().__init__(visual.app.workspace_id, visual.message, one)  # type: ignore[attr-defined]
        self.renew()
        self.usual = not About(visual.state, {}, []).kept(self.title, "folded")

    # --- what is on it ---

    @property
    def together(self) -> bool:
        return len(self.nodes) > 1

    def mine(self, title: str) -> list[dict[str, Any]]:
        """What was started from the card with this title."""
        extras = self.visual.message.get("extras") or []
        return [e for e in extras if e.get("plugin") == PLUGIN and e.get("source") == title]

    def about(self, title: str, small: bool = False) -> About:
        # Both are of the app, as this is also asked while the card is not on the screen yet.
        plugin = plugin_of(self.visual.app) or {}
        actions = (plugin.get("ui") or {}).get("actions") or []
        return About(self.visual.state, plugin.get("values") or {}, actions, self.mine(title), small)

    def card_of(self, node: Node) -> dict[str, Any]:
        make = mixer_of if node.name == "PromptMixer" else prompt_of
        return make(node, self.about(node.get("title") or "Image prompt", self.small))

    def renew(self) -> None:
        """As it is by now."""
        titles = dict.fromkeys(n.get("title") or "Image prompt" for n in self.nodes)
        self.known = (
            together_of(self.nodes, self.about(""), [t for t in titles if is_fresh(self.mine(t))])
            if self.together
            else self.card_of(self.nodes[0])
        )
        self.title = self.known["panel"]["title"]
        id = f"{self.visual.block}/{self.nodes[0].name if self.together else ''}/{self.title}"
        self.one = {**self.one, "id": id, "source": self.title, "panel": self.known["panel"]}

    @property
    def extras(self) -> list[dict[str, Any]]:
        return [] if self.together else self.mine(self.title)

    async def draw(self) -> None:
        self.renew()
        await super().draw()

    def load(self, quiet: bool = False) -> None:  # type: ignore[override]
        if self.is_attached:
            self.run_worker(self.draw(), group="draw")

    # --- changing ---

    def keep(self, name: str, value: Any) -> None:
        self.visual.put("", "Saved", name, value)

    async def save(self, f: dict[str, Any], value: Any) -> bool:
        name, value = f["name"], str(value) if f.get("text") and value is not None else value

        if picks := self.known.get("picks") if f.get("part") else None:
            self.keep(name, {**picks[1], f["part"]: value if value is not None else picks[2][f["part"]][0]})
        elif self.together and f.get("part"):  # A prompt that is left out, or not any more.
            out = [t for t in self.known["titles"] if t not in self.known["ticked"] and t != f["part"]]
            self.keep(name, out if value or value is None else [*out, f["part"]])
        elif self.together:
            for title in self.known["titles"]:
                self.keep(f"{title}: {name.removeprefix('all: ')}", value)
        else:
            self.keep(name, value)

        self.others()
        return True

    def others(self) -> None:
        """The other cards of the block show the same settings."""
        self.renew()

        for card in self.visual.query(PartCard):
            if card is not self:
                card.load()

    # --- the buttons ---

    def press(self, a: dict[str, Any], said: str | None = None, sure: bool = False) -> None:
        app: Any = self.app
        id = a["id"]

        if a.get("off"):
            return app.tell(a["off"])

        if id == "copy":
            return app.copy(clean(self.known["job"]["text"]), "The prompt is copied")

        if id == "chance":
            name, _, options = self.known["picks"]
            self.keep(name, {n: random.choice(values) for n, values in options.items()})
            return self.load()

        if id in ("all", "none"):
            self.keep(self.known["off"], self.known["titles"] if id == "none" else [])
            return self.others()

        if id == "new":
            self.keep(self.known["off"], [t for t in self.known["titles"] if t not in self.known["fresh"]])
            return self.others()

        if id == "more":
            many = len(self.known["titles"])
            return self.say_it(f"Give me {many} more image prompts like these, all different from the ones so far.")

        if id.startswith("idea "):
            return self.say_it(*asks_for(self.known, self.nodes[0], self.known["ideas"][int(id[5:])]))

        if id == "refine" and said is not None:
            return self.say_it(*asks_for(self.known, self.nodes[0], said))

        return super().press(a, said, sure)

    def say_it(self, text: str, context: str = "") -> None:
        app: Any = self.app
        app.leave_inside()
        app.send(text, files=False, context=context)

    def jobs(self) -> list[dict[str, Any]]:
        """One, or those of all that are chosen. Forge loads a model only once when those with the same preset follow each other."""
        if not self.together:
            return [self.known["job"]]

        there = {(card := self.card_of(n))["job"]["title"]: card["job"] for n in self.nodes}
        jobs = [there[t] for t in self.known["ticked"] if there[t]["text"].strip()]
        order = list(dict.fromkeys(j["data"].get("preset") for j in jobs))
        jobs.sort(key=lambda j: order.index(j["data"].get("preset")))
        press = {"press": {"id": secrets.token_hex(8), "of": len(jobs)}} if len(jobs) > 1 else {}
        return [{**j, "data": {**j["data"], **press}} for j in jobs]

    async def ask_press(self, a: dict[str, Any], said: str | None) -> dict[str, Any] | None:
        started = []

        for job in self.jobs():
            body = {"plugin": PLUGIN, "action": a["id"], **job, "title": one_line(job["title"], 200)}

            if not (begun := await self.app.ask("POST", f"/messages/{self.message}/plugin", body)):  # type: ignore[attr-defined]
                break

            started.append(begun)

        return {"started": started, "note": "", "write": None, "send": None} if started else None
