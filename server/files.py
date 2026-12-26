"""Tools that work in the mounted folders of a workspace: list, read, search, write, edit and run a command.

What keeps this safe, and what does not:
- A path is `name of the folder/below it`. It is resolved on the server for each call, links and all, and must end inside
  a mounted folder. Files that usually hold secrets ask first, and so does everything that changes something.
- A change is shown as a difference before it happens, and is refused when the file is another one by then.
- A command is not kept in the folder. It can do whatever the user's account can. So it is always asked about, word for word.
"""

from __future__ import annotations

import asyncio
import base64
import difflib
import fnmatch
import functools
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil
import regex

from . import store, workspaces
from .asking import Ask, Call
from .attachments import decode
from .db import Database
from .images import TYPES, contains
from .library import SECONDS as SEARCH_SECONDS
from .tools import Tool, ToolError, ToolResult

ID = "files"
FILE_LIMIT = 5_000_000  # Bytes of a text file.
LISTED, FOUND, LINES = 300, 60, 800
LINE = 400
SKIPPED = {".git", "node_modules", ".venv", "venv", "__pycache__", ".next", ".cache", "target", ".pytest_cache", ".mypy_cache"}
# Read only with a yes. What is in them must not end in a chat by the way.
SECRET = re.compile(r"(?i)^(\.env(\..+)?|.*\.(pem|key|pfx|p12|kdbx|keystore)|id_(rsa|dsa|ecdsa|ed25519)|\.netrc|\.npmrc|\.pypirc|credentials(\.json)?|\.git-credentials)$")
SECRET_FOLDERS = {".ssh", ".aws", ".gnupg", ".azure", ".kube"}
# Other programs run what is written here, so it is asked about even when writing is allowed.
LIVE = {".git", ".vscode", ".idea", ".claude", ".husky", ".github"}
RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)(\..*)?$")
RUN_SECONDS, RUN_MOST = 120, 1800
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
    """Blocking. Refuses whatever does not end inside a mounted folder."""
    text = given.strip().strip('"').replace("\\", "/") if isinstance(given, str) else ""
    names = ", ".join(m["name"] for m in mounts)
    if "\0" in text or text.startswith("//"):
        raise ToolError("This is not a path.")
    mount = rest = None
    if os.path.isabs(text) and len(text) > 1 and not text.startswith("/") or (os.path.isabs(text) and sys.platform != "win32"):
        real = os.path.normpath(text)
        # The innermost, should one mounted folder be in another.
        for m in sorted(mounts, key=lambda m: -len(m["path"])):
            if contains(m["path"], real):
                mount, rest = m, os.path.relpath(real, m["path"]).replace("\\", "/")
                break
        if not mount:
            raise ToolError(f"{given} is not in a folder of this workspace. There are: {names}")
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
        raise ToolError(f"{given} leads out of the folder {mount['name']}, so it cannot be used.")
    inside = path.relative_to(mount["path"]).as_posix()
    return Place(mount, path, mount["name"] if inside == "." else f"{mount['name']}/{inside}")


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
        raise ToolError(f"{place.shown} has {place.path.stat().st_size:,} bytes, which is too large. The limit is {FILE_LIMIT:,}.")
    return place.path.read_bytes()


def _text(place: Place) -> str:
    text = decode(_bytes(place))
    if text is None:
        raise ToolError(f"{place.shown} is not a text file.")
    return text


def _mark(data: bytes | None) -> str:
    return hashlib.sha256(data).hexdigest() if data is not None else ""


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
    return e.is_dir(follow_symlinks=False) and not getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)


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
                yield from _below(sorted(os.scandir(e.path), key=lambda x: (not x.is_dir(follow_symlinks=False), x.name.lower())), f"{prefix}{e.name}/", deep - 1, everything)
        except OSError:
            continue  # Not allowed to look there.


# --- what the tools do ----------------------------------------------------

def list_files(mounts: list[dict[str, Any]], args: dict[str, Any]) -> str:
    if not args.get("path") and len(mounts) > 1:
        return "Folders of this workspace:\n" + "\n".join(f"{m['name']}/" for m in mounts)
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


