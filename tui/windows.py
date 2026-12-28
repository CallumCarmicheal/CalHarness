"""The small windows: finding things, one line of text, a question, signing in, and the look."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Input, Label, OptionList
from textual.widgets.option_list import Option

from .chat import clean, one_line
from .client import Client, Failed
from .commands import MODES, Command, find, in_mode
from .options import CHOICES, Options
from .themes import THEMES


class Window(ModalScreen[Any]):
    """Closes with Esc, or with a click beside it."""

    BINDINGS = [("escape", "leave", "Close")]

    def action_leave(self) -> None:
        self.dismiss(None)

    def on_click(self, event: events.Click) -> None:
        if event.widget is self:
            self.action_leave()


class Rows(OptionList):
    can_focus = False


class Palette(Window):
    """Finds anything. The first character says what is searched. Also used for every list to choose from."""

    def __init__(self, commands: list[Command], start: str = "", title: str = "", recent: list[str] | None = None, search: Callable[[str], Awaitable[list[Command]]] | None = None):
        super().__init__()
        self.all, self.start, self.heading, self.recent, self.search = commands, start, title, recent or [], search
        self.rows: list[Command] = []
        self.asked = 0

    def compose(self) -> ComposeResult:
        with Vertical(classes="window tall"):
            if self.heading:
                yield Label(Content(self.heading), classes="window-title")
            yield Input(self.start, placeholder="Find" if self.heading else "Find a chat or command", select_on_focus=False, id="find")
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
            return
        if mode == "?":
            return self._put([("Type one of these first", [Command(f"mode {m}", "", said, keys=m or "nothing") for m, said in MODES.items() if m != "?"])])
        many = bool(self.heading or mode)
        self._put(find(in_mode(self.all, mode), text, [] if self.heading else self.recent, 400 if many else 7))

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
                space = room - Content(right).cell_length - 2
                line = left.truncate(max(12, space), ellipsis=True, pad=space > 12)
                options.append(Option(Content.assemble((line.plain, "$muted" if c.off else "$accent" if c.on else "$ink"), ("  " + right, "$muted")), id=str(len(self.rows))))
                self.rows.append(c)
        rows.clear_options()
        rows.add_options(options or [Option(Content.styled("Nothing matches", "$muted"), disabled=True)])
        rows.highlighted = next((i for i, o in enumerate(options) if not o.disabled), None)

    def on_input_changed(self) -> None:
        self.fill()

    def on_resize(self) -> None:
        self.call_after_refresh(self.fill)

    def on_key(self, event: events.Key) -> None:
        rows = self.query_one("#found", OptionList)
        move = {"down": rows.action_cursor_down, "up": rows.action_cursor_up, "pagedown": rows.action_page_down, "pageup": rows.action_page_up}.get(event.key)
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


class Line(Window):
    """Asks for one line."""

    def __init__(self, title: str, text: str = "", placeholder: str = "", secret: bool = False, note: str = ""):
        super().__init__()
        self.heading, self.text, self.placeholder, self.secret, self.note = title, text, placeholder, secret, note

    def compose(self) -> ComposeResult:
        with Vertical(classes="window"):
            yield Label(Content(self.heading), classes="window-title")
            if self.note:
                yield Label(Content(clean(self.note)), classes="problem")
            yield Input(self.text, placeholder=self.placeholder, password=self.secret)
            yield Label("Enter to go on, Esc to leave", classes="hint")

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.value.strip():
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
    """The same sign-in as on the page, or the first account of a new CalHarness. The password is sent and then forgotten."""

    def __init__(self, client: Client, new: bool):
        super().__init__()
        self.client, self.new = client, new

    def compose(self) -> ComposeResult:
        with Vertical(classes="window"):
            yield Label("Your first account" if self.new else "Sign in to CalHarness", classes="window-title")
            yield Label(Content(self.client.address), classes="hint")
            if self.client.open_to_others:
                yield Label("This address has no HTTPS: others in the network could read the password.", classes="problem")
            if self.new:
                yield Input(placeholder="Code, from the window of CalHarness", id="code")
                yield Input(placeholder="Your name", id="name")
            yield Input(placeholder="Email" if self.new else "Email or name", id="login")
            yield Input(placeholder="Password", password=True, id="password")
            yield Label("", classes="problem", id="problem")
            yield Label("Enter to go on, Esc to leave", classes="hint")

    def on_mount(self) -> None:
        self.query_one("#problem").display = False
        self.query(Input).first().focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        boxes = list(self.query(Input))
        empty = next((b for b in boxes if not b.value.strip()), None)
        if empty:
            empty.focus()
        else:
            self.run_worker(self._go({b.id: b.value for b in boxes}), exclusive=True)

    async def _go(self, given: dict[Any, str]) -> None:
        try:
            if self.new:
                await self.client.call("POST", "/setup", {"code": given["code"], "name": given["name"], "email": given["login"], "password": given["password"]})
            else:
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
        return {"account": "As on the page", True: "On", False: "Off", "": "That of the theme"}.get(value, str(value)) if not isinstance(value, (list, int)) or isinstance(value, bool) else ", ".join(value) or "Nothing" if isinstance(value, list) else str(value)

    def fill(self, stay: str) -> None:
        rows, options, group = self.query_one("#look", OptionList), [], ""
        room = max(30, rows.size.width - 3)
        for key in self.keys:
            section, _, _, name = CHOICES[key]
            if section != group:
                options.append(Option(Content.styled(section, "$muted bold"), disabled=True))
                group = section
            value = self._said(key)
            options.append(Option(Content.assemble((Content(name).truncate(max(10, room - len(value) - 2), ellipsis=True, pad=True).plain, "$ink"), ("  " + value, "$accent")), id=key))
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
            rows = [Command("account", "", "As on the page", on=self.options[key] == "account" or None)] + [Command(id, "", t[0], on=self.options[key] == id or None) for id, t in THEMES.items()]
            self.app.push_screen(Palette(rows, title="Theme"), lambda c: self._set(key, c.id) if c else None)
        elif key == "status":
            self.app.push_screen(Line(CHOICES[key][3], " ".join(self.options[key]), " ".join(kind)), lambda t: self._set(key, t.replace(",", " ").split()) if t is not None else None)
        elif kind == "colour":
            self.app.push_screen(Line("Accent", self.options[key], "#d98a4f, or none"), lambda t: self._set(key, "" if t == "none" else t) if t is not None else None)
        elif isinstance(kind, tuple):
            self.app.push_screen(Line(CHOICES[key][3], str(self.options[key]), f"{kind[0]} to {kind[1]}"), lambda t: self._set(key, int(t) if t.isdecimal() else -1) if t is not None else None)
        else:
            self._step(key, 1)
