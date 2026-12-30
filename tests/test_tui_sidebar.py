"""The lists at both sides of the chat in the terminal. Every part by keyboard, and the same by mouse."""

from __future__ import annotations

import json
import sqlite3
import time

from textual.geometry import Offset
from textual.widgets import Input, Static

from tui.box import Box
from tui.sidebar import OFFLINE, age, day_of, listed, marked
from tui.windows import Choose, Line, Menu, Palette, SignIn

from .conftest import MAIL, PASSWORD, free_port
from .test_tui import Screen, home, play

NOW = time.mktime((2026, 12, 23, 15, 0, 0, 0, 0, -1)) * 1000  # A Wednesday.
HOUR, DAY = 3600_000, 24 * 3600_000


def chat(id: str, ago: float = 0, **more) -> dict:
    return {
        "id": id,
        "title": id,
        "workspace_id": "w",
        "parent_id": None,
        "pinned": 0,
        "updated_at": NOW - ago,
        "created_at": NOW - ago,
        "mount_id": None,
        "folder_id": None,
        **more,
    }


def rows(s: Screen, id: str = "#list") -> list[str]:
    return [r.id for r in s.app.in_rows.get(id, []) if r.id]


def at(s: Screen) -> str:
    return s.app.chosen_in_list()


async def to(s: Screen, id: str, key: str = "down") -> None:
    for _ in range(60):
        if at(s) == id:
            return
        await s.press(key)
    raise AssertionError(f"{id} is not there:\n{s.text()}")


async def asked(s: Screen, words: str) -> None:
    """Gives a window what it asks for."""
    await s.until(lambda: len(s.app.screen_stack) > 1 and s.app.screen.query(Input), "the question")
    s.app.screen.query_one(Input).value = words
    await s.press("enter")


async def click(s: Screen, words: str, button: int = 1, inside: str = "#list") -> None:
    """Where these words stand."""
    await s.shows(words)
    area = s.app.main.query_one(inside).region
    for y, row in enumerate(s.text().split("\n")):
        if area.y <= y < area.bottom and (x := row.find(words, area.x)) >= 0 and x < area.right:
            return await s.pilot.click(offset=Offset(x + 1, y), button=button) and None
    raise AssertionError(f"{words} is not in {inside}")


def agents_of(client, folder, chat: str, *names: str) -> list[str]:
    """Chats that a model would have started."""
    made = [client.new_chat(title=n) for n in names]
    with sqlite3.connect(folder / "chat.db", timeout=20) as db:
        for id in made:
            db.execute("UPDATE chats SET parent_id = ? WHERE id = ?", (chat, id))
    return made


# --- without a screen ---


def test_how_long_ago_and_below_which_day():
    assert [age(NOW - x, NOW) for x in (-5, 59_000, 60_000, HOUR, DAY - 1, DAY, 400 * DAY)] == [
        "now",
        "now",
        "1m",
        "1h",
        "23h",
        "1d",
        "1y",
    ]
    assert [day_of(chat("c", x), NOW) for x in (0, 16 * HOUR, 40 * HOUR, 8 * DAY, 40 * DAY)] == [
        "Today",
        "Yesterday",
        "Last 7 days",
        "Last 30 days",
        "Older",
    ]
    assert [day_of(chat("c", x), NOW, True) for x in (0, 40 * HOUR, 4 * DAY, 40 * DAY)] == [
        "Today",
        "This week",
        "This month",
        "Earlier",
    ]
    assert day_of(chat("c", DAY, temporary=1), NOW) == "Not saved"


