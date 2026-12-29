"""The icon in the tray of KDE and others, over D-Bus: StatusNotifierItem for the icon and com.canonical.dbusmenu for its menu.

GNOME shows it with the extension AppIndicator. Where nobody shows such icons, this ends and nothing else happens.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from jeepney import DBusAddress, HeaderFields, MessageType, new_error, new_method_call, new_method_return
from jeepney.bus_messages import message_bus
from jeepney.io.blocking import DBusConnection, open_dbus_connection

if TYPE_CHECKING:
    from .tray import Tray

ITEM, MENU = "/StatusNotifierItem", "/MenuBar"
WATCHER = DBusAddress("/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher", "org.kde.StatusNotifierWatcher")
UNKNOWN = "org.freedesktop.DBus.Error.UnknownMethod"
SIZES = (22, 44, 64)


class Shown:
    """Answers what the desktop asks. It knows nothing of the connection, so that it can be tried without one."""

    def __init__(self, tray: Tray):
        from .tray import picture

        self.tray = tray
        self.items = tray.items()
        # Each point as alpha, red, green, blue.
        self.pixels = [
            (n, n, b"".join(bytes((a, r, g, b)) for r, g, b, a in picture(n).get_flattened_data())) for n in SIZES
        ]

    def facts(self, interface: str) -> dict[str, tuple[str, Any]]:
        if interface == "com.canonical.dbusmenu":
            return {"Version": ("u", 3), "Status": ("s", "normal"), "TextDirection": ("s", "ltr")}
        return {
            "Category": ("s", "ApplicationStatus"),
            "Id": ("s", "calharness"),
            "Title": ("s", "CalHarness"),
            "Status": ("s", "Active"),
            "IconName": ("s", ""),
            "IconPixmap": ("a(iiay)", self.pixels),
            "ToolTip": ("(sa(iiay)ss)", ("", [], "CalHarness", self.items[0][0])),
            "ItemIsMenu": ("b", False),
            "Menu": ("o", MENU),
        }

    def entry(self, id: int) -> dict[str, tuple[str, Any]]:
        if id == 0:
            return {"children-display": ("s", "submenu")}
        text, action = self.items[id - 1]
        if not text:
            return {"type": ("s", "separator")}
        return {"label": ("s", text.replace("_", "__")), "enabled": ("b", bool(action))}

    def _press(self, id: int, event: str) -> None:
        if event == "clicked" and 0 < id <= len(self.items) and (action := self.items[id - 1][1]):
            _apart(action)

    def answer(self, interface: str, name: str, given: tuple) -> tuple[str, tuple] | None:
        """The signature and the values. None: there is no such thing."""
        ids = range(len(self.items) + 1)
        match interface, name:
            case "org.freedesktop.DBus.Properties", "GetAll":
                return "a{sv}", (self.facts(given[0]),)
            case "org.freedesktop.DBus.Properties", "Get":
                fact = self.facts(given[0]).get(given[1])
                return ("v", (fact,)) if fact else None
            case "org.kde.StatusNotifierItem", "Activate":
                _apart(self.tray.open_page)
                return "", ()
            case "org.kde.StatusNotifierItem", "SecondaryActivate" | "ContextMenu" | "Scroll":
                return "", ()
            case "com.canonical.dbusmenu", "GetLayout":
                whole = given[0] == 0
                below = [("(ia{sv}av)", (i, self.entry(i), [])) for i in ids if i] if whole and given[1] else []
                return "u(ia{sv}av)", (1, (given[0], self.entry(given[0]) if given[0] in ids else {}, below))
            case "com.canonical.dbusmenu", "GetGroupProperties":
                return "a(ia{sv})", ([(i, self.entry(i)) for i in given[0] or ids if i in ids],)
            case "com.canonical.dbusmenu", "GetProperty":
                value = self.entry(given[0]).get(given[1]) if given[0] in ids else None
                return ("v", (value,)) if value else None
            case "com.canonical.dbusmenu", "Event":
                self._press(given[0], given[1])
                return "", ()
            case "com.canonical.dbusmenu", "EventGroup":
                for id, event, _, _ in given[0]:
                    self._press(id, event)
                return "ai", ([],)
            case "com.canonical.dbusmenu", "AboutToShow":
                return "b", (False,)
            case "com.canonical.dbusmenu", "AboutToShowGroup":
                return "aiai", ([], [])
            case "org.freedesktop.DBus.Peer", "Ping":
                return "", ()
        return None


def _apart(action: Callable[[], None]) -> None:
    """The desktop waits for the answer, and a question to the user can take long."""
    threading.Thread(target=action, daemon=True).start()


def _register(bus: DBusConnection, name: str) -> bool:
    answer = bus.send_and_get_reply(new_method_call(WATCHER, "RegisterStatusNotifierItem", "s", (name,)), timeout=10)
    return answer.header.message_type is not MessageType.error


def show(tray: Tray) -> None:
    """Until the server has stopped."""
    try:
        bus = open_dbus_connection("SESSION")
        name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        bus.send_and_get_reply(message_bus.RequestName(name), timeout=10)
        shown = Shown(tray)
        if not _register(bus, name):
            return
    except (OSError, TimeoutError, KeyError):
        return
    over = threading.Event()

    def watch() -> None:
        tray.until_gone()
        over.set()

    threading.Thread(target=watch, daemon=True).start()
    while not over.is_set():
        try:
            message = bus.receive(timeout=1)
        except TimeoutError:
            continue
        except OSError:  # The desktop is gone.
            return
        if message.header.message_type is not MessageType.method_call:
            continue
        about = message.header.fields
        found = shown.answer(about.get(HeaderFields.interface, ""), about.get(HeaderFields.member, ""), message.body)
        bus.send(new_method_return(message, *found) if found else new_error(message, UNKNOWN))
