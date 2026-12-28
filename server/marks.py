"""The signs LM Studio puts around thoughts for itself, such as __LM_STUDIO_INTERNAL_LSEP_SYNTHETIC_REASONING_END_f4e9…__.

They are not meant to be seen. When they come through, in a reply or in a file, they are taken out, and what they part becomes blocks of its own.
"""

from __future__ import annotations

import re

HEAD = "__LM_STUDIO_INTERNAL_LSEP_SYNTHETIC_REASONING_"
MARK = re.compile(HEAD + r"(START|END)_[0-9a-f]+__")
# The beginning of one at the end of what has arrived so far.
BEGUN = re.compile(
    "(?:"
    + "|".join(re.escape(HEAD[:n]) for n in range(len(HEAD), 0, -1))
    + "|"
    + HEAD
    + r"(?:S(?:T(?:A(?:R(?:T)?)?)?)?|E(?:N(?:D)?)?|(?:START|END)_[0-9a-f]{0,80}_?))$"
)


class Marks:
    """Takes the pieces of a reply and gives them back without marks. Two more kinds can come out: "break" ends a block, so that
    the next thought is one of its own, and "retag" says that everything before it was a thought."""

    def __init__(self) -> None:
        self.kind, self.held = "", ""
        self.thinking = False  # A start came inside the text.
        self.bare = False  # Nothing followed the last mark yet, so space is left out.

    def feed(self, kind: str, text: str) -> list[tuple[str, str]]:
        out = self.finish() if kind != self.kind else []
        self.kind, text = kind, self.held + text
        self.held = ""
        while found := MARK.search(text):
            out += self._emit(text[: found.start()])
            text = text[found.end() :]
            if found[1] == "END" and kind == "text" and not self.thinking:
                out.append(("retag", ""))
            else:
                out.append(("break", ""))
            self.thinking, self.bare = kind == "text" and found[1] == "START", True
        if begun := BEGUN.search(text):
            text, self.held = text[: begun.start()], text[begun.start() :]
        return out + self._emit(text)

    def _emit(self, text: str) -> list[tuple[str, str]]:
        if self.bare:
            text = text.lstrip()
        if not text:
            return []
        self.bare = False
        return [("reasoning" if self.thinking else self.kind, text)]

    def finish(self) -> list[tuple[str, str]]:
        text, self.held = self.held, ""
        return self._emit(text)


def blocks(kind: str, text: str) -> list[tuple[str, str]]:
    """A whole text at once: (kind, text) for each block in it, without empty ones."""
    marks = Marks()
    out: list[list[str]] = []
    fresh = True
    for what, piece in [*marks.feed(kind, text), *marks.finish()]:
        if what == "retag":
            out = [["reasoning", t] for _, t in out]
        if what in ("retag", "break"):
            fresh = True
        elif fresh or out[-1][0] != what:
            out.append([what, piece])
            fresh = False
        else:
            out[-1][1] += piece
    return [(k, t) for k, t in out if t.strip()]