def test_the_rows_of_the_list():
    def folder(id, mount=None, parent=None):
        return {"id": id, "name": id, "mount_id": mount, "parent_id": parent}

    w = {
        "id": "w",
        "mounts": [{"id": "m", "name": "m", "path": "/m"}],
        "folders": [folder("a"), folder("b", None, "a")],
    }
    many = [chat(f"x{n}", n, parent_id="day") for n in range(5)]
    chats = [
        chat("in", folder_id="b"),
        chat("on", mount_id="m"),
        chat("day", DAY),
        chat("top", pinned=1),
        chat("lost", parent_id="gone"),
        *many,
    ]

    def short(**k):
        return [
            (r.kind, r.text, r.deep)
            for r in listed(
                w, chats, **{"recent": False, "folded": set(), "agents_open": {}, "current": None, "now": NOW, **k}
            )
        ]

    assert short() == [
        ("head", "Pinned", 0),
        ("chat", "top", 0),
        ("head", "Mounts", 0),
        ("place", "m", 0),
        ("chat", "on", 1),
        ("head", "Folders", 0),
        ("place", "a", 0),
        ("place", "b", 1),
        ("chat", "in", 2),
        ("head", "Today", 0),
        ("chat", "lost", 0),
        ("head", "Yesterday", 0),
        ("chat", "day", 0),
    ]
    assert (
        ("chat", "in", 2) not in short(folded={"head:Folders"})
        and ("place", "a", 0) not in short(folded={"head:Folders"})
        and ("head", "Today", 0) in short(folded={"head:Folders"})
    )

    # Three at most, also when one of the others is open, and those at work show by themselves.
    def names(**k):
        return [r[1] for r in short(**k) if r[0] in ("agent", "more")]

    assert names(current="day") == ["x2", "x1", "x0", "See all 5"] and names(current="x4") == [
        "x4",
        "x1",
        "x0",
        "See all 5",
    ]
    assert (
        names(current="day", agents_open={"day": False}) == [] and names(agents_open={"day": True})[-1] == "See all 5"
    )
    many[0]["under"] = "x2"  # One that x2 asked stands below it, a little to the right.
    assert [(r[1], r[2]) for r in short(current="day") if r[0] == "agent"] == [("x2", 0), ("x0", 1), ("x1", 0)]
    many[3]["running"] = True
    assert names() == ["x3"] and names(agents_open={"day": False}) == []
    assert [r[1] for r in short(recent=True) if r[0] == "head"] == ["Today", "This week"]
    assert [r.kind for r in listed(w, [chat("one")], False, set(), {}, None, NOW, dated=False)][-2:] == [
        "head",
        "chat",
    ] and listed(None, chats, False, set(), {}, None, NOW) == []


def test_a_word_that_was_found_is_in_the_line():
    line = marked("a long text before it and then the tomato comes", ["TOMATO"], 20, "$accent")
    assert (
        "tomato" in line.plain
        and line.cell_length <= 20
        and any(line.plain[s.start : s.end] == "tomato" for s in line.spans)
    )
    assert (
        marked("(a+", ["(a+"], 20, "$accent").plain == "(a+"
        and marked("anything", [], 20, "$accent").plain == "anything"
    )


# --- with one ---


def test_all_of_it_by_keyboard(client, home, tmp_path):
    old, new = client.new_chat(title="Tomatoes"), client.new_chat(title="Beans")
    client.send(old, "how much water")
    one, two = agents_of(client, tmp_path, old, "Reads the soil", "Asks the sky")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.shows("Ctrl+B to focus the sidebar")
        await s.press("ctrl+b")
        assert at(s) == old
        await s.shows("n new  w workspace")  # The keys stand there while it has them.
        assert {"head:Today", old, one, two, new} == set(rows(s))
        await s.press("left")
        await s.until(lambda: one not in rows(s), "the fold")
        await s.press("right")
        await s.until(lambda: one in rows(s), "the agents")
        await to(s, two)
        await s.press("left")
        assert at(s) == old
        await s.press("left", "left")
        assert at(s) == "head:Today"
        await s.press("enter")
        await s.until(lambda: rows(s) == ["head:Today"], "the folded day")
        assert json.loads((home / "folds.json").read_text("utf-8"))["agents"] == {old: False}
        await s.press("right", "r")
        await s.until(lambda: rows(s)[0] == "recent:Today", "the last used")
        assert s.app.options["chats_view"] == "recent" and 'chats_view = "recent"' in s.app.options.file.read_text(
            "utf-8"
        )
        # Up through all that is above it, and down again.
        await s.press("home")
        for id in ("side-view", "side-find", "side-place", "side-top"):
            await s.press("up")
            assert s.app.main.focused.id == id
        await s.press("down")
        await s.press("enter")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the workspaces")
        await s.press("escape", "slash")
        assert s.app.main.focused.id == "side-find"
        await s.press(*"water")
        await s.until(lambda: f"hit:{old}" in rows(s) and len(rows(s)) == 3, "what was found")
        await s.press("enter", "down", "enter")
        await s.until(lambda: s.app.main.focused is s.app.main.query_one(Box), "the message box")
        await s.press("ctrl+x", "b", "slash", "escape")
        assert s.app.looked_for == ""
        await s.press("escape")
        assert s.app.main.focused is s.app.main.query_one(Box)
        await s.press("ctrl+b", "h")
        assert not s.app.shown_list() and "≡" in s.text().split("\n")[0]
        await s.press("ctrl+b", "n")
        await s.until(lambda: s.app.chat_id is None, "a new chat")

    play(client, story, chat=old)
    # What was folded stays so.
    kept = json.loads((home / "folds.json").read_text("utf-8"))
    assert kept == {"places": [], "agents": {old: False}}


