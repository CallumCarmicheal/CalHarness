"""What is remembered in a workspace, its mounts and folders and the open chat, and a box to say something in one's own words. As MemoriesPage.tsx, with server/memories_api.py behind it."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from .chat import one_line
from .client import Failed
from .commands import Command
from .forms import Form
from .places import memory_switches
from .windows import Line, Palette, Write
from .working import bar

LONGEST, HEADLINE, SAID = 1000, 100, 4000
LEVELS = {
    "workspace": ("Workspace", "What stays true in every chat, such as what you like"),
    "mount": ("Mounts", "Facts and decisions about the project in that folder"),
    "folder": ("Folders", "What the chats of a folder are about"),
    "chat": ("Chats", "Small notes that outlive the older messages of a chat"),
}
DID = {"save": "Saved", "there": "Known already", "change": "Changed", "forget": "Forgotten"}
OLD = ("text", "headline", "always")


def name_of(p: dict[str, Any]) -> str:
    return "This chat" if p["kind"] == "chat" else p["name"]


def too_long(most: int) -> Callable[[str], str]:
    return lambda text: f"At most {most:,} letters, and this has {len(text):,}." if len(text) > most else ""


class Memories(Form):
    EVERY = 5.0
    LABELS = 25  # The memories themselves are no labels.

    def __init__(self, place: str, chat: str | None, start: str = ""):
        super().__init__("Memories", place)
        self.chat = chat
        self.here_id = start or chat or place
        self.known: dict[str, Any] | None = None
        self.given = ""  # The text that the model gets here.
        self.telling = False
        self.answer: dict[str, Any] | None = None  # What the model did with the last thing it was told.
        self.unsorted = ""  # What no model could sort.
        self.undo: tuple[str, Callable[[], Awaitable[Any]]] | None = None

    @property
    def base(self) -> str:
        return f"/workspaces/{self.place}/memories"

    @property
    def places(self) -> list[dict[str, Any]]:
        return self.known["places"] if self.known else []

    @property
    def here(self) -> dict[str, Any]:
        return next((p for p in self.places if p["id"] == self.here_id), self.places[0])

    async def fetch(self) -> None:
        self.known = await self.get(self.base + (f"?chat={self.chat}" if self.chat else ""))
        await self.fetch_given()

    async def fetch_given(self) -> None:
        here = self.here
        self.given = (await self.get(f"{self.base}/given?kind={here['kind']}&place={here['id']}"))["text"]

    # --- where one is ---

    def above(self, place: dict[str, Any]) -> list[dict[str, Any]]:
        """Down to this place, from the workspace or the nearest one that inherits nothing."""
        out: list[dict[str, Any]] = []
        at: dict[str, Any] | None = place
        while at and at not in out:
            out.insert(0, at)
            up = at["parent"] if at["inherit"] else None
            at = next((p for p in self.places if p["id"] == up), None)
        return out

    def in_order(self) -> list[tuple[dict[str, Any], str]]:
        """Each place after the one it is in, with the way to it."""
        ids = {p["id"] for p in self.places}

        def below(parent: str | None, way: str) -> list[tuple[dict[str, Any], str]]:
            return [
                one
                for p in self.places
                if (p["parent"] if p["parent"] in ids else None) == parent
                for one in [(p, way + name_of(p)), *below(p["id"], "" if parent is None else f"{way}{name_of(p)} › ")]
            ]

        return below(None, "")

    async def to_place(self, id: str) -> bool:
        self.here_id = id
        try:
            await self.fetch_given()
        except Failed as error:
            self.app.tell(error, bad=True)  # type: ignore[attr-defined]
        return True

    # --- changing them ---

    async def send(self, method: str, path: str, body: dict[str, Any]) -> str | None:
        """Gives the name it has now, or None when it did not work, which was said by then."""
        got = await self.app.ask(method, f"{self.base}{path}", {**body, "chat": self.chat})  # type: ignore[attr-defined]
        if got is None:
            return None
        self.known = got
        return got.get("name", "")

    async def add(self, place: dict[str, Any], memory: dict[str, Any]) -> str | None:
        return await self.send("POST", "", {"kind": place["kind"], "place": place["place"], **memory})

    def later(self, go: Callable[[], Awaitable[Any]]) -> None:
        """One change after the other, and then what the model gets by now."""
        self.at_once(go, lambda: self.load(quiet=True) if self.is_attached else None)

    def write(self, m: dict[str, Any] | None = None) -> None:
        """A memory, and a headline when it is too long to be its own."""
        here, app = self.here, self.app
        at = {"kind": here["kind"], "place": here["id"]}

        def keep(text: str, headline: str) -> None:
            new = {"text": text, "headline": headline}
            self.later(lambda: self.send("PATCH", f"/{m['name']}", new) if m else self.add(at, new))

        def written(got: tuple[str, str] | None) -> None:
            if not got or not (text := got[1].strip()):
                return None
            if len(text) <= HEADLINE:
                return keep(text, "")
            app.push_screen(
                Line(
                    "A headline, for when there is no room for all of it",
                    m["headline"] if m and m["headline"] != m["text"] else "",
                    "Empty: the first sentence",
                    check=too_long(HEADLINE),
                    empty=True,
                ),
                lambda said: keep(text, said) if said is not None else None,
            )
            return None

        app.push_screen(
            Write(
                "Change this memory" if m else f"Add a memory: {one_line(name_of(here), 60)}",
                m["text"] if m else "",
                [("save", "Save")],
                check=too_long(LONGEST),
            ),
            written,
        )

    def forget(self, m: dict[str, Any]) -> None:
        async def go() -> Any:
            if (name := await self.send("DELETE", f"/{m['name']}", {})) is not None:
                self.undo = ("Forgotten", lambda: self.add(m, {k: m[k] for k in OLD}))
            return name

        self.later(go)

    def move(self, m: dict[str, Any], done: dict[str, Any] | None = None) -> None:
        def to(p: dict[str, Any]) -> None:
            async def go() -> Any:
                name = await self.send("PATCH", f"/{m['name']}", {"to": {"kind": p["kind"], "place": p["id"]}})
                if name:
                    back = {"to": {"kind": m["kind"], "place": m["place"]}}
                    self.undo = (f"Moved to {name_of(p)}", lambda: self.send("PATCH", f"/{name}", back))
                    if done:  # The same line of the answer, where it is now.
                        self.undo = None
                        done.update(name=name, kind=p["kind"], place=p["id"], title=name_of(p))
                return name

            self.later(go)

        rows = [
            Command(p["id"], "", way, lambda p=p: to(p), hint=LEVELS[p["kind"]][0])
            for p, way in self.in_order()
            if p["on"] and p["change"] and p["id"] != m["place"]
        ]
        if not rows:
            return self.app.tell("There is no other place that is switched on.")  # type: ignore[attr-defined]
        self.app.push_screen(Palette(rows, title="Move to"), lambda c: self.app.start(c) if c else None)  # type: ignore[attr-defined]
        return None

    def take_back(self) -> None:
        if undo := self.undo:
            self.undo = None
            self.later(undo[1])

    def switch(self, changes: dict[str, Any]) -> Callable[[], Awaitable[Any]]:
        async def go() -> Any:
            got = await self.app.placed("PATCH", f"/workspaces/{self.place}", changes)  # type: ignore[attr-defined]
            if got is not None:
                await self.fetch()
            return got

        return go

    # --- the box ---

    def tell_it(self) -> None:
        if self.telling:
            return self.app.tell("The model still sorts what you said before.")  # type: ignore[attr-defined]
        self.app.push_screen(
            Write(
                "Tell me something to remember",
                self.unsorted,
                [("tell", "Remember")],
                "Such as “I like using computers”. The model picks the level and changes what is there already. You can also ask what it knows, or tell it to forget.",
                check=too_long(SAID),
            ),
            lambda got: self.app.run_worker(self.sort(got[1].strip())) if got else None,
        )
        return None

    async def sort(self, said: str) -> None:
        self.telling, self.answer, self.unsorted, self.undo = True, None, "", None
        await self.draw()
        try:
            got = await self.app.client.call("POST", f"{self.base}/tell", {"text": said, "chat": self.chat}, 600)  # type: ignore[attr-defined]
            self.known = self.answer = got
        except Failed as error:
            self.unsorted = said
            self.app.tell(error, bad=True)  # type: ignore[attr-defined]
        self.telling = False
        self.changes += 1
        if self.is_attached:
            self.load(quiet=True)

    def done_undo(self, d: dict[str, Any]) -> None:
        """Takes one of the things back that the model did."""

        async def go() -> Any:
            name = await (
                self.send("DELETE", f"/{d['name']}", {})
                if d["do"] == "save"
                else self.send("PATCH", f"/{d['name']}", d["before"])
                if d["do"] == "change"
                else self.add(d, d["before"])
            )
            if name is not None and self.answer:
                self.answer["done"] = [x for x in self.answer["done"] if x is not d]
            return name

        self.later(go)

    def keep_unsorted(self) -> None:
        here, text = self.here, self.unsorted

        async def go() -> Any:
            name = await self.add({"kind": here["kind"], "place": here["id"]}, {"text": text})
            if name:
                self.unsorted = ""
            return name

        self.later(go)

    # --- the page ---

    def search(self) -> None:
        def go(m: dict[str, Any]) -> None:
            async def there() -> bool:
                return await self.to_place(m["place"])

            self.at_once(there, lambda: self.go_to(m["name"]))

        names = {p["id"]: name_of(p) for p in self.places}
        rows = [
            Command(m["name"], "", one_line(m["text"], 200), lambda m=m: go(m), hint=one_line(names[p["id"]], 30))
            for p in self.places
            for m in p["memories"]
        ]
        if not rows:
            return self.app.tell("Nothing is remembered yet.")  # type: ignore[attr-defined]
        self.app.push_screen(
            Palette(rows, title="Search the memories"),
            lambda c: self.app.start(c) if c else None,  # type: ignore[attr-defined]
        )
        return None

    def memory(self, m: dict[str, Any], change: bool, above: bool = False) -> dict[str, Any]:
        facts = [m["name"], "by the model" if m["by"] == "model" else "by you", "always in full" if m["always"] else ""]
        own = m["text"].startswith(m["headline"].rstrip("…"))  # Only its beginning, and nobody wrote it.
        out: dict[str, Any] = {
            "kind": "link",
            "name": f"above {m['name']}" if above else m["name"],
            "label": m["text"] if own else m["headline"],
            "whole": True,
            "tone": "muted" if above else "",
            "under": [
                *([] if own else [m["text"]]),
                f"  {self.app.signs['sep']}  ".join(f for f in facts if f),  # type: ignore[attr-defined]
            ],
        }
        if change and not above:
            title = one_line(m["headline"], 60)
            out |= {
                "does": "change",
                "run": lambda: self.write(m),
                "menu": [
                    Command(
                        "full",
                        title,
                        "Not always in full" if m["always"] else "Always in full",
                        lambda: self.later(lambda: self.send("PATCH", f"/{m['name']}", {"always": not m["always"]})),
                        hint="Also when others are only headlines",
                        keys="F",
                    ),
                    Command("move", title, "Move to…", lambda: self.move(m), keys="V"),
                    Command("forget", title, "Forget it", lambda: self.forget(m), keys="X"),
                ],
            }
        return out

    def told_parts(self) -> list[dict[str, Any]]:
        if self.telling:
            return [{"kind": "text", "text": "The model looks for the right place…", "tone": "muted"}]
        out: list[dict[str, Any]] = []
        here = self.here
        if self.unsorted and here["on"] and here["change"] and len(self.unsorted) <= LONGEST:
            out.append(
                {
                    "kind": "button",
                    "id": "keep",
                    "label": f"Save it as it is, to {name_of(here)}",
                    "key": "k",
                    "hint": one_line(self.unsorted, 200),
                    "run": self.keep_unsorted,
                }
            )
        if self.answer:
            if self.answer["say"]:
                out.append({"kind": "text", "text": self.answer["say"]})
            for d in self.answer["done"]:
                menu = []
                if d["do"] != "there":
                    menu.append(Command("back", "", "Take it back", lambda d=d: self.done_undo(d), keys="B"))
                if d["do"] == "save":
                    menu.append(Command("move", "", "Move to…", lambda d=d: self.move(d, d), keys="V"))
                out.append(
                    {
                        "kind": "link",
                        "name": f"done {d['name']}",
                        "label": d["text"] or (d["before"] or {}).get("text", ""),
                        "whole": True,
                        "sign": (self.app.signs["done"], "$good"),  # type: ignore[attr-defined]
                        "under": [f"{DID[d['do']]}  {self.app.signs['sep']}  {d['title']}"],  # type: ignore[attr-defined]
                        "menu": menu,
                    }
                )
        return out

    def parts(self) -> list[dict[str, Any]]:
        if not self.places:
            return []
        known, here = self.known or {}, self.here
        chain = self.above(here)
        out: list[dict[str, Any]] = []
        if any(p["on"] and p["change"] for p in self.places):
            out.append(
                {
                    "kind": "button",
                    "id": "tell",
                    "label": "Tell me something to remember…",
                    "key": "t",
                    "main": True,
                    "hint": "In your own words. The model picks the level",
                    "run": self.tell_it,
                }
            )
        out += self.told_parts()
        if self.undo:
            out.append(
                {"kind": "button", "id": "undo", "label": f"{self.undo[0]}. Undo", "key": "u", "run": self.take_back}
            )
        out.append(
            {
                "kind": "choice",
                "name": "place",
                "label": "Where",
                "value": here["id"],
                "hint": LEVELS[here["kind"]][1],
                "options": [
                    {"value": p["id"], "label": way, "hint": str(p["count"] or "") if p["on"] else "off"}
                    for p, way in self.in_order()
                ],
                "save": self.to_place,
            }
        )
        out += self.here_parts(here, chain)
        higher = [m for p in chain[:-1] for m in p["memories"]]
        if higher:
            out.append({"kind": "heading", "text": f"From above ({len(higher)})", "fold": True})
            out += [self.memory(m, False, above=True) for m in higher]
        if self.given:
            out.append({"kind": "heading", "text": "What the model gets", "fold": True})
            out.append({"kind": "text", "text": self.given, "tone": "muted"})
        if known["own"]:
            out += self.level_parts(known)
        return out

    def here_parts(self, here: dict[str, Any], chain: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if not here["on"]:
            kept = f" {here['count']} kept, and the model does not get them." if here["count"] else ""
            return [{"kind": "text", "text": f"This level is switched off.{kept}", "tone": "muted"}]
        reads = next((p for p in reversed(chain) if not p["contribute"]), None)
        note = (
            f"{name_of(chain[0])} inherits nothing, so what is remembered above it is not used here."
            if not chain[0]["inherit"]
            else f"The model saves nothing above {'this' if reads is here else name_of(reads)}, and only reads it."
            if reads
            else ""
        )
        if note:
            out.append({"kind": "text", "text": note, "tone": "muted"})
        used, budget = sum(p["tokens"] for p in chain if p["on"]), self.known["budget"]  # type: ignore[index]
        rest = "The model gets headlines, and reads the rest when it needs it." if used > budget else "All in full."
        line = bar(used / max(1, budget), 20, self.app.signs["sep"] == "-").rsplit("  ", 1)[0]  # type: ignore[attr-defined]
        out.append(
            {"kind": "text", "text": f"{line}  {used:,} of {budget:,} tokens. {rest}", "tone": "muted"},
        )
        out += [self.memory(m, here["change"]) for m in here["memories"]]
        if not here["memories"]:
            out.append({"kind": "text", "text": "Nothing is remembered here yet.", "tone": "muted"})
        if here["change"]:
            out.append({"kind": "button", "id": "add", "label": "Add a memory…", "key": "a", "run": self.write})
        out.append(
            {"kind": "button", "id": "search", "label": "Search all places…", "key": "s", "run": self.search},
        )
        info = self.app.chat.info if here["kind"] == "chat" else {}  # type: ignore[attr-defined]
        if here["kind"] != "workspace" and here["change"] and not info.get("temporary"):
            it = {"memory_inherit": here["inherit"], "memory_contribute": here["contribute"]}
            out += memory_switches(it, here["kind"], "", self.keep_switch)
        return out

    def keep_switch(self, key: str) -> Callable[[Any], Awaitable[Any]]:
        here = self.here
        path = {"mount": "/mounts/", "folder": "/folders/", "chat": "/chats/"}[here["kind"]] + here["id"]

        async def go(value: Any) -> Any:
            do = self.app.ask if here["kind"] == "chat" else self.app.placed  # type: ignore[attr-defined]
            got = await do("PATCH", path, {key: value})
            if got is not None:
                await self.fetch()
            return got

        return go

    def level_parts(self, known: dict[str, Any]) -> list[dict[str, Any]]:
        on = known["levels"]
        out: list[dict[str, Any]] = [
            {"kind": "heading", "text": "What is remembered", "fold": True},
            {
                "kind": "switch",
                "name": "memory_on",
                "label": "Memories",
                "value": known["on"],
                "hint": "Off hides them all. Nothing is deleted.",
                "save": lambda v: self.switch({"memory_on": v})(),
            },
        ]
        if known["on"]:
            out += [
                {
                    "kind": "switch",
                    "name": f"level {level}",
                    "label": name,
                    "value": level in on,
                    "hint": about,
                    "save": lambda v, level=level: self.switch(
                        {"memory_levels": [x for x in LEVELS if (v if x == level else x in on)]}
                    )(),
                }
                for level, (name, about) in LEVELS.items()
            ]
        return out
