"""The icon beside the clock, for a server that runs without a window. A small program of its own, started by running.py.

It only reads what the server says of itself and gives the same commands as `calharness` does. So the server goes on when
the icon is gone, and everything works on a computer without a tray. The icon goes when the server has stopped.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from . import running
from .config import ROOT, Config

LOCK, PAGE_LOG = "tray.lock", "page.log"
Item = tuple[str, "Callable[[], None] | list[Item] | None"]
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
        self.building = False
        self.changed: Callable[[], None] = lambda: None  # The menu is another one now.

    @property
    def title(self) -> str:
        """What the server is called in the settings, to tell several of them apart."""
        return " ".join(self.said.get("title", "").split()) or "CalHarness"

    @property
    def hint(self) -> str:
        """With the mouse over the icon. Windows takes 127 letters."""
        return f"{self.title}\n{self.said.get('url', '').removeprefix('http://')}".strip()[:127]

    def items(self) -> list[Item]:
        """The menu from top to bottom. None: only a text. A list: a menu below it. An empty text: a line. What follows a tab stands at the right."""
        doors = self.said.get("doors") or [("This computer", self.said.get("url", ""), True)]
        return [
            (self.title, None),
            ("", None),
            *((f"{where}\t{url}", partial(self.open_page, url) if opens else None) for where, url, opens in doors),
            ("", None),
            ("Open in the browser", self.open_page),
            ("Open the terminal", self.open_terminal),
            ("", None),
            ("Reload", self.reloads()),
            ("Exit", self.exit),
        ]

    def reloads(self) -> list[Item]:
        out: list[Item] = [("Restart now", self.restart)]
        if (ROOT / "web" / "src").is_dir():  # A release has the page in it and nothing to build it from.
            out.append(
                ("Building the page …", None) if self.building else ("Rebuild the page and restart", self.rebuild)
            )
        return out

    def open_page(self, url: str = "") -> None:
        said = running.about(self.config.data_dir) or self.said
        url = url or said["url"]
        webbrowser.open(f"{url}/#setup={said['code']}" if said.get("code") else url)

    def open_terminal(self) -> bool:
        """Whether there was a way to."""
        if sys.platform == "win32":
            # In a console of its own, which Windows opens in the terminal that the user chose.
            subprocess.Popen(
                ["cmd.exe", "/c", str(ROOT / "start-terminal.bat")], creationflags=subprocess.CREATE_NEW_CONSOLE
            )
            return True
        for name, before in TERMINALS.items():
            if found := shutil.which(name):
                subprocess.Popen(
                    [found, *before, "sh", str(ROOT / "bin" / "calharness"), "tui"], start_new_session=True
                )
                return True
        return False

    def _end(self, word: str, question: str) -> None:
        """Asks first when something would be lost."""
        if not (said := running.about(self.config.data_dir)):
            return
        lost, chats = list(said["busy"]), said.get("temporary", 0)
        if chats:
            lost.append(f"{chats} temporary chat{'s' * (chats > 1)}")
        if not lost or sure(f"{self.title} still has {' and '.join(lost)}.\n\n{question}"):
            running.tell(self.config.data_dir, word)

    def exit(self) -> None:
        self._end("stop", "Stop it anyway?")

    def restart(self) -> None:
        self._end("restart", "Restart it anyway?")

    def rebuild(self) -> None:
        """Beside the menu, which has to answer meanwhile."""
        if not self.building:
            self.building = True
            threading.Thread(target=self._rebuild, daemon=True).start()

    def _rebuild(self) -> None:
        self.changed()
        file = self.config.data_dir / PAGE_LOG
        try:
            with open(file, "wb") as out:
                built = subprocess.call(
                    [sys.executable, str(ROOT / "scripts" / "build_page.py"), "--strict"],
                    cwd=ROOT,
                    stdin=subprocess.DEVNULL,
                    stdout=out,
                    stderr=out,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                )
        finally:
            self.building = False
            self.changed()
        if built == 0:
            self.restart()
            return
        lines = re.sub(r"\x1b\[[\d;]*m", "", file.read_text("utf-8", errors="replace")).strip().splitlines()
        tell(
            "The page was not built, so nothing has changed.\n\n"
            + "\n".join(lines[-8:])
            + f"\n\nAll of it is in {file}"
        )

    def until_gone(self) -> None:
        """Returns when the server has stopped. During a restart it is away for a moment, and its file stays."""
        away = 0
        while (self.config.data_dir / running.ABOUT).exists() and away < GONE:
            said = running.about(self.config.data_dir)
            away = 0 if said else away + 1
            before, self.said = (
                self.said,
                {**self.said, **(said or {})},
            )  # After a restart the title comes a moment later.
            if any(before.get(k) != self.said.get(k) for k in ("title", "doors", "url")):
                self.changed()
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


def tell(problem: str) -> None:
    if sys.platform == "win32":
        import ctypes

        warning, in_front = 0x30, 0x50000
        ctypes.windll.user32.MessageBoxW(None, problem, "CalHarness", warning | in_front)
        return
    for command in (["kdialog", "--error", problem], ["zenity", "--error", "--no-markup", f"--text={problem}"]):
        if shutil.which(command[0]):
            subprocess.run(command, check=False)
            return


def on_windows(tray: Tray) -> None:
    import pystray

    def entry(text: str, action: Any) -> Any:
        if not text:
            return pystray.Menu.SEPARATOR
        if isinstance(action, list):
            return pystray.MenuItem(text, pystray.Menu(*(entry(*i) for i in action)))
        # A click on the icon itself does what is marked as default.
        return pystray.MenuItem(
            text.replace("&", "&&"),  # A single one underlines the next letter.
            (lambda *_: action()) if action else None,
            enabled=bool(action),
            default=action == tray.open_page,
        )

    def menu() -> Any:
        return pystray.Menu(*(entry(*i) for i in tray.items()))

    icon = pystray.Icon("CalHarness", picture(), tray.hint, menu())

    def changed() -> None:
        icon.title = tray.hint
        icon.menu = menu()

    tray.changed = changed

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
