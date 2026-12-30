"""The keys for typing, the same in the message box, in a field of one line and in a text of several."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from textual import events
from textual._ansi_sequences import ANSI_SEQUENCES_KEYS
from textual.geometry import Offset
from textual.widgets import Input

import tui.fields
import tui.terminal
from tui.box import Box
from tui.fields import Area, Field, word_at
from tui.windows import Line, Menu, Write

from .test_tui import Screen, home, play


@pytest.fixture(autouse=True)
def board(monkeypatch):
    """In place of the clipboard of whoever runs the tests."""
    held = [""]
    monkeypatch.setattr("tui.app.Terminal.copy", lambda self, text, said="Copied": held.__setitem__(0, text))
    monkeypatch.setattr(tui.fields, "clipboard_text", lambda: held[0])
    return held


def said(box) -> str:
    return box.value if isinstance(box, Input) else box.text


async def the_keys(s: Screen, box, board: list[str]) -> None:
    """With an empty one that has the keys."""

    async def is_(text: str) -> None:
        await s.until(lambda: said(box) == text, f"{text!r}, not {said(box)!r}")

    await s.press(*"one", "space", *"two", "space", *"three")
    await s.press("ctrl+a")
    assert box.selected_text == "one two three"
    await s.press("ctrl+c")
    await s.until(lambda: board[0] == "one two three", "the copy")
    await s.press("x")
    await is_("x")
    await s.press("ctrl+z")
    await is_("one two three")
    await s.press("ctrl+y")
    await is_("x")
    await s.press("ctrl+z", "ctrl+shift+z")
    await is_("x")
    await s.press("ctrl+a", "ctrl+v")
    await is_("one two three")
    # By word, to select and to delete.
    await s.press("end", "ctrl+backspace")
    await is_("one two ")
    await s.press("home", "ctrl+delete")
    await s.until(lambda: said(box).strip() == "two", "the first word gone")
    await s.press("ctrl+z", "end", "ctrl+shift+left")
    assert box.selected_text.strip() == "two"
    await s.press("ctrl+x")
    await is_("one ")
    assert board[0].strip() == "two" and not s.app.chord
    await s.press("shift+home")
    assert box.selected_text == "one "
    await s.press("ctrl+z")
    await is_("one two ")
    await s.press("end", "ctrl+u")
    await is_("")


def test_the_message_box(client, board):
    async def story(s: Screen):
        box = s.app.main.query_one(Box)
        await the_keys(s, box, board)
        # Several lines, and the ends of all of it before those of the chat.
        box.put("first\nsecond\nthird")
        await s.press("ctrl+a")
        assert box.selected_text == "first\nsecond\nthird"
        await s.press("ctrl+home")
        assert box.cursor_location == (0, 0) and box.selection.is_empty
        await s.press("ctrl+shift+end")
        assert box.selected_text == "first\nsecond\nthird"
        await s.press("ctrl+end")
        assert box.cursor_location == (2, 5) and box.selection.is_empty
        await s.press("ctrl+end", "ctrl+a", "backspace")
        assert box.text == ""
        await s.press("ctrl+x")  # With nothing selected it begins the keys that go in pairs, as before.
        assert s.app.chord
        await s.press("escape")

    play(client, story)


def test_a_field_and_a_text(client, board):
    async def story(s: Screen):
        s.app.push_screen(Line("A name"))
        await s.until(lambda: isinstance(s.app.focused, Field) and s.app.focused.region.width, "the field")
        await the_keys(s, s.app.focused, board)
        await s.press("escape")
        s.app.push_screen(Write("A text", "", [("save", "Save")]))
        await s.until(lambda: isinstance(s.app.focused, Area), "the text")
        await the_keys(s, s.app.focused, board)
        await s.press("escape")
        # The search in the list of chats, where letters are keys too.
        await s.press("ctrl+b", "slash")
        await s.until(lambda: s.app.main.focused.id == "side-find", "the search")
        await the_keys(s, s.app.main.focused, board)

    play(client, story)


def test_the_mouse(client, board):
    async def story(s: Screen):
        box = s.app.main.query_one(Box)

        async def menu(at, row: str) -> None:
            await s.pilot.click(at, offset=(2, 0), button=3)
            await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
            y = next(n for n, line in enumerate(s.text().split("\n")) if re.search(rf"\b{row}\b", line))
            x = s.text().split("\n")[y].index(row)
            await s.pilot.click(offset=Offset(x + 1, y))
            await s.until(lambda: not isinstance(s.app.screen, Menu), "the end of the menu")

        box.put("one two-three\nmore of it")
        await s.until(lambda: box.content_region.height >= 2, "room for both lines")
        await s.pilot.pause()
        start = box.content_region.offset - box.region.offset
        await s.pilot.click(box, offset=start + (5, 0), times=2)
        assert box.selected_text == "two"
        await s.pilot.click(box, offset=start + (5, 0), times=3)
        assert box.selected_text.strip("\n") == "one two-three"
        await s.pilot.click(box, offset=start + (5, 0), times=4)
        assert box.selected_text == box.text
        # The right button keeps what is selected.
        await menu(box, "Copy")
        await s.until(lambda: board[0] == "one two-three\nmore of it", "the copy")
        await menu(box, "Cut")
        await s.until(lambda: not box.text, "the cut")
        await menu(box, "Undo")
        await s.until(lambda: box.text == "one two-three\nmore of it", "undo")
        await menu(box, "Select all")
        await s.until(lambda: box.selected_text == box.text, "all of it")
        board[0] = "from elsewhere"
        await menu(box, "Paste")
        await s.until(lambda: box.text == "from elsewhere", "the paste")

        s.app.push_screen(Line("A name", "red blue"))
        await s.until(lambda: isinstance(s.app.focused, Field) and s.app.focused.region.width, "the field")
        field = s.app.focused
        await s.pilot.click(field, offset=(6, 0), times=2)
        assert field.selected_text == "blue"
        await menu(field, "Cut")
        await s.until(lambda: field.value == "red ", "the cut")
        await s.pilot.click(field, offset=(2, 0), times=3)
        assert field.selected_text == "red "

    play(client, story)


def test_a_password_is_neither_copied_nor_kept(client, board):
    async def story(s: Screen):
        s.app.push_screen(Line("The password", secret=True))
        await s.until(lambda: isinstance(s.app.focused, Field) and s.app.focused.region.width, "the field")
        field = s.app.focused
        await s.press(*"hush", "ctrl+a", "ctrl+c", "ctrl+x")
        assert field.value == "hush" and not board[0] and not field.before
        await s.pilot.click(field, offset=(2, 0), button=3)
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press("c")
        await s.pilot.pause(0.2)
        assert not board[0]

    play(client, story)


def test_what_the_app_puts_into_a_field_ends_what_can_be_undone(client):
    async def story(s: Screen):
        s.app.push_screen(Line("A name"))
        await s.until(lambda: isinstance(s.app.focused, Field) and s.app.focused.region.width, "the field")
        field = s.app.focused
        await s.press(*"abc")
        field.value = "new"
        await s.press("ctrl+z")
        assert field.value == "new"
        await s.press("end", "x", "ctrl+z", "ctrl+z")
        assert field.value == "new"

    play(client, story)


def test_a_backspace_with_ctrl(monkeypatch):
    monkeypatch.setitem(ANSI_SEQUENCES_KEYS, "\x08", ANSI_SEQUENCES_KEYS["\x08"])
    monkeypatch.setattr(tui.terminal.sys, "platform", "win32")
    tui.terminal.tell_backspaces_apart()
    assert [k.value for k in ANSI_SEQUENCES_KEYS["\x08"]] == ["ctrl+backspace"]
    assert [k.value for k in ANSI_SEQUENCES_KEYS["\x7f"]] == ["backspace"]


def test_every_text_box_is_one_of_the_two():
    for file in (Path(__file__).parent.parent / "tui").glob("*.py"):
        if file.name != "fields.py":
            text = file.read_text("utf-8")
            assert not re.search(r"(yield|return|=) (Input|TextArea)\(", text) and "(TextArea):" not in text, file.name


def test_words():
    assert word_at("one two", 5) == (4, 7) and word_at("one two", 3) == (3, 4) and word_at("", 0) == (0, 0)
    assert word_at("a--b", 1) == (1, 3)
