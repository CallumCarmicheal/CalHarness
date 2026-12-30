"""Deciding whether text produced by Continue really continues the reply.

The model server may treat a trailing assistant message as a finished turn, depending on the model's
chat template. The model then restarts the reply or says nothing. The start of the output is
held back and judged here before any of it is shown.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

# Asks the server to leave the last message open and write on inside it. vLLM, SGLang and Strata need it, or they begin a new turn after it.
# Others go on by themselves and do not know these two.
GO_ON = {"continue_final_message": True, "add_generation_prompt": False}
REMEMBERED = (
    "continue_by:"  # And the model: which way worked. Another name than before there was GO_ON, as more works now.
)
HOLD_CHARS = 80
OVERLAP_WINDOW = 2000
MIN_OVERLAP = 10


@dataclass
class Verdict:
    kind: Literal["wait", "ok", "empty", "restart"]
    text: str = ""


def _meaningful(overlap: str) -> bool:
    """Repeated rules, indents or table borders are normal content, not a repeated ending."""
    return len(overlap) >= MIN_OVERLAP and len({ch for ch in overlap.lower() if ch.isalnum()}) >= 5


def overlap_length(old: str, new: str) -> int:
    """How much of the start of new repeats the end of old."""
    for n in range(min(len(old), len(new), OVERLAP_WINDOW), 0, -1):
        if old.endswith(new[:n]):
            whole_reply = n == len(old.lstrip()) and n >= 3
            return n if whole_reply or _meaningful(new[:n]) else 0
    return 0


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _restarts(old: str, new: str) -> bool:
    a, b = _squash(old), _squash(new)
    n = min(len(a), len(b), 40)
    if n >= 12 and a[:n] == b[:n]:
        return True
    # The opening can also come back after a preamble such as "Certainly!".
    return len(a) >= 30 and a[:30] in b


def join(old: str, new: str) -> str:
    """The part of new to append to old."""
    trimmed = new[overlap_length(old, new) :]
    if trimmed == new:
        # Templates sometimes strip the final space, and the model then writes it again.
        if old.endswith(" ") and new.startswith(" ") and not new.startswith("  "):
            return new[1:]
    return trimmed


def judge(old: str, held: str, final: bool, replay_ok: bool) -> Verdict:
    """Judge the held-back output. replay_ok lets a full repeat of the reply be trimmed away,
    which the fallback uses because there is no further method to try."""
    if not held.strip():
        return Verdict("empty") if final else Verdict("wait")
    if not final and len(held) < HOLD_CHARS:
        return Verdict("wait")

    stripped = held.lstrip()
    for candidate in dict.fromkeys((held, stripped)):
        n = overlap_length(old, candidate)
        if n:
            rest = candidate[n:]
            if rest.strip() or not final:
                return Verdict("ok", rest)
            return Verdict("empty")

    body = old.lstrip()
    if replay_ok and stripped.startswith(body):  # Longer than the overlap window.
        return Verdict("ok", stripped[len(body) :])
    if body.startswith(stripped):
        if replay_ok and not final:
            return Verdict("wait")
        return Verdict("restart")
    if _restarts(old, held):
        return Verdict("restart")
    # The model may be repeating a long ending that has not finished arriving yet.
    if not final and _meaningful(stripped) and stripped in old[-OVERLAP_WINDOW:]:
        return Verdict("wait")
    return Verdict("ok", join(old, held))


def instruction(old: str) -> str:
    tail = old[-60:]
    if len(old) > 60 and " " in tail:
        tail = tail.split(" ", 1)[1]
    return (
        "Your previous reply was cut off before it was finished. It ended with exactly these characters:\n"
        f"<<<{tail}>>>\n"
        "Write only the text that comes next, starting from the very next character. "
        "If it was cut off inside a word, finish that word first. "
        "If a space or a new line comes next, start with it. "
        "If it was inside a code block, stay inside it and do not open it again. "
        "Do not repeat anything already written, and do not add an introduction, an apology or a comment."
    )
