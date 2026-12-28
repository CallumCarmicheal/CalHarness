"""What can follow a key like Ctrl+X: a list above the last line, which shows as soon as that key was pressed."""

from __future__ import annotations

from typing import Any, NamedTuple

from textual import events
from textual.containers import VerticalScroll
from textual.content import Content
from textual.style import Style
from textual.widgets import Static

from .options import KEYS

# In this order. What is in none of them stands under the last.
GROUPS = {
    "Chats": ["new", "find_chat", "chats", "to_lists", "hide_chats", "right", "hide_right", "next_chat", "previous_chat"],
    "This chat": [
        "message", "copy_reply", "retry", "inside", "queue", "plan", "changes", "context", "agents", "browser"
    ],
    "Your message": ["editor", "files", "paste_picture"],
    "Pictures and plugins": ["library", "made", "pictures", "cards", "steps"],
    "CalHarness": [],
}  # fmt: skip
SIGNS = {"left_square_bracket": "[", "right_square_bracket": "]"}
NAMES = {"[": "[", "]": "]", "tab": "Tab", "space": "Space", "enter": "Enter", "up": "↑", "down": "↓"}
WIDE = 38  # What a column needs.


class Pair(NamedTuple):
    key: str  # The second one.
    name: str  # What it does, as in KEYS.
    title: str


def as_written(key: str) -> str:
    """How a pair of keys is written in the options, where Textual has long names for some signs."""
    return SIGNS.get(key, key)


def as_shown(key: str) -> str:
    """Ctrl+X"""
    return "+".join(p.capitalize() for p in key.split("+"))


def short(what: str) -> str:
    """Only what it does, without the explanation after it."""
    return what.split(",")[0].split(":")[0]


def grouped(keys: dict[str, list[str]], first: str) -> list[tuple[str, list[Pair]]]:
    """What can follow `first`, by what it is about."""
    pairs = [
        Pair(k.split(" ", 1)[1], name, short(KEYS[name][1]))
        for name, given in keys.items()
        for k in given
        if k.startswith(f"{first} ")
    ]
    listed = {name for names in GROUPS.values() for name in names}
    out = []

    for group, names in GROUPS.items():
        mine = [p for p in pairs if (p.name in names if names else p.name not in listed)]
        mine.sort(key=lambda p: names.index(p.name) if names else 0)

        if mine:
            out.append((group, mine))

    return out


def columns(groups: list[tuple[str, list[Pair]]], count: int) -> list[list[tuple[str, list[Pair]]]]:
    """The groups side by side, in their order, so that the longest column is as short as it can be."""
    sizes = [len(pairs) + 2 for _, pairs in groups]

    for most in range(max(sizes, default=0), sum(sizes) + 1):
        out: list[list[tuple[str, list[Pair]]]] = [[]]
        used = 0

        for group, size in zip(groups, sizes):
            if out[-1] and used + size > most:
                out.append([])
                used = 0

            out[-1].append(group)
            used += size

        if len(out) <= count:
            return out

    return []


class Chords(VerticalScroll, can_focus=False):
    """The list. A letter does it at once, ↑ ↓ ← → and Enter or a click do it too."""

    def __init__(self) -> None:
        super().__init__(id="chords")
        self.first = ""
        self.places: dict[str, tuple[int, int]] = {}  # The column and the line of each.
        self.at = ""  # The second key of the one that is chosen by arrows.

    def compose(self) -> Any:
        yield Static()

    def open(self, first: str) -> None:
        self.first, self.at = first, ""
        self.display = True
        self.scroll_home(animate=False)
        self.draw()

    def close(self) -> None:
        self.first = ""
        self.display = False

    def on_resize(self, _: events.Resize) -> None:
        self.draw()

    def draw(self) -> None:
        if not self.first:
            return

        width = max(20, self.app.size.width - 6)
        groups = grouped(self.app.options.keys, self.first)  # type: ignore[attr-defined]
        side_by_side = columns(groups, max(1, width // WIDE))
        wide = min(WIDE + 8, width // max(1, len(side_by_side)))
        self.places = {}
        drawn = [self._column(n, column, wide) for n, column in enumerate(side_by_side)]
        rows = max(map(len, drawn), default=0)
        empty = Content(" " * wide)
        lines = [Content("").join(c[n] if n < len(c) else empty for c in drawn) for n in range(rows)]
        self.query_one(Static).update(Content("\n").join(lines))

    def _column(self, n: int, groups: list[tuple[str, list[Pair]]], wide: int) -> list[Content]:
        out: list[Content] = []

        for group, pairs in groups:
            if out:
                out.append(Content(" " * wide))

            out.append(Content.styled(group, "$muted bold").truncate(wide, pad=True))

            for pair in pairs:
                self.places[pair.key] = (n, len(out))
                key = NAMES.get(pair.key, as_shown(pair.key))
                line = Content.assemble((f"{key:<4}", "$accent bold"), (pair.title, "$ink"))
                line = line.truncate(wide - 2, ellipsis=True, pad=True)
                line = line.stylize_before(Style.from_meta({"@click": f"app.key_name('{pair.name}')"}))

                if pair.key == self.at:
                    line = line.stylize_before("on $hover")

                out.append(line + Content("  "))

        return out

    def key(self, key: str) -> bool:
        """The keys that go through the list. False: it was none of them."""
        if key in ("pageup", "pagedown"):
            (self.scroll_page_up if key == "pageup" else self.scroll_page_down)(animate=False)
            return True

        if key not in ("up", "down", "left", "right") or not self.places:
            return False

        if self.at not in self.places:
            self.at = next(iter(self.places))
        else:
            self.at = self._beside(key)

        self.draw()
        line = self.places[self.at][1]
        height = max(1, self.content_size.height)

        if not self.scroll_y <= line < self.scroll_y + height:
            self.scroll_to(y=max(0, line - height // 2), animate=False)

        return True

    def _beside(self, key: str) -> str:
        """The one that an arrow leads to, or the same one at the edge."""
        column, line = self.places[self.at]

        if key in ("up", "down"):
            order = list(self.places)
            to = order.index(self.at) + (1 if key == "down" else -1)
            return order[max(0, min(len(order) - 1, to))]

        there = column + (1 if key == "right" else -1)
        near = [(abs(y - line), k) for k, (x, y) in self.places.items() if x == there]
        return min(near)[1] if near else self.at
