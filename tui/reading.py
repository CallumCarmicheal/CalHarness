"""The keys belong to the text box, or to the chat while one reads: Esc goes back and forth. There the arrows scroll, Enter chooses a message, and whatever is typed goes into the box again."""

from __future__ import annotations

from typing import Any

from textual.app import App
from textual.content import Content
from textual.style import Style

from .asking import AskCard
from .box import Box
from .parts import Log

LINES = 2  # With one press of an arrow.
# Beside letters, what is meant for the text box.
FOR_BOX = ("backspace", "delete", "ctrl+a", "ctrl+v", "ctrl+z", "ctrl+y", "shift+insert")


class Reading(App[int]):
    _reads = False

    @property
    def in_chat(self: Any) -> bool:
        return self._reads and self.main.focused is None

    def to_chat(self: Any) -> None:
        """Into the chat, and back."""
        if self.in_chat:
            self.leave_message()
            return self.to_box()
        if not self.chat.path or self.pages:
            return None
        self._reads = True
        self.main.set_focus(None)
        self.say()
        return None

    def to_box(self: Any, box_only: bool = False) -> None:
        """Back to the box, or to a question that waits."""
        self._reads = False
        box, card = self.main.query_one(Box), next(iter(self.main.query(AskCard)), None)
        if card and not box_only and not box.text.strip():
            card.focus_first()
        else:
            self.main.set_focus(box)
        self.say()

    def back_in_box(self: Any) -> None:
        """Also after a click into it."""
        if self._reads:
            self._reads = False
            self.say()

    def _reading_key(self: Any, key: str) -> bool:
        """True when the key was for the chat."""
        log = self.main.query_one(Log)
        if key == "escape":
            if not self._escape():
                self.to_box()
        elif key in ("tab", "shift+tab"):
            self.to_box()
        elif key in ("up", "down"):
            log.lines(-LINES if key == "up" else LINES)
        elif key in ("home", "end"):
            self.press("top" if key == "home" else "bottom")
        elif key == "enter":
            self.choose_seen()
        elif key in ("left", "right", "space"):
            pass
        else:
            if key in FOR_BOX or "+" not in key and len(self.typed) == 1 and self.typed.isprintable():
                self.to_box(box_only=True)
            return False  # The box gets it, or the app.
        return True

    def choose_seen(self: Any) -> None:
        """The message that fills most of the screen, or the last one at the end. What one reads stays where it is."""
        log = self.main.query_one(Log)
        top, end = log.scroll_y, log.scroll_y + log.size.height

        def seen(view: Any) -> int:
            at = view.virtual_region
            return min(at.bottom, end) - max(at.y, top)

        if log.views:
            self.chosen = (log.views[-1] if log.follows else max(log.views, key=seen)).message["id"]
            self.mark()
            self.say()

    def reading_hint(self: Any) -> Content:
        def row(key: str, what: str, does: str) -> Content:
            return Content(f"{key} {what}").stylize(Style.from_meta({"@click": f"app.key_name('{does}')"}))

        return (
            Content("   ")
            .join(
                [
                    row("Esc", "write", "read"),
                    Content("↑ ↓ scroll"),
                    Content("PgUp PgDn"),
                    Content("Enter choose a message"),
                    row("Home", "start", "top"),
                    row("End", "end", "bottom"),
                ]
            )
            .stylize("$accent")
        )
