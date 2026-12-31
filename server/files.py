"""Tools that work in the mounts of a workspace: list, read, search, write, edit and run a command.

What keeps this safe, and what does not:
- A path is `name of the folder/below it`. It is resolved on the server for each call, links and all, and must end inside
  a mount, or a folder that the user opened to this chat. What a chat may not do there yet, it asks for. Files that usually hold secrets ask first, and so does everything that changes something.
- A change is shown as a difference before it happens, and is refused when the file is another one by then.
- A command is not kept in the folder. It can do whatever the user's account can. So it is always asked about, word for word.
"""

from __future__ import annotations

import asyncio
import base64
import difflib
import fnmatch
import functools
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import psutil
import regex

from . import patch, seen, store, undo, workspaces
from .asking import Ask, Call, Control
from .attachments import decode
from .db import Database
from .images import TYPES, contains
from .judge import LONGEST, risky
from .library import SECONDS as SEARCH_SECONDS
from .tools import Tool, ToolError, ToolResult, read_on

ID = "files"
FILE_LIMIT = 5_000_000  # Bytes of a text file.
LISTED, FOUND, LINES = 300, 60, 800
LINE = 400
SKIPPED = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".next",
    ".cache",
    "target",
    ".pytest_cache",
    ".mypy_cache",
}
# Read only with a yes. What is in them must not end in a chat by the way.
SECRET = re.compile(
    r"(?i)^(\.env(\..+)?|.*\.(pem|key|pfx|p12|kdbx|keystore)|id_(rsa|dsa|ecdsa|ed25519)|\.netrc|\.npmrc|\.pypirc|credentials(\.json)?|\.git-credentials)$"
)
SECRET_FOLDERS = {".ssh", ".aws", ".gnupg", ".azure", ".kube"}
# Other programs run what is written here, so it is asked about even when writing is allowed.
LIVE = {".git", ".vscode", ".idea", ".claude", ".husky", ".github"}
RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)(\..*)?$")
RUN_SECONDS, RUN_MOST = 120, 1800
# What a chat must be allowed for each tool. An edit finds out what is in a file, so it needs both.
NEEDS = {"list": "r", "read": "r", "search": "r", "write": "w", "edit": "rw", "patch": "rw", "run": "x"}
RUNS_ON = " It runs on in the background until it ends or is stopped."
CHANGES = ("write", "edit", "patch")
FLAGS = {"r": "read", "w": "write", "x": "execute"}
KEPT = 200_000  # Characters of what a command writes.


@dataclass(frozen=True)
class Place:
    mount: dict[str, Any]
    path: Path  # Where it really is.
    shown: str  # As the model writes it.

    @property
    def below(self) -> tuple[str, ...]:
        return self.path.relative_to(self.mount["path"]).parts


def resolve(mounts: list[dict[str, Any]], given: Any) -> Place:
    """Blocking. Refuses whatever does not end inside a mount."""
    text = given.strip().strip('"').replace("\\", "/") if isinstance(given, str) else ""
    names = ", ".join(m["name"] for m in mounts)
    if "\0" in text or text.startswith("//"):
        raise ToolError("This is not a path.")
    mount = rest = None
    if (
        os.path.isabs(text)
        and len(text) > 1
        and not text.startswith("/")
        or (os.path.isabs(text) and sys.platform != "win32")
    ):
        real = os.path.normpath(text)
        # The innermost, should one mount be in another.
        for m in sorted(mounts, key=lambda m: -len(m["path"])):
            if contains(m["path"], real):
                mount, rest = m, os.path.relpath(real, m["path"]).replace("\\", "/")
                break
        if not mount:
            raise ToolError(f"{given} is not in a folder that can be used. There are: {names}")
    else:
        parts = [p for p in text.split("/") if p not in ("", ".")]
        mount = next((m for m in mounts if parts and m["name"].lower() == parts[0].lower()), None)
        rest = "/".join(parts[1:] if mount else parts)
        mount = mount or mounts[0]
    steps = [p for p in rest.split("/") if p not in ("", ".")]
    if ".." in steps:
        raise ToolError("Write the path without '..'.")
    # A colon would name a hidden stream of a file, and a dot or space at the end is dropped by Windows.
    if sys.platform == "win32" and any(re.search(r'[:*?"<>|\x00-\x1f]|[. ]$', p) or RESERVED.match(p) for p in steps):
        raise ToolError("This name is not possible on Windows.")
    path = Path(os.path.realpath(os.path.join(mount["path"], *steps)))
    if not contains(mount["path"], str(path)):
        raise ToolError(f"{given} leads out of the mount {mount['name']}, so it cannot be used.")
    inside = path.relative_to(mount["path"]).as_posix()
    return Place(mount, path, mount["name"] if inside == "." else f"{mount['name']}/{inside}")


def _other_folder(mounts: list[dict[str, Any]], tool: str, given: Any) -> str:
    """The folder to ask for when a full path is in no mount: the one it names, or the one its file is in."""
    text = os.path.normpath(given.strip().strip('"')) if isinstance(given, str) and "\0" not in given else ""
    # Only looking at a network path can already send credentials to another machine.
    if not os.path.isabs(text) or text.startswith(("\\\\", "//")) or any(contains(m["path"], text) for m in mounts):
        return ""
    real = os.path.realpath(text)
    if real.startswith(("\\\\", "//")) or any(contains(m["path"], real) for m in mounts):
        return ""
    folder = real if os.path.isdir(real) else os.path.dirname(real)
    while tool in ("write", "patch") and not os.path.isdir(folder) and folder != os.path.dirname(folder):
        folder = os.path.dirname(folder)
    if not os.path.isdir(folder):
        raise ToolError(f"There is no folder {Path(folder).as_posix()}.")
    return folder


