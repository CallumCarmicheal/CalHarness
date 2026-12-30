"""How the terminal looks and which keys it has. Kept on this computer in tui.toml, which is written with an explanation for each line."""

from __future__ import annotations

import json
import os
import sys
import tomllib
from pathlib import Path
from typing import Any

from .themes import THEMES, is_colour


def folder() -> Path:
    """Of this user of the computer."""
    if given := os.environ.get("CALHARNESS_TUI_HOME"):
        return Path(given)
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming") / "CalHarness"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "calharness"


# Key: (group, usual value, what it can be, what it is called). A list is a choice, a pair of numbers a range.
CHOICES: dict[str, tuple[str, Any, Any, str]] = {
    "theme": ("Colours", "account", ["account", *THEMES], "Theme"),
    "mode": ("Colours", "auto", ["auto", "dark", "light"], "Dark or light"),
    "accent": ("Colours", "", "colour", "Accent, such as #d98a4f. Empty: that of the theme"),
    "contrast": ("Colours", "account", ["account", "soft", "normal", "high"], "Contrast"),
    "edges": ("Colours", True, bool, "The edge of the terminal in the colour of the app too"),
    "chats": ("Layout", "auto", ["auto", "shown", "hidden"], "List of chats. auto: when there is room for it"),
    "chats_side": ("Layout", "left", ["left", "right"], "Side the list of chats is on"),
    "chats_width": ("Layout", 32, (20, 60), "Width of the list of chats"),
    "chats_view": (
        "Layout",
        "folders",
        ["folders", "recent"],
        "What the list of chats goes by: mounts and folders, or the last use alone",
    ),
    "right": (
        "Layout",
        "auto",
        ["auto", "shown", "hidden"],
        "List at the other side, with the Library, images, sub-agents and tasks. auto: in a very wide window",
    ),
    "page_links": ("Layout", True, bool, "Library and Images at the right end of the first line"),
    "library_sort": (
        "Layout",
        "own",
        ["own", "newest", "oldest"],
        "What the Library goes by: your own order, or when something was last changed",
    ),
    "text_width": ("Layout", 110, (40, 400), "Widest a line of the chat gets"),
    "align": ("Layout", "left", ["left", "centre"], "Where the chat stands in a wide window"),
    "spacing": ("Layout", "roomy", ["compact", "roomy"], "Room between messages"),
    "box": ("Layout", "round", ["round", "line", "heavy", "plain"], "Frame of the message box"),
    "messages": ("Messages", "bar", ["bar", "card", "plain"], "Your own messages"),
    "thoughts": ("Messages", "line", ["line", "open", "hidden"], "Thoughts of the model"),
    "tools": ("Messages", "line", ["line", "open"], "Tool calls"),
    "visuals": (
        "Messages",
        "drawn",
        ["drawn", "line"],
        "Visual replies. line: each is one line, and is seen in the browser",
    ),
    "live": ("Messages", True, bool, "Live HTML, where the terminal can show real pictures"),
    "show_model": ("Messages", False, bool, "Model and speed below each reply"),
    "pictures": (
        "Messages",
        "auto",
        ["auto", "sixel", "kitty", "blocks", "names"],
        "Pictures. auto: real ones where the terminal can, or else coloured blocks",
    ),
    "moving": ("Messages", True, bool, "Pictures that move play while they are seen"),
    "picture_height": ("Messages", 14, (4, 60), "Most lines a picture in the chat gets"),
    "letter_width": (
        "Messages",
        0,
        (0, 100),
        "Width of a letter in percent of its height, if pictures look squeezed. 0: as the terminal says",
    ),
    "symbols": ("Messages", "unicode", ["unicode", "ascii"], "Symbols. ascii is for fonts that lack some"),
    "status": (
        "Bottom line",
        ["model", "context", "speed", "workspace", "hints"],
        ["model", "context", "speed", "workspace", "hints"],
        "What the bottom line shows, in this order",
    ),
    "send": (
        "Behaviour",
        "account",
        ["account", "enter", "ctrl"],
        "Key that sends. ctrl: Ctrl+Enter, or Alt+Enter where the terminal does not pass that on",
    ),
    "animation": ("Behaviour", True, bool, "Movement"),
    "mouse": (
        "Behaviour",
        True,
        bool,
        "Mouse. Counts from the next start. Without it the terminal selects text by itself",
    ),
    "alert": ("Behaviour", "bell", ["bell", "quiet"], "When a chat waits for you"),
}