def test_the_same_by_mouse(client, tmp_path):
    old, new = client.new_chat(title="Tomatoes"), client.new_chat(title="Beans")
    client.send(old, "hello")
    (one,) = agents_of(client, tmp_path, old, "Reads the soil")

    async def story(s: Screen):
        await s.shows("Reads the soil")
        await click(s, "◆1")
        await s.until(lambda: one not in rows(s), "the fold")
        assert s.app.chat_id == old
        await click(s, "◆1")
        await click(s, "Reads the soil")
        await s.until(lambda: s.app.chat_id == one, "the sub-agent")
        await click(s, "Today")
        await s.until(lambda: "head:Today" in rows(s) and new not in rows(s), "the folded day")
        await click(s, "Today")
        await click(s, "Recent", inside="#side-view")
        await s.until(lambda: rows(s)[0] == "recent:Today", "the last used")
        await click(s, "Beans", button=3)
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        assert s.app.screen.heading == "Beans"
        await s.press("escape")
        await click(s, "Home", inside="#side-place")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the workspaces")
        assert "2 chats" in s.text()
        await s.press("escape")
        await click(s, "Hide", inside="#side-top")
        await s.until(lambda: not s.app.shown_list(), "no list")
        await s.pilot.click("#title", offset=(2, 0))
        await s.shows("« Hide")
        await click(s, "Settings", inside="#side-foot")
        await s.until(lambda: s.app.page and s.app.page.title == "Settings", "the settings")
        await click(s, "New chat", inside="#side-top")
        await s.until(lambda: s.app.chat_id is None and not s.app.pages, "a new chat")

    play(client, story, chat=old)


def test_the_keys_that_go_into_them_and_hide_them(client, home):
    home.mkdir(parents=True)
    (home / "tui.toml").write_text(
        '[keys]\nchats = ["ctrl+b", "ctrl+x ["]\nright = ["alt+b", "ctrl+x ]"]\n', "utf-8"
    )  # As an older version wrote it.
    chat = client.new_chat(title="Tomatoes")

    async def story(s: Screen):
        box = s.app.main.query_one(Box)
        await s.shows("Ctrl+B to focus the sidebar")
        await s.press("ctrl+b", "ctrl+b")
        assert s.app.main.focused is box and s.app.shown_list()  # The same key goes back and hides nothing.
        await s.press("ctrl+b", "h")
        assert not s.app.shown_list() and s.app.main.focused is box
        assert s.app.options["chats"] == "hidden" and 'chats = "hidden"' in s.app.options.file.read_text("utf-8")
        # It stays hidden, and lies over the chat for as long as one is in it.
        await s.shows("Ctrl+B chats")
        await s.press("ctrl+b")
        await s.shows("h keep open")
        assert s.app.floating and at(s) == chat and s.app.main.query_one("#main").region.x == 0
        await s.press("escape")
        await s.until(lambda: not s.app.shown_list(), "the chat alone")
        assert s.app.main.focused is box and s.app.options["chats"] == "hidden"
        await s.press("ctrl+b", "slash")
        await s.until(lambda: s.app.main.focused.id == "side-find", "the search")
        await s.press("escape", "ctrl+b", "h")
        assert s.app.shown_list() and not s.app.floating
        await s.press("h")
        assert not s.app.shown_list()
        await s.press("ctrl+b", "h")
        await s.shows("h hide")
        assert s.app.shown_list() and s.app.options["chats"] == "shown"
        assert at(s) == chat
        await s.press("alt+b")
        await s.shows("H  Hide »")
        assert s.app.main.focused.id == "right-list"
        await s.press("alt+b")
        await s.shows("Alt+B")
        assert s.app.main.focused is box and s.app.shown_list(True)
        await s.press("alt+b", "h")
        assert not s.app.shown_list(True) and s.app.shown_list()
        for key, right in (("left_square_bracket", False), ("right_square_bracket", True)):
            before = s.app.shown_list(right)
            for now in (not before, before):
                await s.press("ctrl+x", key)
                assert s.app.shown_list(right) is now
        await s.press("escape", *"ha")
        assert box.text == "ha"  # In the message letters are letters.
        await click(s, "focus the sidebar", inside="#side-hint")
        await s.shows("n new  w workspace")
        await click(s, "hide", inside="#side-hint")
        await s.until(lambda: not s.app.shown_list(), "no list")

    play(client, story, chat=chat)


