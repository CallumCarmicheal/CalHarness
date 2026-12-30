"""The server of this folder, when it runs on this computer: starting it, stopping it, and telling it that a terminal is open.

`python -m server` does the work, see server/running.py. Nothing of it is imported here.
"""

from __future__ import annotations

import contextlib
import re
import signal
import subprocess
import sys
import threading
from collections.abc import Callable

import httpx2

from .client import AGENT, ROOT, own_address

BEAT = 5  # Seconds. The server ends about 20 seconds after the last sign of a terminal.


def command(*flags: str) -> int:
    """With its words on the screen."""
    # Ctrl+C goes to the server as well, which then ends in its own time.
    signal.signal(signal.SIGINT, lambda *_: None)
    return subprocess.call([sys.executable, "-m", "server", *flags], cwd=ROOT)


def begin() -> tuple[bool, str]:
    """Starts a server that ends when nobody uses it any more, unless one runs already. Whether that worked, and what it said."""
    done = subprocess.run(
        [sys.executable, "-m", "server", "--background", "--ends"],
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return done.returncode == 0, (done.stdout if done.returncode == 0 else done.stderr).strip()


def code_in(said: str) -> str:
    """The code for the first account."""
    found = re.search(r"code to make the first one: (\S+)", said)
    return found[1] if found else ""


class Heart:
    """In a thread of its own, as the app stands still while an editor is open, and asks for nothing while somebody signs in."""

    def __init__(self, wanted: Callable[[], bool]) -> None:
        self.wanted = wanted  # Not while the terminal uses the server of another computer.
        self.over = threading.Event()
        threading.Thread(target=self._beat, daemon=True, name="heart").start()

    def _beat(self) -> None:
        with httpx2.Client(trust_env=False, timeout=5, headers={"User-Agent": AGENT}) as http:
            while not self.over.is_set():
                if self.wanted():
                    with contextlib.suppress(httpx2.HTTPError):
                        http.get(f"{own_address()}/api/me")
                self.over.wait(BEAT)

    def stop(self) -> None:
        self.over.set()
