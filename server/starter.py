"""Runs the server as a program of its own, so that it can start again with the code as it is now, without a new window.

Ctrl+R in the terminal does that, and "Restart CalHarness" in the settings, for which the server ends with AGAIN. Only swap.py,
which puts an update in place, is imported here: this part stays as it was when the window was opened. It must also keep working
when the new code cannot start, or when new requirements are to be installed.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from . import swap

ROOT = Path(__file__).resolve().parent.parent
AGAIN = 75  # The exit code with which the server asks to be started again.
CTRL_R = "\x12"
OPENS = {"t": "terminal", "b": "page"}  # Keys that open something beside this window, see `show` in running.py.
PATIENCE = 20  # Seconds the server has to end by itself.


@contextmanager
def keyboard() -> Iterator[Callable[[], str] | None]:
    """Gives a function that returns the key that was pressed, or "". None without a terminal."""
    if not sys.stdin or not sys.stdin.isatty():
        yield None
    elif os.name == "nt":
        import msvcrt

        yield lambda: msvcrt.getwch() if msvcrt.kbhit() else ""
    else:
        import select
        import termios
        import tty

        fd = sys.stdin.fileno()
        before = termios.tcgetattr(fd)
        tty.setcbreak(fd)
        try:
            yield lambda: os.read(fd, 1).decode("ascii", "ignore") if select.select([fd], [], [], 0)[0] else ""
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, before)


def install() -> bool:
    """What start-web.bat does at the start: installs the requirements if they are others than last time."""
    wanted, known = ROOT / "requirements.txt", ROOT / ".venv" / "installed.txt"
    if (
        Path(sys.prefix) != ROOT / ".venv"
        or not wanted.exists()
        or known.exists()
        and known.read_bytes() == wanted.read_bytes()
    ):
        return True
    print("Installing what the new version needs.", flush=True)
    if subprocess.run(
        [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", str(wanted)], cwd=ROOT
    ).returncode:
        return False
    known.write_bytes(wanted.read_bytes())
    return True


def back(why: str) -> bool:
    try:
        swap.back(ROOT, why)
    except OSError as error:
        print(
            f"The version before could not be put back: {error}\nIts files are in {ROOT / swap.FOLDER / 'old'}. Copy them over those in {ROOT}.",
            flush=True,
        )
        return False
    return True


def update() -> None:
    """Puts a new version in place that somebody asked for in the app, or that the setting for it has made ready."""
    if not (go := swap.wanted(ROOT)):
        return
    from .config import update_locks

    if update_locks()[1 if go.get("auto") else 0]:  # The .env file was changed since.
        (ROOT / swap.FOLDER / "go.json").unlink(missing_ok=True)
        return
    print(f"Updating to CalHarness {go.get('version')} ...", flush=True)
    try:
        swap.begin(ROOT)
    except Exception as error:  # noqa: BLE001 - Whatever it is, the version that is there has to start.
        print(f"The update did not work: {error}", flush=True)
        if swap.on_trial(ROOT):
            back(str(error))
        else:
            swap.give_up(ROOT, go.get("version", ""), str(error))


def end(server: subprocess.Popen) -> int:
    """The server stops when its input is closed. That is also how it notices that this program is gone."""
    with suppress(OSError):
        server.stdin.close()
    try:
        return server.wait(PATIENCE)
    except subprocess.TimeoutExpired:
        server.kill()
        return server.wait()


def opened(key: str) -> None:
    """In a program of its own, so that it is the code as it is now, and nothing here waits for it."""
    subprocess.Popen([sys.executable, "-m", "server", "--show", OPENS[key.lower()]], cwd=ROOT, stdin=subprocess.DEVNULL)


def run(command: list[str], first: list[str], key: Callable[[], str] | None) -> int:
    """`first` are arguments for the first start only, such as the one that opens the browser."""
    stop = restarted = False

    def stopped(*_) -> None:  # The server gets Ctrl+C from the terminal too, and ends by itself.
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, stopped)
    while True:
        update()
        asked, code = False, None if install() else 1
        if code is None:
            with subprocess.Popen(
                command if restarted else [*command, *first], cwd=ROOT, stdin=subprocess.PIPE
            ) as server:
                while (code := server.poll()) is None:
                    pressed = key() if key and not stop else ""
                    if pressed.lower() in OPENS:
                        opened(pressed)
                    elif pressed == CTRL_R:
                        print("Restarting ...", flush=True)
                        asked, code = True, end(server)
                        while key() == CTRL_R:  # It was held down.
                            pass
                        break
                    time.sleep(0.1)
        if stop:
            return 0 if code == AGAIN else code
        if not asked and code not in (0, AGAIN) and swap.on_trial(ROOT):
            print("The new version did not start, so the one before is put back.", flush=True)
            if not back("It did not start"):
                return code
        elif not asked and code != AGAIN:
            if code == 0 or not restarted or not key:
                return code
            print(
                "\nCalHarness could not start again. The message above says why. Ctrl+R tries it once more, Ctrl+C ends.",
                flush=True,
            )
            while not stop and key() != CTRL_R:
                time.sleep(0.1)
            if stop:
                return code
        restarted = True


def main() -> int:
    with keyboard() as key:
        return run([sys.executable, "-m", "server", "--child", *(["--keys"] if key else [])], sys.argv[1:], key)
