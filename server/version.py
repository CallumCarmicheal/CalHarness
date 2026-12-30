"""Which CalHarness this is. A release says so in server/release.json, and a copy of the repository asks git."""

from __future__ import annotations

import json
import platform
import subprocess
import sys
from functools import cache
from pathlib import Path
from typing import Any

from .config import ROOT

RELEASE = ROOT / "server" / "release.json"
# What ends up in a release.
PARTS = [
    "server",
    "plugins",
    "scripts",
    "web",
    "tui",
    "start-web.bat",
    "start-web.sh",
    "start-terminal.bat",
    "start-terminal.sh",
    "start-server.bat",
    "start-server.sh",
    "stop.bat",
    "stop.sh",
    "bin",
    "publish.bat",
    "requirements.txt",
    "requirements-tui.txt",
    "requirements-live.txt",
    "THIRD-PARTY-NOTICES.md",
    ".env.example",
    "docs/PLUGINS.md",
]


def _git(*command: str) -> str:
    done = subprocess.run(
        ["git", *command],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    return done.stdout.strip() if done.returncode == 0 else ""


def from_git() -> dict[str, Any]:
    """The commit, and whether files were changed after it. Empty when this is not a repository of its own."""
    try:
        top = _git("rev-parse", "--show-toplevel")
        if not top or Path(top).resolve() != ROOT:
            return {}
        commit, _, date = _git("log", "-1", "--format=%h %cI").partition(" ")
        return (
            {"commit": commit, "date": date, "changed": bool(_git("status", "--porcelain", "--", *PARTS))}
            if commit
            else {}
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}


def number() -> str:
    try:
        return json.loads((ROOT / "web" / "package.json").read_text("utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return ""


@cache
def about() -> dict[str, Any]:
    """Found out once at the start, since that is the version that runs, whatever changes on the disk later."""
    try:
        known = {**json.loads(RELEASE.read_text("utf-8")), "release": True}
    except (OSError, ValueError):
        known = {"version": number(), **from_git(), "release": False}
    return {"commit": "", "date": "", "changed": False, **known, "python": platform.python_version()}
