"""The card for a call that waits: what it wants to do, and the answers by number. The same rules as `Ask` in ToolCard.tsx."""

from __future__ import annotations

import json
import time
from typing import Any

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.content import Content
from textual.message import Message as Event
from textual.widgets import Checkbox, Input, Label, OptionList, RadioButton, RadioSet, SelectionList, Static
from textual.widgets.option_list import Option

from .chat import clean, input_of
from .fields import Field
from .parts import about_auto, arguments, diff_of

ADVICE = ("recommend", "Get a recommendation from the model")
GUARD = 0.4  # Seconds in which a key is not for the card yet: it came while something else was typed.


class AskCard(Vertical):
    class Answered(Event):
        def __init__(self, call: str, body: dict[str, Any]):
            super().__init__()
            self.call, self.body = call, body

    class Edit(Event):
        def __init__(self, card: AskCard, input: dict[str, Any]):
            super().__init__()
            self.card, self.input = card, input

    class Advise(Event):
        """What does the model think of this call? It decides nothing."""

        def __init__(self, call: str):
            super().__init__()
            self.call = call

    def __init__(self, part: dict[str, Any], admin: bool):
        super().__init__(id="ask")
        self.part, self.admin = part, admin
        self.ask: dict[str, Any] = part.get("ask") or {}
        self.controls: list[dict[str, Any]] = self.ask.get("controls") or []
        self.question = self.ask.get("kind") == "question"
        self.input = part.get("input") or part.get("args") or {}
        self.edited: dict[str, Any] | None = None
        self.since = time.monotonic()
        self.sent = False
        self.choices = self._choices()
        self.room = (14, 14)  # For the answers and for what it is about, in lines.

    def fit(self, height: int) -> None:
        """The answers and the message box always stay on the screen, however low it is."""
        low = height < 16
        room = max(4, height - (3 if low else 6) - (0 if low else 2) - 2)
        choices = max(2, min(len(self.choices) + 2, room // 2))
        self.room = choices, max(1, room - choices)
        if self.is_attached and self.is_mounted:
            self.share_room()

    def share_room(self) -> None:
        self.query_one("#ask-choices").styles.max_height, self.query_one("#ask-about").styles.max_height = self.room

    def _choices(self) -> list[tuple[str, str]]:
        name, server = clean(self.part.get("tool") or self.part.get("name")), clean(self.part.get("server"))
        if self.question:
            return [("once", "Send the answer"), ("deny", "Do not answer")]
        out = [("once", "Yes")]
        if not self.part.get("allowed") and self.ask.get("always") is not False:
            out.append(("always_chat", f"Yes, and always allow {name} in this chat"))
            if self.admin:
                out += [
                    ("always", f"Yes, and always allow {name} in every chat"),
                    ("always_server", f"Yes, and always allow every tool {server} has now, in every chat"),
                ]
        return [
            *out,
            ("deny", "No"),
            ("reason", "No, and say what to do instead"),
            ("edit", "Change it first, in the editor"),
            *([ADVICE] if (self.part.get("auto") or {}).get("offer") else []),
        ]

    def compose(self) -> ComposeResult:
        name = clean(self.part.get("tool") or self.part.get("name"))
        yield Label(
            Content("The model asks you")
            if self.question
            else Content.assemble(
                "The model wants to use ", (name, "bold $accent"), (f"  {clean(self.part.get('server'))}", "$muted")
            ),
            id="ask-title",
        )
        with VerticalScroll(id="ask-about", can_focus=False):
            yield Static(id="ask-auto")  # First, as the call itself can be long.
            yield Static(self._about(), id="ask-text")
            for i, control in enumerate(self.controls):
                yield from self._control(i, control)
        yield Label("", id="ask-note")
        yield OptionList(
            *(
                Option(Content.assemble((f"{n}  ", "$accent"), text), id=id)
                for n, (id, text) in enumerate(self.choices, 1)
            ),
            id="ask-choices",
        )
        yield Field(
            placeholder="Tell the model why, or what to do instead. Enter sends it", id="ask-reason", max_length=2000
        )

    def _about(self) -> Content:
        rows = [Content(clean(self.ask["text"]))] if self.ask.get("text") else []
        if self.edited is not None:
            return Content("\n").join([*rows, Content.styled("Changed by you:", "$accent"), arguments(self.edited)])
        if self.ask.get("kind") == "command":
            rows.append(Content.styled(clean(self.ask.get("code") or ""), "$code-f"))
        elif self.ask.get("kind") == "change":
            rows.append(diff_of(self.ask.get("diff") or ""))
        elif not self.question:
            rows.append(arguments(input_of(self.part)))
        rows += [Content.styled(f"  {clean(d)}", "$muted") for d in self.ask.get("details") or []]
        if images := self.ask.get("images"):
            rows.append(Content.styled(f"It is about {len(images)} pictures. The browser shows them.", "$muted"))
        return Content("\n").join(rows)

    def _control(self, i: int, c: dict[str, Any]) -> ComposeResult:
        if c["kind"] == "switch":
            yield Checkbox(Content(clean(c["label"])), value=c.get("default") is True, id=f"c{i}")
            return
        if c.get("label"):
            yield Label(Content(clean(c["label"])), classes="ask-label")

        def say(o):
            return Content.assemble(clean(o["label"]), (f"  {clean(o['hint'])}" if o.get("hint") else "", "$muted"))

        if c["kind"] == "choice":
            yield RadioSet(
                *(RadioButton(say(o), value=o["value"] == c.get("default")) for o in c["options"]), id=f"c{i}"
            )
        elif c["kind"] == "choices":
            yield SelectionList(
                *((say(o), o["value"], o["value"] == c.get("default")) for o in c["options"]), id=f"c{i}"
            )
        if c["kind"] == "text" or c.get("other"):
            yield Field(placeholder="Your answer" if c["kind"] == "text" else "Something else", id=f"o{i}")

    def on_mount(self) -> None:
        self.share_room()
        self.query_one("#ask-reason").display = False
        self.query_one("#ask-choices", OptionList).highlighted = 0
        self.say_auto()
        self.tick()
        self.set_interval(1, self.tick)

    def focus_first(self) -> None:
        """The answers, or what still has to be chosen before them."""
        self.since = time.monotonic()
        first = (
            next(iter(self.query("RadioSet, SelectionList, #ask-about Input").results()), None)
            if self.question or self.answers() is None
            else None
        )
        (first or self.query_one("#ask-choices")).focus()

    def show(self, part: dict[str, Any]) -> None:
        self.part = part
        self.say_auto()
        self.tick()

    def say_auto(self) -> None:
        """Why it was not approved, and what the model recommends once it has said that."""
        auto, here = self.part.get("auto") or {}, self.query_one("#ask-auto", Static)
        here.display = bool(auto) and not auto.get("ok")
        if here.display:
            here.update(Content("\n").join(about_auto(auto, waiting=True)))

        rows = self.query_one("#ask-choices", OptionList)
        if ADVICE in self.choices and not auto.get("offer"):  # Always the last, so the numbers of the others stay.
            self.choices.remove(ADVICE)
            rows.remove_option(ADVICE[0])

    def tick(self, problem: str = "") -> None:
        part, note = self.part, []
        if problem:
            note.append((problem, "$danger"))
        elif part.get("checking"):
            note.append(("Checking whether this can run without you. You can also answer now.", "$muted"))
        if part.get("until"):
            left = max(0, round(part["until"] / 1000 - time.time()))
            note.append(
                (
                    f"{'  ' if note else ''}{left // 60}:{left % 60:02} left to answer. H takes your time",
                    "$danger" if left <= 10 else "$muted",
                )
            )
        if self.query_one("#ask-about").max_scroll_y > 0:
            note.append((f"{'  ' if note else ''}{self.app.options.key('page_down')} shows the rest of it", "$muted"))
        label = self.query_one("#ask-note", Label)
        label.display = bool(note)
        label.update(Content.assemble(*note))

    def page(self, by: int) -> bool:
        """What it is about can be longer than its place. False when it is not, or when the user is elsewhere."""
        about = self.query_one("#ask-about")
        if not self.has_focus_within or about.max_scroll_y <= 0:
            return False
        about.scroll_relative(y=by * max(1, about.size.height - 1), animate=False)
        return True

    # --- the answer ---

    def answers(self) -> dict[str, Any] | None:
        """None while something is missing."""
        out: dict[str, Any] = {}
        for i, c in enumerate(self.controls):
            other = self.query_one(f"#o{i}", Input).value.strip() if c["kind"] == "text" or c.get("other") else ""
            if c["kind"] == "switch":
                out[c["id"]] = self.query_one(f"#c{i}", Checkbox).value
            elif c["kind"] == "text":
                out[c["id"]] = other
            elif c["kind"] == "choice":
                at = self.query_one(f"#c{i}", RadioSet).pressed_index
                out[c["id"]] = [other] if other else [c["options"][at]["value"]] if at >= 0 else []
            else:
                out[c["id"]] = [*self.query_one(f"#c{i}", SelectionList).selected, *([other] if other else [])]
            if c.get("required") and out[c["id"]] in ("", []):
                return None
        return out

    def choose(self, id: str) -> None:
        if self.sent:
            return None
        if id == "reason":
            box = self.query_one("#ask-reason", Input)
            box.display = True
            box.focus()
            return None
        if id == "recommend":
            self.post_message(self.Advise(self.part["call_id"]))
            return None
        if id == "edit":
            self.post_message(self.Edit(self, self.edited if self.edited is not None else self.input))
            return None
        body: dict[str, Any] = {"decision": id}
        if id != "deny":
            if (given := self.answers()) is None:
                return self.tick(
                    "Pick or write an answer first." if self.question else "Something above still needs a choice."
                )
            if self.ask:
                body["answers"] = given
            if self.edited is not None:
                body["args"] = self.edited
        self._send(body)
        return None

    def _send(self, body: dict[str, Any]) -> None:
        self.sent = True
        self.post_message(self.Answered(self.part["call_id"], body))

    def failed(self) -> None:
        self.sent = False

    def change(self, text: str) -> None:
        try:
            value = json.loads(text)
            if not isinstance(value, dict):
                raise ValueError("they must be one JSON object")
        except ValueError as error:
            return self.tick(f"These arguments cannot be used: {error}")
        self.edited = value if value != self.input else None
        self.query_one("#ask-text", Static).update(self._about())
        self.tick()
        return None

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id == "ask-choices":
            event.stop()
            if time.monotonic() - self.since >= GUARD:
                self.choose(str(event.option_id))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        if event.input.id == "ask-reason":
            if not self.sent:
                self._send({"decision": "deny", "reason": event.value.strip()})
        else:
            self.query_one("#ask-choices").focus()

    def on_radio_set_changed(self, event: RadioSet.Changed) -> None:
        event.stop()
        if self.question and len(self.controls) == 1 and time.monotonic() - self.since >= GUARD:
            self.query_one("#ask-choices").focus()  # Enter once more sends it.

    def on_key(self, event: events.Key) -> None:
        if isinstance(self.screen.focused, Input):
            return
        soon = time.monotonic() - self.since < GUARD
        if event.key.isdigit() and self.query_one("#ask-choices").has_focus:
            event.stop()
            if not soon and 0 < int(event.key) <= len(self.choices):
                self.choose(self.choices[int(event.key) - 1][0])
        elif event.key == "h" and self.part.get("until"):
            event.stop()
            self.post_message(self.Answered(self.part["call_id"], {"decision": "hold"}))
