"""What the model knows of the files it wants to change, so that it does not write from memory over what someone else did.

Nothing is stored for this. Each result of a file tool carries, in its `data`, hashes of the files it was about. What counts is what is still in the model's
context: `Call.context` has only those results. So after compaction, on another branch or in an agent, exactly the right files count as seen.
"""

from __future__ import annotations

import hashlib
import os
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

KEEP = 16_000_000  # Characters of files that are remembered in memory, to say what changed. Never written to the disk.
_texts: OrderedDict[str, str] = OrderedDict()


def mark(data: bytes | None) -> str:
    return hashlib.sha256(data).hexdigest() if data is not None else ""


def name(path: Any) -> str:
    """Stands for a file, without telling a page where it is."""
    return hashlib.sha256(os.path.normcase(str(path)).encode()).hexdigest()[:16]


def remember(m: str, text: str) -> None:
    _texts[m[:16]] = text
    _texts.move_to_end(m[:16])
    while len(_texts) > 1 and sum(map(len, _texts.values())) > KEEP:
        _texts.popitem(last=False)


def text_of(m: str) -> str | None:
    return _texts.get(m[:16])


# --- what a result says ---------------------------------------------------


def read(path: Any, m: str, first: int, last: int, of: int) -> dict[str, Any]:
    return {"file": name(path), "mark": m[:16], "lines": [first, last, of]}


def found(path: Any, m: str) -> dict[str, Any]:
    """Some of it was seen, but not how much."""
    return {"file": name(path), "mark": m[:16]}


def wrote(path: Any, m: str) -> dict[str, Any]:
    return {"file": name(path), "mark": m[:16], "whole": True}


def became(path: Any, before: str, m: str) -> dict[str, Any]:
    """The model knows what was changed, and so knows as much of it as before."""
    return {"file": name(path), "mark": m[:16], "from": before[:16]}


@dataclass
class Known:
    mark: str
    whole: bool = False
    lines: list[tuple[int, int]] = field(default_factory=list)

    def add(self, first: int, last: int, of: int) -> None:
        self.lines.append((first, last))
        end = 0
        for a, b in sorted(self.lines):
            if a > end + 1:
                return
            end = max(end, b)
        self.whole = self.whole or end >= of


def known(context: list[Any]) -> dict[str, Known]:
    """By the name of the file, from all results that are in the context, oldest first."""
    out: dict[str, Known] = {}
    for data in context:
        for s in data.get("seen", ()) if isinstance(data, dict) else ():
            old = out.get(s["file"])
            if "from" in s:
                now = Known(s["mark"], bool(old and old.mark == s["from"] and old.whole))
            else:
                now = old if old and old.mark == s["mark"] else Known(s["mark"])
                now.whole = now.whole or bool(s.get("whole"))
                if lines := s.get("lines"):
                    now.add(*lines)
            out[s["file"]] = now
    return out
