"""The icon beside the clock, for a server that runs without a window. A small program of its own, started by running.py.

It only reads what the server says of itself and gives the same commands as `calharness` does. So the server goes on when
the icon is gone, and everything works on a computer without a tray. The icon goes when the server has stopped.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from . import running
from .config import ROOT, Config

LOCK = "tray.lock"
GONE = 60  # Seconds without a server after which it is not just a restart.
# How each terminal wants to be told what to run in it. The first one that is there is taken.
TERMINALS = {
    "x-terminal-emulator": ["-e"],
    "konsole": ["-e"],
    "gnome-terminal": ["--"],
    "kitty": [],
    "ghostty": ["-e"],
    "wezterm": ["start", "--"],
    "alacritty": ["-e"],
    "foot": [],
    "xfce4-terminal": ["-x"],
    "xterm": ["-e"],
}


def possible() -> bool:
    if sys.platform == "win32":
        return True
    screen = os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    return sys.platform == "linux" and bool(screen and os.environ.get("DBUS_SESSION_BUS_ADDRESS"))


def picture(size: int = 64) -> Image.Image:
    """web/public/icon.svg, drawn four times as large and made smaller, for smooth edges."""
    unit = size * 4 / 32
    image = Image.new("RGBA", (size * 4, size * 4))
    draw = ImageDraw.Draw(image)

    def box(left: float, top: float, right: float, bottom: float) -> list[float]:
        return [left * unit, top * unit, right * unit, bottom * unit]

    draw.rounded_rectangle(box(0, 0, 32, 32), 8.2 * unit, "#2a1e17", "#7a4d30", round(1.5 * unit))
    # The C is a part of a circle of 9 around 16.35, 16, with a line of 4.8 and round ends.
    draw.arc(box(4.95, 4.6, 27.75, 27.4), 40, 320, "#e08a50", round(4.8 * unit))
    for y in (10.2, 21.8):
        draw.ellipse(box(20.8, y - 2.4, 25.6, y + 2.4), "#e08a50")
    draw.rounded_rectangle(box(19.5, 13.3, 24.9, 18.7), 1.3 * unit, "#fff6ec")
    return image.resize((size, size), Image.Resampling.LANCZOS)


class Tray:
    """What the icon does, wherever it is drawn."""

    def __init__(self, config: Config):
        self.config = config
        self.said = running.about(config.data_dir) or {}

    def items(self) -> list[tuple[str, Callable[[], None] | None]]:
        """The menu from top to bottom. None: only a text. An empty text: a line."""
        return [
            (self.said.get("url", "").removeprefix("http://") or "CalHarness", None),
            ("", None),
            ("Open in the browser", self.open_page),
            ("Open the terminal", self.open_terminal),
            ("", None),
            ("Exit", self.exit),
        ]

    def open_page(self) -> None:
        said = running.about(self.config.data_dir) or self.said
        webbrowser.open(f"{said['url']}/#setup={said['code']}" if said.get("code") else said["url"])

    def open_terminal(self) -> None:
        if sys.platform == "win32":
            # In a console of its own, which Windows opens in the terminal that the user chose.
            subprocess.Popen(
                ["cmd.exe", "/c", str(ROOT / "start-terminal.bat")], creationflags=subprocess.CREATE_NEW_CONSOLE
            )
            return
        for name, before in TERMINALS.items():
            if found := shutil.which(name):
                subprocess.Popen([found, *before, "sh", str(ROOT / "calharness.sh")], start_new_session=True)
                return

    def exit(self) -> None:
        said = running.about(self.config.data_dir)
        if said and (
            not said["busy"] or sure(f"CalHarness still has {' and '.join(said['busy'])}.\n\nStop it anyway?")
        ):
            running.tell(self.config.data_dir, "stop")

    def until_gone(self) -> None:
        """Returns when the server has stopped. During a restart it is away for a moment, and its file stays."""
        away = 0
        while (self.config.data_dir / running.ABOUT).exists() and away < GONE:
            said = running.about(self.config.data_dir)
            away = 0 if said else away + 1
            self.said = said or self.said
            time.sleep(1)


def sure(question: str) -> bool:
    if sys.platform == "win32":
        import ctypes

        yes_no, warning, in_front, second = 0x4, 0x30, 0x50000, 0x100  # "No" is chosen when only Enter is pressed.
        return ctypes.windll.user32.MessageBoxW(None, question, "CalHarness", yes_no | warning | in_front | second) == 6
    for command in (["kdialog", "--yesno", question], ["zenity", "--question", f"--text={question}"]):
        if shutil.which(command[0]):
            return subprocess.run(command, check=False).returncode == 0
    return False  # Nobody can be asked. "calharness stop" does ask.


def on_windows(tray: Tray) -> None:
    import pystray

    def entry(text: str, action: Callable[[], None] | None) -> Any:
        if not text:
            return pystray.Menu.SEPARATOR
        # A click on the icon itself does what is marked as default.
        return pystray.MenuItem(
            text, (lambda *_: action()) if action else None, enabled=bool(action), default=action == tray.open_page
        )

    icon = pystray.Icon("CalHarness", picture(), "CalHarness", pystray.Menu(*(entry(*i) for i in tray.items())))

    def watch() -> None:
        tray.until_gone()
        icon.stop()

    threading.Thread(target=watch, daemon=True).start()
    icon.run()


def main() -> int:
    config = Config()
    held = running.lock(config.data_dir, LOCK)
    if not held or not running.about(config.data_dir):
        return 0  # There is one already, or nothing to show.
    if sys.platform == "win32":
        on_windows(Tray(config))
    else:
        from .tray_linux import show

        show(Tray(config))
    return 0


def begin(data_dir: Path) -> None:
    """Beside the server, and only where there can be a tray."""
    if not possible():
        return
    with open(data_dir / "tray.log", "wb") as out:
        subprocess.Popen(
            [sys.executable, "-m", "server.tray"],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=out,
            **running.apart(),
        )


if __name__ == "__main__":
    sys.exit(main())