def read_file(mounts: list[dict[str, Any]], args: dict[str, Any], page: int) -> str:
    place = resolve(mounts, args.get("path"))
    if place.path.suffix.lower() in TYPES and place.path.is_file():
        raise ToolError(f"{place.shown} is an image. Its full path for the tools for images is {place.path.as_posix()}")
    lines = _text(place).split("\n")
    first, count = _number(args, "from_line", 1, 1, 10**9), _number(args, "lines", LINES, 1, LINES)
    if first > len(lines):
        raise ToolError(f"{place.shown} has only {len(lines):,} lines.")
    out, size, at = [], 0, first
    for line in lines[first - 1:first - 1 + count]:
        shown = f"{at}\t{line if len(line) <= 4000 else line[:4000] + ' [line cut]'}"
        if out and size + len(shown) > page - 300:
            break
        out.append(shown)
        size += len(shown) + 1
        at += 1
    where = f"{place.shown}, lines {first:,} to {at - 1:,} of {len(lines):,}. The number and the tab before each line are not part of it."
    return where + ("" if at > len(lines) else f" For more, use from_line {at}.") + "\n\n" + "\n".join(out)


def search_files(mounts: list[dict[str, Any]], args: dict[str, Any], page: int) -> str:
    words = args.get("text")
    if not isinstance(words, str) or not words or len(words) > 500:
        raise ToolError("text must be what to look for, at most 500 characters.")
    places = [resolve(mounts, args["path"])] if args.get("path") else [resolve(mounts, m["name"]) for m in mounts]
    try:
        pattern = regex.compile(words if args.get("pattern") is True else regex.escape(words), regex.IGNORECASE)
    except regex.error as error:
        raise ToolError(f"This pattern cannot be used: {error}") from None
    names, until = str(args.get("name") or "*").lower(), time.monotonic() + SEARCH_SECONDS * 2
    out, size, hits, files, stopped = [], 0, 0, 0, ""
    for place in places:
        if place.path.is_file():
            found: Iterator[tuple[str, str, Path]] = iter([(place.path.name, place.shown, place.path)])
        elif place.path.is_dir():
            found = ((e.name, f"{place.shown}/{name}", Path(e.path)) for e, name in _walk(place, 40) if e.is_file(follow_symlinks=False))
        else:
            raise ToolError(f"There is nothing at {place.shown}.")
        for name, shown, path in found:
            if time.monotonic() > until:
                stopped = "Stopped, because it took too long. Look in a smaller folder."
                break
            if not fnmatch.fnmatch(name.lower(), names) or (path != place.path and _hides(tuple(shown.split("/")))):
                continue
            try:
                if path.stat().st_size > FILE_LIMIT or (text := decode(path.read_bytes())) is None:
                    continue
                lines = []
                for number, line in enumerate(text.split("\n"), 1):
                    if m := pattern.search(line, timeout=1):
                        start = max(0, m.start() - 120)
                        lines.append(f"{number}: {'…' if start else ''}{line[start:start + LINE].strip()}")
                        if len(lines) == 20:
                            break
            except (OSError, TimeoutError):
                continue
            if lines:
                files += 1
                hits += len(lines)
                out.append(f"{shown}\n" + "\n".join(lines))
                size += len(out[-1])
                if hits >= FOUND or size > page - 500:
                    stopped = "There may be more. Look in one folder, or for more exact words."
                    break
        if stopped:
            break
    return "\n\n".join([*out, stopped] if stopped else out) or "Found nowhere."


