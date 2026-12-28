"""The patch format of `files__patch`: that of Codex, because models know it. Lines are found by what is in them, never by number.

    *** Begin Patch
    *** Update File: Project/src/main.py
    *** Move to: Project/src/start.py        (only to rename it)
    @@ def hello():                          (a line above the change, only needed when the lines fit in several places)
     a line that stays
    -a line that goes
    +a line that comes
    *** Add File: Project/new.txt
    +every line of it
    *** Delete File: Project/old.txt
    *** End Patch

Nothing is guessed: lines that fit nowhere, or in several places, are refused, and the answer shows what is there instead. Only two things are let pass,
because they cannot hit the wrong lines: spaces at the end of a line, and an indentation that is off by the same amount in all lines of a hunk.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

HEAD = re.compile(r"^\*\*\* (Update|Add|Delete) File: *(.+?)\s*$")
MOVE = re.compile(r"^\*\*\* Move to: *(.+?)\s*$")
NUMBERS = re.compile(r"^-\d+(,\d+)? \+\d+(,\d+)? ?(@@)?")
MOST_FILES = 50


class PatchError(Exception):
    pass


@dataclass
class Hunk:
    above: list[str] = field(default_factory=list)  # What the @@ lines name.
    lines: list[tuple[str, str]] = field(default_factory=list)  # " ", "-" or "+", and the text.
    at_end: bool = False


@dataclass
class Step:
    kind: str  # "update", "add" or "delete"
    path: str
    to: str = ""
    hunks: list[Hunk] = field(default_factory=list)
    text: str = ""


def parse(patch: object) -> list[Step]:
    if not isinstance(patch, str) or not patch.strip():
        raise PatchError("patch must be a text that starts with *** Begin Patch.")
    lines = patch.replace("\r\n", "\n").strip("\n").split("\n")
    while lines and (not lines[0].strip() or lines[0].startswith("```")):
        lines.pop(0)
    while lines and (not lines[-1].strip() or lines[-1].startswith("```")):
        lines.pop()
    steps: list[Step] = []
    hunk: Hunk | None = None
    for number, line in enumerate(lines, 1):
        if line.strip() in ("*** Begin Patch", "*** End Patch"):
            continue
        if head := HEAD.match(line):
            steps.append(Step(head[1].lower(), head[2].strip('"`')))
            hunk = None
            continue
        if not steps:
            raise PatchError(
                f"Line {number} comes before any file. Start with *** Update File:, *** Add File: or *** Delete File: and the path."
            )
        step = steps[-1]
        if move := MOVE.match(line):
            if step.kind != "update" or step.hunks:
                raise PatchError("*** Move to: goes right below *** Update File:.")
            step.to = move[1].strip('"`')
        elif step.kind == "add":
            if not line.startswith("+"):
                raise PatchError(
                    f"Every line of the new file {step.path} starts with a +. Line {number} does not: {line[:80]}"
                )
            step.text += line[1:] + "\n"
        elif step.kind == "delete":
            if line.strip():
                raise PatchError(f"Nothing goes below *** Delete File: {step.path}.")
        elif line.startswith("@@"):
            name = NUMBERS.sub("", line[2:].strip()).strip()
            if not hunk or hunk.lines:
                step.hunks.append(hunk := Hunk())
            if name:
                hunk.above.append(name)
        elif line.strip() == "*** End of File":
            if hunk:
                hunk.at_end = True
        elif line[:1] in (" ", "-", "+") or not line:
            if not hunk:
                step.hunks.append(hunk := Hunk())
            hunk.lines.append((line[:1] or " ", line[1:]))
        else:
            raise PatchError(f"Line {number} must start with a space, - or +: {line[:80]}")
    if not steps:
        raise PatchError("There is no file in this patch.")
    if len(steps) > MOST_FILES:
        raise PatchError(f"At most {MOST_FILES} files in one patch.")
    for step in steps:
        for h in step.hunks:
            # An empty line between two hunks belongs to neither.
            while h.lines and h.lines[-1] == (" ", "") and not h.at_end and len(h.lines) > 1:
                h.lines.pop()
        step.hunks = [h for h in step.hunks if h.lines or h.above]
        if step.kind == "update" and not step.to and not any(s != " " for h in step.hunks for s, _ in h.lines):
            raise PatchError(f"Nothing is changed in {step.path}. Lines that go start with -, lines that come with +.")
    return steps


def _indent(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def _shift(old: list[str], there: list[str]) -> tuple[str, str] | None:
    """What to take off and put before each line so that both are the same, if one answer is right for all of them."""
    found: set[tuple[str, str]] = set()
    for a, b in zip(old, there):
        if a.strip() != b.strip():
            return None
        if not a.strip():
            continue
        x, y = _indent(a), _indent(b)
        if y.endswith(x):
            found.add(("", y[: len(y) - len(x)]))
        elif x.endswith(y):
            found.add((x[: len(x) - len(y)], ""))
        else:
            return None
    return found.pop() if len(found) == 1 else None


def _near(lines: list[str], old: list[str]) -> str:
    """The place that is most like what was looked for."""
    where = defaultdict(list)
    for i, line in enumerate(lines):
        if line.strip():
            where[line.strip()].append(i)
    votes = Counter(i - n for n, line in enumerate(old) for i in where.get(line.strip(), ())[:50])
    if not votes:
        return " None of these lines are in the file. Read it again."
    at = max(0, votes.most_common(1)[0][0])
    return f" The nearest place, from line {at + 1}, has:\n" + "\n".join(lines[at : at + len(old) + 1])


def _fits(lines: list[str], old: list[str], start: int, at_end: bool) -> tuple[list[int], str]:
    """Where these lines are, and how well: the strictest way that finds something."""
    last = len(lines) - len(old)
    places = [last] if at_end and last >= start else range(start, last + 1)
    ways = (
        ("exact", lambda i: lines[i : i + len(old)] == old),
        ("end", lambda i: all(a.rstrip() == b.rstrip() for a, b in zip(lines[i : i + len(old)], old))),
        ("shift", lambda i: _shift(old, lines[i : i + len(old)]) is not None),
    )
    for name, same in ways:
        if found := [i for i in places if same(i)]:
            return found, name
    return [], ""


def apply(text: str, step: Step) -> str:
    """The text after all hunks of one file. They come in the order of the file."""
    ends = text.endswith("\n")
    lines = text[:-1].split("\n") if ends else text.split("\n") if text else []
    out, cursor = [], 0
    for number, hunk in enumerate(step.hunks, 1):
        what = f"Hunk {number} of {step.path}"
        start = cursor
        for name in hunk.above:
            named = [i for i in range(start, len(lines)) if lines[i].strip() == name.strip()] or [
                i for i in range(start, len(lines)) if name.strip() in lines[i]
            ]
            if not named:
                raise PatchError(f"{what}: there is no line “{name}” below the hunk before it.")
            start = named[0] + (
                0
                if hunk.lines and hunk.lines[0][0] != "+" and hunk.lines[0][1].strip() == lines[named[0]].strip()
                else 1
            )
        old = [line for sign, line in hunk.lines if sign != "+"]
        if not old:
            at, way = (start if hunk.above and not hunk.at_end else len(lines)), "exact"
        else:
            found, way = _fits(lines, old, start, hunk.at_end)
            if not found:
                again = (
                    " It is above the hunk before it. Give the hunks in the order of the file."
                    if _fits(lines, old, 0, False)[0]
                    else _near(lines, old)
                )
                raise PatchError(f"{what} does not fit: these lines are not there one after the other." + again)
            if len(found) > 1 and not hunk.above:
                raise PatchError(
                    f"{what} fits in {len(found)} places, at lines {', '.join(str(i + 1) for i in found[:8])}. Give more lines around it, or name a line above it after @@."
                )
            at = found[0]
        off, on = _shift(old, lines[at : at + len(old)]) if way == "shift" else ("", "")
        out += lines[cursor:at]
        for sign, line in hunk.lines:
            if sign == "+":
                out.append(on + line.removeprefix(off) if line.strip() else line)
            else:
                if sign == " ":
                    out.append(lines[at])  # As it is in the file, also where the patch wrote it a little differently.
                at += 1
        cursor = at
    out += lines[cursor:]
    return "\n".join(out) + ("\n" if out and (ends or not text) else "")
