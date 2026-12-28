"""Prints a page to PDF with a browser that is on this computer. Edge comes with Windows."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

NAMES = ("microsoft-edge", "msedge", "google-chrome", "google-chrome-stable", "chrome", "chromium", "chromium-browser")
PLACES = (
    "Microsoft/Edge/Application/msedge.exe",
    "Google/Chrome/Application/chrome.exe",
    "Chromium/Application/chrome.exe",
)
TIME = 120


class NoBrowser(Exception):
    pass


def browser() -> str | None:
    if sys.platform == "win32":
        for root in filter(None, map(os.environ.get, ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"))):
            for place in PLACES:
                if (path := Path(root, place)).is_file():
                    return str(path)
    if sys.platform == "darwin":
        for name in ("Google Chrome", "Microsoft Edge", "Chromium"):
            if (path := Path(f"/Applications/{name}.app/Contents/MacOS/{name}")).is_file():
                return str(path)
    return next(filter(None, map(shutil.which, NAMES)), None)


def _print(program: str, page: str) -> bytes:
    # A profile of its own, so it neither touches the one of the user nor waits for their open windows.
    with tempfile.TemporaryDirectory(prefix="calharness-pdf-", ignore_cleanup_errors=True) as folder:
        source, target = Path(folder, "chat.html"), Path(folder, "chat.pdf")
        source.write_text(page, "utf-8")
        flags = [
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-sync",
            "--disable-background-networking",
            "--disable-component-update",
            "--no-pdf-header-footer",
            "--virtual-time-budget=20000",
            f"--user-data-dir={Path(folder, 'profile')}",
            f"--print-to-pdf={target}",
        ]
        more = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        try:
            subprocess.run(
                [program, *flags, f"{source.as_uri()}#print"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=TIME,
                check=False,
                **more,
            )
        except subprocess.TimeoutExpired:
            raise NoBrowser("The browser took too long to print this chat. Export it as HTML and print that.") from None
        if not target.is_file():
            raise NoBrowser("The browser could not print this chat. Export it as HTML and print that.")
        return target.read_bytes()


async def of(page: str) -> bytes:
    if not (program := browser()):
        raise NoBrowser(
            "A PDF is printed with Edge, Chrome or Chromium, and none was found. Export the chat as HTML and print that."
        )
    return await asyncio.to_thread(_print, program, page)
