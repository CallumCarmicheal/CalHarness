"""The icon in the tray of KDE and others, over D-Bus: StatusNotifierItem for the icon and com.canonical.dbusmenu for its menu.

GNOME shows it with the extension AppIndicator. Where nobody shows such icons, this ends and nothing else happens.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from jeepney import (
    DBusAddress,
    HeaderFields,
    Message,
    MessageType,
    new_error,
    new_method_call,
    new_method_return,
    new_signal,
)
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
        self._number()
        self.version = 1  # Of the menu.
        # Each point as alpha, red, green, blue.
        self.pixels = [
            (n, n, b"".join(bytes((a, r, g, b)) for r, g, b, a in picture(n).get_flattened_data())) for n in SIZES
        ]

    def _number(self) -> None:
        """Each entry gets a number, also those of a menu below another one. 0 is the whole menu."""
        self.items: list[tuple[str, Any]] = [("", None)]
        self.below: dict[int, list[int]] = {}

        def add(above: int, items: list) -> None:
            self.below[above] = []
            for text, action in items:
                self.items.append((text, action))
                self.below[above].append(id := len(self.items) - 1)
                if isinstance(action, list):
                    add(id, action)

        add(0, self.tray.items())

    def _layout(self, id: int, depth: int) -> tuple[int, dict, list]:
        """`depth`: how many menus deep. -1 is all."""
        ids = self.below.get(id, []) if depth else []
        return id, self.entry(id), [("(ia{sv}av)", self._layout(i, depth - 1)) for i in ids]

    def facts(self, interface: str) -> dict[str, tuple[str, Any]]:
        if interface == "com.canonical.dbusmenu":
            return {"Version": ("u", 3), "Status": ("s", "normal"), "TextDirection": ("s", "ltr")}
        return {
            "Category": ("s", "ApplicationStatus"),
            "Id": ("s", "calharness"),
            "Title": ("s", self.tray.title),
            "Status": ("s", "Active"),
            "IconName": ("s", ""),
            "IconPixmap": ("a(iiay)", self.pixels),
            "ToolTip": ("(sa(iiay)ss)", ("", [], self.tray.title, self.tray.hint.partition("\n")[2])),
            "ItemIsMenu": ("b", False),
            "Menu": ("o", MENU),
        }

    def entry(self, id: int) -> dict[str, tuple[str, Any]]:
        if id == 0:
            return {"children-display": ("s", "submenu")}
        text, action = self.items[id]
        if not text:
            return {"type": ("s", "separator")}
        more = {"children-display": ("s", "submenu")} if id in self.below else {}
        return more | {"label": ("s", text.replace("_", "__").replace("\t", "   ")), "enabled": ("b", bool(action))}

    def _press(self, id: int, event: str) -> None:
        if event == "clicked" and 0 < id < len(self.items) and callable(action := self.items[id][1]):
            _apart(action)

    def renew(self) -> list[Message]:
        """The server has another title or other addresses. What the desktop is told, so that it asks again."""
        self._number()
        self.version += 1
        item = DBusAddress(ITEM, interface="org.kde.StatusNotifierItem")
        return [
            new_signal(DBusAddress(MENU, interface="com.canonical.dbusmenu"), "LayoutUpdated", "ui", (self.version, 0)),
            new_signal(item, "NewTitle"),
            new_signal(item, "NewToolTip"),
        ]

    def answer(self, interface: str, name: str, given: tuple) -> tuple[str, tuple] | None:
        """The signature and the values. None: there is no such thing."""
        ids = range(len(self.items))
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
                known = given[0] in ids
                return "u(ia{sv}av)", (self.version, self._layout(*given[:2]) if known else (given[0], {}, []))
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
    over, changed = threading.Event(), threading.Event()
    tray.changed = changed.set

    def watch() -> None:
        tray.until_gone()
        over.set()

    threading.Thread(target=watch, daemon=True).start()
    while not over.is_set():
        try:
            if changed.is_set():
                changed.clear()
                for signal in shown.renew():
                    bus.send(signal)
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