# What a key does: (usual keys, what it is called). Two keys with a room between them are pressed one after the other.
KEYS: dict[str, tuple[list[str], str]] = {
    "palette": (["ctrl+p"], "Find anything"),
    "commands": (["f1", "ctrl+@", "ctrl+space"], "Commands"),
    "stop": (["escape"], "Stop the reply"),
    "quit": (["ctrl+q", "ctrl+x q"], "Leave"),
    "new": (["alt+n", "ctrl+x n"], "New chat"),
    "chats": (["ctrl+b"], "Into the list of chats, where letters press its buttons, and back"),
    "to_lists": (["ctrl+x b"], "Into the list of chats, then the right one, then back"),
    "right": (["alt+b"], "Into the list at the right, and back"),
    "hide_chats": (["ctrl+x ["], "Show or hide the list of chats"),
    "hide_right": (["ctrl+x ]"], "Show or hide the list at the right"),
    "find_chat": (["ctrl+x l"], "Go to a chat"),
    "lock": (["alt+l"], "Lock CalHarness here"),
    "next_chat": (["alt+down"], "Next chat"),
    "previous_chat": (["alt+up"], "Previous chat"),
    "retry": (["alt+r", "ctrl+x r"], "Regenerate the last reply"),
    "model": (["ctrl+x m"], "Change the model"),
    "details": (["ctrl+o"], "Unfold or fold thoughts and tool calls"),
    "copy_reply": (["ctrl+x y"], "Copy the last reply"),
    "editor": (["ctrl+g", "ctrl+x e"], "Write in your own editor"),
    "browser": (["ctrl+x o"], "Open this chat in the browser"),
    "queue": (["ctrl+x u"], "Queued messages"),
    "read": (["ctrl+up"], "Into the chat, where the arrows scroll, and back. Esc does it too when nothing runs"),
    "message": (["ctrl+x g"], "Choose a message"),
    "files": (["ctrl+x a"], "Files of your message"),
    "paste_picture": (["alt+v"], "Attach the picture in the clipboard"),
    "plan": (["ctrl+x p"], "Fold the plan and the goal"),
    "changes": (["ctrl+x d"], "Changed files"),
    "library": (["ctrl+x k"], "Library"),
    "made": (["ctrl+x v"], "Generated images"),
    "cards": (["ctrl+x f"], "Into the last card of a plugin, such as Forge's"),
    "steps": (["ctrl+x z"], "Pages of plugins, such as Forge's saved sets"),
    "settings": (["ctrl+x s"], "Settings"),
    "tools": (["ctrl+x w"], "Tools and tool servers"),
    "agents": (["ctrl+x h"], "Sub-agents of this chat"),
    "tasks": (["ctrl+x j"], "Tasks"),
    "inside": (["ctrl+x tab"], "Into the visual reply: its tabs, forms and tables"),
    "menu": (["shift+f10", "ctrl+x x"], "Menu of what is chosen, as with the right button"),
    "pictures": (["ctrl+x i"], "Pictures of this chat, large"),
    "context": (["ctrl+x c"], "What the model sees"),
    "look": (["ctrl+x t"], "Look and layout"),
    "page_up": (["pageup"], "Scroll up"),
    "page_down": (["pagedown"], "Scroll down"),
    "top": (["ctrl+home"], "To the start of the chat"),
    "bottom": (["ctrl+end"], "To the end of the chat"),
}


# Usual keys of older versions. A file written then has all of them, though nobody chose them.
ONCE = {"chats": (["ctrl+b", "ctrl+x b"], ["ctrl+b", "ctrl+x ["]), "right": (["alt+b", "ctrl+x ]"],)}