def _secret(place: Place) -> bool:
    return _hides(place.below)


def _hides(parts: tuple[str, ...]) -> bool:
    return bool(parts) and (bool(SECRET.match(parts[-1])) or bool(SECRET_FOLDERS & {p.lower() for p in parts}))


def _live(place: Place) -> bool:
    return bool(LIVE & {p.lower() for p in place.below})


def _bytes(place: Place) -> bytes:
    if place.path.is_dir():
        raise ToolError(f"{place.shown} is a folder. List it instead.")
    if not place.path.is_file():
        raise ToolError(f"There is no file {place.shown}.")
    if place.path.stat().st_size > FILE_LIMIT:
        raise ToolError(
            f"{place.shown} has {place.path.stat().st_size:,} bytes, which is too large. The limit is {FILE_LIMIT:,}."
        )
    return place.path.read_bytes()


def _encoded(old: bytes | None, text: str) -> bytes:
    """Written the way the file was: its encoding and its line ends."""
    text = text.replace("\r\n", "\n")
    if old is None:
        return text.encode()
    if b"\r\n" in old or b"\r\0\n\0" in old:
        text = text.replace("\n", "\r\n")
    if old.startswith((b"\xff\xfe", b"\xfe\xff")):
        order = "le" if old.startswith(b"\xff\xfe") else "be"
        return old[:2] + text.encode(f"utf-16-{order}")
    if old.startswith(b"\xef\xbb\xbf"):
        return old[:3] + text.encode()
    try:
        old.decode()
    except UnicodeDecodeError:
        try:
            return text.encode("cp1252")
        except UnicodeEncodeError:
            pass
    return text.encode()


def _number(args: dict[str, Any], key: str, default: int, low: int, high: int) -> int:
    value = args.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolError(f"{key} must be a whole number.")
    return min(high, max(low, int(value)))


def _is_folder(e: os.DirEntry) -> bool:
    """A real one. A junction of Windows is a link as well, and is not followed."""
    return e.is_dir(follow_symlinks=False) and not getattr(
        e.stat(follow_symlinks=False), "st_file_attributes", 0
    ) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)


def _walk(place: Place, deep: int, everything: bool = False) -> Iterator[tuple[os.DirEntry, str]]:
    """Files and folders below, without following links. `deep` is how many levels."""
    try:
        entries = sorted(os.scandir(place.path), key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))
    except OSError:
        return
    yield from _below(entries, "", deep, everything)


def _below(entries: list[os.DirEntry], prefix: str, deep: int, everything: bool) -> Iterator[tuple[os.DirEntry, str]]:
    for e in entries:
        yield e, prefix + e.name
        try:
            if deep > 1 and _is_folder(e) and (everything or e.name not in SKIPPED):
                yield from _below(
                    sorted(os.scandir(e.path), key=lambda x: (not x.is_dir(follow_symlinks=False), x.name.lower())),
                    f"{prefix}{e.name}/",
                    deep - 1,
                    everything,
                )
        except OSError:
            continue  # Not allowed to look there.


# --- what the tools do ----------------------------------------------------


def list_files(mounts: list[dict[str, Any]], args: dict[str, Any]) -> str:
    if not args.get("path") and len(mounts) > 1:
        return "Folders this chat can name:\n" + "\n".join(
            f"{m['name']}/  {Path(m['path']).as_posix()}" for m in mounts
        )
    place = resolve(mounts, args.get("path") or mounts[0]["name"])
    if not place.path.is_dir():
        raise ToolError(f"There is no folder {place.shown}.")
    pattern, deep = str(args.get("name") or "").strip().lower(), _number(args, "levels", 0, 1, 20)
    deep = deep or (20 if pattern else 1)
    lines: list[str] = []
    for e, name in _walk(place, deep):
        folder = e.is_dir(follow_symlinks=False)
        if pattern and not (fnmatch.fnmatch(e.name.lower(), pattern) or fnmatch.fnmatch(name.lower(), pattern)):
            continue
        if len(lines) == LISTED:
            lines.append(f"[More than {LISTED}. Look in one of the folders, or give a name.]")
            break
        if folder:
            lines.append(f"{name}/" + (" (not looked into)" if deep > 1 and e.name in SKIPPED else ""))
        else:
            try:
                lines.append(f"{name}  {e.stat(follow_symlinks=False).st_size:,} bytes")
            except OSError:
                lines.append(name)
    return f"{place.shown}/\n" + ("\n".join(lines) or ("Nothing has this name." if pattern else "(empty)"))


