"""The icon beside the clock. No test puts one on the screen: what it does and what it answers a desktop is looked at without one."""

import json
import os

import psutil
import pytest
from jeepney import new_method_return
from jeepney.low_level import Header, HeaderFields, Message, MessageFlag, MessageType, Parser

from server import running, tray, tray_linux
from server.config import Config

from .test_browser import SHOTS

MENU = "com.canonical.dbusmenu"


@pytest.fixture
def icon(tmp_path):
    said = {
        "pid": os.getpid(),
        "born": psutil.Process().create_time(),
        "url": "http://127.0.0.1:1",
        "ends": False,
        "busy": [],
        "code": "",
    }

    def write(**more):
        (tmp_path / running.ABOUT).write_text(json.dumps({**said, **more}))

    write()
    out = tray.Tray(Config(data_dir=tmp_path))
    out.write = write
    return out


def test_the_menu(icon, tmp_path, monkeypatch):
    opened, asked = [], []
    monkeypatch.setattr(tray.webbrowser, "open", opened.append)
    monkeypatch.setattr(tray, "sure", lambda text: asked.append(text) or len(asked) > 1)
    todo = {text: action for text, action in icon.items() if action}
    assert list(todo) == ["Open in the browser", "Open the terminal", "Exit"]
    todo["Open in the browser"]()
    icon.write(code="ABCD")
    todo["Open in the browser"]()
    assert opened == ["http://127.0.0.1:1", "http://127.0.0.1:1/#setup=ABCD"]

    # Work is not cut off by a click beside the right entry.
    icon.write(busy=["1 reply under way"])
    todo["Exit"]()
    assert "1 reply under way" in asked[0] and not (tmp_path / running.WORD).exists()
    todo["Exit"]()
    assert (tmp_path / running.WORD).read_text() == "stop"


def test_it_goes_with_the_server(icon, tmp_path, monkeypatch):
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        if len(slept) == 3:
            icon.write(born=1.0)  # The server restarts.
        if len(slept) == 6:
            icon.write()
        if len(slept) == 9:
            (tmp_path / running.ABOUT).unlink()

    monkeypatch.setattr(tray.time, "sleep", sleep)
    icon.until_gone()
    assert len(slept) == 9


def sent(signature, values):
    """Through the format of D-Bus and back, which refuses what does not fit the signature."""
    call = Message(Header(1, MessageType.method_call, MessageFlag(0), 1, 0, 1, {HeaderFields.sender: ":1.1"}), ())
    parser = Parser()
    parser.add_data(new_method_return(call, signature or None, values).serialise(serial=2))
    return parser.get_next_message().body


def test_what_a_linux_desktop_is_told(icon, monkeypatch):
    done = []
    monkeypatch.setattr(tray_linux, "_apart", lambda action: done.append(action.__name__))
    shown = tray_linux.Shown(icon)

    def ask(interface, name, *given):
        return sent(*shown.answer(interface, name, given))

    (facts,) = ask("org.freedesktop.DBus.Properties", "GetAll", "org.kde.StatusNotifierItem")
    assert facts["Menu"] == ("o", "/MenuBar") and facts["Status"] == ("s", "Active")
    assert [(w, h, len(p)) for w, h, p in facts["IconPixmap"][1]] == [(n, n, n * n * 4) for n in tray_linux.SIZES]
    assert ask("org.freedesktop.DBus.Properties", "Get", MENU, "Version") == (("u", 3),)

    _, (_, _, below) = ask(MENU, "GetLayout", 0, -1, [])
    entries = [(id, facts) for _, (id, facts, _) in below]
    assert [f.get("label", ("s", "-"))[1] for _, f in entries] == [text or "-" for text, _ in icon.items()]
    assert entries[0][1]["enabled"] == ("b", False)
    last = entries[-1][0]
    ask(MENU, "Event", last, "hovered", ("i", 0), 0)
    ask(MENU, "Event", 1, "clicked", ("i", 0), 0)  # Only a text.
    assert done == []
    ask(MENU, "Event", last, "clicked", ("i", 0), 0)
    ask("org.kde.StatusNotifierItem", "Activate", 0, 0)
    assert done == ["exit", "open_page"]
    assert shown.answer("org.kde.StatusNotifierItem", "Unknown", ()) is None


def test_the_icon_is_that_of_the_page():
    image = tray.picture(64)
    image.resize((256, 256), 0).save(SHOTS / "tray.png")
    assert image.getpixel((0, 0))[3] == 0  # The corner is round.
    assert image.getpixel((12, 32))[:3] == (224, 138, 80)
    assert image.getpixel((44, 32))[:3] == (255, 246, 236)