def checked(key: str, value: Any) -> Any:
    """The value if it fits, or None."""
    kind = CHOICES[key][2]
    if key == "status":
        return list(dict.fromkeys(value)) if isinstance(value, list) and all(v in kind for v in value) else None
    if kind is bool:
        return value if isinstance(value, bool) else None
    if kind == "colour":
        return value if value == "" or is_colour(value) else None
    if isinstance(kind, tuple):
        return value if type(value) is int and kind[0] <= value <= kind[1] else None
    return value if value in kind else None


class Options:
    def __init__(self) -> None:
        self.file = folder() / "tui.toml"
        self.values: dict[str, Any] = {k: c[1] for k, c in CHOICES.items()}
        self.keys: dict[str, list[str]] = {k: list(v[0]) for k, v in KEYS.items()}
        self.problems: list[str] = []
        self.broken = False
        self._read()

    def _read(self) -> None:
        try:
            found = tomllib.loads(self.file.read_text("utf-8-sig"))
        except FileNotFoundError:
            return
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
            self.broken = True  # Then it is not written over either.
            self.problems.append(f"{self.file} could not be read, so everything is as usual: {error}")
            return
        keys = found.pop("keys", {})
        for key, value in found.items():
            good = checked(key, value) if key in CHOICES else None
            if good is None:
                self.problems.append(f"{self.file.name}: {key} = {value!r} is not possible")
            else:
                self.values[key] = good
        for name, given in keys.items() if isinstance(keys, dict) else ():
            given = [given] if isinstance(given, str) else given
            if name not in KEYS or not isinstance(given, list) or not all(isinstance(k, str) for k in given):
                self.problems.append(f"{self.file.name}: there is no key {name!r}, or not like this")
            elif given not in ONCE.get(name, ()):
                self.keys[name] = [" ".join(k.lower().split()) for k in given if k.strip()]
        taken = {k for name in keys for k in self.keys.get(name, [])} if isinstance(keys, dict) else set()
        for name in self.keys.keys() - set(keys):  # What the user gave a key counts more than what it usually does.
            self.keys[name] = [k for k in self.keys[name] if k not in taken]

    def __getitem__(self, key: str) -> Any:
        return self.values[key]

    def key(self, name: str) -> str:
        """The first key for it, as people write it: Ctrl+X N."""
        given = self.keys[name][:1]
        names = {"escape": "Esc", "pageup": "PgUp", "pagedown": "PgDn", "ctrl+@": "Ctrl+Space"}
        return (
            " ".join(names.get(k, "+".join(p.capitalize() for p in k.split("+"))) for k in given[0].split())
            if given
            else ""
        )

    def set(self, key: str, value: Any) -> None:
        good = checked(key, value)
        if good is None:
            raise ValueError(f"{CHOICES[key][3]} cannot be {value!r}")
        self.values[key] = good
        self.save()

    def keep(self, key: str, value: Any) -> None:
        """For what is chosen in passing: without a file it is only for now."""
        try:
            self.set(key, value)
        except OSError:
            self.values[key] = value

    def save(self) -> None:
        if self.broken:
            raise OSError(f"{self.file} has a mistake in it and is left alone. Correct or delete it first.")
        out, group = (
            ["# How CalHarness looks in the terminal. Also under /look there, which writes this file anew."],
            "",
        )
        for key, (section, _, kind, name) in CHOICES.items():
            if section != group:
                out += ["", f"# --- {section} ---"]
                group = section
            can = (
                f" {kind[0]} to {kind[1]}"
                if isinstance(kind, tuple)
                else ""
                if kind is bool or kind == "colour" or key == "theme"
                else " One or more of: " + ", ".join(kind)
                if key == "status"
                else " " + ", ".join(kind)
            )
            out += [f"# {name}.{can}", f"{key} = {json.dumps(self.values[key])}"]
        out += [
            "",
            '# Keys. Several for one thing are possible, and "ctrl+x n" means one after the other. [] turns one off.',
            "[keys]",
        ]
        out += [f"{name} = {json.dumps(self.keys[name])}  # {what}" for name, (_, what) in KEYS.items()]
        self.file.parent.mkdir(parents=True, exist_ok=True)
        new = self.file.with_suffix(".new")
        new.write_text("\n".join(out) + "\n", "utf-8")
        new.replace(self.file)
