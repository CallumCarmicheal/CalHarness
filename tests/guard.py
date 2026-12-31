"""What no test may do to the computer it runs on, whatever a mistake in the app or in a test would lead to.

A test must never rely on the app to hold back something dangerous: the app may be wrong, and that is what the test looks for.
So this sits below both. It refuses, with an error that names what was tried:

- deleting, moving or writing files anywhere but in the temporary folder and in what the tests make here,
- commands of the tool "run" that are not on a short list of harmless ones,
- ending a program that this test run did not start,
- reaching another computer, or the programs the user has open: CalHarness itself, LM Studio or Strata, and Forge,
- opening a window, a tunnel to the internet, or changing the registry.

It works in this process, where the app of nearly all tests runs. The few tests that start the app as a program of its own give it a data folder in the
temporary folder, and a home folder there, which this file sets for all. Only `harmless` and `may_write` may be made wider, and only for what cannot hurt.
"""

from __future__ import annotations

import asyncio
import os
import re
import socket
import sys
import tempfile
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parent.parent
TEMP = Path(os.path.realpath(tempfile.gettempdir()))
OURS = [os.path.normcase(p) for p in (TEMP, ROOT / "test-output", ROOT / ".pytest_cache")]
# The browser of the tests needs the real one to start. It gets a profile of its own from Playwright all the same.
HOME = {key: os.environ[key] for key in ("USERPROFILE", "HOME", "APPDATA", "XDG_CONFIG_HOME") if key in os.environ}
THEIRS = {8765, 8766, 1234, 7860}  # Ports of CalHarness, of LM Studio and Strata, and of Forge, as the user runs them.
NOWHERE = "http://127.0.0.1:9/v1"  # Nothing listens there.
PROGRAMS = {"cloudflared", "lms", "explorer", "taskkill", "shutdown", "reg", "schtasks", "certutil", "msiexec"}
CHANGES = ("winreg.CreateKey", "winreg.DeleteKey", "winreg.DeleteValue", "winreg.SetValue", "winreg.SaveKey")


class Refused(BaseException):
    """Not an Exception, so that no part of the app takes it for an ordinary failure and goes on."""


def refuse(what: str) -> None:
    print(f"\nREFUSED by tests/guard.py: {what}", file=sys.stderr, flush=True)
    raise Refused(what)


# --- files ----------------------------------------------------------------


def may_write(path: object) -> bool:
    if isinstance(path, int) or not path:
        return True  # A file that is open already.
    text = os.fsdecode(path)
    if re.match(r"\\\\\?\\[a-z]:", text, re.I):
        text = text[4:]  # Another way to write the same path, without a limit for its length.
    if text.lower() in ("nul", os.devnull) or text.startswith("\\\\.\\"):
        return True
    if "__pycache__" in text:
        return True  # What Python keeps for itself.
    # The folder is followed to where it really is: a link in the temporary folder may lead out of it. The file itself may be a link that goes.
    folder, name = os.path.split(os.path.abspath(text))
    real = os.path.normcase(os.path.join(os.path.realpath(folder), name))
    return any(real.startswith(ours + os.sep) for ours in OURS)


def _files(event: str, args: tuple) -> None:
    if event in ("os.remove", "os.rmdir", "shutil.rmtree", "os.truncate", "os.mkdir", "os.chmod"):
        paths = args[:1]
    elif event in ("os.rename", "shutil.move", "os.link", "os.symlink"):
        paths = args[1:2] if event in ("os.link", "os.symlink") else args[:2]
    elif event == "open":
        path, mode, flags = args
        writes = set(mode) & set("wax+") if isinstance(mode, str) else flags & (os.O_WRONLY | os.O_RDWR)
        paths = [path] if writes else []
    elif event == "sqlite3.connect" and not str(args[0]).startswith(("file:", ":memory:")):
        paths = args[:1]
    else:
        return
    for path in paths:
        if (
            event in ("os.mkdir", "open")
            and not isinstance(path, int)
            and os.path.normcase(os.path.realpath(path)) in OURS
        ):
            continue  # "Make it unless it is there", and a temporary file without a name, which is opened by its folder.
        if not may_write(path):
            refuse(f"{event} of {path}, which is not in the temporary folder")


# --- commands and programs ------------------------------------------------

