"""Starting CalHarness without a window, stopping it, and letting it end by itself.

Opening the terminal starts a server that ends soon after the last terminal and page are gone. One that was started with
`calharness serve` or start-web stays until it is stopped. `calharness start` keeps it in the window at hand instead.

The commands and the server talk through small files in the data folder. So only who can use that folder can stop
CalHarness, and there is no door for it over HTTP.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import subprocess
import sys
import time
import webbrowser
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx2
import psutil

from .config import ROOT, Config

ABOUT, WORD, LOG, LOCK = "running.json", "running.word", "server.log", "running.lock"
ENDS = "CALHARNESS_ENDS"  # In the environment, where it lasts when the starter starts the server again.
# How long after a request somebody still counts as there. A terminal says so every few seconds, a page in the background once a minute.
TERMINAL_STAYS, PAGE_STAYS = 20, 150
START_PATIENCE, STOP_PATIENCE = 120, 40
LOOK = 5  # Seconds between two looks at the title and the addresses.


def answers(url: str) -> bool:
    try:
        return httpx2.get(f"{url}/api/me", timeout=2, trust_env=False).status_code == 200
    except httpx2.HTTPError:
        return False


def _write(file: Path, text: str) -> None:
    """In one step, so that nobody reads half of it. For this user alone."""
    new = file.with_name(f"{file.name}.{os.getpid()}.new")
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as out:
        out.write(text)
    for left in range(20, -1, -1):
        try:
            new.replace(file)
            return
        except PermissionError:  # Windows, while somebody reads the old one.
            if not left:
                new.unlink(missing_ok=True)
                raise
            time.sleep(0.02)


def about(data_dir: Path) -> dict[str, Any] | None:
    """What the running server says of itself. None when it does not run, also when it ended without taking the file away."""
    try:
        said = json.loads((data_dir / ABOUT).read_text("utf-8"))
        there = psutil.Process(said["pid"]).create_time()
    except (OSError, ValueError, KeyError, TypeError, psutil.Error):
        return None
    return said if abs(there - said["born"]) < 1 else None


def lock(data_dir: Path, name: str = LOCK) -> Any:
    """Two servers must not use one data folder. None when another one has it. It is free again when the program ends."""
    data_dir.mkdir(parents=True, exist_ok=True)
    file = open(data_dir / name, "a+b")
    try:
        if os.name == "nt":
            import msvcrt

            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        file.close()
        return None
    return file


def tell(data_dir: Path, word: str) -> None:
    """ "stay", "stop" or "restart". The server looks once a second."""
    _write(data_dir / WORD, word)


def apart() -> dict[str, Any]:
    """For a program that goes on when the window it was started from is closed, and has none itself."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


# --- in the server --------------------------------------------------------


class Life:
    """Knows who uses the server and what it works on, does what the commands ask for, and ends it when its time has come."""

    def __init__(
        self,
        app: Any,
        data_dir: Path,
        url: str,
        busy: Callable[[], list[str]],
        code: Callable[[], str],
        shown: Callable[[], Awaitable[dict[str, Any]]] | None = None,
    ):
        self.app, self.data_dir, self.url, self.busy, self.code = app, data_dir, url, busy, code
        self.shown = shown  # Its title and addresses, for the icon beside the clock.
        self.facts: dict[str, Any] = {}
        self.looking: asyncio.Task | None = None
        before = self._before()
        self.ends = os.environ.get(ENDS) == "1" and not (before.get("again") and not before.get("ends"))
        self.now = 0  # Seconds in which the computer was awake, so nobody is gone only because it slept.
        self.until = PAGE_STAYS  # Whoever started it needs a moment to come.
        self.open = 0  # Requests under way. A page with an open chat always has one.
        self.told = ""
        self.again = False  # Whether it ends to be started again.

    def _before(self) -> dict[str, Any]:
        """What the one before a restart left."""
        (self.data_dir / WORD).unlink(missing_ok=True)
        try:
            said = json.loads((self.data_dir / ABOUT).read_text("utf-8"))
            return said if isinstance(said, dict) else {}
        except (OSError, ValueError):
            return {}

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        agent = dict(scope["headers"]).get(b"user-agent", b"")
        stays = TERMINAL_STAYS if agent.startswith(b"CalHarness-Terminal") else PAGE_STAYS
        self.open += 1
        try:
            return await self.app(scope, receive, send)
        finally:
            self.open -= 1
            self.until = max(self.until, self.now + stays)

    def say(self, **more: Any) -> None:
        said = {
            "pid": os.getpid(),
            "born": psutil.Process().create_time(),
            "url": self.url,
            "ends": self.ends,
            "busy": self.busy(),
            "code": self.code(),
            **self.facts,
            **more,
        }
        if (text := json.dumps(said)) != self.told:
            _write(self.data_dir / ABOUT, text)
            self.told = text

    def second(self) -> bool:
        """Once a second. True when the server should end."""
        self.now += 1
        file = self.data_dir / WORD
        with contextlib.suppress(OSError):
            word = file.read_text("utf-8").strip()
            file.unlink()
            if word in ("stop", "restart"):
                self.again = word == "restart"
                return True
            if word == "stay":
                self.ends = False
        self.say()
        return self.ends and not self.open and self.now >= self.until and not self.busy()

    async def _look(self) -> None:
        if self.shown:
            self.facts = await self.shown()

    async def watch(self, end: Callable[[], None]) -> None:
        while True:
            # On its own, so that a slow or failed look never keeps "stop" from being heard.
            if self.now % LOOK == 0 and (not self.looking or self.looking.done()):
                self.looking = asyncio.create_task(self._look())
            try:
                if self.second():
                    return end()
            except OSError as error:  # Such as a full disk. The server goes on without it.
                print(f"The file {ABOUT} could not be written: {error}", flush=True)
                await asyncio.sleep(60)
            await asyncio.sleep(1)

    def over(self, again: bool) -> None:
        with contextlib.suppress(OSError):
            if again:
                self.say(again=True)
            else:
                (self.data_dir / ABOUT).unlink(missing_ok=True)