def read_file(mounts: list[dict[str, Any]], args: dict[str, Any], page: int) -> ToolResult:
    place = resolve(mounts, args.get("path"))
    if place.path.suffix.lower() in TYPES and place.path.is_file():
        raise ToolError(f"{place.shown} is an image. Its full path for the tools for images is {place.path.as_posix()}")
    data = _bytes(place)
    if (text := decode(data)) is None:
        raise ToolError(f"{place.shown} is not a text file.")
    lines = text.split("\n")
    first, count = _number(args, "from_line", 1, 1, 10**9), _number(args, "lines", LINES, 1, LINES)
    if first > len(lines):
        raise ToolError(f"{place.shown} has only {len(lines):,} lines.")
    out, size, at = [], 0, first
    for line in lines[first - 1 : first - 1 + count]:
        shown = f"{at}\t{line if len(line) <= 4000 else line[:4000] + ' [line cut]'}"
        if out and size + len(shown) > page - 300:
            break
        out.append(shown)
        size += len(shown) + 1
        at += 1
    where = f"{place.shown}, lines {first:,} to {at - 1:,} of {len(lines):,}. The number and the tab before each line are not part of it."
    seen.remember(m := seen.mark(data), text)
    return ToolResult(
        where + ("" if at > len(lines) else f" For more, use from_line {at}.") + "\n\n" + "\n".join(out),
        data={"seen": [seen.read(place.path, m, first, at - 1, len(lines))]},
    )


def search_files(mounts: list[dict[str, Any]], args: dict[str, Any], page: int) -> ToolResult:
    words = args.get("text")
    if not isinstance(words, str) or not words or len(words) > 500:
        raise ToolError("text must be what to look for, at most 500 characters.")
    places = [resolve(mounts, args["path"])] if args.get("path") else [resolve(mounts, m["name"]) for m in mounts]
    try:
        pattern = regex.compile(words if args.get("pattern") is True else regex.escape(words), regex.IGNORECASE)
    except regex.error as error:
        raise ToolError(f"This pattern cannot be used: {error}") from None
    names, until = str(args.get("name") or "*").lower(), time.monotonic() + SEARCH_SECONDS * 2
    out, size, hits, stopped, looked = [], 0, 0, "", []
    for place in places:
        if place.path.is_file():
            found: Iterator[tuple[str, str, Path]] = iter([(place.path.name, place.shown, place.path)])
        elif place.path.is_dir():
            found = (
                (e.name, f"{place.shown}/{name}", Path(e.path))
                for e, name in _walk(place, 40)
                if e.is_file(follow_symlinks=False)
            )
        else:
            raise ToolError(f"There is nothing at {place.shown}.")
        for name, shown, path in found:
            if time.monotonic() > until:
                stopped = "Stopped, because it took too long. Look in a smaller folder."
                break
            if not fnmatch.fnmatch(name.lower(), names) or (path != place.path and _hides(tuple(shown.split("/")))):
                continue
            try:
                if path.stat().st_size > FILE_LIMIT or (text := decode(data := path.read_bytes())) is None:
                    continue
                lines, first = [], None
                for number, line in enumerate(text.split("\n"), 1):
                    if m := pattern.search(line, timeout=1):
                        first, start = first or number, max(0, m.start() - 120)
                        lines.append(f"{number}: {'…' if start else ''}{line[start : start + LINE].strip()}")
                        if len(lines) == 20:
                            break
            except (OSError, TimeoutError):
                continue
            if lines:
                looked.append(seen.found(os.path.realpath(path), seen.mark(data)))
                hits += len(lines)
                out.append(
                    "\n".join([f"File: {shown}", *lines, read_on(ID, "read", path=shown, from_line=max(1, first - 5))])
                )
                size += len(out[-1])
                if hits >= FOUND or size > page - 500:
                    stopped = "There may be more. Look in one folder, or for more exact words."
                    break
        if stopped:
            break
    return ToolResult(
        "\n\n".join([*out, stopped] if stopped else out) or "Found nowhere.", data={"seen": looked} if looked else None
    )


@dataclass(frozen=True)
class Change:
    """What becomes of one file. Nothing has happened yet."""

    place: Place
    old: bytes | None  # None: there is no such file.
    before: str
    after: str | None  # None: it goes.
    came_from: Place | None = None  # It is moved as well.

    @property
    def places(self) -> list[Place]:
        return [self.place, *([self.came_from] if self.came_from else [])]