def test_menus_of_the_workspace_and_of_a_chat(client):
    chat = client.new_chat(title="Tomatoes")
    client.send(chat, "hello")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.press("ctrl+x", "b", "m")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press("f")
        await s.until(lambda: s.app.chat_id != chat, "the copy")
        await s.press("ctrl+x", "b", "w", "f")
        await asked(s, "Garden")
        await s.shows("▾ Garden")
        assert "Folders" in s.text()
        await s.press("w", "w")
        await asked(s, "Second")
        await s.until(lambda: s.app.workspace["name"] == "Second", "the other one")
        await s.shows("No chats yet")
        s.app.main.query_one("#list").focus()
        await s.press("w", "2")
        await s.until(lambda: s.app.workspace["name"] == "Home", "the first")

    play(client, story, chat=chat)


def test_the_list_at_the_right(client, tmp_path):
    chat = client.new_chat(title="Tomatoes")
    client.send(chat, "hello")
    (one,) = agents_of(client, tmp_path, chat, "Reads the soil")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        assert not s.app.shown_list(True)
        await s.press("alt+b")
        await s.until(lambda: one in rows(s, "#right-list"), "the sub-agent")
        await to(s, "go:library")
        await s.press("enter")
        await s.until(lambda: s.app.page and s.app.page.title == "Library", "the Library")
        await s.press("escape", "ctrl+x", "b")
        assert at(s) == chat
        await s.press("ctrl+x", "b")
        await to(s, "go:agents")
        await s.press("enter")
        await s.until(lambda: s.app.page and s.app.page.title == "Sub-agents", "their page")
        await click(s, "Reads the soil", inside="#right-list")
        await s.until(lambda: s.app.chat_id == one and not s.app.pages, "the sub-agent")
        await s.until(lambda: chat in rows(s, "#right-list"), "the way back")
        # The rows come one after the other, and a click must not meet the heading that stood there before.
        before = ""
        while before != (before := s.text()):
            await s.pilot.pause(0.3)
        await click(s, "All", inside="#right-list") if "All of them" in s.text() else await click(
            s, "Nothing runs", inside="#right-list"
        )
        await s.until(lambda: s.app.page and s.app.page.title == "Tasks", "the tasks")
        await click(s, "Hide", inside="#right-top")
        await s.until(lambda: not s.app.shown_list(True), "no list")
        await s.pilot.resize_terminal(76, 24)
        await s.press("escape", "alt+b")
        await s.until(
            lambda: s.app.main.query_one("#right").has_class("over") and not s.app.main.query_one("#main").display,
            "all of the window",
        )
        await s.press("escape")
        await s.until(
            lambda: s.app.main.query_one("#main").display and s.app.main.focused is s.app.main.query_one(Box),
            "the chat",
        )

    play(client, story, chat=chat)