# --- the commands ---------------------------------------------------------


def _welcome(said: dict[str, Any]) -> None:
    print(f"CalHarness runs at {said['url']}")
    if said.get("code"):
        print(f"There is no account yet. The code to make the first one: {said['code']}")
    if not said.get("ends"):
        print('It stays until "calharness stop".')


def start(config: Config, ends: bool, page: bool) -> int:
    """Starts the server without a window, or keeps the one that runs. `ends`: it may end when nobody uses it any more."""
    from . import tray

    url = f"http://127.0.0.1:{config.port}"
    if answers(url):
        said = about(config.data_dir)
        if said and said["ends"] and not ends:
            tell(config.data_dir, "stay")
            tray.begin(config.data_dir)
            said["ends"] = False
        if page:
            webbrowser.open(f"{url}/#setup={said['code']}" if said and said.get("code") else url)
        _welcome(said or {"url": url})
        return 0
    # Not in a release, which has the page in it. A terminal does not need it, and should open at once.
    if not ends and (ROOT / "web" / "src").is_dir():
        if subprocess.call([sys.executable, str(ROOT / "scripts" / "build_page.py")], cwd=ROOT):
            return 1
    config.data_dir.mkdir(parents=True, exist_ok=True)
    log = config.data_dir / LOG
    env = {k: v for k, v in os.environ.items() if k != ENDS} | ({ENDS: "1"} if ends else {})
    with os.fdopen(os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
        # A pipe that ends, as "nothing" counts as a keyboard on Windows, see starter.py.
        server = subprocess.Popen(
            [sys.executable, "-m", "server", *(["--open"] if page else [])],
            cwd=ROOT,
            env=env,
            stdin=subprocess.PIPE,
            stdout=out,
            stderr=out,
            **apart(),
        )
    server.stdin.close()
    until = time.monotonic() + START_PATIENCE
    while time.monotonic() < until:
        if (said := about(config.data_dir)) and answers(url):
            _welcome(said)
            if not ends:
                tray.begin(config.data_dir)
            return 0
        if server.poll() is not None and not answers(url):
            break
        time.sleep(0.1)
    print(f"CalHarness did not start. This is the end of {log}:\n", file=sys.stderr)
    print("\n".join(log.read_text("utf-8", errors="replace").splitlines()[-15:]), file=sys.stderr)
    return 1


def stop(config: Config, force: bool) -> int:
    said = about(config.data_dir)
    if not said:
        url = f"http://127.0.0.1:{config.port}"
        if answers(url):
            print(f"What runs at {url} was not started from this folder, or is an older version. Close its window.")
            return 1
        print("CalHarness is not running.")
        return 0
    if said["busy"] and not force:
        print(f"CalHarness still has {' and '.join(said['busy'])}.")
        if not sys.stdin or not sys.stdin.isatty():
            print("Add --force to stop it anyway.")
            return 1
        try:
            sure = input("Stop it anyway? [y/N] ").strip().lower()
        except EOFError:
            sure = ""
        if sure not in ("y", "yes"):
            return 1
    tell(config.data_dir, "stop")
    until = time.monotonic() + STOP_PATIENCE
    while time.monotonic() < until:
        if not about(config.data_dir):
            print("CalHarness has stopped.")
            return 0
        time.sleep(0.1)
    print("CalHarness did not stop. It may still be ending something, so look again in a moment.", file=sys.stderr)
    return 1


def window(config: Config) -> int:
    """The server in this window, with what it says. It ends with the window."""
    from . import starter

    if answers(url := f"http://127.0.0.1:{config.port}"):
        _welcome(about(config.data_dir) or {"url": url})
        print('It runs already, so not in this window. End it with "calharness stop" first to have it here.')
        return 1
    return starter.main()


def _page_is_old() -> bool:
    """Whether there is a source of the page that is newer than what was built. A release has none."""
    web = ROOT / "web"
    if not (web / "src").is_dir():
        return False
    try:
        built = (web / "dist" / "index.html").stat().st_mtime
    except OSError:
        return True
    files = [*(web / "src").rglob("*"), *(web / "public").rglob("*"), web / "package.json", web / "pnpm-lock.yaml"]
    return any(f.stat().st_mtime > built for f in files if f.is_file())


def show(config: Config, what: str) -> int:
    """What the keys in the window of the server open: "terminal", in a window of its own, or "page"."""
    from . import tray

    if not about(config.data_dir):
        print("One moment, CalHarness is still starting.", flush=True)
        return 1
    icon = tray.Tray(config)
    if what == "terminal":
        if not icon.open_terminal():
            print("No program for a new terminal window was found. Open one and run: calharness tui", flush=True)
            return 1
        return 0
    if _page_is_old() and subprocess.call([sys.executable, str(ROOT / "scripts" / "build_page.py")], cwd=ROOT):
        return 1
    icon.open_page()
    return 0


def main() -> int:
    given = sys.argv[1:]
    if "--window" in given:
        return window(Config())
    if "--show" in given:
        return show(Config(), given[-1])
    if "--stop" in given:
        return stop(Config(), "--force" in given)
    return start(Config(), "--ends" in given, "--open" in given)