def planned(mounts: list[dict[str, Any]], tool: str, args: dict[str, Any], context: list[Any]) -> list[Change]:
    """What a write, an edit or a patch comes to. All of it is checked here, so that it happens whole or not at all."""
    known = seen.known(context)
    if tool != "patch":
        place = resolve(mounts, args.get("path"))
        old, before = _there(place, new=tool == "write")
        if tool == "write":
            if not isinstance(after := args.get("text"), str):
                raise ToolError("text must be the whole new text of the file.")
            _must_know(place, old, before, known, whole=True)
        else:
            find, replace = args.get("find"), args.get("replace")
            if not isinstance(find, str) or not find or not isinstance(replace, str):
                raise ToolError("find and replace must be texts, and find cannot be empty.")
            _must_know(place, old, before, known)
            find, count = find.replace("\r\n", "\n"), before.count(find.replace("\r\n", "\n"))
            if not count:
                raise ToolError(
                    f"This text is not in {place.shown}. It must be exactly as in the file, spaces too, without the line numbers."
                )
            if count > 1 and args.get("all") is not True:
                raise ToolError(
                    f"This text is in {place.shown} {count} times. Give more of what is around it, or set all to true."
                )
            after = before.replace(find, replace)
        return [_change(place, old, before, after)]
    try:
        steps, out, taken = patch.parse(args.get("patch")), [], set()
        for step in steps:
            place = resolve(mounts, step.path)
            old, before = _there(place, new=step.kind == "add")
            target = resolve(mounts, step.to) if step.to else place
            for p in {place.path, target.path}:
                if p in taken:
                    raise ToolError(f"{step.path} is in this patch more than once. Put all its hunks in one part.")
                taken.add(p)
            if step.kind == "add" and old is not None:
                raise ToolError(f"There is a file {place.shown} already. Change it with *** Update File:.")
            if target is not place and (target.path.exists() or not target.below):
                raise ToolError(f"There is something at {target.shown} already.")
            if step.kind != "add":
                _must_know(place, old, before, known)
            if step.kind == "delete":
                out.append(Change(place, old, before, None))
            elif target is not place:
                out.append(Change(target, old, before, patch.apply(before, step), place))
            else:
                out.append(_change(place, old, before, step.text if step.kind == "add" else patch.apply(before, step)))
    except patch.PatchError as error:
        raise ToolError(f"{error}\nNothing was changed.") from None
    if len({c.place.mount["id"] for c in out} | {c.came_from.mount["id"] for c in out if c.came_from}) > 1:
        raise ToolError("All files of one patch must be in the same mount. Make one patch for each.")
    return out


def _there(place: Place, new: bool) -> tuple[bytes | None, str]:
    if not place.below or place.path.is_dir():
        raise ToolError(f"{place.shown} is a folder.")
    if not place.path.exists():
        if not new:
            raise ToolError(f"There is no file {place.shown}.")
        return None, ""
    old = _bytes(place)
    if (before := decode(old)) is None:
        raise ToolError(f"{place.shown} is not a text file.")
    return old, before


def _change(place: Place, old: bytes | None, before: str, after: str) -> Change:
    after = after.replace("\r\n", "\n")
    if len(after) > FILE_LIMIT:
        raise ToolError("The new text is too long.")
    if old is not None and after == before:
        raise ToolError(f"Nothing would change in {place.shown}.")
    return Change(place, old, before, after)


def _must_know(place: Place, old: bytes | None, before: str, known: dict[str, seen.Known], whole: bool = False) -> None:
    """The model may only change what it has seen as it is now."""
    if old is None:
        return
    has, now = known.get(seen.name(place.path)), seen.mark(old)
    if not has:
        raise ToolError(
            f"You have not read {place.shown}, or can no longer see what you read. Read it first, then change it."
        )
    if has.mark != now[:16]:
        was = seen.text_of(has.mark)
        diff = difference(was, before, place.shown) if was is not None else ""
        if not diff or len(diff) > 6000:
            raise ToolError(
                f"{place.shown} is not as you last saw it: something else changed it. Read it again before you change it."
            )
        seen.remember(now, before)
        raise ToolError(
            f"{place.shown} is not as you last saw it: something else changed it. Nothing was written. This is what changed:\n\n{diff}\n\nMake your change again so that it keeps this.",
            data={"seen": [seen.became(place.path, has.mark, now)]},
        )
    if whole and not has.whole:
        raise ToolError(
            f"You have only seen a part of {place.shown}, and write replaces all of it. Change that part with patch or edit, or read the rest first."
        )


def difference(before: str, after: str, name: str) -> str:
    if len(before) + len(after) > 2_000_000:
        return f"[Too long to compare. It had {len(before):,} characters and would have {len(after):,}.]"
    lines = list(
        difflib.unified_diff(before.split("\n") if before else [], after.split("\n"), name, name, lineterm="", n=3)
    )[2:]
    return "\n".join(lines[:2000]) + (f"\n[{len(lines) - 2000:,} more lines]" if len(lines) > 2000 else "")


def differences(changes: list[Change]) -> str:
    """For the user. With several files, each has a line with its name."""
    out = []
    for c in changes:
        if len(changes) > 1 or c.came_from or c.after is None:
            out.append(
                f"=== {c.place.shown}"
                + (
                    f" (was {c.came_from.shown})"
                    if c.came_from
                    else " (deleted)"
                    if c.after is None
                    else " (new)"
                    if c.old is None
                    else ""
                )
            )
        if c.after is None:
            out += [f"-{line}" for line in c.before.removesuffix("\n").split("\n")[:2000]]
        elif c.after != c.before:
            out.append(difference(c.before, c.after, c.place.shown))
    return "\n".join(out)


def names(changes: list[Change]) -> str:
    return changes[0].place.shown if len(changes) == 1 else f"{len(changes)} files"


def _marks(changes: list[Change]) -> dict[str, str]:
    return {str((c.came_from or c.place).path): seen.mark(c.old) for c in changes}


_written: dict[Path, str] = {}  # What the model left in each file, as a hash.