def planned(mounts: list[dict[str, Any]], tool: str, args: dict[str, Any]) -> tuple[Place, bytes | None, str, str]:
    """What a write or edit comes to: where, the file as it is, its text and the new text. Nothing is changed yet."""
    place = resolve(mounts, args.get("path"))
    if place.mount["access"] == "read":
        raise ToolError(f"The folder {place.mount['name']} can only be read. The user can allow writing in the settings of the workspace.")
    if not place.below or place.path.is_dir():
        raise ToolError(f"{place.shown} is a folder.")
    there = place.path.exists()
    old = _bytes(place) if there else None
    before = decode(old) if old is not None else ""
    if before is None:
        raise ToolError(f"{place.shown} is not a text file.")
    if tool == "write":
        text = args.get("text")
        if not isinstance(text, str):
            raise ToolError("text must be the whole new text of the file.")
        after = text
    else:
        if not there:
            raise ToolError(f"There is no file {place.shown}. Make it with write.")
        find, replace = args.get("find"), args.get("replace")
        if not isinstance(find, str) or not find or not isinstance(replace, str):
            raise ToolError("find and replace must be texts, and find cannot be empty.")
        find, count = find.replace("\r\n", "\n"), before.count(find.replace("\r\n", "\n"))
        if not count:
            raise ToolError(f"This text is not in {place.shown}. It must be exactly as in the file, spaces too, without the line numbers.")
        if count > 1 and args.get("all") is not True:
            raise ToolError(f"This text is in {place.shown} {count} times. Give more of what is around it, or set all to true.")
        after = before.replace(find, replace)
    after = after.replace("\r\n", "\n")
    if len(after) > FILE_LIMIT:
        raise ToolError("The new text is too long.")
    if there and after == before:
        raise ToolError("Nothing would change.")
    return place, old, before, after


def difference(before: str, after: str, name: str) -> str:
    if len(before) + len(after) > 2_000_000:
        return f"[Too long to compare. It had {len(before):,} characters and would have {len(after):,}.]"
    lines = list(difflib.unified_diff(before.split("\n") if before else [], after.split("\n"), name, name, lineterm="", n=3))[2:]
    return "\n".join(lines[:2000]) + (f"\n[{len(lines) - 2000:,} more lines]" if len(lines) > 2000 else "")


_written: dict[Path, str] = {}  # What the model left in each file, as a hash.


