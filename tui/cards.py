"""Cards of plugins, such as Forge's image card: what stands in a reply in place of their code, and the page where one is filled in.

The plugin says what a card holds (server/panels.py). Here it is only drawn. What was changed and which button was pressed goes back, and the plugin works out what comes of it.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

from textual import work
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widget import Widget

from .box import Box
from .chat import Message, clean, one_line
from .client import Failed
from .commands import Command
from .fences import wanted
from .forms import Form
from .making import Making, running
from .pages import Hint, Paging
from .pictures import Gallery, Picture, of_extra
from .windows import Line, Palette


class OfPlugin(Form):
    """What a plugin gave to fill in: fields and buttons. A card in a reply, or a page (steps.py)."""

    LABELS = 24
    panel: dict[str, Any] | None = None
    of = ""  # What its buttons are about, for the question before one that takes away.

    @property
    def path_(self) -> str:
        """Where the server has it."""
        raise NotImplementedError

    def below(self) -> str:
        """The message that what it starts stands below."""
        raise NotImplementedError

    def along(self) -> dict[str, Any]:
        """What goes with every change and every button."""
        return {}

    async def take(self, got: dict[str, Any]) -> None:
        """The answer to a change."""
        raise NotImplementedError

    def pressed(self, got: dict[str, Any]) -> None:
        """The answer to a button. Something may have been changed since, so it is asked again."""
        self.load(quiet=True)

    def body(self) -> list[dict[str, Any]]:
        return (self.panel or {}).get("body") or []

    def nothing(self) -> list[dict[str, Any]]:
        """What stands there without a panel."""
        return []

    # --- changing ---

    def way_back(self, f: dict[str, Any]) -> bool:
        return True

    def reset(self, f: dict[str, Any]) -> None:
        self.put(f, lambda _: None)

    async def save(self, f: dict[str, Any], value: Any) -> bool:
        got = await self.app.ask(
            "PATCH", self.path_, {**self.along(), "state": {f["name"]: {f["part"]: value} if f.get("part") else value}}
        )  # type: ignore[attr-defined]
        if got and self.is_attached:
            await self.take(got)
        return bool(got)

    # --- the buttons ---

    def letters(self) -> dict[str, dict[str, Any]]:
        """A letter for each button, out of its own words. The others belong to the page."""
        out: dict[str, dict[str, Any]] = {}
        for a in (self.panel or {}).get("actions") or []:
            if letter := next((c for c in a["label"].lower() if c in "bcdefghijklpqrtuvwy" and c not in out), None):
                out[letter] = a
        return out

    async def ask_press(self, a: dict[str, Any], said: str | None) -> dict[str, Any] | None:
        """Gives the button to the server. None when that went wrong, which is said by then."""
        body = {
            **self.along(),
            "action": a["id"],
            **({"row": a["row"]} if a.get("row") else {}),
            **({"said": said} if said is not None else {}),
        }
        return await self.app.ask("POST", f"{self.path_}/press", body, wait=900)  # type: ignore[attr-defined]

    def press(self, a: dict[str, Any], said: str | None = None, sure: bool = False) -> None:
        app: Any = self.app
        if a.get("off"):
            return app.tell(a["off"])
        if a.get("asks") and said is None:
            return app.push_screen(
                Line(one_line(a["asks"], 200)), lambda text: self.press(a, text, sure) if text else None
            )
        if a.get("danger") and not sure:
            return app.sure(
                f"{one_line(a['label'], 80)}?",
                "\n".join(x for x in (one_line(a.get("of") or self.of, 200), one_line(a.get("hint", ""), 300)) if x),
                one_line(a["label"], 80),
                lambda: self.press(a, said, True),
            )
        if self.pressing:
            return app.tell("The last button is still at work.")
        self.pressing, chat = True, app.chat_id

        async def go() -> None:
            try:
                async with self.lock:  # After the changes that are on their way.
                    pass
                if said:  # A model can be asked for it, which takes a while. The card can be used meanwhile.
                    app.tell(f"{one_line(a['label'], 60)}: at work")
                got = await self.ask_press(a, said)
            finally:
                self.pressing = False
            if not got:
                return
            if self.is_attached:
                self.pressed(got)
            begun = got["started"]
            app.tell(
                got["note"]
                or (
                    "It is in your message"
                    if got["write"]
                    else f"{one_line(a['label'], 60)}: {len(begun)} started"
                    if len(begun) > 1
                    else f"{one_line(a['label'], 60)}: started"
                    if begun
                    else "Done"
                )
            )
            if chat != app.chat_id:
                return
            for one in begun:
                if one.get("attach") == "reference":
                    app.put_in(f"#{one['tag']}")
                elif one.get("attach"):
                    app.attach_made(
                        {"message": self.below(), "extra": one["extra"], "tag": one["tag"], "label": self.title}
                    )
            if got["write"]:
                self.write(clean(got["write"]))
            if got["send"]:
                app.send(got["send"][0], context=got["send"][1])

        app.run_worker(go())
        return None

    def write(self, text: str) -> None:
        """What the plugin wrote for the user to go on with. On lines of its own, below what stands there."""
        box = self.app.main.query_one(Box)  # type: ignore[attr-defined]
        box.move_cursor(box.document.end)
        box.insert(("\n\n" if box.text.strip() else "") + text)
        box.focus()

    def buttons(self, but: str = "") -> list[Command]:
        """All of them for the menu, also those that stand only there."""
        given, off = {a["id"]: k.upper() for k, a in self.letters().items()}, (self.panel or {}).get("problem", "")
        return [
            Command(
                f"press {a['id']}",
                "Buttons",
                one_line(a["label"], 80),
                lambda a=a: self.press(a),
                hint=one_line(a.get("hint", ""), 80),
                keys=given.get(a["id"], ""),
                off=a.get("off") or off,
            )
            for a in (self.panel or {}).get("actions") or []
            if a["id"] != but
        ]

    # --- drawing ---

    def parts(self) -> list[dict[str, Any]]:
        panel = self.panel
        if not panel:
            return self.nothing()
        return [
            *([{"kind": "text", "text": panel["problem"], "tone": "bad"}] if panel.get("problem") else []),
            *self.body(),
            *(
                {**a, "kind": "button"}
                for a in panel.get("actions") or []
                if not a.get("more") and not panel.get("problem")
            ),
        ]


class Card(OfPlugin):
    """One card, filled in by arrows and Enter or with the mouse."""

    def __init__(self, place: str, message: str, one: dict[str, Any]):
        super().__init__(one["panel"]["title"] if one["panel"] else "Card", place)
        self.message, self.one = message, one
        self.said: Any = None

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="page-body"):
            yield Making(self.message, [])
            yield Gallery([])
        yield Hint()

    def on_mount(self) -> None:
        super().on_mount()
        self.set_interval(1.0, self.look)

    @property
    def panel(self) -> dict[str, Any] | None:  # type: ignore[override]
        return self.one["panel"]

    @property
    def path_(self) -> str:
        return f"/messages/{self.message}/panels/{quote(self.one['id'], safe='')}"

    @property
    def extras(self) -> list[dict[str, Any]]:
        m = next((m for m in self.app.chat.path if m["id"] == self.message), None)  # type: ignore[attr-defined]
        return [e for e in (m or {}).get("extras") or [] if str(e.get("source") or "").startswith(self.one["scope"])]

    # --- what the server says ---

    def look(self) -> None:
        """What was started shows by itself: the chat already gets it."""
        now = [(e["id"], e["status"], len(e.get("images") or [])) for e in self.extras]
        if now != self.said:
            self.said = now
            self.load(quiet=True)

    @work(exclusive=True, group="load")
    async def load(self, quiet: bool = False) -> None:
        app: Any = self.app
        try:
            found = (await app.client.call("GET", f"/messages/{self.message}/panels"))["panels"]
        except Failed as error:
            if error.code == 404:
                return app.leave(self)
            return None if quiet else app.tell(error, bad=True)
        app.keep_cards(self.message, found)
        if one := next((c for c in found if c["id"] == self.one["id"]), None):
            await self.take(one)
        else:
            app.tell("This card is not there any more.")
            app.leave(self)
        return None

    async def take(self, one: dict[str, Any]) -> None:
        self.one = one
        self.app.keep_card(self.message, one)  # type: ignore[attr-defined]
        if one["panel"] and self.title != one["panel"]["title"]:
            self.title = one["panel"]["title"]
            self.app.say_path()  # type: ignore[attr-defined]
        await self.draw()

    # --- drawing ---

    def below(self) -> str:
        return self.message

    def nothing(self) -> list[dict[str, Any]]:
        return [{"kind": "text", "text": self.one.get("error") or "The plugin could not show this.", "tone": "bad"}]

    async def drawn(self) -> None:
        self.all = [
            s for e in reversed(self.extras) if e["status"] != "running" for s in of_extra(e, self.message, failed=True)
        ]
        for gallery in self.query(Gallery).filter(
            ".page-body > Gallery, .card-body > Gallery"
        ):  # None when the page was closed meanwhile.
            await gallery.show(self.all)
            gallery.display = bool(self.all)
        for making in self.query(Making):
            making.show(running(self.extras))

    def tiles(self) -> list[Widget]:
        return list(self.query(Picture))

    def words(self) -> tuple[str, list[tuple[str, str, str]]]:
        if picture := self.chosen_picture():
            words = [
                (c.keys, w, c.id)
                for c in self.commands()
                if (w := {"open": "large", "name": "name it", "attach": "attach", "save": "save"}.get(c.id))
            ]
            return f"{picture.name}  {one_line(picture.note or picture.about, 300)}", words
        return super().words()

    def say(self) -> None:
        super().say()
        picture = self.chosen_picture()
        for tile in self.query(Picture):
            tile.choose(self.active and tile.shown == picture)

    def choose(self, row: Any) -> None:
        was = self.chosen_picture()
        super().choose(row)
        if was:
            self.say()

    def commands(self) -> list[Command]:
        app: Any = self.app
        out, row, picture = [], self.chosen_row(), self.chosen_picture()
        if picture and picture.url:
            out += [
                Command("open", "Picture", "Large", lambda: app.show_pictures(picture), keys="Enter"),
                Command("save", "Picture", "Save…", lambda: app.save_picture(picture), keys="S"),
            ]
            if picture.tag:
                out[1:1] = [
                    Command(
                        "name", "Picture", "Name it in your message", lambda: app.put_in(f"#{picture.tag}"), keys="N"
                    ),
                    Command(
                        "attach",
                        "Picture",
                        "Attach",
                        lambda: app.attach_made(
                            {"message": self.message, "extra": picture.extra, "tag": picture.tag, "label": picture.name}
                        ),
                        keys="A",
                    ),
                ]
        else:
            out += [c for c in super().commands() if not c.id.startswith("press ") and c.id != "find"]
        out += self.buttons(row.item[1]["id"] if row and row.item[0] == "action" else "")
        out += [
            Command(
                f"stop {e['id']}",
                "Card",
                f"Stop {one_line(e.get('label') or e['title'], 60)}",
                lambda e=e: app.action_stop_making(self.message, e["id"]),
            )
            for e in running(self.extras)
        ]
        out += app.step_commands("chat", self.one["plugin"])
        return [*out, Command("browser", "Card", "Open the chat in the browser", app.browse, keys="O")]


class Carding(Paging):
    """The part of Terminal that knows the cards of the open chat."""

    def _begin_cards(self: Any) -> None:
        # By message: what it was asked for, and what came.
        self.cards: dict[str, tuple[str, list[dict[str, Any]]]] = {}

    @property
    def card_labels(self: Any) -> set[str]:
        return {
            str(x).lower()
            for p in self.plugins
            if p.get("enabled") and p.get("ready")
            for x in (p.get("panels") or {}).get("labels") or []
        }

    def cards_of(self: Any, message: Message) -> list[dict[str, Any]]:
        """Those that are known. Asks for them when that was not done yet, and the message is drawn again then."""
        labels = self.card_labels
        if not wanted(message, labels):
            return []
        # Not the state: it is not told anew when it changes, and the page asks itself.
        mark = f"{sorted(labels)} {hash(json.dumps(message['parts'], sort_keys=True, default=str))}"
        known = self.cards.get(message["id"])
        if not known or known[0] != mark:
            self.cards[message["id"]] = (mark, known[1] if known else [])
            self.run_worker(self._ask_cards(message["id"], mark))
        return self.cards[message["id"]][1]

    async def _ask_cards(self: Any, id: str, mark: str) -> None:
        try:
            found = (await self.client.call("GET", f"/messages/{id}/panels"))["panels"]
        except Failed:  # Their code stays, and an older server has none.
            return
        if (self.cards.get(id) or ("",))[0] == mark:
            self.keep_cards(id, found)

    def look_at_cards(self: Any, id: str) -> None:
        """Asks again, as something may have changed that the parts of the message do not tell."""
        if known := self.cards.get(id):
            self.run_worker(self._ask_cards(id, known[0]), exclusive=True, group=f"cards {id}")

    def keep_cards(self: Any, id: str, found: list[dict[str, Any]]) -> None:
        if (known := self.cards.get(id)) and known[1] != found:
            self.cards[id] = (known[0], found)
            self.dirty.add(id)
            self.redraw.set()

    def keep_card(self: Any, id: str, one: dict[str, Any]) -> None:
        if known := self.cards.get(id):
            self.keep_cards(id, [one if c["id"] == one["id"] else c for c in known[1]])

    def open_card(self: Any, message: str, id: str) -> None:
        if one := next((c for c in (self.cards.get(message) or ("", []))[1] if c["id"] == id), None):
            self.back_to(0)
            self.go(Card(self.workspace_id, message, one))
        else:
            self.tell("This card is not there any more.")

    def card_commands(self: Any, message: str) -> list[Command]:
        return [
            Command(
                f"card {n}",
                "",
                one_line(c["panel"]["title"] if c["panel"] else "Card", 100),
                lambda c=c: self.to_card(message, c["id"]),
                hint=one_line((c["panel"] or {}).get("about", ""), 60),
            )
            for n, c in enumerate((self.cards.get(message) or ("", []))[1])
        ]

    @work(exclusive=True, group="cards")
    async def open_cards(self: Any) -> None:
        """A list of the cards of the chat. A single one gets the keys at once."""
        labels, chat = self.card_labels, self.chat_id
        mine = [m for m in reversed(self.chat.path) if wanted(m, labels)][:20]
        for m in mine:
            self.cards_of(m)
            if not self.cards[m["id"]][1]:
                await self._ask_cards(m["id"], self.cards[m["id"]][0])
        if chat != self.chat_id:
            return None
        found = [c for m in mine for c in reversed(self.card_commands(m["id"]))]
        if not found:
            return self.tell("There are no cards in this chat.")
        if len(found) == 1:
            return self.start(found[0])
        for n, c in enumerate(found):
            c.id = f"card {n}"
        self.push_screen(Palette(found, title="Cards of this chat"), lambda c: self.start(c) if c else None)
        return None