def write_changes(changes: list[Change], asked: dict[str, str] | None, tool: str) -> ToolResult:
    """Blocking, and under `undo.writing`. `asked` is what the files were when the user was asked."""
    new = [None if c.after is None else _encoded(c.old, c.after) for c in changes]
    for c in changes:
        path, now = (c.came_from or c.place).path, seen.mark(c.old)
        # Several edits of one file can be asked about together. Those before this one are no surprise.
        if (
            asked is not None
            and asked.get(str(path)) != now
            and not (tool != "write" and str(path) in asked and _written.get(path) == now)
        ):
            raise ToolError(
                f"{c.place.shown} was changed by something else while the user looked at this. Read it again."
            )
    first: dict[str, bytes | None] = {}
    after: dict[str, bytes | None] = {}
    for c, data in zip(changes, new):
        if c.came_from:
            first[str(c.came_from.path)], after[str(c.came_from.path)] = c.old, None
            first[str(c.place.path)] = None
        else:
            first[str(c.place.path)] = c.old
        after[str(c.place.path)] = data
    try:
        undo.write_all(first, after)
    except OSError as error:
        raise ToolError(
            f"{names(changes)} could not be written: {error.strerror or error}. Nothing was changed."
        ) from None
    told, knows = [], []
    for c, data in zip(changes, new):
        now = seen.mark(data)
        _written[c.place.path] = now
        if c.after is None:
            told.append(f"Deleted {c.place.shown}.")
            continue
        seen.remember(now, c.after)
        knows.append(
            seen.wrote(c.place.path, now)
            if tool == "write" or c.old is None
            else seen.became(c.place.path, seen.mark(c.old), now)
        )
        if c.came_from:  # Known under its old name until now.
            knows.append(seen.found(c.place.path, now))
        lines = difference(c.before, c.after, c.place.shown).split("\n")
        added, gone = (sum(line.startswith(s) for line in lines) for s in "+-")
        told.append(
            f"{f'Moved {c.came_from.shown} to' if c.came_from else 'Changed' if c.old is not None else 'Created'} {c.place.shown}: lines added: {added}, removed: {gone}."
        )
    return ToolResult("\n".join(told), data={"diff": differences(changes), "path": names(changes), "seen": knows})


def write_file(
    mounts: list[dict[str, Any]], tool: str, args: dict[str, Any], asked: dict[str, str] | None, context: list[Any] = ()
) -> ToolResult:
    """Without keeping anything to go back with."""
    with undo.writing:
        return write_changes(planned(mounts, tool, args, list(context)), asked, tool)


# --- commands -------------------------------------------------------------


@functools.cache
def shell() -> tuple[str, str]:
    """The program that runs a command, and its name for the model."""
    if sys.platform == "win32":
        found = shutil.which("pwsh")
        return (found, "PowerShell 7") if found else (shutil.which("powershell") or "powershell", "Windows PowerShell")
    return (shutil.which("bash") or "/bin/sh", "bash" if shutil.which("bash") else "sh")


def _command(text: str) -> list[str]:
    program, _ = shell()
    if sys.platform != "win32":
        return [program, "-c", text]
    script = f"$ProgressPreference='SilentlyContinue';[Console]::OutputEncoding=[Text.Encoding]::UTF8;$OutputEncoding=[Text.Encoding]::UTF8\n{text}\nif ($null -ne $LASTEXITCODE) {{ exit $LASTEXITCODE }} elseif (-not $?) {{ exit 1 }}"
    return [
        program,
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-OutputFormat",
        "Text",
        "-EncodedCommand",
        base64.b64encode(script.encode("utf-16-le")).decode(),
    ]


def _stop(pid: int) -> None:
    """The command and all it started."""
    try:
        top = psutil.Process(pid)
        family = [*top.children(recursive=True), top]
    except psutil.Error:
        return
    for process in family:
        try:
            process.kill()
        except psutil.Error:
            pass


