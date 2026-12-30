"""The icon beside the clock. No test puts one on the screen: what it does and what it answers a desktop is looked at without one."""

import json
import os
from dataclasses import replace

import psutil
import pytest
from jeepney import new_method_return
from jeepney.low_level import Header, HeaderFields, Message, MessageFlag, MessageType, Parser

from server import running, tray, tray_linux
from server.app import doors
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
    assert list(todo) == [
        "This computer\thttp://127.0.0.1:1",
        "Open in the browser",
        "Open the terminal",
        "Reload",
        "Exit",
    ]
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


def test_the_title_and_the_addresses(icon, monkeypatch):
    """They tell several servers apart, and can change while the icon is there."""
    opened, seen = [], []
    monkeypatch.setattr(tray.webbrowser, "open", opened.append)
    assert icon.hint == "CalHarness\n127.0.0.1:1"
    doors = [
        ["This computer", "http://127.0.0.1:1", True],
        ["Your network", "https://192.0.2.7:2", True],
        ["Shared links", "https://share.example.com", False],
    ]
    icon.write(title="Work & play", doors=doors)
    monkeypatch.setattr(tray.time, "sleep", lambda _: (icon.config.data_dir / running.ABOUT).unlink())
    icon.changed = lambda: seen.append(icon.title)
    icon.until_gone()
    assert seen == ["Work & play"] and icon.hint == "Work & play\n127.0.0.1:1"
    items = dict(icon.items())
    assert items["Work & play"] is None and items["Shared links\thttps://share.example.com"] is None
    items["Your network\thttps://192.0.2.7:2"]()
    assert opened == ["https://192.0.2.7:2"]
    icon.said["title"] = "x" * 200
    assert len(icon.hint) == 127  # More than that, and Windows shows no icon at all.


def test_which_addresses_are_told(tmp_path, monkeypatch):
    monkeypatch.setattr("server.app.in_network", lambda host: ["192.0.2.7"] if host == "0.0.0.0" else [host])
    plain = Config(data_dir=tmp_path, port=1)
    here = ("This computer", "http://127.0.0.1:1", True)
    assert doors(plain) == [here]
    assert doors(replace(plain, host="0.0.0.0")) == [here, ("Your network", "http://192.0.2.7:1", True)]
    everything = replace(
        plain,
        host="0.0.0.0",
        https=True,
        https_port=2,
        https_host="0.0.0.0",
        share_port=3,
        share_host="0.0.0.0",
        share_domain="share.example.com",
        share_https=True,
    )
    assert doors(everything, "a-b.trycloudflare.com") == [
        here,
        ("Your network, leads to HTTPS", "http://192.0.2.7:1", True),
        ("This computer", "https://localhost:2", True),
        ("Your network", "https://192.0.2.7:2", True),
        ("Shared links", "https://share.example.com", False),
        ("Shared links, for your proxy", "http://192.0.2.7:3", False),
        ("Shared links, Cloudflare", "https://a-b.trycloudflare.com", False),
    ]
    assert not any("Shared" in where for where, _, _ in doors(everything, proxied=False))  # The port was taken.


def test_restarting_and_building_the_page(icon, tmp_path, monkeypatch):
    called, asked, told, seen = [], [], [], []
    codes = [1, 0]
    word = tmp_path / running.WORD

    def build(command, stdout, **_):
        called.append(command[1:])
        seen.append([text for text, _ in icon.reloads()])
        stdout.write(b"\x1b[31mno pnpm\x1b[0m")
        return codes.pop(0)

    monkeypatch.setattr(tray.subprocess, "call", build)
    monkeypatch.setattr(tray, "sure", lambda text: asked.append(text) or len(asked) > 1)
    monkeypatch.setattr(tray, "tell", told.append)

    icon.write(temporary=1)  # It would be gone after a restart.
    icon.restart()
    assert "1 temporary chat." in asked[0] and not word.exists()
    icon.restart()
    assert word.read_text() == "restart"
    word.unlink()

    icon.write()
    icon.building = True
    icon._rebuild()  # Without its thread.
    assert "no pnpm" in told[0] and "\x1b" not in told[0] and not word.exists() and not icon.building
    icon.building = True
    icon._rebuild()
    assert word.read_text() == "restart" and len(told) == 1
    assert called[0][-1] == "--strict" and seen[0] == ["Restart now", "Building the page …"]

    monkeypatch.setattr(tray, "ROOT", tmp_path)  # A release has nothing to build.
    assert [text for text, _ in icon.reloads()] == ["Restart now"]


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
    assert [f.get("label", ("s", "-"))[1] for _, f in entries] == [
        text.replace("\t", "   ") or "-" for text, _ in icon.items()
    ]
    assert entries[0][1]["enabled"] == ("b", False)
    reload = next(id for id, f in entries if f.get("label") == ("s", "Reload"))
    _, (_, facts, more) = ask(MENU, "GetLayout", reload, -1, [])
    assert facts["children-display"] == ("s", "submenu")
    assert more[0][1][1]["label"] == ("s", "Restart now")
    ask(MENU, "Event", more[0][1][0], "clicked", ("i", 0), 0)
    assert done.pop() == "restart"
    _, (_, _, flat) = ask(MENU, "GetLayout", 0, 1, [])
    assert all(not deeper for _, (_, _, deeper) in flat)
    last = entries[-1][0]
    ask(MENU, "Event", last, "hovered", ("i", 0), 0)
    ask(MENU, "Event", 1, "clicked", ("i", 0), 0)  # Only a text.
    assert done == []
    ask(MENU, "Event", last, "clicked", ("i", 0), 0)
    ask("org.kde.StatusNotifierItem", "Activate", 0, 0)
    assert done == ["exit", "open_page"]
    assert shown.answer("org.kde.StatusNotifierItem", "Unknown", ()) is None

    icon.said["title"] = "At work"
    for signal in shown.renew():
        signal.serialise(serial=3)
    version, (_, _, below) = ask(MENU, "GetLayout", 0, -1, [])
    assert version == 2 and below[0][1][1]["label"] == ("s", "At work")
    assert ask("org.freedesktop.DBus.Properties", "Get", "org.kde.StatusNotifierItem", "Title") == (("s", "At work"),)


def test_the_icon_is_that_of_the_page():
    image = tray.picture(64)
    image.resize((256, 256), 0).save(SHOTS / "tray.png")
    assert image.getpixel((0, 0))[3] == 0  # The corner is round.
    assert image.getpixel((12, 32))[:3] == (224, 138, 80)
    assert image.getpixel((44, 32))[:3] == (255, 246, 236)
