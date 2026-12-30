"""The first start of a new CalHarness: the first user, the model server, the look. The same steps as Setup.tsx of the page, and everything in it can be changed later."""

from __future__ import annotations

import re
from typing import Any

from textual import events, on, work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.widgets import Button, Input, Label, OptionList, Static
from textual.widgets.option_list import Option

from .acting import counted
from .chat import clean, one_line
from .client import Client, Failed
from .fields import Field
from .options import CHOICES
from .themes import THEMES, colours, from_account
from .windows import Window

STEPS = ["You", "Models", "Look", "Ready"]
MODES = {"system": "Match system", "light": "Light", "dark": "Dark"}
FIELDS = [("name", "Your name"), ("login", "Email"), ("password", "Password"), ("again", "Password again")]


def problem_of(given: dict[str, str]) -> tuple[str, str]:
    """The field that is not right yet, and why. The same words as checkAccount() of the page."""
    if not given["code"].strip():
        return "code", "Give the code, so that nobody else can be first. “calharness start” shows it."
    if not given["name"].strip():
        return "name", "Tell us your name."
    if not re.fullmatch(r"\S+@\S+", given["login"].strip()):
        return "login", "Give an email address, such as sam@example.com."
    if len(given["password"]) < 8:
        return "password", "The password needs at least 8 characters."
    if given["password"] != given["again"]:
        return "again", "The two passwords are not the same."
    return "", ""