class Running:
    """A command at work, and what it wrote so far."""

    def __init__(self, process: asyncio.subprocess.Process):
        self.process, self.started = process, time.monotonic()
        self.start, self.end, self.size = bytearray(), bytearray(), 0
        self.late = self.left = False
        self.reader = asyncio.create_task(self._read())

    @property
    def code(self) -> int | None:
        return self.process.returncode

    async def _read(self) -> None:
        # Something it leaves running can hold the output open, so the end of the output is not waited for.
        while piece := await self.process.stdout.read(65_536):
            self.size += len(piece)
            room = max(0, KEPT // 2 - len(self.start))
            self.start.extend(piece[:room])
            self.end.extend(piece[room:])
            del self.end[: -KEPT // 2]

    async def wait(self, seconds: int | None) -> None:
        """Until it ends or its time is up. When this is cancelled, the command is stopped."""
        try:
            async with asyncio.timeout(seconds):
                while self.code is None:
                    await asyncio.sleep(0.05)
            self.left = not (await asyncio.wait({self.reader}, timeout=1))[0]
        except TimeoutError:
            self.late = True
        finally:
            await self.stop()

    async def stop(self) -> None:
        if self.code is None:
            await asyncio.to_thread(_stop, self.process.pid)
            await asyncio.wait({self.reader}, timeout=2)
        self.reader.cancel()

    def output(self) -> str:
        out = bytes(self.start).decode("utf-8", "replace")
        if self.size > KEPT:
            out += f"\n[{self.size - KEPT:,} bytes left out]\n"
        out += bytes(self.end).decode("utf-8", "replace")
        return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", out).replace("\r\n", "\n").strip()


async def start_command(place: Place, text: str) -> Running:
    if not place.path.is_dir():
        raise ToolError(f"There is no folder {place.shown}.")
    more = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {"start_new_session": True}
    try:
        process = await asyncio.create_subprocess_exec(
            *_command(text),
            cwd=place.path,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            **more,
        )
    except OSError as error:
        raise ToolError(f"The command could not be started: {error}") from None
    return Running(process)


async def run_command(place: Place, text: str, seconds: int) -> ToolResult:
    running = await start_command(place, text)
    await running.wait(seconds)
    how = (
        f"Stopped after {seconds} seconds, because it was not done."
        if running.late
        else f"Exit code {running.code}, after {time.monotonic() - running.started:.1f} s."
    )
    how += " Something that it started is still running." if running.left else ""
    return ToolResult(f"{how}\n\n{running.output() or '(no output)'}", error=running.late or running.code != 0)


# --- the source -----------------------------------------------------------

PATCH = """Change one or several files, all of them or none. Read them first. Format:
*** Begin Patch
*** Update File: Project/src/main.py
@@ def hello():
 a line that stays, with a space before it
-a line that goes
+a line that comes
*** Add File: Project/new.txt
+every line of it
*** Delete File: Project/old.txt
*** End Patch
Give two or three lines that stay around each change, exactly as in the file, without line numbers. @@ and a line above the change are only needed when the same lines are there several times. To rename: *** Move to: Project/new_name.py right below *** Update File."""


def _why_ask(command: str) -> str | None:
    """The Execute flag of a mount is the user's yes to commands, but not to these."""
    return "It is very long." if len(command) > LONGEST else risky(command)


def _first_path(args: dict[str, Any]) -> str:
    try:
        return patch.parse(args.get("patch"))[0].path
    except patch.PatchError as error:
        raise ToolError(f"{error}\nNothing was changed.") from None


class Files:
    id, title = ID, "Files in mounts"
    patient = True  # It keeps its own time.

    def __init__(self, db: Database):
        self.db = db
        self.changing = asyncio.Lock()
        self.commands: Any = None  # A BackgroundCommands, see app.py.

    def tools(self) -> list[Tool]:
        path = {
            "type": "string",
            "description": "Such as Project/src/main.py. It starts with the name of a mount, or is a full path. The user is asked about folders that are not open to this chat.",
        }
        where = {"type": "string", "description": "Only in this folder or file. Default: everywhere."}
        return [
            Tool(
                ID,
                "list",
                "List a folder in a mount, or find files by name.",
                {
                    "type": "object",
                    "properties": {
                        "path": path,
                        "levels": {"type": "integer", "description": "How many levels deep. Default 1."},
                        "name": {"type": "string", "description": "Only names like this, in all levels, such as *.py"},
                    },
                },
                free=True,
            ),
            Tool(
                ID,
                "read",
                f"Read a text file, up to {LINES} lines at a time, with line numbers.",
                {
                    "type": "object",
                    "required": ["path"],
                    "properties": {"path": path, "from_line": {"type": "integer"}, "lines": {"type": "integer"}},
                },
                free=True,
            ),
            Tool(
                ID,
                "search",
                "Find text in the files of the mounts. Gives file, line number and line.",
                {
                    "type": "object",
                    "required": ["text"],
                    "properties": {
                        "text": {"type": "string"},
                        "path": where,
                        "name": {"type": "string", "description": "Only in files with names like this, such as *.ts"},
                        "pattern": {"type": "boolean", "description": "text is a regular expression"},
                    },
                },
                free=True,
            ),
            Tool(
                ID,
                "write",
                "Make a text file, or replace all of one. To change a part, use edit or patch. Read a file before you replace it.",
                {
                    "type": "object",
                    "required": ["path", "text"],
                    "properties": {"path": path, "text": {"type": "string", "description": "The whole text"}},
                },
                free=True,
            ),
            Tool(
                ID,
                "edit",
                "Replace a text in a file. Read the file first.",
                {
                    "type": "object",
                    "required": ["path", "find", "replace"],
                    "properties": {
                        "path": path,
                        "find": {"type": "string", "description": "Exactly as in the file, and only there once"},
                        "replace": {"type": "string"},
                        "all": {"type": "boolean", "description": "Replace it everywhere in the file"},
                    },
                },
                free=True,
            ),
            Tool(
                ID,
                "patch",
                PATCH,
                {"type": "object", "required": ["patch"], "properties": {"patch": {"type": "string"}}},
                free=True,
            ),
            Tool(
                ID,
                "run",
                f"Run a command in {shell()[1]} on the user's computer. It gets no input. Use the other tools to read and change files.",
                {
                    "type": "object",
                    "required": ["command"],
                    "properties": {
                        "command": {"type": "string"},
                        "path": {"type": "string", "description": "The folder it runs in. Default: the first mount."},
                        "seconds": {
                            "type": "integer",
                            "description": f"When to stop it. Default {RUN_SECONDS}, at most {RUN_MOST}. In the background there is no limit unless you give one.",
                        },
                        "background": {
                            "type": "boolean",
                            "description": "It runs on while you do other things: for servers, watchers and long builds. You get its output when it ends, and can look at it or stop it before that with the tool commands.",
                        },
                    },
                },
                free=True,
            ),
            Tool(
                ID,
                "commands",
                "Commands that you started in the background: how they stand, the output of one so far, or stop it. You are told by yourself when one ends, so do not ask again and again.",
                {
                    "type": "object",
                    "properties": {
                        "id": {
                            "type": "string",
                            "description": "One of them, to read its output. Default: a list of all.",
                        },
                        "wait": {
                            "type": "integer",
                            "description": "Wait up to so many seconds for its end first, at most 120.",
                        },
                        "stop": {"type": "boolean", "description": "Stop this one."},
                    },
                },
                free=True,
            ),
        ]

    def notes(self) -> str:
        return ""

    async def in_chat(self, chat: dict[str, Any]) -> _InChat:
        return _InChat(self, await self.db.run(workspaces.mounts_of, chat), chat["mount_id"])

    async def _reach(self, call: Call) -> tuple[list[dict[str, Any]], dict[str, Any] | None, str]:
        """All folders this call can name, the one it still needs a yes for, and the flags that are missing there."""
        chat = await self.db.run(store.get_chat, call.chat_id)
        mounts = await self.db.run(workspaces.mounts_of, chat)
        return await asyncio.to_thread(self._look, mounts, call)

    @staticmethod
    def _look(mounts: list[dict[str, Any]], call: Call) -> tuple[list[dict[str, Any]], dict[str, Any] | None, str]:
        needs, path = NEEDS[call.tool], call.args.get("path") if call.tool != "patch" else _first_path(call.args)
        # The folder is looked up again: a link in its place would lead elsewhere.
        there = [
            m
            for m in mounts
            if os.path.normcase(os.path.realpath(m["path"])) == os.path.normcase(m["path"]) and os.path.isdir(m["path"])
        ]
        if path and (other := _other_folder(there, call.tool, path)):
            there.append(workspaces.own_folder(there, other))
        if not there:
            raise ToolError(
                "The mounts of this workspace are not there right now." if mounts else "This workspace has no mounts."
            )
        if path or call.tool in ("run", *CHANGES):
            asked = resolve(there, path or there[0]["name"]).mount
        elif len(there) == 1:
            asked = there[0]
        elif call.tool == "list" or any("r" in m["access"] for m in there):
            return there, None, ""  # Only names, or a search in what is open.
        else:
            raise ToolError("Say in which mount to look. There are: " + ", ".join(m["name"] for m in there))
        missing = "".join(f for f in needs if f not in asked["access"])
        return there, asked if missing else None, missing

    async def ask(self, call: Call) -> Ask | None:
        if call.tool == "commands":
            return None
        mounts, closed, missing = await self._reach(call)
        ask = await self._ask(mounts, call)
        if not closed:
            return ask
        place = await asyncio.to_thread(
            resolve,
            mounts,
            (call.args.get("path") if call.tool != "patch" else _first_path(call.args)) or closed["name"],
        )
        if call.tool not in ("write", "patch") and not place.path.exists():
            raise ToolError(f"There is nothing at {place.shown}.")  # Nobody is asked for nothing.
        may = " and ".join(FLAGS[f] for f in missing)
        child = (await self.db.run(store.get_chat, call.chat_id))["parent_id"]  # An agent only has what its chat has.
        text = f"This chat may not {may} in {closed['name']} yet." + (f" {ask.text}" if ask else "")
        control = Control(
            "access",
            "choice",
            "If you allow it",
            [
                {"value": "once", "label": "Only this time"},
                {
                    "value": "chat",
                    "label": f"Let this chat {may} in {closed['name']}",
                    "hint": Path(closed["path"]).as_posix(),
                },
            ],
            default="once",
        )
        ask = ask or Ask("", details=[place.path.as_posix()])
        return replace(
            ask,
            text=text,
            controls=[] if child else [control],
            keep={**ask.keep, "opens": closed["id"], "flags": missing},
            needed=True,
            always=False,
            auto=False,
        )

    async def _ask(self, mounts: list[dict[str, Any]], call: Call) -> Ask | None:
        if call.tool == "run":
            place, text, _ = self._run_args(mounts, call.args)
            why = _why_ask(text)
            return Ask(
                f"Run this command? {f'{why} ' if why else ''}It can do everything on this computer that you can, not only in this folder.{RUNS_ON if call.args.get('background') is True else ''}",
                kind="command",
                details=[place.path.as_posix()],
                code=text,
                keep={"cwd": str(place.path)},
                always=not why,
                needed=bool(why),
                auto=True,
            )
        if call.tool in CHANGES:
            changes = await asyncio.to_thread(planned, mounts, call.tool, call.args, call.context)
            careful, gone = (
                any(_live(p) or _secret(p) for c in changes for p in c.places),
                [c for c in changes if c.after is None],
            )
            verb = (
                "Delete"
                if len(gone) == len(changes)
                else "Create"
                if all(c.old is None for c in changes)
                else "Move"
                if all(c.came_from for c in changes)
                else "Change"
            )
            text = (
                f"{verb} {names(changes)}?"
                + (f" {len(gone)} of them would be deleted." if gone and len(changes) > len(gone) else "")
                + (" Other programs may run or trust what is in this file." if careful else "")
            )
            # A file that goes is asked about each time: there may be no way back.
            return Ask(
                text,
                kind="change",
                details=[c.place.path.as_posix() for c in changes],
                diff=await asyncio.to_thread(differences, changes),
                keep={"seen": _marks(changes)},
                always=not careful and not gone,
                needed=careful or bool(gone),
                auto=not careful and not gone,
            )
        if (
            call.tool in ("read", "search")
            and call.args.get("path")
            and _secret(place := await asyncio.to_thread(resolve, mounts, call.args["path"]))
        ):
            return Ask(
                "Files like this often hold passwords or keys. The model would see what is in it.",
                details=[place.path.as_posix()],
                always=False,
                keep={"secret": str(place.path)},
            )
        return None

    async def _allowed(self, call: Call) -> list[dict[str, Any]]:
        """The folders this call may use: those that are open, and what the user has just said yes to."""
        mounts, closed, missing = await self._reach(call)
        if closed:
            keep = call.ask["keep"] if call.ask else {}
            if keep.get("opens") != closed["id"] or not set(missing) <= set(keep.get("flags", "")):
                raise ToolError(f"This chat may not {' and '.join(FLAGS[f] for f in missing)} in {closed['name']}.")
            closed["access"] = "".join(f for f in "rwx" if f in closed["access"] + missing)
            if call.answers.get("access", [""])[0] == "chat":
                await self.db.run(workspaces.set_access, call.chat_id, {closed["id"]: closed["access"]})
        return (
            [m for m in mounts if set(NEEDS[call.tool]) <= set(m["access"])]
            if call.tool != "list" or call.args.get("path")
            else mounts
        )

    @staticmethod
    def _run_args(mounts: list[dict[str, Any]], args: dict[str, Any]) -> tuple[Place, str, int]:
        text = args.get("command")
        if not isinstance(text, str) or not text.strip() or len(text) > 20_000 or "\0" in text:
            raise ToolError("command must be a text of at most 20,000 characters.")
        place = resolve(mounts, args.get("path") or mounts[0]["name"])
        return place, text, _number(args, "seconds", RUN_SECONDS, 1, RUN_MOST)

    async def run(self, call: Call) -> ToolResult:
        args = call.args
        page = call.page or (await self.db.run(store.settings_for, call.chat_id))["tool_result_limit"]
        if call.tool == "commands":
            return await self.commands.look(call, page)
        mounts = await self._allowed(call)
        if call.tool == "run":
            place, text, seconds = self._run_args(mounts, args)
            if call.ask["keep"].get("cwd") != str(place.path) if call.ask else _why_ask(text):
                raise ToolError("The user was not asked about this command.")
            if args.get("background") is True:
                return await self.commands.start(call, place, text, seconds if args.get("seconds") else None)
            return await run_command(place, text, seconds)
        if call.tool in CHANGES:
            return await self._change(mounts, call)
        if call.tool == "list":
            return ToolResult(await asyncio.to_thread(list_files, mounts, args))
        if (
            args.get("path")
            and _secret(place := await asyncio.to_thread(resolve, mounts, args["path"]))
            and (not call.ask or call.ask["keep"].get("secret") != str(place.path))
        ):
            raise ToolError("The user was not asked about this file.")
        return await asyncio.to_thread(read_file if call.tool == "read" else search_files, mounts, args, page)

    async def _change(self, mounts: list[dict[str, Any]], call: Call) -> ToolResult:
        settings = await self.db.run(store.settings_for, call.chat_id)
        async with self.changing:
            changes = await asyncio.to_thread(planned, mounts, call.tool, call.args, call.context)
            if not call.ask and any(c.after is None or _live(p) or _secret(p) for c in changes for p in c.places):
                raise ToolError("The user was not asked about this file.")
            rows: list[int] = []
            if settings["undo_files"] and call.message_id:
                # Written down first, so that there is no change without a way back.
                done = [
                    undo.Done(
                        str(c.place.path),
                        c.place.shown,
                        c.old,
                        None if c.after is None else _encoded(c.old, c.after),
                        str(c.came_from.path) if c.came_from else "",
                    )
                    for c in changes
                ]
                kept = await asyncio.to_thread(undo.prepare, done, seen.mark)
                rows = await self.db.run(
                    undo.keep, call.chat_id, call.message_id, call.call_id, kept, settings["undo_mb"] * 1_000_000
                )
            try:
                return await asyncio.to_thread(self._write, changes, call)
            except BaseException:
                if rows:
                    await self.db.run(undo.forget, rows)
                raise

    @staticmethod
    def _write(changes: list[Change], call: Call) -> ToolResult:
        with undo.writing:
            return write_changes(changes, call.ask["keep"].get("seen") if call.ask else None, call.tool)


class _InChat:
    """As one chat sees it. Without mounts there are no tools, and it costs nothing.

    What the chat may do is not told here: a yes in the middle of a chat would change the start of it, and the model
    would have to read everything again. It is asked for when it is needed."""

    id, title = ID, Files.title

    def __init__(self, whole: Files, mounts: list[dict[str, Any]], home: str | None):
        self.whole, self.mounts, self.home = whole, mounts, home

    def tools(self) -> list[Tool]:
        return self.whole.tools() if self.mounts else []

    def notes(self) -> str:
        if not self.mounts:
            return ""
        shown = [m for m in self.mounts if not os.path.isabs(m["id"])]
        return (
            "Mounts: folders of the user's computer that belong to this workspace. Paths start with their names. Look at the files before you say what is in them. What you may do in each is up to the user. The app asks them about the rest by itself.\n"
            + "\n".join(
                f"- {m['name']}{' (this chat belongs to it)' if m['id'] == self.home else ''}: {Path(m['path']).as_posix()}"
                for m in shown
            )
        )