def write_file(mounts: list[dict[str, Any]], tool: str, args: dict[str, Any], seen: str | None) -> ToolResult:
    place, old, before, after = planned(mounts, tool, args)
    # Several edits of one file can be asked about together. Those before this one are no surprise.
    if seen is not None and seen != f"{place.path}\n{_mark(old)}" and not (tool == "edit" and seen.startswith(f"{place.path}\n") and _written.get(place.path) == _mark(old)):
        raise ToolError(f"{place.shown} was changed by something else while the user looked at this. Read it again.")
    place.path.parent.mkdir(parents=True, exist_ok=True)
    temporary = place.path.with_name(f".{place.path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(new := _encoded(old, after))
        if old is not None:
            shutil.copymode(place.path, temporary)
        os.replace(temporary, place.path)  # Whole or not at all.
        _written[place.path] = _mark(new)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        raise ToolError(f"{place.shown} could not be written: {error.strerror or error}") from None
    diff = difference(before, after, place.shown)
    added, gone = (sum(line.startswith(s) for line in diff.split("\n")) for s in "+-")
    return ToolResult(f"{'Changed' if old is not None else 'Created'} {place.shown}: lines added: {added}, removed: {gone}.", data={"diff": diff, "path": place.shown})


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
    return [program, "-NoLogo", "-NoProfile", "-NonInteractive", "-OutputFormat", "Text", "-EncodedCommand", base64.b64encode(script.encode("utf-16-le")).decode()]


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


async def run_command(place: Place, text: str, seconds: int) -> ToolResult:
    if not place.path.is_dir():
        raise ToolError(f"There is no folder {place.shown}.")
    started = time.monotonic()
    more = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {"start_new_session": True}
    try:
        process = await asyncio.create_subprocess_exec(*_command(text), cwd=place.path, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **more)
    except OSError as error:
        raise ToolError(f"The command could not be started: {error}") from None
    start, end, size, late = bytearray(), bytearray(), 0, False

    async def read() -> None:
        nonlocal size
        # Something it leaves running can hold the output open, so the end of the output is not waited for.
        while piece := await process.stdout.read(65_536):
            size += len(piece)
            room = KEPT // 2 - len(start)
            start.extend(piece[:max(0, room)])
            end.extend(piece[max(0, room):])
            del end[:-KEPT // 2]

    reader, left = asyncio.create_task(read()), False
    try:
        async with asyncio.timeout(seconds):
            while process.returncode is None:
                await asyncio.sleep(0.05)
        left = not (await asyncio.wait({reader}, timeout=1))[0]
    except TimeoutError:
        late = True
    finally:
        if process.returncode is None:
            await asyncio.to_thread(_stop, process.pid)
            await asyncio.wait({reader}, timeout=2)
        reader.cancel()
    out = bytes(start).decode("utf-8", "replace")
    if size > KEPT:
        out += f"\n[{size - KEPT:,} bytes left out]\n"
    out = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", out + bytes(end).decode("utf-8", "replace")).replace("\r\n", "\n").strip()
    how = f"Stopped after {seconds} seconds, because it was not done." if late else f"Exit code {process.returncode}, after {time.monotonic() - started:.1f} s."
    how += " Something that it started is still running." if left else ""
    return ToolResult(f"{how}\n\n{out or '(no output)'}", error=late or process.returncode != 0)


# --- the source -----------------------------------------------------------

class Files:
    id, title = ID, "Files of the workspace"
    patient = True  # It keeps its own time.

    def __init__(self, db: Database):
        self.db = db

    def tools(self) -> list[Tool]:
        path = {"type": "string", "description": "Such as Project/src/main.py. It starts with the name of a folder of the workspace."}
        where = {"type": "string", "description": "Only in this folder or file. Default: everywhere."}
        return [
            Tool(ID, "list", "List a folder of the workspace, or find files by name.", {"type": "object", "properties": {
                "path": path, "levels": {"type": "integer", "description": "How many levels deep. Default 1."}, "name": {"type": "string", "description": "Only names like this, in all levels, such as *.py"}}}, free=True),
            Tool(ID, "read", f"Read a text file, up to {LINES} lines at a time, with line numbers.", {"type": "object", "required": ["path"], "properties": {
                "path": path, "from_line": {"type": "integer"}, "lines": {"type": "integer"}}}, free=True),
            Tool(ID, "search", "Find text in the files of the workspace. Gives file, line number and line.", {"type": "object", "required": ["text"], "properties": {
                "text": {"type": "string"}, "path": where, "name": {"type": "string", "description": "Only in files with names like this, such as *.ts"}, "pattern": {"type": "boolean", "description": "text is a regular expression"}}}, free=True),
            Tool(ID, "write", "Make a text file, or replace all of one. To change a part, use edit. The user sees the difference first.", {"type": "object", "required": ["path", "text"], "properties": {
                "path": path, "text": {"type": "string", "description": "The whole text"}}}),
            Tool(ID, "edit", "Replace a text in a file. Read the file first. The user sees the difference first.", {"type": "object", "required": ["path", "find", "replace"], "properties": {
                "path": path, "find": {"type": "string", "description": "Exactly as in the file, and only there once"}, "replace": {"type": "string"}, "all": {"type": "boolean", "description": "Replace it everywhere in the file"}}}),
            Tool(ID, "run", f"Run a command in {shell()[1]} on the user's computer, who is always asked first. It gets no input. Use the other tools to read and change files.", {"type": "object", "required": ["command"], "properties": {
                "command": {"type": "string"}, "path": {"type": "string", "description": "The folder it runs in. Default: the first one."}, "seconds": {"type": "integer", "description": f"When to stop it. Default {RUN_SECONDS}, at most {RUN_MOST}."}}}),
        ]

    def notes(self) -> str:
        return ""

    async def in_chat(self, chat: dict[str, Any]) -> _InChat:
        return _InChat(self, await self.db.run(workspaces.mounts_of, chat))

    async def _mounts(self, call: Call, needs: str = "read") -> list[dict[str, Any]]:
        mounts = await self.db.run(lambda c: workspaces.mounts_of(c, store.get_chat(c, call.chat_id)))
        # The folder is looked up again: a link in its place would lead elsewhere.
        there = [m for m in mounts if os.path.normcase(os.path.realpath(m["path"])) == os.path.normcase(m["path"]) and os.path.isdir(m["path"])]
        if not there:
            raise ToolError("The folders of this workspace are not there right now." if mounts else "This workspace has no folders.")
        return there

    async def ask(self, call: Call) -> Ask | None:
        mounts = await self._mounts(call)
        if call.tool == "run":
            place, text, _ = self._run_args(mounts, call.args)
            return Ask("Run this command? It can do everything on this computer that you can, not only in this folder.", kind="command", details=[place.path.as_posix()], code=text, keep={"cwd": str(place.path)}, always=False)
        if call.tool in ("write", "edit"):
            place, old, before, after = await asyncio.to_thread(planned, mounts, call.tool, call.args)
            careful = _live(place) or _secret(place)
            text = f"{'Change' if old is not None else 'Create'} {place.shown}?" + (" Other programs may run or trust what is in this file." if careful else "")
            keep = {"seen": f"{place.path}\n{_mark(old)}"}
            return Ask(text, kind="change", details=[place.path.as_posix()], diff=await asyncio.to_thread(difference, before, after, place.shown), keep=keep, always=not careful, needed=careful)
        if call.tool in ("read", "search") and call.args.get("path") and _secret(place := resolve(mounts, call.args["path"])):
            return Ask("Files like this often hold passwords or keys. The model would see what is in it.", details=[place.path.as_posix()], always=False)
        return None

    @staticmethod
    def _run_args(mounts: list[dict[str, Any]], args: dict[str, Any]) -> tuple[Place, str, int]:
        text = args.get("command")
        if not isinstance(text, str) or not text.strip() or len(text) > 20_000 or "\0" in text:
            raise ToolError("command must be a text of at most 20,000 characters.")
        able = [m for m in mounts if m["access"] == "run"]
        if not able:
            raise ToolError("Commands are not allowed in the folders of this workspace. The user can allow them in the settings of the workspace.")
        place = resolve(mounts, args["path"]) if args.get("path") else resolve(able, able[0]["name"])
        if place.mount["access"] != "run":
            raise ToolError(f"Commands are not allowed in {place.mount['name']}.")
        return place, text, _number(args, "seconds", RUN_SECONDS, 1, RUN_MOST)

    async def run(self, call: Call) -> ToolResult:
        mounts, args = await self._mounts(call), call.args
        page = (await self.db.run(store.settings_for, call.chat_id))["tool_result_limit"]
        if call.tool == "run":
            place, text, seconds = self._run_args(mounts, args)
            if not call.ask or call.ask["keep"]["cwd"] != str(place.path):
                raise ToolError("The user was not asked about this command.")
            return await run_command(place, text, seconds)
        if call.tool in ("write", "edit"):
            if not call.ask and (_live(place := await asyncio.to_thread(resolve, mounts, args.get("path"))) or _secret(place)):
                raise ToolError("The user was not asked about this file.")
            return await asyncio.to_thread(write_file, mounts, call.tool, args, call.ask["keep"]["seen"] if call.ask else None)
        if call.tool == "list":
            return ToolResult(await asyncio.to_thread(list_files, mounts, args))
        if args.get("path") and not call.ask and _secret(await asyncio.to_thread(resolve, mounts, args["path"])):
            raise ToolError("The user was not asked about this file.")
        return ToolResult(await asyncio.to_thread(read_file if call.tool == "read" else search_files, mounts, args, page))


class _InChat:
    """As one chat sees it. Without mounted folders there are no tools, and it costs nothing."""

    id, title = ID, Files.title

    def __init__(self, whole: Files, mounts: list[dict[str, Any]]):
        self.whole, self.mounts = whole, mounts

    def tools(self) -> list[Tool]:
        can = {m["access"] for m in self.mounts}
        names = {*(("list", "read", "search") if can else ()), *(("write", "edit") if can & {"write", "run"} else ()), *(("run",) if "run" in can else ())}
        return [t for t in self.whole.tools() if t.name in names]

    def notes(self) -> str:
        if not self.mounts:
            return ""
        can = {"read": "read only", "write": "read and write", "run": "read, write and run commands"}
        return "Folders of the user's computer that belong to this workspace. Paths start with their names. Look at the files before you say what is in them.\n" + "\n".join(f"- {m['name']} ({can[m['access']]}): {Path(m['path']).as_posix()}" for m in self.mounts)