def test_the_model_server_does_not_answer(client):
    client.new_chat(title="One")

    async def story(s: Screen):
        async def look():
            s.app._take_status(await s.app.client.call("GET", "/status"))
            s.app.say()
            await s.pilot.pause()

        await s.until(lambda: rows(s), "the list")
        assert OFFLINE not in s.text()
        address = client.call("GET", "/api/settings")["lmstudio_url"]
        client.call("PATCH", "/api/settings", {"lmstudio_url": f"http://127.0.0.1:{free_port()}/v1"})
        await look()
        await s.shows(OFFLINE)
        assert s.text().count(OFFLINE) == 1
        await click(s, OFFLINE, inside="#side-offline")
        await s.shows("Settings › Model server")
        s.app.back_to(0)
        await s.press("ctrl+b")
        await s.shows("o model server")
        await s.press("o")
        await s.shows("Settings › Model server")
        s.app.back_to(0)
        await s.press("ctrl+x", "left_square_bracket")
        await s.until(lambda: not s.app.shown_list(), "the list to be gone")
        s.app.say()
        await s.shows(OFFLINE)  # Now in the bottom line.
        client.call("PATCH", "/api/settings", {"lmstudio_url": address})
        await look()
        await s.until(lambda: OFFLINE not in s.text(), "the end of it")

    play(client, story)


def test_a_locked_workspace_shows_nothing(client):
    client.new_chat(title="Secret plans")
    w = client.call("GET", "/api/workspaces")["workspaces"][0]["id"]
    client.call("PUT", f"/api/workspaces/{w}/password", {"password": "open it now", "current": ""})
    client.call("POST", f"/api/workspaces/{w}/lock", {})

    async def story(s: Screen):
        await s.pilot.pause(0.3)
        s.app.workspace_id = w
        s.app.open(None)
        await s.pilot.pause(0.3)
        assert "Secret plans" not in s.text() and rows(s) == ["unlock"]
        s.app.main.query_one("#list").focus()
        await s.press("w")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the workspaces")
        assert "locked" in s.text() and "1 chat" not in s.text()
        await s.press("escape", "home", "enter")
        await asked(s, "open it now")
        await s.shows("Secret plans")

    play(client, story)


def test_a_workspace_that_locks_itself_hides_the_open_chat(client):
    chat = client.new_chat(title="Secret plans")
    client.send(chat, "the hidden cellar")
    w = client.call("GET", "/api/workspaces")["workspaces"][0]["id"]

    async def story(s: Screen):
        await s.shows("the hidden cellar")
        await s.app.client.call("PUT", f"/workspaces/{w}/password", {"password": "open it now", "current": ""})
        await s.app._look_at_places()
        box = s.app.main.query_one(Box)
        box.insert("half a thought")
        await s.press("ctrl+x", "t")  # A window is open over it.
        await s.until(lambda: len(s.app.screen_stack) == 2, "the window")
        # As after some minutes away: the server locks it, and nobody here asked for that.
        await s.app.client.call("POST", f"/workspaces/{w}/lock")
        await s.until(lambda: isinstance(s.app.screen, Line), "the question for the password")
        await s.pilot.pause(0.3)
        assert len(s.app.screen_stack) == 2 and s.app.chat_id is None and box.text == ""
        for secret in ("hidden cellar", "Secret plans", "half a thought"):
            assert secret not in s.text() and secret not in "".join(str(x.render()) for x in s.app.main.query(Static))
        await asked(s, "open it now")
        await s.shows("the hidden cellar")
        await s.until(lambda: s.app.chat_id == chat and box.text == "half a thought", "the chat and its draft")

    play(client, story, chat=chat)


