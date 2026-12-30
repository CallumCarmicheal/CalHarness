"""What the terminal can do beside letters. It is asked before the app starts, as its answers come the same way as keys."""

from __future__ import annotations

import os
import re
import sys
import time
from types import SimpleNamespace

WAIT = 0.7  # Seconds. Every terminal answers the last question, most within a few milliseconds.
_CELL, _SELF = re.compile(r"\x1b\[6;(\d+);(\d+)t"), re.compile(r"\x1b\[\?([\d;]*)c")
# Dots of a letter where the terminal does not say. Those of Sixel in Windows Terminal, whatever the font.
USUAL = (10, 20)


def _on_windows(question: str) -> str:
    import ctypes
    from ctypes import wintypes

    from textual.drivers import win32

    said, end, handle = "", time.monotonic() + WAIT, win32.GetStdHandle(win32.STD_INPUT_HANDLE)
    was, out = win32.get_console_mode(sys.__stdin__), win32.get_console_mode(sys.__stdout__)  # type: ignore[arg-type]
    records, count = (win32.INPUT_RECORD * 64)(), wintypes.DWORD()
    try:
        win32.set_console_mode(sys.__stdout__, out | win32.ENABLE_VIRTUAL_TERMINAL_PROCESSING)  # type: ignore[arg-type]
        win32.set_console_mode(sys.__stdin__, win32.ENABLE_VIRTUAL_TERMINAL_INPUT)  # type: ignore[arg-type]
        sys.__stdout__.write(question)  # type: ignore[union-attr]
        sys.__stdout__.flush()  # type: ignore[union-attr]
        while not _SELF.search(said) and (left := end - time.monotonic()) > 0:
            if win32.wait_for_handles([handle], int(left * 1000) + 1) is None:
                break
            win32.KERNEL32.ReadConsoleInputW(handle, ctypes.byref(records), len(records), ctypes.byref(count))
            said += "".join(
                r.Event.KeyEvent.uChar.UnicodeChar
                for r in records[: count.value]
                if r.EventType == 1 and r.Event.KeyEvent.bKeyDown
            )
    finally:
        win32.set_console_mode(sys.__stdin__, was)  # type: ignore[arg-type]
        win32.set_console_mode(sys.__stdout__, out)  # type: ignore[arg-type]
    return said


def _elsewhere(question: str) -> str:
    import select
    import termios
    import tty

    said, end, file = "", time.monotonic() + WAIT, sys.__stdin__.fileno()  # type: ignore[union-attr]
    was = termios.tcgetattr(file)  # type: ignore[attr-defined,unused-ignore]
    try:
        tty.setcbreak(file)  # type: ignore[attr-defined,unused-ignore]
        sys.__stdout__.write(question)  # type: ignore[union-attr]
        sys.__stdout__.flush()  # type: ignore[union-attr]
        while not _SELF.search(said) and (left := end - time.monotonic()) > 0:
            if not select.select([file], [], [], left)[0]:
                break
            said += os.read(file, 1024).decode("ascii", "ignore")
    finally:
        termios.tcsetattr(file, termios.TCSADRAIN, was)  # type: ignore[attr-defined,unused-ignore]
    return said


def read(said: str, env: dict[str, str]) -> tuple[str, tuple[int, int]]:
    """How pictures are drawn, "kitty", "sixel" or "blocks", and the dots of one letter."""
    cell = _CELL.search(said)
    size = (int(cell[2]), int(cell[1])) if cell else USUAL
    size = size if 4 <= size[0] <= 100 and 8 <= size[1] <= 200 else USUAL
    # Others speak a part of kitty's language too, but not the one where a picture stands in the text.
    if not env.get("TMUX") and (
        env.get("KITTY_WINDOW_ID")
        or env.get("TERM") in ("xterm-kitty", "xterm-ghostty")
        or env.get("TERM_PROGRAM") == "ghostty"
    ):
        return "kitty", size
    can = _SELF.search(said)
    return ("sixel" if can and "4" in can[1].split(";")[1:] else "blocks"), size


def ask() -> tuple[str, tuple[int, int]]:
    try:
        said = (_on_windows if sys.platform == "win32" else _elsewhere)("\x1b[16t\x1b[c")
    except Exception:  # noqa: BLE001 - Whatever goes wrong here, the app works without it.
        said = ""
    return read(said, dict(os.environ))


def tell_backspaces_apart() -> None:
    """Many terminals give Ctrl+Backspace as Ctrl+H, which Textual takes for Backspace. It is only that where Backspace itself is another one."""
    from textual._ansi_sequences import ANSI_SEQUENCES_KEYS

    if sys.platform != "win32":
        import termios

        try:
            if termios.tcgetattr(sys.stdin)[6][termios.VERASE] != b"\x7f":
                return
        except (OSError, termios.error, ValueError):
            return
    ANSI_SEQUENCES_KEYS["\x08"] = (SimpleNamespace(value="ctrl+backspace"),)  # type: ignore[assignment]
