"""A card of a plugin where it stands in the chat: all of it, to fill in right there, and to fold to one line as on the page.

It has the same rows as the page of a card (cards.py). What differs is where the keys come from (inside.py) and what surrounds it.
"""

from __future__ import annotations

from typing import Any

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.content import Content
from textual.style import Style
from textual.widget import Widget
from textual.widgets import Static

from .cards import Card
from .chat import Message, one_line
from .commands import Command
from .forms import Row
from .making import Making
from .pictures import Gallery, Picture
from .windows import Menu

HEAD = ("head", "")  # The first line, when the keys are at it.


class Head(Static):
    """Its name. A click folds the card or unfolds it."""

    def on_click(self, event: events.Click) -> None:
        event.stop()
        card = next(a for a in self.ancestors if isinstance(a, InCard))

        if event.button == 3:
            card.menu(event.screen_offset)
        elif event.style.meta.get("large"):
            card.large()
        elif not self.screen.get_selected_text():
            card.fold()

    def on_resize(self) -> None:
        next(a for a in self.ancestors if isinstance(a, InCard)).draw_head()


class InCard(Card):
    """The card itself."""

    arrows = True
    pages = True  # Whether it can be opened as a page of its own.
    chosen, live, controls = None, False, ()  # Like a visual reply (visual.py), whose parts are not those of a card.

    def __init__(self, place: str, message: Message, one: dict[str, Any]):
        super().__init__(place, message["id"], one)
        self.set_classes("in-chat")
        self.at = HEAD
        # As it was left on the page, unless it was folded here.
        kept = (message.get("form_state") or {}).get(one["id"]) or {}
        folded = kept.get(f"{self.title}: folded") if isinstance(kept, dict) else None
        self.usual = not (folded.get("value") if isinstance(folded, dict) else folded)

    def compose(self) -> ComposeResult:
        yield Head()

        with Vertical(classes="card-body"):
            yield Making(self.message, [])
            yield Gallery([])

    def on_mount(self, event: events.Mount) -> None:
        event.prevent_default()
        self.said = self.states()
        # The chat already hears of what changes, so nothing is asked every few seconds.
        self.run_worker(self.draw(), group="draw")

    # --- what it is part of ---

    @property
    def active(self) -> bool:
        """Whether it has the keys."""
        return self.app.inside is self  # type: ignore[attr-defined]

    @property
    def open(self) -> bool:
        return self.app.folds.agents.get(self.place_of, self.usual)  # type: ignore[attr-defined]

    @property
    def place_of(self) -> str:
        return f"card {self.message} {self.one['id']}"

    async def renewed(self, message: Message) -> None:
        """The message changed, maybe with a new picture."""
        now = self.states()

        if now != self.said:
            self.said = now
            await self.draw()

    def states(self) -> list[tuple[Any, ...]]:
        """How far each picture of it is."""
        return [(e["id"], e["status"], len(e.get("images") or [])) for e in self.extras]

    def lost(self, rows: list[Row]) -> None:
        self.at = HEAD

    def box(self) -> Widget | None:
        return next(iter(self.query(".card-body")), None)

    async def sync(self, one: dict[str, Any]) -> None:
        """The message was drawn again, maybe with something new about this card."""
        now = self.states()

        if now != self.said:
            self.said = now
            self.load(quiet=True)
        elif one == self.one:
            return

        self.one = one
        await self.draw()

    def load(self, quiet: bool = False) -> None:  # type: ignore[override]
        self.app.look_at_cards(self.message)  # type: ignore[attr-defined]

    # --- drawing ---

    async def draw(self) -> None:
        if body := self.box():
            body.display = self.open

        if self.open:
            await super().draw()

        self.draw_head()

    def draw_head(self) -> None:
        if not (head := next(iter(self.query(Head)), None)):
            return

        signs = self.app.signs  # type: ignore[attr-defined]
        panel = self.panel or {}
        width = max(12, head.content_size.width or 60)
        large = Content.styled("As a page", "$muted").stylize(Style.from_meta({"large": True}))
        about = one_line(panel.get("problem") or panel.get("about") or self.one.get("error") or "", 300)
        name = Content.assemble(
            (f"{signs['open' if self.open else 'shut']} ", "$muted"),
            (one_line(self.title, 200), "$accent bold"),
            (f"  {about}" if about else "", "$danger" if panel.get("problem") or not self.panel else "$muted"),
        )

        if width >= 40 and self.pages:
            name = name.truncate(width - large.cell_length - 2, ellipsis=True, pad=True) + Content("  ") + large
        else:
            name = name.truncate(width, ellipsis=True)

        head.update(name)
        head.set_class(self.active and self.at == HEAD, "chosen")
        self.set_class(self.active, "inside")
        self.set_class(not self.open, "folded")

    def say(self) -> None:
        super().say()
        self.draw_head()

    def say_hint(self) -> None:
        if self.active:
            self.app.say()  # type: ignore[attr-defined]

    def hint(self) -> str:
        """What the keys do, for the last line of the window."""
        if self.at == HEAD:
            words = [f"Enter {'fold' if self.open else 'unfold'}", *(["↓ into it"] if self.open else [])]
        else:
            words = [f"{key} {what}" for key, what, _ in self.words()[1]]

        main = next(
            (
                f"{k.upper()} {one_line(a['label'], 30).lower()}"
                for k, a in self.letters().items()
                if a.get("main") and not a.get("off")
            ),
            "",
        )
        return "   ".join(filter(None, ["Esc back", *words, main, "M more", "Tab next"]))

    # --- folding ---

    def fold(self, open: bool | None = None) -> None:
        folds = self.app.folds  # type: ignore[attr-defined]
        now = not self.open if open is None else open
        folds.agents.pop(self.place_of, None)  # The newest stand at the end.
        folds.agents[self.place_of] = now
        folds.save()

        if not now:
            self.at = HEAD

        self.run_worker(self.draw(), group="draw")
        self.say_hint()

    def large(self) -> None:
        self.app.open_card(self.message, self.one["id"])  # type: ignore[attr-defined]

    # --- the keys ---

    def stops(self) -> list[Widget]:
        head: list[Widget] = [self.query_one(Head)]
        return [*head, *self.rows(), *self.tiles()] if self.open else head

    def here(self) -> int:
        """Which of the stops is chosen."""
        chosen, picture = self.chosen_row(), self.chosen_picture()

        for n, one in enumerate(self.stops()):
            if one is chosen or isinstance(one, Picture) and picture and one.shown == picture:
                return n

        return 0

    def wake(self) -> None:
        """The keys come to it."""
        self.load(quiet=True)
        self.say()
        self.show_chosen()

    def rest(self) -> None:
        """They go somewhere else."""
        if self.is_attached:
            self.at = HEAD
            self.say()

    def step(self, by: int) -> None:
        stops = self.stops()
        self.under = ""  # The keys count now, wherever the mouse was left.
        to = stops[max(0, min(len(stops) - 1, self.here() + by))]

        if isinstance(to, Row):
            self.at = self.name_of(to.item)
        elif isinstance(to, Picture):
            self.at = ("picture", to.shown.url or to.shown.extra)
        else:
            self.at = HEAD

        self.say()
        self.show_chosen()

    def show_chosen(self, tries: int = 5) -> None:
        """Brings what is chosen into sight, with the whole card when its first line is chosen."""
        to = self.stops()[self.here()]
        whole = self if self.at == HEAD else to
        log = self.app.main.query_one("#log")  # type: ignore[attr-defined]
        self.app.reading()  # type: ignore[attr-defined]

        def go() -> None:
            if whole.is_attached:
                top = whole.virtual_region.height > log.size.height
                log.scroll_to_widget(whole, animate=False, top=top, force=True)
                self.set_timer(0.05, look)

        # The cards above may still be growing, and then it was scrolled to the wrong place.
        def look() -> None:
            if tries and self.active and to.is_attached and not log.region.overlaps(to.region):
                self.show_chosen(tries - 1)

        self.call_after_refresh(go)

    def key(self, key: str) -> bool:
        if key in ("pageup", "pagedown"):
            return False

        if self.at == HEAD and key in ("enter", "space", "left", "right"):
            self.fold({"left": False, "right": True}.get(key))
            return True

        if super().key(key):
            return True

        for c in self.commands():
            if c.keys and c.keys.lower() == {"delete": "x"}.get(key, key):
                self.app.start(c)  # type: ignore[attr-defined]
                return True

        return False

    def choose(self, row: Any) -> None:
        """A click only uses what is there. The keys stay in the message, so that no letter of it presses a button."""
        self.app.reading()  # type: ignore[attr-defined]
        self.at = self.name_of(row.item)  # For its menu, and for the keys when they come.
        self.say()

    def pressed(self, got: dict[str, Any]) -> None:
        super().pressed(got)

        if self.active and (got["write"] or got["send"]):
            self.app.leave_inside()  # type: ignore[attr-defined]  It goes on in the message.

    def to_band(self, name: str) -> None:
        super().to_band(name)
        self.app.to_control(self, None)  # type: ignore[attr-defined]

    # --- what can be done ---

    def commands(self) -> list[Command]:
        fold = Command("fold", "Card", "Fold it" if self.open else "Unfold it", self.fold)
        large = [Command("large", "Card", "As a page of its own", self.large)] if self.pages else []
        return [*super().commands(), fold, *large]

    def menu(self, at: Any = None) -> None:
        app: Any = self.app
        app.push_screen(Menu(self.commands(), at, one_line(self.title, 60)), lambda c: app.start(c) if c else None)