def test_two_users_at_one_terminal(client, home):
    client.new_chat(title="Of the first")
    client.call("POST", "/api/users", {"name": "Second", "email": "second@example.com", "password": "another sesame"})

    async def sign_in(s: Screen, login: str, password: str) -> None:
        await s.until(lambda: isinstance(s.app.screen, SignIn), "the sign-in")
        s.app.screen.query_one("#login", Input).value = login
        s.app.screen.query_one("#password", Input).value = password
        s.app.screen.query_one("#password").focus()
        await s.press("enter")
        await s.until(lambda: s.app.live, "the connection")

    async def story(s: Screen):
        await s.shows("Of the first")
        first = s.app.me["id"]
        await s.press("ctrl+x", "b", "u", "w")
        await s.until(lambda: isinstance(s.app.screen, Choose), "the question")
        await s.press("down", "enter")
        await sign_in(s, "second@example.com", "another sesame")
        assert (
            s.app.me["name"] == "Second"
            and "Of the first" not in s.text()
            and [x["id"] for x in s.app.waiting] == [first]
        )
        s.app.main.query_one("#list").focus()
        await s.press("u", "1")
        await s.until(lambda: isinstance(s.app.screen, Choose), "the question")
        await s.press("enter")  # The second is signed out.
        await s.until(lambda: s.app.live and s.app.me.get("id") == first, "the first again")
        await s.shows("Of the first")
        assert s.app.waiting == []
        await s.press("ctrl+x", "b", "u", "o")
        await s.until(lambda: json.loads((home / "sessions.json").read_text("utf-8")) == {}, "the end of the session")

    play(client, story)
    kept = (home / "sessions.json").read_text("utf-8")
    assert json.loads(kept) == {} and PASSWORD not in kept and MAIL not in kept


def test_a_hidden_list_lies_over_the_chat_until_something_is_done(client):
    one, two = client.new_chat(title="Tomatoes"), client.new_chat(title="Beans")

    async def story(s: Screen):
        box, side = s.app.main.query_one(Box), s.app.main.query_one("#side")

        async def gone(what: str) -> None:
            await s.until(lambda: not s.app.shown_list() and not side.region.width, f"the end of it after {what}")

        s.app.options.set("chats", "hidden")
        s.app.fit()
        await gone("the option")
        width = s.app.main.query_one("#main").region.width
        # By mouse: the bottom line, the parts of the list, and a click beside it.
        await click(s, "Ctrl+B chats", inside="#status")
        await s.until(lambda: s.app.floating, "the list")
        await click(s, "Recent", inside="#side-view")
        await s.until(lambda: s.app.is_recent, "the other view")
        await click(s, "Beans", button=3)
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press("escape")
        await s.pilot.pause(0.2)
        assert s.app.floating and s.app.main.query_one("#main").region.width == width  # The chat does not move.
        await s.pilot.click(offset=Offset(90, 10))
        await gone("a click beside it")
        await s.press("ctrl+b")
        await click(s, "Beans")
        await s.until(lambda: s.app.chat_id == two, "the chat")
        await gone("choosing a chat")
        # By keyboard: opening, a page, something out of a menu.
        await s.press("ctrl+b")
        await to(s, one)
        await s.press("enter")
        await s.until(lambda: s.app.chat_id == one, "the other chat")
        await gone("Enter")
        await s.press("ctrl+b", "s")
        await s.until(lambda: s.app.pages, "the settings")
        await gone("the settings")
        await s.press("escape", "ctrl+b", "m")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press("r")
        await gone("the menu")
        await s.press("escape", "ctrl+b", "tab")
        await s.press(*["shift+tab"] * 9)
        await gone("Tab out of it")
        assert s.app.main.focused is box and s.app.options["chats"] == "hidden"
        # In a narrow window it takes all of it, and goes the same way.
        await s.pilot.resize_terminal(60, 24)
        await s.until(lambda: s.app.size.width == 60, "the size")
        await s.press("ctrl+b")
        await s.until(lambda: side.region.width == 60, "all of it")
        await s.press("escape")
        await gone("Esc")
        assert s.app.main.query_one("#main").display

    play(client, story, chat=one)


def test_the_hidden_list_comes_at_the_open_chat(client):
    first = client.new_chat(title="The oldest")
    for n in range(40):
        client.new_chat(title=f"Number {n}")

    async def story(s: Screen):
        s.app.options.set("chats", "hidden")
        s.app.fit()
        await s.until(lambda: not s.app.shown_list(), "the chat alone")
        for _ in range(2):  # Also when it was somewhere else the last time.
            await s.press("ctrl+b")
            await s.until(lambda: "The oldest" in s.text().split("\n", 3)[3] and at(s) == first, "the open chat")
            await s.pilot.pause(0.3)
            assert "The oldest" in s.text().split("\n", 3)[3] and at(s) == first
            await s.press(*["up"] * 30, "escape")

    play(client, story, chat=first)