_piece = r"""(?:echo [\w äöü.-]*|exit \d+|Start-Sleep(?: -Seconds)? \d+|sleep \d+)"""
# Needed as they are, to see how a command ends that takes long, leaves something running or writes a lot.
EXACT = {
    "echo ä; ping -n 60 127.0.0.1",
    "echo ä; sleep 60",
    "Start-Process -NoNewWindow ping '-n 8 127.0.0.1'\necho done",
    "sleep 8 &\necho done",
    "1..60000 | % { 'x' * 20 }",
    "yes xxxxxxxxxxxxxxxxxxxx | head -60000",
    "Start-Sleep 5; 'x' > late.txt",
    "sleep 5; echo x > late.txt",
}
HARMLESS = re.compile(rf"\s*{_piece}(?:\s*[;\n]\s*{_piece})*\s*")


def harmless(command: str) -> bool:
    return command in EXACT or bool(HARMLESS.fullmatch(command))


def ours(process: psutil.Process) -> bool:
    """Whether this test run started it, itself or through another program."""
    try:
        return os.getpid() in [p.pid for p in process.parents()]
    except psutil.NoSuchProcess:
        return True  # It is gone, so nothing can happen to it.


def _programs(event: str, args: tuple) -> None:
    if event == "subprocess.Popen":
        command = args[1] if isinstance(args[1], (list, tuple)) else [args[1]]
        # What `subprocess` hands on is one line on Windows, with quotes around a path with spaces.
        first = str(args[0] or command[0]).strip()
        if first.startswith('"'):
            first = first[1:].split('"')[0]
        elif not args[0] and isinstance(args[1], str):
            first = first.split(" ")[0]
        name = re.split(r"[\\/]", first)[-1].lower().removesuffix(".exe")
        # One in the temporary folder is made by the test, or is not there at all.
        if name in PROGRAMS and not (os.path.isabs(first) and may_write(first)):
            refuse(f"starting {name}")
    elif event in ("os.startfile", "os.startfile/2", "webbrowser.open", "os.system"):
        refuse(f"{event} of {args[0]}")
    elif event.startswith(CHANGES):
        refuse(f"{event}, which changes the registry")


# --- the network ----------------------------------------------------------


def may_reach(address: object) -> bool:
    if not isinstance(address, tuple):
        return True  # Not an address of a network.
    host, port = str(address[0]), address[1]
    here = {"127.0.0.1", "::1", "localhost", "0.0.0.0", "", *_own()}
    return host in here and port not in THEIRS


def _own() -> list[str]:
    try:
        return [a.address for all in psutil.net_if_addrs().values() for a in all]
    except OSError:
        return []


def _network(event: str, args: tuple) -> None:
    # A datagram socket that "connects" sends nothing: that is how the app finds out its own address.
    if event == "socket.connect" and args[0].type == socket.SOCK_STREAM and not may_reach(args[1]):
        refuse(f"connecting to {args[1]}")


# --- all of it ------------------------------------------------------------


def _watch(event: str, args: tuple) -> None:
    _files(event, args)
    _programs(event, args)
    _network(event, args)


def install() -> None:
    from server import config, files

    config.DEFAULT_SETTINGS["lmstudio_url"] = (
        NOWHERE  # A new CalHarness looks for the model server of whoever runs the tests.
    )
    home = Path(tempfile.mkdtemp(prefix="calharness-tests-home-"))
    # No test finds the user's own LM Studio, its log or its list of tool servers, neither here nor in a program it starts.
    os.environ["USERPROFILE"] = os.environ["HOME"] = str(home)
    # Nor the options and sign-ins of the terminal.
    os.environ["APPDATA"] = os.environ["XDG_CONFIG_HOME"] = str(home / "settings")

    run, start = files.run_command, files.start_command

    async def run_command(place, text: str, seconds: int):
        if not harmless(text):
            refuse(f"running this command: {text[:300]}")
        return await run(place, text, seconds)

    files.run_command = run_command

    async def start_command(place, text: str):
        """What `run_command` and those in the background start with, so nothing gets past."""
        if not harmless(text):
            refuse(f"starting this command: {text[:300]}")
        return await start(place, text)

    files.start_command = start_command

    for name in ("kill", "terminate", "suspend", "send_signal"):
        before = getattr(psutil.Process, name)

        def end(self, *args, _before=before, _name=name):
            if not ours(self):
                refuse(f"{_name} of the program {self.pid}, which this test run did not start")
            return _before(self, *args)

        setattr(psutil.Process, name, end)

    if sys.platform == "win32":  # asyncio connects past `socket` there, so nothing is told about it.
        connect = asyncio.IocpProactor.connect

        def checked(self, conn, address):
            if conn.type == socket.SOCK_STREAM and not may_reach(address):
                refuse(f"connecting to {address}")
            return connect(self, conn, address)

        asyncio.IocpProactor.connect = checked

    sys.addaudithook(_watch)
