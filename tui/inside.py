"""Going into a visual reply: which part of it is chosen, what the keys and the menu do there, and what is sent when a button is pressed."""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable
from datetime import date
from typing import Any

from textual import events, on
from textual.errors import NoWidget

from . import openui
from .charts import number, said
from .chat import clean, one_line
from .commands import Command
from .incard import InCard
from .live import Large, Live, Pane
from .openui import Node
from .parts import Log
from .places import Placing
from .visual import Control, Visual, spoken
from .windows import Line, Menu, Palette, Write

WAIT = 0.4  # Seconds until what was filled in is kept on the server.


def _dates(text: str, both: bool) -> list[date] | None:
    try:
        found = [date.fromisoformat(x.strip()) for x in (text.split(" to ") if both else [text])]
    except ValueError:
        return None
    return found if len(found) == (2 if both else 1) and found == sorted(found) else None


def message_of(block: Visual | Live | InCard) -> str:
    return block.message if isinstance(block, InCard) else str(block.message["id"])


class Inside(Placing):
    """The part of Terminal that knows the visual replies of the open chat."""

    def _begin_inside(self: Any) -> None:
        self.inside: Visual | Live | InCard | None = None
        self.left: tuple[str, str] | None = None  # The live block that was left last.
        self.unkept: dict[tuple[str, str], Any] = {}  # Timers, by message and block.

    # --- going there ---

    def visuals(self: Any, message: str | None = None) -> list[Any]:
        """The blocks of a message, or those of the last one that has any."""
        for view in reversed(self.main.query_one(Log).views):
            if message in (None, view.message["id"]) and (
                found := [w for w in view.query("Visual, Live, InCard") if isinstance(w, (Visual, Live, InCard))]
            ):
                return found
        return []

    def go_inside(self: Any, message: str | None = None) -> None:
        if self.inside:
            return self.leave_inside()
        found = self.visuals(message)
        if not found:
            return self.tell("There is no visual reply here.")
        if all(v.live for v in found):
            return self.tell("It is still being written.")
        self.back_to(0)
        self.chosen = message_of(found[0])
        self.mark(True)
        visual = next((v for v in found if v.controls or isinstance(v, (Live, InCard))), found[0])
        # Esc and Tab lead from one live block to the next.
        if at := next(
            (n + 1 for n, v in enumerate(found) if isinstance(v, Live) and (message_of(v), v.block) == self.left), 0
        ):
            visual = found[at % len(found)]
        self.left = None
        self.to_control(visual, visual.controls[0] if visual.controls else None)
        return None

    def to_control(self: Any, visual: Visual | Live, control: Control | None, go: bool = True) -> None:
        before, self.inside = self.inside, visual
        if before and before is not visual:
            before.rest() if isinstance(before, InCard) else before.choose(None)
        if isinstance(visual, InCard):
            self.chosen = visual.message
            self.mark()
            return visual.wake()
        visual.choose(control)
        self.mark()
        if not go:
            return self.say()
        log = self.main.query_one(Log)
        log.release_anchor()
        self.call_after_refresh(
            lambda: (
                log.scroll_to_widget(there, animate=False, force=True)
                if (there := control or visual).is_attached
                else None
            )
        )
        self.say()
        return None

    def leave_inside(self: Any) -> None:
        was, self.inside = self.inside, None
        if was:
            was.rest() if isinstance(was, InCard) else was.choose(None)
        self.left = (was.message["id"], was.block) if isinstance(was, Live) else None
        self.mark()
        self.say()

    def _inside_key(self: Any, key: str) -> bool:
        """True when the key was for the part that is chosen."""
        visual = self.inside
        if not visual.is_attached or key == "escape":
            self.leave_inside()
            return key == "escape"
        if isinstance(visual, Live):
            if (
                key.startswith(("ctrl+", "alt+"))
                or key == "shift+f10"
                or len(key) < 4
                and key[0] == "f"
                and key[1:].isdecimal()
            ):
                return False  # Those of the app stay its own.
            visual.run.key(key, self.typed)
            return True
        if isinstance(visual, InCard):
            return self._card_key(visual, key)
        all_ = self.places_in(self.visuals(visual.message["id"]))
        control = visual.chosen
        at = next((n for n, (v, c) in enumerate(all_) if v is visual and c is control), -1)
        if way := {"down": 1, "tab": 1, "j": 1, "up": -1, "shift+tab": -1, "k": -1}.get(key):
            if all_ and 0 <= (to := at + way if at >= 0 else 0) < len(all_):
                self.to_control(*all_[to])
        elif key in ("home", "end"):
            if all_:
                self.to_control(*all_[0 if key == "home" else -1])
        elif key in ("enter", "space"):
            if control:
                self.use_control(visual, control)
            else:
                self.visual_menu(visual, None)
        elif key in ("left", "right"):
            if control and control.turn_:
                control.turn_(1 if key == "right" else -1)
        elif key == "m":
            self.visual_menu(visual, control)
        elif c := next((c for c in self.visual_commands(visual, control) if c.keys.lower() == key), None):
            self.start(c)
        elif key in ("pageup", "pagedown"):
            self.main.query_one(Log).page(-1 if key == "pageup" else 1)
        elif key.startswith(("ctrl+", "alt+")):
            return False  # Those of the app.
        elif len(key) > 1 and key not in ("delete", "backspace"):
            self.leave_inside()  # A key for something else.
            self.leave_message()
            return False
        return True

    @staticmethod
    def places_in(blocks: list[Any]) -> list[tuple[Any, Control | None]]:
        """What Tab goes through: each part of a visual reply, and each card as a whole."""
        return [(v, c) for v in blocks for c in ([None] if isinstance(v, InCard) else v.controls)]

    def _card_key(self: Any, card: InCard, key: str) -> bool:
        """The keys of a card in the chat. At its ends ↑ and ↓ go on to what is beside it, and Tab does so at once."""
        log = self.main.query_one(Log)
        at, last = card.here(), len(card.stops()) - 1
        way = {"tab": 1, "shift+tab": -1}.get(key) or (key == "down" and at == last) - (key == "up" and at == 0)
        if way:
            places = self.places_in([v for view in log.views for v in self.visuals(view.message["id"])])
            to = next(n for n, (v, _) in enumerate(places) if v is card) + way
            if 0 <= to < len(places):
                self.to_control(*places[to])
        elif card.key(key):
            pass
        elif key in ("m", "full_stop", "shift+f10"):
            card.menu()
        elif key in ("pageup", "pagedown"):
            log.page(-1 if key == "pageup" else 1)
        elif key.startswith(("ctrl+", "alt+")):
            return False  # Those of the app.
        elif len(key) > 1 and key not in ("delete", "backspace"):
            self.leave_inside()  # A key for something else.
            self.leave_message()
            return False
        return True

    def reading(self: Any) -> None:
        """The chat stays where it is, also while something is written at its end."""
        self.main.query_one(Log).release_anchor()

    def to_card(self: Any, message: str, id: str) -> None:
        """Gives a card in the chat the keys. One that is further up than what is drawn opens as a page."""
        self.back_to(0)
        card = next((v for v in self.visuals(message) if isinstance(v, InCard) and v.one["id"] == id), None)
        self.to_control(card, None) if card else self.open_card(message, id)

    def into_cards(self: Any) -> None:
        """Into the last card of the chat, or of the chosen message. The same key goes back."""
        if isinstance(self.inside, InCard):
            return self.leave_inside()
        self.back_to(0)
        blocks = [v for view in self.main.query_one(Log).views for v in self.visuals(view.message["id"])]
        cards = [v for v in blocks if isinstance(v, InCard)]
        mine = [c for c in cards if c.message == self.chosen] or cards
        return self.to_control(mine[-1], None) if mine else self.open_cards()

    def use_control(self: Any, visual: Visual, control: Control, at: Any = None) -> None:
        if control.press_ and not visual.live:
            control.press_(at)
        self.call_after_refresh(self.say)

    def inside_hint(self: Any) -> str:
        if isinstance(self.inside, InCard):
            return self.inside.hint()
        if isinstance(self.inside, Live):
            return f"Esc back   {self.options.key('menu')} menu   The other keys go into the block"
        control, out = self.inside.chosen, ["Esc back"]
        if control:
            out.append("Tab ↑ ↓ others")
            if control.does:
                out.append(f"Enter {control.does}")
            if control.turns:
                out.append(f"← → {control.turns}")
            out += [
                f"{c.keys} {c.title.split(',')[0].rstrip('…').lower()}"
                for c in (control.more() if control.more else [])
                if c.title.lower() != control.does
            ][:2]
        return "   ".join([*out, "M more"])

    @on(Visual.Used)
    def _used(self: Any, event: Visual.Used) -> None:
        event.stop()
        if len(self.screen_stack) == 1 and not event.visual.live:
            if self.inside:  # The keys go on from where the mouse was.
                self.to_control(event.visual, event.part)
            self.use_control(event.visual, event.part, event.at)

    # --- the menu ---

    def visual_commands(self: Any, visual: Visual, control: Control | None) -> list[Command]:
        if isinstance(visual, Live):
            return self.live_commands(visual)
        out = []
        if control:
            if control.does and control.does not in (c.title.lower() for c in (control.more() if control.more else [])):
                out.append(
                    Command(
                        "use",
                        "Part",
                        one_line(control.does, 60).capitalize(),
                        lambda: self.use_control(visual, control),
                        keys="Enter",
                    )
                )
            out += [
                Command(c.id, "Part", c.title, c.run, keys=c.keys) for c in (control.more() if control.more else [])
            ]
        text = visual.text()
        return [
            *out,
            *(
                [
                    Command(
                        "fix",
                        "Block",
                        "Ask the model to fix it",
                        lambda: self.fix_visual(visual.message["id"], visual.block),
                        keys="F",
                    )
                ]
                if visual.problems and not visual.live
                else []
            ),
            Command(
                "copy-text",
                "Block",
                "Copy its text",
                lambda: self.copy(text, "The text is copied"),
                keys="A",
                off="" if text else "It has no text",
            ),
            Command(
                "copy-block",
                "Block",
                "Copy its code",
                lambda: self.copy(clean(visual.code), "The code is copied"),
                keys="B",
            ),
            Command("browser", "Block", "Open the chat in the browser", self.browse, keys="O"),
        ]

    def visual_menu(self: Any, visual: Visual, control: Control | None, at: Any = None) -> None:
        if isinstance(visual, InCard):
            return visual.menu(at)
        about = "Live view" if isinstance(visual, Live) else one_line(visual.text() or "Visual reply", 60)
        self.push_screen(Menu(self.visual_commands(visual, control), at, about), lambda c: self.start(c) if c else None)
        return None

    @on(Visual.Menu)
    def _visual_menu(self: Any, event: Visual.Menu) -> None:
        event.stop()
        if len(self.screen_stack) == 1:
            self.visual_menu(event.visual, event.part, event.at)

    # --- live blocks ---

    def live_commands(self: Any, live: Live) -> list[Command]:
        return [
            Command(
                "large",
                "Block",
                "As large as the terminal",
                lambda: self.live_large(live),
                keys="L",
                off="" if live.run.runs else "It does not run",
            ),
            Command(
                "again",
                "Block",
                "Start again",
                lambda: self.action_live_again(live.message["id"], live.block),
                keys="R",
                off="It is still being written" if live.live else "",
            ),
            *(
                [
                    Command(
                        "fix",
                        "Block",
                        "Ask the model to fix it",
                        lambda: self.fix_visual(live.message["id"], live.block),
                        keys="F",
                    )
                ]
                if live.problems and not live.live
                else []
            ),
            Command(
                "copy-block",
                "Block",
                "Copy its code",
                lambda: self.copy(clean(live.code), "The code is copied"),
                keys="B",
            ),
            Command(
                "browser",
                "Block",
                "See it in the browser",
                lambda: self.action_live_browser(live.message["id"], live.block),
                keys="O",
            ),
        ]

    def live_of(self: Any, message: str, block: str) -> Live | None:
        return next((v for v in self.visuals(message) if isinstance(v, Live) and v.block == block), None)

    def live_large(self: Any, live: Live) -> None:
        if self.inside is not live:
            self.chosen = live.message["id"]
            self.to_control(live, None, go=False)
        self.push_screen(Large(live, "Live view"))

    def action_live_again(self: Any, message: str, block: str) -> None:
        if live := self.live_of(message, block):
            self.run_worker(live.run.again())

    def action_live_browser(self: Any, message: str, block: str) -> None:
        self.open_url(f"{self.client.address}/view/{self.chat_id}/{message}/{block}")

    def say_from_live(self: Any, text: str) -> None:
        """What a block sends after a key or a click in it."""
        if self.sending or not self._may_send():
            return
        self.sending = True
        self.leave_inside()
        self.leave_message()
        self.send(text[:20_000], files=False)

    def _live_event(self: Any, event: Any) -> bool:
        """What is pasted goes into the block that has the keys. A click elsewhere takes them away from it."""
        if not isinstance(self.inside, Live) or len(self.screen_stack) > 1:
            return False
        if isinstance(event, events.Paste):
            self.inside.run.write(event.text)
            return True
        with contextlib.suppress(NoWidget):
            under = self.screen.get_widget_at(int(event.screen_x), int(event.screen_y))[0]
            if self.inside not in under.ancestors_with_self:
                self.leave_inside()
                self.leave_message()
        return False

    @on(Pane.Touched)
    def _live_touched(self: Any, event: Pane.Touched) -> None:
        event.stop()
        live = event.pane.parent
        if isinstance(live, Live) and self.inside is not live and len(self.screen_stack) == 1:
            self.chosen = live.message["id"]
            self.to_control(live, None, go=False)

    @on(Pane.Menu)
    def _live_menu(self: Any, event: Pane.Menu) -> None:
        event.stop()
        if isinstance(event.pane.parent, Live) and len(self.screen_stack) == 1:
            self.visual_menu(event.pane.parent, None, event.at)

    # --- keeping what was filled in ---

    @on(Visual.Changed)
    def _visual_changed(self: Any, event: Visual.Changed) -> None:
        event.stop()
        key = (event.visual.message["id"], event.visual.block)
        if old := self.unkept.pop(key, None):
            old.stop()
        self.unkept[key] = self.set_timer(WAIT, lambda v=event.visual: self.run_worker(self.keep_form(v)))

    async def keep_form(self: Any, visual: Visual) -> None:
        message, kept = visual.message, visual.kept()
        if timer := self.unkept.pop((message["id"], visual.block), None):
            timer.stop()
        elif kept == visual.saved:
            return
        visual.saved = kept
        message["form_state"] = {**(message.get("form_state") or {}), visual.block: kept}
        await self.ask("PUT", f"/messages/{message['id']}/form-state", {"block": visual.block, "state": kept})

    # --- buttons ---

    @on(Visual.Pressed)
    def _visual_pressed(self: Any, event: Visual.Pressed) -> None:
        event.stop()
        visual, action = event.visual, event.action
        if isinstance(action, dict) and "steps" not in action:
            params, kind = (
                {**(action.get("params") or {}), **{k: action[k] for k in ("url", "context") if action.get(k)}},
                action.get("type") or "continue_conversation",
            )
            steps = [
                {"do": "open", "url": string_of(params.get("url"))}
                if kind == "open_url"
                else {"do": "say", "text": event.label, "context": params.get("context")}
                if kind == "continue_conversation"
                else {"do": "", "text": string_of(kind)}
            ]
        else:
            steps = (
                action["steps"] if isinstance(action, dict) else [{"do": "say", "text": event.label, "context": None}]
            )
        for step in steps:
            if step["do"] == "open":
                self.ask_link(step["url"])
            elif step["do"] == "say":
                self.run_worker(self.answer(visual, step["text"], event.form, step.get("context")))
            else:
                self.tell(f"This block asked for something unknown: {one_line(step['text'], 80)}")
        if not steps:
            self.tell("This button does nothing here. The browser may know more about it.")

    async def answer(self: Any, visual: Visual, text: str, form: str, context: Any) -> None:
        """Sends what a button says, with what was filled in."""
        if self.sending or not self._may_send():
            return None
        self.sending = True
        await self.keep_form(visual)
        values = openui.describe(visual.filled(form), openui.labels(visual.reply.root)) if form else ""
        text = "\n\n".join(t for t in (clean(text).strip(), values) if t)
        if not text:
            self.sending = False
            return self.tell("This button says nothing.")
        extra = (
            ""
            if context is None or context is openui.LATER
            else context
            if isinstance(context, str)
            else json.dumps(context, ensure_ascii=False, default=str)
        )
        last = self.chat.path and self.chat.path[-1]["id"] == visual.message["id"]
        self.leave_inside()
        self.leave_message()
        self.send(text, files=False, context=extra, about=None if last and not extra else self.quoted(visual))
        return None

    def quoted(self: Any, visual: Visual) -> dict[str, str]:
        lines = [one_line(x, 400) for x in visual.text().split("\n") if x.strip()]
        return {
            "message": visual.message["id"],
            "card": visual.block,
            "title": (lines or ["The block that could not be shown"])[0][:200],
            "text": (" · ".join(lines[1:]) if lines else visual.code)[:400],
        }

    def fix_visual(self: Any, message: str, block: str) -> None:
        visual = next((v for v in self.visuals(message) if not isinstance(v, InCard) and v.block == block), None)
        if not visual or self.sending or not self._may_send():
            return None
        self.sending = True
        self.leave_inside()
        self.leave_message()
        said = "\n".join(f"- {p}" for p in visual.problems)
        if isinstance(visual, Live):
            return self.send(
                f"Your live block failed with this error: {visual.problems[0]}\n\nWrite the whole block again with this corrected.",
                files=False,
                context=f"The block in question:\n{visual.code}",
            )
        self.send(
            f"Your OpenUI block {'could not be shown' if visual.failed else 'was only partly shown'}. The renderer reported:\n{said}\n\nWrite the whole block again with this corrected.",
            files=False,
            context=f"The block in question:\n{visual.code}",
            about=self.quoted(visual),
        )
        return None

    def action_fix_visual(self: Any, message: str, block: str) -> None:
        self.fix_visual(message, block)

    # --- fields ---

    def edit_field(
        self: Any,
        title: str,
        kind: str,
        node: Node,
        now: Any,
        choices: list[tuple[str, str]],
        put: Callable[[Any], None],
    ) -> None:
        about = clean(node.get("placeholder") or "")
        if kind == "Select":
            rows = [Command(id, "", name, lambda id=id: put(id), on=id == now) for id, name in choices]
            return (
                self.push_screen(Palette(rows, title=title), lambda c: self.start(c) if c else None)
                if rows
                else self.tell("There is nothing to choose from.")
            )
        if kind == "TextArea":
            return self.push_screen(
                Write(title, clean(now or ""), [("ok", "Done")], hint=about, empty=True),
                lambda a: put(a[1]) if a else None,
            )
        if kind == "DatePicker":
            both = node.get("mode") == "range"
            usual = "2027-01-31 to 2027-02-07" if both else "2027-01-31"

            def keep(text: str | None) -> None:
                if text is not None:
                    days = _dates(text, both) or []
                    put(
                        None
                        if not days
                        else {"from": openui.moment(days[0]), "to": openui.moment(days[1])}
                        if both
                        else openui.moment(days[0])
                    )

            return self.push_screen(
                Line(
                    title,
                    spoken(now, both),
                    usual,
                    check=lambda t: "" if not t.strip() or _dates(t.strip(), both) else f"Write it as {usual}",
                    empty=True,
                ),
                keep,
            )
        of = node.get("type")
        self.push_screen(
            Line(
                title,
                clean(str(now if now is not None else "")),
                about,
                secret=of == "password",
                empty=True,
                note="It goes to the model when you send the form, and is not kept anywhere else."
                if of == "password"
                else "",
                check=(lambda t: "" if not t.strip() or number(t) is not None else "Write a number")
                if of == "number"
                else None,
            ),
            lambda text: put(text) if text is not None else None,
        )
        return None

    def edit_slider(
        self: Any, title: str, values: list[float], ends: tuple[float, float], put: Callable[[list[float]], None]
    ) -> None:
        def read(text: str) -> list[float]:
            return sorted(
                n
                for x in (text.split(" to ") if len(values) == 2 else [text])
                if (n := number(x)) is not None and ends[0] <= n <= ends[1]
            )

        self.push_screen(
            Line(
                title,
                " to ".join(said(v) for v in values),
                check=lambda t: (
                    ""
                    if len(read(t)) == len(values)
                    else f"Write {'two numbers with to between them' if len(values) == 2 else 'a number'}, from {said(ends[0])} to {said(ends[1])}"
                ),
            ),
            lambda text: put(read(text)) if text else None,
        )

    def edit_cell(self: Any, title: str, column: dict[str, Any], now: Any, put: Callable[[Any], None]) -> None:
        kind = column.get("type")
        if kind == "select":
            rows = [
                Command(
                    str(o.get("value")),
                    "",
                    one_line(o.get("label"), 200),
                    lambda o=o: put(o.get("value")),
                    on=o.get("value") == now,
                )
                for o in column.get("options") or []
            ]
            return self.push_screen(Palette(rows, title=title), lambda c: self.start(c) if c else None)
        day, count = kind == "date-single", kind == "number"

        def keep(text: str | None) -> None:
            if text is not None:
                n = number(text) if count else None
                put(
                    openui.moment(date.fromisoformat(text))
                    if day and text
                    else (int(n) if n.is_integer() else n)
                    if n is not None
                    else text
                )

        self.push_screen(
            Line(
                title,
                spoken(now, False) if day else clean(str(now if now is not None else "")),
                empty=True,
                check=lambda t: (
                    ""
                    if not t.strip()
                    else "Write it as 2027-01-31"
                    if day and not _dates(t.strip(), False)
                    else "Write a number"
                    if count and number(t) is None
                    else ""
                ),
            ),
            keep,
        )
        return None


def string_of(value: Any) -> str:
    return value if isinstance(value, str) else ""
