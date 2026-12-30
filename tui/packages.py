"""What only the app in the terminal needs. It is fetched when that is opened for the first time, as whoever uses the page can do without."""

from __future__ import annotations

import importlib
import shutil
import subprocess
import sys
from pathlib import Path

from .client import ROOT, Failed


def _missing(name: str) -> bool:
    """Whether this list is another one than what was installed last."""
    wanted, known = ROOT / f"requirements-{name}.txt", Path(sys.prefix) / f"installed-{name}.txt"
    return wanted.is_file() and not (known.is_file() and known.read_bytes() == wanted.read_bytes())


def _install(name: str, *more: str) -> bool:
    wanted = ROOT / f"requirements-{name}.txt"
    done = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", *more, "-r", str(wanted)],
        stdin=subprocess.DEVNULL,
        capture_output=bool(more),
        check=False,
    )
    return not done.returncode


def _keep(name: str) -> None:
    shutil.copyfile(ROOT / f"requirements-{name}.txt", Path(sys.prefix) / f"installed-{name}.txt")


def fetch() -> None:
    if Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        return  # Not the one that CalHarness made for itself.
    if _missing("tui"):
        print("Getting what the terminal needs, once ...", file=sys.stderr, flush=True)
        if not _install("tui"):
            raise Failed("That did not work. The message above says why.")
        _keep("tui")
    # Draws live HTML in the terminal. Not made for every computer, so it is tried once and may be missing.
    if _missing("live"):
        print("Getting what draws live HTML in the terminal, once ...", file=sys.stderr, flush=True)
        if not _install("live", "--only-binary", ":all:"):
            print("It is not there for this computer. Such blocks stay code.", file=sys.stderr)
        _keep("live")
    importlib.invalidate_caches()
