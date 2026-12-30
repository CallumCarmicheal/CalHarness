"""The small windows: finding things, one line of text, a question, signing in, and the look."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from textual import events, on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.geometry import Offset
from textual.message import Message as Event
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Button, Checkbox, Input, Label, OptionList, Static, TextArea
from textual.widgets.option_list import Option

from .chat import clean, one_line
from .client import Client, Failed
from .commands import MODES, Command, find, in_mode
from .fields import Area, Field
from .options import CHOICES, Options
from .parts import Prose
from .themes import THEMES


class Window(ModalScreen[Any]):
    """Closes with Esc, or with a click beside it."""

    BINDINGS = [("escape", "leave", "Close")]

    def action_leave(self) -> None:
        self.dismiss(None)

    def on_click(self, event: events.Click) -> None:
        if self.get_widget_at(*event.screen_offset)[0] is self:
            self.action_leave()


class Rows(OptionList):
    can_focus = False


class Palette(Window):
    """Finds anything. The first character says what is searched. Also used for every list to choose from."""

    def __init__(
        self,
        commands: list[Command],
        start: str = "",
        title: str = "",
        recent: list[str] | None = None,
        search: Callable[[str], Awaitable[list[Command]]] | None = None,
        note: str = "",
        stay: str = "",
        above: Widget | None = None,
    ):
        super().__init__()
        self.note, self.stay, self.above = note, stay, above
        self.all, self.start, self.heading, self.recent, self.search = commands, start, title, recent or [], search
        self.rows: list[Command] = []
        self.asked = 0

    def compose(self) -> ComposeResult:
        with Vertical(classes="window tall"):
            if self.heading:
                yield Label(Content(self.heading), classes="window-title")
            if self.note:
                yield Label(Content(self.note), classes="window-text")
            if self.above:
                yield self.above
            yield Field(
                self.start,
                placeholder="Find" if self.heading else "Find a chat or command",
                select_on_focus=False,
                id="find",
            )
            yield Rows(id="found")
            if not self.heading:
                yield Label("> commands   @ chats   # messages   ? help", classes="hint")

    def on_mount(self) -> None:
        self.query_one("#find").focus()
        self.fill()

    def _mode(self, text: str) -> tuple[str, str]:
        first = text.lstrip()[:1]
        return (first, text.lstrip()[1:]) if first and first in MODES and not self.heading else ("", text)

    def fill(self) -> None:
        mode, text = self._mode(self.query_one("#find", Input).value)
        self.asked += 1
        if mode == "#":
            self._put([])
            if len(text.strip()) > 1 and self.search:
                self.run_worker(self._look(text.strip(), self.asked), exclusive=True)
            return None
        if mode == "?":
            return self._put(
                [
                    (
                        "Type one of these first",
                        [Command(f"mode {m}", "", said, keys=m or "nothing") for m, said in MODES.items() if m != "?"],
                    )
                ]
            )
        many = bool(self.heading or mode)
        self._put(find(in_mode(self.all, mode), text, [] if self.heading else self.recent, 400 if many else 7))
        return None

    async def _look(self, words: str, mine: int) -> None:
        found = await self.search(words) if self.search else []
        if mine == self.asked and self.is_attached:
            self._put([("In chats", found)] if found else [])

    def _put(self, groups: list[tuple[str, list[Command]]]) -> None:
        rows, room = self.query_one("#found", OptionList), max(20, self.query_one("#found").size.width - 3)
        self.rows, options = [], []
        for name, items in groups:
            if name and not (self.heading and len(groups) == 1):
                options.append(Option(Content.styled(name, "$muted bold"), disabled=True))
            for c in items:
                state = "" if not c.switch else "on" if c.on else "off"
                right = "  ".join(t for t in (one_line(c.off or c.hint, 60), state, c.keys) if t)
                left = Content(one_line(c.title, 300))
                space = room - Content(right).cell_length - 2 - 2 * bool(c.mark)
                line = left.truncate(max(12, space), ellipsis=True, pad=space > 12)
                options.append(
                    Option(
                        Content.assemble(
                            ("■ " if c.mark else "", c.mark or "$ink"),
                            (line.plain, "$muted" if c.off else "$accent" if c.on else "$ink"),
                            ("  " + right, "$muted"),
                        ),
                        id=str(len(self.rows)),
                    )
                )
                self.rows.append(c)
        rows.clear_options()
        rows.add_options(options or [Option(Content.styled("Nothing matches", "$muted"), disabled=True)])
        at = next((n for n, c in enumerate(self.rows) if self.stay and c.id == self.stay), 0)
        rows.highlighted = next((i for i, o in enumerate(options) if o.id == str(at)), None)

    def on_input_changed(self, event: Input.Changed) -> None:
        self.stay = self.stay if event.value == self.start else ""
        self.fill()

    def on_resize(self) -> None:
        self.call_after_refresh(self.fill)

    def on_key(self, event: events.Key) -> None:
        rows = self.query_one("#found", OptionList)
        move = {
            "down": rows.action_cursor_down,
            "up": rows.action_cursor_up,
            "pagedown": rows.action_page_down,
            "pageup": rows.action_page_up,
        }.get(event.key)
        if move:
            event.stop()
            event.prevent_default()
            move()

    def on_input_submitted(self) -> None:
        rows = self.query_one("#found", OptionList)
        if rows.highlighted is not None and (id := rows.get_option_at_index(rows.highlighted).id):
            self._pick(int(id))

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_id:
            self._pick(int(event.option_id))

    def _pick(self, at: int) -> None:
        c = self.rows[at]
        if c.off:
            return
        if c.id.startswith("mode "):
            box = self.query_one("#find", Input)
            box.value = c.id[5:]
            box.cursor_position = len(box.value)
            return
        self.dismiss(c)


def split(parts: list[float], width: int) -> list[int]:
    """Shares a line among them. Whatever there is gets at least one letter, as long as there are enough."""
    total = sum(parts) or 1
    out = [max(1, int(p * width / total)) for p in parts]
    while sum(out) > width and max(out) > 1:
        out[max(range(len(out)), key=lambda i: out[i])] -= 1
    while out and sum(out) < width:
        out[max(range(len(out)), key=lambda i: parts[i] * width / total - out[i])] += 1
    return out


class Bar(Static):
    """What fills the context, each group in its colour, and below it what the colours mean."""

    def __init__(self, parts: list[tuple[str, int, str]]):
        super().__init__(classes="bar-of-all")
        self.parts = parts

    def on_resize(self) -> None:
        width, total = self.size.width, sum(n for _, n, _ in self.parts) or 1
        cells = split([n for _, n, _ in self.parts], width)
        line = Content.assemble(*((" " * n, f"on {colour}") for n, (_, _, colour) in zip(cells, self.parts)))
        rows, row = [line, line] if self.app.size.height >= 30 else [line], Content("")
        for name, n, colour in self.parts:
            percent = 100 * n / total
            one = Content.assemble(("■ ", colour), name, (f" {percent:.1f}%" if percent >= 0.1 else " <0.1%", "$muted"))
            if row.cell_length and row.cell_length + 3 + one.cell_length > width:
                rows, row = [*rows, row], Content("")
            row = row + Content("   ") + one if row.cell_length else one
        self.update(Content("\n").join([*rows, row]))


class Choices(OptionList):
    """A list whose rows also have a menu, with the right button."""

    class Clicked(Event):
        def __init__(self, rows: Choices, at: Offset):
            super().__init__()
            self.rows, self.at = rows, at

        @property
        def control(self) -> Choices:
            return self.rows

    class Menu(Clicked):
        """The right button."""

    class Tick(Clicked):
        """Ctrl and the left button: this one too."""

    async def on_click(self, event: events.Click) -> None:
        if event.button != 3 and not event.ctrl:
            return
        event.stop()
        event.prevent_default()  # The list would open the row.
        at = event.style.meta.get("option")
        if at is not None and not self.get_option_at_index(at).disabled:
            self.highlighted = at
        self.post_message((self.Menu if event.button == 3 else self.Tick)(self, event.screen_offset))


class Menu(Window):
    """A small menu where the mouse is, or beside what is chosen. Every row has the letter that does the same without it."""

    def __init__(self, commands: list[Command], at: Offset | None = None, title: str = ""):
        super().__init__()
        self.commands, self.at, self.heading = [c for c in commands if not c.quiet], at, title
        self.styles.align = ("left", "top")

    def compose(self) -> ComposeResult:
        with Vertical(id="menu"):
            if self.heading:
                yield Label(Content(one_line(self.heading, 60)), id="menu-title")
            yield OptionList(id="menu-rows")

    def on_mount(self) -> None:
        room = min(64, max(6, self.app.size.width - 5))
        names = [("✓ " if c.on else "") + c.title for c in self.commands]
        width = min(
            room,
            max(
                [Content(n).cell_length + len(c.keys) + 3 for n, c in zip(names, self.commands)]
                + [16, min(60, Content(self.heading).cell_length)]
            ),
        )
        rows, box, group = (
            self.query_one(OptionList),
            self.query_one("#menu"),
            self.commands[0].group if self.commands else "",
        )
        for n, (name, c) in enumerate(zip(names, self.commands)):
            if c.group != group:
                rows.add_option(None)
                group = c.group
            rows.add_option(
                Option(
                    Content.assemble(
                        (
                            Content(name).truncate(width - len(c.keys) - 2, ellipsis=True, pad=True).plain,
                            "$muted" if c.off else "$ink",
                        ),
                        ("  " + c.keys, "$muted"),
                    ),
                    id=str(n),
                )
            )
        rows.highlighted = 0
        rows.focus()
        tall = min(
            self.app.size.height - 2,
            len(self.commands) + len({c.group for c in self.commands}) + 1 + bool(self.heading),
        )
        box.styles.width, box.styles.height = width + 4, tall
        at = self.at or Offset((self.app.size.width - width) // 2, (self.app.size.height - tall) // 3)
        box.styles.offset = (
            max(0, min(at.x, self.app.size.width - width - 4)),
            max(0, min(at.y, self.app.size.height - tall)),
        )

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.dismiss(self.commands[int(event.option_id or 0)])

    def on_key(self, event: events.Key) -> None:
        key = {"left": "←", "right": "→", "delete": "x", "slash": "/"}.get(event.key, event.key)
        # Enter is for the row that is chosen.
        if c := next((c for c in self.commands if c.keys and key != "enter" and c.keys.lower() == key), None):
            event.stop()
            self.dismiss(c)


class Line(Window):
    """Asks for one line."""

    def __init__(
        self,
        title: str,
        text: str = "",
        placeholder: str = "",
        secret: bool = False,
        note: str = "",
        check: Callable[[str], str] | None = None,
        empty: bool = False,
    ):
        super().__init__()
        self.heading, self.text, self.placeholder, self.secret, self.note, self.check, self.empty = (
            title,
            text,
            placeholder,
            secret,
            note,
            check,
            empty,
        )

    def compose(self) -> ComposeResult:
        with Vertical(classes="window"):
            yield Label(Content(self.heading), classes="window-title")
            if self.note:
                yield Label(Content(clean(self.note)), classes="problem")
            yield Field(self.text, placeholder=self.placeholder, password=self.secret)
            yield Label("", classes="problem", id="line-problem")
            yield Label("Enter to go on, Esc to leave", classes="hint")

    def on_mount(self) -> None:
        self.query_one("#line-problem").display = False
        self.query_one(Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if problem := self.check(event.value) if self.check else "":
            self.query_one("#line-problem", Label).update(Content(problem))
            self.query_one("#line-problem").display = True
        elif event.value.strip() or self.empty:
            self.dismiss(event.value if self.secret else event.value.strip())


class Choose(Window):
    """A question with a few answers. The first one is the careful one."""

    def __init__(self, title: str, text: str, answers: list[tuple[str, str]]):
        super().__init__()
        self.heading, self.text, self.given = title, text, answers

    def compose(self) -> ComposeResult:
        with Vertical(classes="window"):
            yield Label(Content(self.heading), classes="window-title")
            if self.text:
                yield Label(Content(clean(self.text)), classes="window-text")
            yield OptionList(*(Option(Content(text), id=id) for id, text in self.given))

    def on_mount(self) -> None:
        self.query_one(OptionList).focus()
        self.query_one(OptionList).highlighted = 0

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option_id)


class SignIn(Window):
    """The same sign-in as on the page. The password is sent and then forgotten. The first account is made in welcome.py."""

    def __init__(self, client: Client, name: str = "CalHarness"):
        super().__init__()
        self.client, self.called = client, name

    def compose(self) -> ComposeResult:
        with Vertical(classes="window"):
            yield Label(Content(f"Sign in to {self.called}"), classes="window-title")
            yield Label(
                Content.assemble((self.client.address, "$muted"), "   ", ("Change", "$accent underline")), id="server"
            )
            if self.client.open_to_others:
                yield Label(
                    "This address has no HTTPS: others in the network could read the password.", classes="problem"
                )
            yield Field(placeholder="Email or name", id="login")
            yield Field(placeholder="Password", password=True, id="password")
            yield Label("", classes="problem", id="problem")
            yield Label("Enter to go on, F2 another server, Esc to leave", classes="hint")

    def on_key(self, event: events.Key) -> None:
        if event.key == "f2":
            event.stop()
            self.dismiss("server")

    @on(events.Click, "#server")
    def _server(self) -> None:
        self.dismiss("server")

    def on_mount(self) -> None:
        self.query_one("#problem").display = False
        boxes = list(self.query(Input))
        next((b for b in boxes if not b.value), boxes[-1]).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        boxes = list(self.query(Input))
        empty = next((b for b in boxes if not b.value.strip()), None)
        if empty:
            empty.focus()
        else:
            self.run_worker(self._go({b.id: b.value for b in boxes}), exclusive=True)

    async def _go(self, given: dict[Any, str]) -> None:
        try:
            await self.client.sign_in(given["login"], given["password"])
        except Failed as error:
            label = self.query_one("#problem", Label)
            label.update(Content(clean(error)))
            label.display = True
            box = self.query_one("#password", Input)
            box.value = ""
            box.focus()
            return
        self.dismiss(True)


class Locked(Window):
    """In place of everything while this terminal is locked. As LockedPage in Users.tsx."""

    def __init__(self, client: Client, name: str, called: str = "CalHarness"):
        super().__init__()
        self.client, self.who, self.called = client, name, called

    def compose(self) -> ComposeResult:
        with Vertical(classes="window"):
            yield Label(Content(f"{self.called} is locked"), classes="window-title")
            yield Label(Content(clean(self.who)))
            yield Field(placeholder="Your password", password=True)
            yield Label("", classes="problem", id="problem")
            yield Label("Enter to unlock, Esc to leave", classes="hint")
            yield Label(Content.assemble(("F2", "$ink"), " to sign out instead"), classes="hint", id="out")

    def on_mount(self) -> None:
        self.query_one("#problem").display = False
        self.query_one(Input).focus()

    def on_key(self, event: events.Key) -> None:
        if event.key == "f2":
            event.stop()
            self._out()

    @on(events.Click, "#out")
    def _out(self) -> None:
        self.run_worker(self._go(self.client.sign_out(), "out"), exclusive=True)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.value:
            self.run_worker(self._go(self.client.unlock(event.value), "open"), exclusive=True)

    async def _go(self, call: Awaitable[None], done: str) -> None:
        try:
            await call
        except Failed as error:
            label, box = self.query_one("#problem", Label), self.query_one(Input)
            label.update(Content(clean(error)))
            label.display = True
            box.value = ""
            box.focus()
            return
        self.dismiss(done)


class Look(Window):
    """Every option of tui.toml. Left and right change one, and it shows at once."""

    def __init__(self, options: Options, change: Callable[[str, Any], None]):
        super().__init__()
        self.options, self.change = options, change
        self.keys = list(CHOICES)

    def compose(self) -> ComposeResult:
        with Vertical(classes="window tall"):
            yield Label("Look and layout", classes="window-title")
            yield OptionList(id="look")
            yield Label(Content(f"← → change   Enter write or choose   Kept in {self.options.file}"), classes="hint")

    def on_mount(self) -> None:
        self.query_one("#look").focus()
        self.fill(self.keys[0])

    def on_resize(self) -> None:
        self.call_after_refresh(self.fill, self.at)

    @property
    def at(self) -> str:
        rows = self.query_one("#look", OptionList)
        return (rows.get_option_at_index(rows.highlighted).id if rows.highlighted is not None else None) or self.keys[0]

    def _said(self, key: str) -> str:
        value = self.options[key]
        if key == "theme":
            return "As on the page" if value == "account" else THEMES[value][0]
        return (
            {"account": "As on the page", True: "On", False: "Off", "": "That of the theme"}.get(value, str(value))
            if not isinstance(value, (list, int)) or isinstance(value, bool)
            else ", ".join(value) or "Nothing"
            if isinstance(value, list)
            else str(value)
        )

    def fill(self, stay: str) -> None:
        rows, options, group = self.query_one("#look", OptionList), [], ""
        room = max(30, rows.size.width - 3)
        for key in self.keys:
            section, _, _, name = CHOICES[key]
            if section != group:
                options.append(Option(Content.styled(section, "$muted bold"), disabled=True))
                group = section
            value = self._said(key)
            options.append(
                Option(
                    Content.assemble(
                        (Content(name).truncate(max(10, room - len(value) - 2), ellipsis=True, pad=True).plain, "$ink"),
                        ("  " + value, "$accent"),
                    ),
                    id=key,
                )
            )
        rows.clear_options()
        rows.add_options(options)
        rows.highlighted = next(i for i, o in enumerate(options) if o.id == stay)

    def _step(self, key: str, way: int) -> None:
        kind, value = CHOICES[key][2], self.options[key]
        if kind is bool:
            new: Any = not value
        elif isinstance(kind, tuple):
            new = max(kind[0], min(kind[1], value + way * (2 if kind[1] <= 60 else 10)))
        elif isinstance(kind, list) and key != "status":
            new = kind[(kind.index(value) + way) % len(kind)]
        else:
            return
        self._set(key, new)

    def _set(self, key: str, value: Any) -> None:
        try:
            self.change(key, value)
        except (ValueError, OSError) as error:
            self.notify(clean(error), severity="error", markup=False)
        self.call_after_refresh(self.fill, key)

    def on_key(self, event: events.Key) -> None:
        if event.key in ("left", "right"):
            event.stop()
            self._step(self.at, 1 if event.key == "right" else -1)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        key = str(event.option_id)
        kind = CHOICES[key][2]
        if key == "theme":
            rows = [Command("account", "", "As on the page", on=self.options[key] == "account" or None)] + [
                Command(id, "", t[0], on=self.options[key] == id or None) for id, t in THEMES.items()
            ]
            self.app.push_screen(Palette(rows, title="Theme"), lambda c: self._set(key, c.id) if c else None)
        elif key == "status":
            self.app.push_screen(
                Line(CHOICES[key][3], " ".join(self.options[key]), " ".join(kind)),
                lambda t: self._set(key, t.replace(",", " ").split()) if t is not None else None,
            )
        elif kind == "colour":
            self.app.push_screen(
                Line("Accent", self.options[key], "#d98a4f, or none"),
                lambda t: self._set(key, "" if t == "none" else t) if t is not None else None,
            )
        elif isinstance(kind, tuple):
            self.app.push_screen(
                Line(CHOICES[key][3], str(self.options[key]), f"{kind[0]} to {kind[1]}"),
                lambda t: self._set(key, int(t) if t.isdecimal() else -1) if t is not None else None,
            )
        else:
            self._step(key, 1)


READ_MOST = (6000, 600_000)  # Lines and letters that are drawn at once. Copying takes all of it.


class Reader(Window):
    """Something to read. With `live` it is asked for again while it is open."""

    BINDINGS = [("c", "copy", "Copy"), ("q", "leave", "Close")]

    def __init__(
        self, title: str, get: Callable[[], str | Content], live: bool = False, markdown: bool = False, hint: str = ""
    ):
        super().__init__()
        self.heading, self.get, self.live, self.markdown, self.more = title, get, live, markdown, hint
        self.said: str | Content = ""

    def compose(self) -> ComposeResult:
        with Vertical(classes="window tall wide"):
            yield Label(Content(self.heading), classes="window-title")
            if self.more:
                yield Label(Content(self.more), classes="window-text")
            with VerticalScroll(id="reading"):
                yield Prose("") if self.markdown else Static(id="read")
            yield Label("↑ ↓ PgUp PgDn move   C copy   Esc close", classes="hint")

    async def on_mount(self) -> None:
        self.query_one("#reading").focus()
        await self.fill()
        if self.live:
            self.set_interval(0.3, self.fill)

    async def fill(self) -> None:
        said, box = self.get(), self.query_one("#reading", VerticalScroll)
        if said == self.said:
            return
        self.said, follows = said, self.live and (box.is_vertical_scroll_end or not box.max_scroll_y)
        if self.markdown:
            await self.query_one(Prose).show(str(said))
        else:
            text = said if isinstance(said, Content) else Content(clean(said))
            lines, letters = READ_MOST
            if len(text) > letters:
                text = text[:letters] + Content.styled("\n… There is more. C copies all of it.", "$muted")
            if text.plain.count("\n") > lines:
                text = Content("\n").join(
                    [*text.split("\n")[:lines], Content.styled("… There is more. C copies all of it.", "$muted")]
                )
            self.query_one("#read", Static).update(text)
        if follows:
            self.call_after_refresh(box.scroll_end, animate=False)

    def action_copy(self) -> None:
        self.app.copy(clean(self.said if isinstance(self.said, str) else self.said.plain))  # type: ignore[attr-defined]


class Write(Window):
    """A text to change. Gives the button that was pressed and the text. The first button also has Ctrl+S."""

    def __init__(
        self,
        title: str,
        text: str,
        buttons: list[tuple[str, str]],
        hint: str = "",
        check: Callable[[str], str] | None = None,
        ending: str = ".md",
        empty: bool = False,
    ):
        super().__init__()
        self.heading, self.text, self.given, self.more, self.check, self.ending, self.empty = (
            title,
            text,
            buttons,
            hint,
            check,
            ending,
            empty,
        )
        self.sure = False

    def compose(self) -> ComposeResult:
        with Vertical(classes="window tall wide"):
            yield Label(Content(self.heading), classes="window-title")
            if self.more:
                yield Label(Content(self.more), classes="window-text")
            yield Area(
                self.text,
                soft_wrap=True,
                show_line_numbers=False,
                highlight_cursor_line=False,
                tab_behavior="focus",
                id="writing",
            )
            yield Label("", classes="problem", id="problem")
            with Horizontal(classes="buttons"):
                for id, name in self.given:
                    yield Button(Content(name), id=f"do-{id}", compact=True)
                yield Button("Cancel", id="do-", compact=True)
            yield Label(
                Content(f"Ctrl+S {self.given[0][1].lower()}   Ctrl+G your own editor   Esc leave"), classes="hint"
            )

    def on_mount(self) -> None:
        self.query_one("#problem").display = False
        box = self.query_one(TextArea)
        box.move_cursor(box.document.end)
        box.focus()

    def say(self, text: str) -> None:
        label = self.query_one("#problem", Label)
        label.update(Content(clean(text)))
        label.display = bool(text)

    def on_text_area_changed(self) -> None:
        self.sure = False
        self.say("")

    async def on_event(self, event: events.Event) -> None:
        if isinstance(event, events.Paste):
            event.text = clean(event.text)
        await super().on_event(event)

    def on_key(self, event: events.Key) -> None:
        if event.key in ("ctrl+s", "ctrl+g"):
            event.stop()
            event.prevent_default()
            if event.key == "ctrl+s":
                self.finish(self.given[0][0])
            elif (text := self.app.write_outside(self.query_one(TextArea).text, self.ending)) is not None:  # type: ignore[attr-defined]
                self.query_one(TextArea).text = text.rstrip("\n")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        id = str(event.button.id)[3:]
        self.finish(id) if id else self.dismiss(None)

    def finish(self, id: str) -> None:
        text = self.query_one(TextArea).text
        if not text.strip() and not self.empty:
            return self.say("There is no text yet.")
        if problem := self.check(text) if self.check else "":
            return self.say(problem)
        self.dismiss((id, text))
        return None

    def action_leave(self) -> None:
        if self.query_one(TextArea).text != self.text and not self.sure:
            self.sure = True
            return self.say("Esc once more throws your changes away.")
        self.dismiss(None)
        return None


class UndoFiles(Window):
    """What going back would do to each file, before anything is done. The same as `Ask` in FileChanges.tsx."""

    HOW = {
        False: {"deleted": "is deleted", "comes back": "comes back", "changed": "is changed back"},
        True: {"deleted": "is deleted", "comes back": "is made again", "changed": "is changed again"},
    }

    def __init__(self, client: Client, message: str, last: bool, again: bool):
        super().__init__()
        self.client, self.message, self.last, self.again = client, message, last, again
        self.asked = 0

    def compose(self) -> ComposeResult:
        with Vertical(classes="window"):
            yield Label("Do these changes again?" if self.again else "Undo changes to files?", classes="window-title")
            if not self.last:
                yield Checkbox("Also those of the replies below", id="below")
            with VerticalScroll(id="undo-files", can_focus=False):
                yield Static("Looking…", id="told")
            yield Label("The messages stay. What a command changed is not covered.", classes="hint")
            yield Label("", classes="problem", id="problem")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="no", compact=True)
                yield Button("Do again" if self.again else "Undo", id="yes", compact=True, disabled=True)

    def on_mount(self) -> None:
        self.query_one("#problem").display = False
        self.query_one("#no").focus()
        self.look()

    def on_checkbox_changed(self) -> None:
        self.look()

    def look(self) -> None:
        self.query_one("#yes").disabled = True
        self.run_worker(self._send(True), exclusive=True)

    async def _send(self, look: bool) -> None:
        box = self.query("#below")
        try:
            told = await self.client.call(
                "POST",
                f"/messages/{self.message}/files",
                {"below": bool(box) and box.first(Checkbox).value, "again": self.again, "look": look},
            )
        except Failed as error:
            label = self.query_one("#problem", Label)
            label.update(Content(clean(error)))
            label.display = True
            return None
        if not look and not told["left"]:
            return self.dismiss(True)
        rows = [
            Content.assemble(
                (clean(f["path"]), "$ink"), ("  " + ("Done" if not look else self.HOW[self.again][f["what"]]), "$muted")
            )
            for f in told["files"]
        ]
        rows += [
            Content.assemble((clean(f["path"]), "$ink"), (f"  Left as it is: {clean(f['why'])}", "$danger"))
            for f in told["left"]
        ]
        self.query_one("#told", Static).update(
            Content("\n").join(rows) if rows else Content("The files are already like that.")
        )
        self.query_one("#yes").disabled = not look or not told["files"]
        if not look:
            self.query_one("#no", Button).label = "Close"
            self.query_one("#no").focus()
        return None

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "no":
            self.dismiss(None)
        else:
            event.button.disabled = True
            self.run_worker(self._send(False), exclusive=True)
