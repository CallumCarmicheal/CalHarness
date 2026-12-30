"""Where one types: a field of one line and a text of several. Both have the keys that every editor has, so all text boxes of the app are one of these two."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from textual import events
from textual.actions import SkipAction
from textual.widgets import Input, TextArea
from textual.widgets.input import Selection as Part
from textual.widgets.text_area import Selection

from .chat import clean
from .files import clipboard_text

BOTH = [
    ("ctrl+a", "select_all", ""),
    ("ctrl+z,super+z", "undo", ""),
    ("ctrl+y,ctrl+shift+z,super+shift+z", "redo", ""),
    ("ctrl+insert", "copy", ""),
    ("shift+delete", "cut", ""),
    ("shift+insert", "paste", ""),
]
KEPT = 200  # Steps back in a field.


def word_at(text: str, at: int) -> tuple[int, int]:
    """The word there, or whatever else stands together."""
    return next((m.span() for m in re.finditer(r"\w+|\s+|[^\w\s]+", text) if m.start() <= at < m.end()), (at, at))


class Typing:
    """What both have in common."""

    secret = False  # A password is not copied.

    def on_click(self: Any, event: events.Click) -> None:
        if event.button == 3:
            event.stop()
            self.app.text_menu(self, event.screen_offset)
        elif event.button == 1 and event.chain > 1:
            self.take(event)

    def _on_mouse_down(self, event: events.MouseDown) -> None:
        if event.button != 1:  # What is selected stays, for the menu of the right button.
            event.prevent_default()

    def action_copy(self: Any) -> None:
        if not self.selected_text or self.secret:
            raise SkipAction
        self.app.copy(self.selected_text)

    async def action_paste(self: Any) -> None:
        """Most terminals paste by themselves. This is for those that hand over the key, and for the menu."""
        text = await asyncio.to_thread(clipboard_text)
        if text := self.app.clipboard if text is None else text:
            event = events.Paste(clean(text))
            event.stop()  # The window above would hand it to the box once more.
            self.post_message(event)


class Field(Typing, Input):
    """One line. Textual has no undo for it."""

    BINDINGS = [
        *BOTH,
        ("ctrl+backspace,alt+backspace", "delete_left_word", ""),
        ("ctrl+delete,alt+delete", "delete_right_word", ""),
        ("alt+left", "cursor_left_word", ""),
        ("alt+right", "cursor_right_word", ""),
        ("ctrl+home", "home", ""),
        ("ctrl+end", "end", ""),
        ("ctrl+shift+home", "home(True)", ""),
        ("ctrl+shift+end", "end(True)", ""),
    ]

    def __init__(self, *args: Any, **more: Any) -> None:
        super().__init__(*args, **more)
        self.before: list[tuple[str, Part]] = []
        self.later: list[tuple[str, Part]] = []
        self.known = self.value  # After the last change by hand. Another one was put there by the app.
        self.run_of = (
            "",
            -1,
        )  # Letters typed or deleted in a row are one step: which of the two, and where it goes on.

    @property
    def secret(self) -> bool:  # type: ignore[override]
        return self.password

    def replace(self, text: str, start: int, end: int) -> None:
        old, part = self.value, self.selection
        super().replace(text, start, end)
        if self.value == old or self.secret:
            return
        start, end = sorted((start, end))
        kind = "typed" if len(text) == 1 and start == end else "deleted" if not text and end - start == 1 else ""
        goes_on = kind and self.run_of[0] == kind and self.run_of[1] in (start, end) and not text.isspace()
        if old != self.known:
            self.before, goes_on = [], False
        if not goes_on:
            self.before = [*self.before[1 - KEPT :], (old, part)]
        self.later, self.known, self.run_of = [], self.value, (kind, start + len(text))

    def _go(self, of: list[tuple[str, Part]], to: list[tuple[str, Part]]) -> None:
        if of and self.value == self.known:
            to.append((self.value, self.selection))
            self.value, part = of.pop()
            self.selection, self.known, self.run_of = part, self.value, ("", -1)

    def action_undo(self) -> None:
        self._go(self.before, self.later)

    def action_redo(self) -> None:
        self._go(self.later, self.before)

    def action_cut(self) -> None:
        if self.selected_text and not self.secret:
            self.app.copy(self.selected_text, "Cut")  # type: ignore[attr-defined]
            self.delete_selection()

    def take(self, event: events.Click) -> None:
        """Twice is the word, more is everything."""
        if event.chain == 2 and not self.secret:
            at = self._cell_offset_to_index(event.get_content_offset_capture(self).x)
            self.selection = Part(*word_at(self.value, min(at, max(0, len(self.value) - 1))))
        else:
            self.select_all()


class Area(Typing, TextArea):
    """Several lines."""

    BINDINGS = [
        *BOTH,
        ("ctrl+delete", "delete_word_right", ""),
        ("alt+left", "cursor_word_left", ""),
        ("alt+right", "cursor_word_right", ""),
        ("ctrl+home", "to_end(-1)", ""),
        ("ctrl+end", "to_end(1)", ""),
        ("ctrl+shift+home", "to_end(-1, True)", ""),
        ("ctrl+shift+end", "to_end(1, True)", ""),
    ]

    def action_to_end(self, way: int, select: bool = False) -> None:
        self.move_cursor(self.document.end if way > 0 else (0, 0), select=select)

    def action_cut(self) -> None:
        """Without a selection the line, as in many editors."""
        if self.selection.is_empty:
            self.action_select_line()
        if self.selected_text:
            self.app.copy(self.selected_text, "Cut")  # type: ignore[attr-defined]
            self.replace("", *self.selection)

    def take(self, event: events.Click) -> None:
        """Twice is the word, three times the line, more is everything."""
        row, column = self.get_target_document_location(event)
        if event.chain == 2:
            line = self.document.get_line(row)
            start, end = word_at(line, min(column, max(0, len(line) - 1)))
            self.selection = Selection((row, start), (row, end))
        elif event.chain == 3:
            self.select_line(row)
        else:
            self.select_all()