class Welcome(Window):
    """Gives "server" for another address, None to leave, and True once there is an account."""

    def __init__(self, client: Client, code: str = "", short: bool = False):
        super().__init__()
        self.client, self.code = client, code
        self.short = short  # It was used before there had to be an account.
        self.step = 0
        self.called = ""
        self.checked: str | None = None  # The address that the words below it are about.
        self.connected = False
        self.look: dict[str, Any] = {}
        self.look_changed = False

    # --- what is there ---

    def compose(self) -> ComposeResult:
        with Vertical(classes="window tall", id="first"):
            yield Label("", id="first-title", classes="window-title")
            yield Static("", id="first-steps")
            with VerticalScroll(classes="first", can_focus=False):
                yield from self._you()
            with VerticalScroll(classes="first", can_focus=False):
                yield from self._models()
            with Vertical(classes="first"):
                yield from self._look()
            with VerticalScroll(classes="first", can_focus=False):
                yield Static(self._tips(), id="first-tips")
            yield Label("", id="problem", classes="problem")
            with Horizontal(classes="buttons"):
                yield Button("", id="first-next", compact=True)
                yield Button("Check again", id="first-check", compact=True)
                yield Button("Back", id="first-back", compact=True)
            yield Label("", id="first-hint", classes="hint")

    def _you(self) -> ComposeResult:
        yield Label(
            "CalHarness now asks everyone to sign in, also on this computer. All your chats stay as they are."
            if self.short
            else "A private place to chat with the models on your own computer. First, who are you? You run this CalHarness, and can add other people later.",
            classes="window-text",
        )
        yield Label(
            Content.assemble((self.client.address, "$muted"), "   ", ("Change", "$accent underline")), id="server"
        )
        if self.client.open_to_others:
            yield Label("This address has no HTTPS: others in the network could read the password.", classes="problem")
        with Horizontal(classes="first-row", id="code-row") as row:
            row.display = not self.code  # Known already when the server is one of this computer.
            yield Label("Code")
            yield Field(self.code, placeholder="“calharness start” shows it", id="code")
        for id, name in FIELDS:
            with Horizontal(classes="first-row"):
                yield Label(name)
                yield Field(password=id in ("password", "again"), id=id)
        yield Label(
            "This stays on this computer, and nothing is sent to your email. The password cannot be read back, so choose one you will remember.",
            classes="first-note",
        )

    def _models(self) -> ComposeResult:
        yield Label(
            "The models run in a program of their own, LM Studio or Strata. In LM Studio, start the server on the Developer page. In Strata, load a model; the address is under Serving. Any other server with the OpenAI API works too.",
            classes="window-text",
        )
        with Horizontal(classes="first-row"):
            yield Label("Its address")
            yield Field(id="address")
        yield Static("", id="first-found")

    def _look(self) -> ComposeResult:
        with Horizontal(id="first-modes"):
            for id, name in MODES.items():
                yield Button(name, id=f"mode-{id}", compact=True)
        yield OptionList(id="first-themes")
        yield Label(
            "It counts for the page and the terminal. Match system is dark in a terminal. Your own accent, the layout and much more are under /look.",
            classes="first-note",
        )

    def _tips(self) -> Content:
        key = self.app.options.key  # type: ignore[attr-defined]
        tips = [
            ("Finding things", f"{key('palette')} finds every chat and command. / in the message box does too."),
            (
                "Getting around",
                f"{key('chats')} goes into the list of chats and back. The mouse works everywhere, with a menu at its right button.",
            ),
            (
                "Workspaces",
                "Keep work, home and hobbies apart, each with chats and a Library of its own: /workspace.",
            ),
            (
                "Your files",
                "/mount opens a folder to the model, and you choose what it may do there. It asks before it changes anything.",
            ),
            (
                "In the browser",
                f"The same chats are at {self.client.address}. There you also add other people, in the settings under Users.",
            ),
        ]
        return Content("\n\n").join(
            Content.assemble((title, "bold $accent"), "\n", (clean(text), "$ink")) for title, text in tips
        )

    # --- going through the steps ---

    def on_mount(self) -> None:
        self.show(0)

    def show(self, step: int) -> None:
        self.step = step
        for n, pane in enumerate(self.query(".first")):
            pane.display = n == step
        first = one_line(self.called, 40).split(" ")[0]
        self.query_one("#first-title", Label).update(
            Content(
                "Your account"
                if self.short
                else (
                    "Welcome to CalHarness",
                    "Models",
                    "Look",
                    f"You are all set, {first}" if first else "You are all set",
                )[step]
            )
        )
        signs = self.app.signs  # type: ignore[attr-defined]
        line = Content("   ").join(
            Content.styled(
                f"{signs['done' if n < step else 'run' if n == step else 'wait']} {name}",
                "$good" if n < step else "bold $accent" if n == step else "$muted",
            )
            for n, name in enumerate(STEPS)
        )
        self.query_one("#first-steps", Static).update(line)
        self.query_one("#first-steps").display = not self.short
        self.query_one("#first-check").display = step == 1
        self.query_one("#first-back").display = step > 1
        self.say("")
        self.name_next()
        self.query_one("#first-hint", Label).update(
            (
                "Enter goes on   ↑ ↓ another field   F2 another server   Esc leaves",
                "Enter checks the address   Tab to the buttons   Esc skips the rest",
                "↑ ↓ theme   ← → light or dark   Enter twice goes on   Esc skips the rest",
                "Enter starts   ↑ ↓ scroll",
            )[step]
        )
        if step == 0:
            boxes = [b for b in self.query(".first Input").results(Input) if b.id in ("code", *dict(FIELDS))]
            next((b for b in boxes if not b.value), boxes[-1]).focus()
        elif step == 1:
            self.query_one("#address").focus()
            if self.checked is None:
                self.check()
        elif step == 2:
            self.fill_themes()
            self.query_one("#first-themes").focus()
        else:
            self.query_one("#first-next").focus()

    def name_next(self) -> None:
        button = self.query_one("#first-next", Button)
        button.label = (
            "Create my account",
            "Next" if self.connected else "Do this later",
            "Next",
            "Start chatting",
        )[self.step]
        button.refresh(layout=True)  # As wide as its new words.

    def say(self, text: str) -> None:
        label = self.query_one("#problem", Label)
        label.update(Content(clean(text)))
        label.display = bool(text)

    async def go_on(self) -> None:
        if self.step == 0:
            self.make_account()
        elif self.step == 3:
            self.dismiss(True)
        else:
            if self.step == 2:
                await self.keep_look()
            self.show(self.step + 1)

    @on(Button.Pressed)
    async def _pressed(self, event: Button.Pressed) -> None:
        event.stop()
        what = event.button.id or ""
        if what == "first-next":
            await self.go_on()
        elif what == "first-check":
            self.check(self.query_one("#address", Input).value)
        elif what == "first-back":
            self.show(self.step - 1)
        elif what.startswith("mode-"):
            self.change(mode=what[5:])

    async def action_leave(self) -> None:
        if self.step == 0:
            self.dismiss(None)
        else:  # There is an account now, and the rest is in the settings as well.
            if self.step == 2:
                await self.keep_look()
            self.dismiss(True)

    def on_click(self, event: events.Click) -> None:
        """A click beside it does nothing: it would throw away what was typed."""
        event.prevent_default()  # Or that of Window comes after this one.

    def on_key(self, event: events.Key) -> None:
        if event.key == "f2" and self.step == 0:
            self.dismiss("server")
        elif event.key in ("up", "down") and self.step in (0, 1):
            (self.focus_next if event.key == "down" else self.focus_previous)()
        elif event.key in ("up", "down") and self.step == 3:
            pane = self.query(".first").last()
            (pane.scroll_down if event.key == "down" else pane.scroll_up)(animate=False)
        elif event.key in ("left", "right") and self.step == 2:
            modes = list(MODES)
            self.change(mode=modes[(modes.index(self.mode) + (1 if event.key == "right" else -1)) % len(modes)])
        else:
            return
        event.stop()

    # --- you ---

    @on(events.Click, "#server")
    def _server(self) -> None:
        self.dismiss("server")

    @on(Input.Submitted)
    def _entered(self, event: Input.Submitted) -> None:
        event.stop()
        if self.step == 1:
            self.check(event.value)
            return
        boxes = [self.query_one(f"#{id}", Input) for id in ("code", *dict(FIELDS))]
        later = boxes[boxes.index(event.input) + 1 :]
        empty = next((b for b in [*later, *boxes] if not b.value.strip()), None)
        if empty and empty is not event.input:
            empty.focus()
        else:
            self.make_account()

    @work(exclusive=True, group="account")
    async def make_account(self) -> None:
        given = {id: self.query_one(f"#{id}", Input).value for id in ("code", *dict(FIELDS))}
        field, why = problem_of(given)
        if not field:
            button = self.query_one("#first-next", Button)
            button.disabled = True
            try:
                await self.client.call(
                    "POST",
                    "/setup",
                    {
                        "code": given["code"],
                        "name": given["name"],
                        "email": given["login"],
                        "password": given["password"],
                    },
                )
            except Failed as error:
                field, why = "code" if error.code == 403 else "password", str(error)
                if error.code == 403:  # An old one from before a restart. The rest can stay as it was typed.
                    self.query_one("#code", Input).value = ""
            finally:
                button.disabled = False
        if field:
            self.query_one("#code-row").display |= field == "code"
            self.say(why)
            self.query_one(f"#{field}").focus()
            return
        for id in ("code", "password", "again"):  # Sent, and then forgotten.
            self.query_one(f"#{id}", Input).value = ""
        self.called = given["name"].strip()
        if self.short:
            self.dismiss(True)
        else:
            self.show(1)

    # --- the models ---

    @work(exclusive=True, group="models")
    async def check(self, address: str | None = None) -> None:
        """Without an address it looks at the one that is set."""
        box = self.query_one("#address", Input)
        if address is not None and not address.strip():
            self.found("Give the address of the model server.")
            return
        self.checked = box.value
        self.connected = False
        self.name_next()
        self.found("Looking for the model server…", None)
        try:
            if address is None:
                settings = await self.client.call("GET", "/settings")
                self.look = dict(settings.get("appearance") or {})
                if not box.value:
                    self.checked = box.value = settings.get("lmstudio_url") or ""
            else:
                await self.client.call("PATCH", "/settings", {"lmstudio_url": address.strip()})
            status = await self.client.call("GET", "/status")
        except Failed as error:
            self.found(str(error))
            return
        if not status.get("connected"):
            self.found(status.get("error") or "Nothing answers there.")
            return
        self.connected = True
        self.name_next()
        name = one_line((status.get("server") or {}).get("name") or "the server", 60)
        name = f"the {name[4:]}" if name.startswith("The ") else name
        models = status.get("models") or []
        loaded = next((m for m in models if m.get("loaded")), None)
        self.found(
            f"Connected to {name}. {counted(len(models), 'model')}"
            + (f", {one_line(loaded['name'], 80)} is loaded." if loaded else ", and none is loaded yet.")
            if models
            else f"Connected to {name}, but it has no models yet. Get one there.",
            True,
        )
        if self.step == 1 and self.focused is box and box.value == self.checked:
            self.query_one("#first-next").focus()

    def found(self, text: str, good: bool | None = False) -> None:
        signs = self.app.signs  # type: ignore[attr-defined]
        sign, colour = {None: ("wait", "$muted"), True: ("done", "$good"), False: ("bad", "$danger")}[good]
        self.query_one("#first-found", Static).update(
            Content.assemble((f"{signs[sign]} ", colour), (clean(text), colour if good is False else "$ink"))
        )

    @on(Input.Changed, "#address")
    def _other_address(self, event: Input.Changed) -> None:
        if self.checked is not None and event.value != self.checked:
            self.workers.cancel_group(self, "models")
            self.checked, self.connected = "", False
            self.name_next()
            self.found("Enter checks this address.", None)

    # --- the look ---

    @property
    def mode(self) -> str:
        return self.look["mode"] if self.look.get("mode") in MODES else "system"

    def change(self, **new: str) -> None:
        """Shows at once, everywhere. It is kept when the step is left."""
        if all(self.look.get(k) == v for k, v in new.items()):
            return
        self.look, self.look_changed = {**self.look, **new}, True
        app: Any = self.app
        app.settings = {**app.settings, "appearance": self.look}
        for key in ("theme", "mode", "accent"):  # What this terminal has of its own would hide what is picked here.
            if app.options[key] != CHOICES[key][1]:
                app.options.keep(key, CHOICES[key][1])
        app.dress()
        if "mode" in new:
            self.fill_themes()

    def fill_themes(self) -> None:
        for id in MODES:
            self.query_one(f"#mode-{id}").set_class(id == self.mode, "on")
        now = from_account(self.look)["theme"]
        rows, dark = [], self.mode != "light"
        for id, (name, *_) in THEMES.items():
            c = colours(id, dark)
            rows.append(
                Option(
                    Content.assemble(
                        f"{name:<16}",
                        (" Aa ", f"{c['text']} on {c['bg']}"),
                        *(("  ", f"on {c[k]}") for k in ("accent", "k", "s", "n", "f")),
                    ),
                    id=id,
                )
            )
        box = self.query_one("#first-themes", OptionList)
        with self.prevent(OptionList.OptionHighlighted):
            box.clear_options()
            box.add_options(rows)
            box.highlighted = list(THEMES).index(now) if now in THEMES else 0

    @on(OptionList.OptionHighlighted, "#first-themes")
    def _theme(self, event: OptionList.OptionHighlighted) -> None:
        if self.step == 2 and event.option_id and event.option_id != from_account(self.look)["theme"]:
            self.change(theme=event.option_id, accent="")

    @on(OptionList.OptionSelected, "#first-themes")
    def _theme_taken(self) -> None:
        self.query_one("#first-next").focus()

    async def keep_look(self) -> None:
        if self.look_changed:
            self.look_changed = False
            try:
                await self.client.call("PATCH", "/settings", {"appearance": self.look})
            except Failed as error:
                self.app.tell(f"The look was not kept: {error}", bad=True)  # type: ignore[attr-defined]
