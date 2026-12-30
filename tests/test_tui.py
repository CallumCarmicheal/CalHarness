"""The app in the terminal, against a real server and the fake model. The keys are pressed as a terminal gives them."""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from textual import events
from textual.widgets import Input

from server.app import create_app
from server.config import Config
from server.users import browser_of
from tui import ask as asking
from tui.__main__ import parser
from tui.app import Terminal
from tui.asking import AskCard
from tui.box import Box, Offers
from tui.chat import Chat, clean, path_of
from tui.client import Client as Connection
from tui.client import Failed, tidy_address
from tui.commands import Command, find, matching, read_slash
from tui.options import CHOICES, KEYS, Options
from tui.parts import Log, MessageView, Prose, Step
from tui.themes import THEMES, colours, contrast
from tui.windows import Line, Locked, Look, Menu, Palette, SignIn

from .conftest import MAIL, PASSWORD, Served, text_of
from .conftest import path_of as server_path

ROOT = Path(__file__).parent.parent
ASK = 'call user__ask_user {"question": "Which colour?", "choices": ["Red", "Blue"]}'


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Never the options and sessions of whoever runs the tests."""
    folder = tmp_path / "home"
    monkeypatch.setenv("CALHARNESS_TUI_HOME", str(folder))
    for name in ("CALHARNESS_URL", "CALHARNESS_CERTIFICATE"):
        monkeypatch.delenv(name, raising=False)
    return folder


class Screen:
    """The app with a keyboard."""

    def __init__(self, app: Terminal, pilot):
        self.app, self.pilot = app, pilot

    async def until(self, met: Callable[[], object], what: str = "it", most: float = 15) -> None:
        for _ in range(int(most / 0.03)):
            if met():
                return
            await asyncio.sleep(0.03)
        raise AssertionError(
            f"{what} did not come. On the screen:\n"
            + "\n".join(t.rstrip() for t in self.text().split("\n") if t.strip())
        )

    async def press(self, *keys: str) -> None:
        await self.pilot.press(*keys)

    async def write(self, text: str) -> None:
        self.app.query_one(Box).put(text)
        await self.pilot.pause()

    async def say(self, text: str) -> None:
        await self.write(text)
        await self.press("enter")

    def text(self) -> str:
        """What stands on the screen, as letters."""
        rows = self.app.screen._compositor.render_strips()
        return "\n".join(re.sub(r"[\u2500-\u259f]", " ", "".join(s.text for s in row if not s.control)) for row in rows)

    async def shows(self, text: str, most: float = 15) -> None:
        await self.until(lambda: text in self.text(), repr(text), most)

    async def done(self) -> None:
        await self.until(
            lambda: (
                self.app.chat.path
                and self.app.chat.path[-1]["role"] == "assistant"
                and not self.app.chat.running
                and not self.app.redraw.is_set()
            ),
            "the end of the reply",
        )
        await self.pilot.pause(0.1)


def play(client, story, size=(120, 36), signed_in=True, **given) -> None:
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})

    async def go() -> None:
        if hasattr(asyncio, "eager_task_factory"):  # As Textual does it in a real terminal, but not in a test.
            asyncio.get_running_loop().set_task_factory(asyncio.eager_task_factory)
        connection = Connection(client.base)
        if signed_in:
            await connection.sign_in(MAIL, PASSWORD)
        app = Terminal(connection, **given)
        async with app.run_test(size=size) as pilot:
            screen = Screen(app, pilot)
            if signed_in:
                await screen.until(lambda: app.live, "the connection")
                await pilot.pause()
            await story(screen)

    asyncio.run(go())


# --- without a screen ---


def test_the_colours_are_those_of_the_page():
    source = (ROOT / "web/src/themes.ts").read_text("utf-8")
    page = {
        i: (n, a, b)
        for i, n, a, b in re.findall(
            r'^\s+(\w+): theme\(\s*"([^"]+)",\s*"([0-9a-f ]+)",\s*"([0-9a-f ]+)"\s*\)', source, re.M
        )
    }
    assert page == THEMES and len(page) > 20
    for id in THEMES:
        for dark in (True, False):
            c = colours(id, dark)
            assert (
                contrast(c["text"], c["bg"]) >= 4.5
                and contrast(c["muted"], c["side"]) >= 4.4
                and contrast(c["accent"], c["side"]) >= 4.4
            ), (id, dark)


def test_a_slash_is_a_command_only_at_the_start():
    assert (
        read_slash("/model gemma") == ("model", "gemma")
        and read_slash("/") == ("", None)
        and read_slash("/forge:draw a cat") == ("forge:draw", "a cat")
    )
    assert all(read_slash(t) is None for t in ("/usr/bin", "and/or", " /model", "/ model", "hello"))
    known = [
        Command(n, "", t, slash=s)
        for n, t, s in (
            ("a", "Regenerate the last reply", ["retry", "regenerate"]),
            ("b", "Rename this chat", ["rename", "title"]),
            ("c", "New chat", ["new", "clear"]),
        )
    ]
    assert [c.id for c in matching(known, "re")] == ["b", "a"] or [c.id for c in matching(known, "re")] == ["a", "b"]
    assert [c.id for c in matching(known, "clear")] == ["c"] and [c.id for c in matching(known, "title")] == ["b"]
    assert [c.id for _, cs in find(known, "last reply") for c in cs] == ["a"]


def test_text_from_outside_gives_the_terminal_no_commands():
    assert clean("a\x1b]52;c;aGk=\x07b\x1b[31mc\x9b2J\u202ed\r\ne\tf") == "a]52;c;aGk=b[31mc2Jd\ne    f"


def test_the_state_of_a_chat_follows_the_events():
    def message(id, parent, role, text):
        return {
            "id": id,
            "parent_id": parent,
            "role": role,
            "status": "done",
            "parts": [{"type": "text", "text": text}],
        }

    chat = Chat()
    chat.take(
        {
            "type": "state",
            "chat": {"active_leaf_id": "d"},
            "messages": [
                message("a", None, "user", "x"),
                message("b", "a", "assistant", "one"),
                message("d", "a", "assistant", ""),
            ],
            "running": "d",
            "queue": [],
        }
    )
    assert [m["id"] for m in chat.path] == ["a", "d"]
    chat.take({"type": "delta", "message_id": "d", "index": 0, "kind": "text", "text": "Hel"})
    chat.take({"type": "delta", "message_id": "d", "index": 0, "kind": "text", "text": "lo"})
    chat.take(
        {"type": "part", "message_id": "d", "index": 2, "part": {"type": "tool", "status": "approval", "call_id": "1"}}
    )
    assert chat.path[-1]["parts"][0]["text"] == "Hello" and chat.waiting["call_id"] == "1"
    assert path_of([{"id": "a", "parent_id": "b"}, {"id": "b", "parent_id": "a"}], "a")  # A circle ends.


def test_addresses():
    assert (
        tidy_address("127.0.0.1:8765") == "http://127.0.0.1:8765"
        and tidy_address("https://Box.lan:8766/#/chat/1") == "https://box.lan:8766"
    )
    for bad in ("ftp://x", "http://me:secret@box", ""):
        with pytest.raises(Failed):
            tidy_address(bad)


def test_the_options_file(home):
    options = Options()
    options.set("theme", "nord")
    options.set("text_width", 90)
    text = options.file.read_text("utf-8")
    assert all(f"\n{key} = " in text for key in CHOICES) and all(f"\n{key} = " in text for key in KEYS)
    options.file.write_text(
        'theme = "nord"\ntext_width = 5\nnonsense = 1\n[keys]\nnew = "ctrl+t"\nstop = []\nfly = ["a"]\n', "utf-8"
    )
    again = Options()
    assert (
        again["theme"] == "nord"
        and again["text_width"] == 110
        and again.keys["new"] == ["ctrl+t"]
        and again.keys["stop"] == []
        and len(again.problems) == 3
    )
    options.file.write_text("theme = [", "utf-8")  # A file with a mistake is said, and never written over.
    broken = Options()
    with pytest.raises(OSError):
        broken.set("theme", "nord")
    assert broken.problems and options.file.read_text("utf-8") == "theme = ["


# --- on the screen ---


def test_signing_in_keeps_a_session_and_no_password(client, home):
    async def story(s: Screen):
        await s.until(lambda: isinstance(s.app.screen, SignIn), "the sign-in")
        s.app.screen.query_one("#login", Input).value = MAIL
        s.app.screen.query_one("#password", Input).value = "wrong one"
        s.app.screen.query_one("#password").focus()
        await s.press("enter")
        await s.until(lambda: s.app.screen.query_one("#problem").display, "the problem")
        assert s.app.screen.query_one("#password", Input).value == ""
        await s.press(*"open", "space", *"sesame", "enter")
        await s.until(lambda: s.app.live, "the connection")
        await s.shows("CalHarness")

    play(client, story, signed_in=False)
    kept = (home / "sessions.json").read_text("utf-8")
    assert PASSWORD not in kept and MAIL not in kept and client.base in kept
    if os.name != "nt":
        assert (home / "sessions.json").stat().st_mode & 0o777 == 0o600

    async def again(s: Screen):
        await s.until(lambda: s.app.live, "the kept session")
        await s.press("ctrl+p")
        await s.press(*"sign", "space", *"out", "enter")

    play(client, again, signed_in=False)
    assert json.loads((home / "sessions.json").read_text("utf-8")) == {}


def test_a_password_that_is_typed_at_once_never_shows(client):
    """As a password manager does it."""

    async def story(s: Screen):
        await s.until(lambda: isinstance(s.app.screen, SignIn), "the sign-in")
        for key in [*MAIL.replace("@", "\0").replace(".", "\1"), "tab", *PASSWORD]:
            name = {"\0": "at", "\1": "full_stop", " ": "space"}.get(key, key)
            s.app.post_message(
                events.Key(name, {"at": "@", "full_stop": ".", "space": " "}.get(name, key if len(key) == 1 else None))
            )
        await s.until(lambda: s.app.screen.query_one("#password", Input).value == PASSWORD, "the password")
        assert s.app.screen.query_one("#login", Input).value == MAIL and PASSWORD not in s.text()

    play(client, story, signed_in=False)


def test_the_list_of_sessions_says_terminal():
    assert (
        browser_of("CalHarness-Terminal (Windows)") == "Terminal on Windows"
        and browser_of("CalHarness-Terminal (Linux)") == "Terminal on Linux"
    )


def test_a_message_and_its_reply(client):
    async def story(s: Screen):
        await s.say("markdown please")
        await s.done()
        assert s.app.query_one(Box).text == "" and s.app.chat_id
        await s.until(lambda: len(s.app.chats) == 1, "the chat in the list")
        assert "markdown please" in s.text()
        await s.press("up")  # What was written before.
        assert s.app.query_one(Box).text == "markdown please"
        await s.press("down")
        assert s.app.query_one(Box).text == ""

    play(client, story)
    path = server_path(client.state(client.call("GET", "/api/chats")[0]["id"]))
    assert [m["role"] for m in path] == ["user", "assistant"] and text_of(path[1])


def test_stop_and_queue(client):
    async def story(s: Screen):
        await s.say("slow story")
        await s.until(lambda: s.app.chat.running and text_of(s.app.chat.path[-1]), "the reply")
        await s.say("afterwards")
        await s.until(lambda: s.app.chat.queue, "the queue")
        await s.shows("afterwards")
        await s.write("half a thought")
        await s.press("escape")
        await s.until(lambda: not s.app.chat.running, "the stop")
        assert s.app.query_one(Box).text == "half a thought"
        await s.shows("The queue waits")
        s.app.query_one(Box).put("")
        await s.press("ctrl+x", "u")
        await s.until(lambda: isinstance(s.app.screen, Palette), "the list")
        await s.press("enter")
        await s.until(lambda: not s.app.chat.queue, "the queue to go on")
        await s.done()

    play(client, story)


@pytest.mark.parametrize("keys, status", [("1", "done"), ("2", "done"), ("5", "denied")])
def test_allowing_and_refusing(client, tmp_path, keys, status):
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    client.wait_server("images")
    client.call("PUT", "/api/permissions", {"server": "images", "tool": "list_images", "policy": "ask"})

    async def story(s: Screen):
        await s.say("call images__list_images " + json.dumps({"folder": tmp_path.as_posix()}))
        await s.until(lambda: s.app.query(AskCard) and s.app.query_one("#ask-choices").has_focus, "the question")
        await s.press("1")  # So soon after it came, it was meant for something else.
        assert s.app.chat.waiting
        await asyncio.sleep(0.45)
        await s.press(keys)
        await s.done()
        assert not s.app.query(AskCard) and s.app.query_one(Box).has_focus

    play(client, story)
    state = client.state(client.call("GET", "/api/chats")[0]["id"])
    call = next(p for p in server_path(state)[-1]["parts"] if p["type"] == "tool")
    assert call["status"] == status
    assert (state["chat"]["overrides"].get("tool_policy") or {}) == (
        {"images": {"list_images": "allow"}} if keys == "2" else {}
    )


def test_who_is_writing_is_not_interrupted(client):
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    client.wait_server("images")
    client.call("PUT", "/api/permissions", {"server": "images", "tool": "list_images", "policy": "ask"})

    chat = client.new_chat(title="Here")

    async def story(s: Screen):
        await s.write("1 more th")
        await asyncio.to_thread(client.send, chat, "call images__list_images {}", False)
        await s.until(lambda: s.app.query(AskCard), "the question")
        await asyncio.sleep(0.5)
        await s.press("1", "enter")
        assert s.app.query_one(Box).has_focus and s.app.chat.waiting
        await s.until(lambda: s.app.chat.queue, "the message in the queue")
        await s.press("shift+tab")
        s.app.query_one("#ask-choices").focus()
        await s.press("6")
        await s.press(*"later", "enter")
        await s.until(lambda: not s.app.query(AskCard), "the answer")

    play(client, story, chat=chat)
    parts = [p for m in client.state(chat)["messages"] for p in m["parts"] if p["type"] == "tool"]
    assert parts[0]["status"] == "denied" and "later" in parts[0]["result"]


def test_a_question_of_the_model(client):
    client.call("PATCH", "/api/servers/user", {"enabled": True})
    client.wait_server("user")

    async def story(s: Screen):
        await s.say(ASK)
        await s.until(lambda: s.app.query(AskCard) and s.app.query_one(AskCard).has_focus_within, "the question")
        await s.shows("Which colour?")
        await asyncio.sleep(0.45)
        s.app.query_one("#ask-choices").focus()
        await s.press("1")
        await s.shows("Pick or write an answer first")
        s.app.query_one("#c0").focus()
        await s.press("down", "enter")
        await s.press("enter")
        await s.done()

    play(client, story)
    call = next(
        p
        for p in server_path(client.state(client.call("GET", "/api/chats")[0]["id"]))[-1]["parts"]
        if p["type"] == "tool"
    )
    assert call["status"] == "done" and any(o in json.dumps(call["answers"]) for o in ("Red", "Blue"))


def test_commands_with_a_slash(client):
    chat = client.new_chat(title="Old name")
    client.send(chat, "hello")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.press("slash", *"ren")
        assert s.app.query_one(Offers).display and "/rename" in s.text()
        await s.press("tab")
        assert s.app.query_one(Box).text == "/rename "
        await s.press(*"Better", "enter")
        await s.shows("Better")
        await s.press("slash", *"zzz", "enter")
        await s.until(
            lambda: any("no command /zzz" in str(n.message) for n in s.app._notifications), "the word about it"
        )
        assert s.app.query_one(Box).text == "/zzz"
        await s.press("ctrl+c")
        await s.press("slash", *"re", "escape")  # Puts the list away and leaves the text.
        assert not s.app.query_one(Offers).display and s.app.query_one(Box).text == "/re"
        await s.press("ctrl+c")
        await s.press("slash", *"retry", "enter")
        await s.until(lambda: len(s.app.chat.messages) == 3, "the new version")
        await s.done()
        await s.shows("version 2 of 2")
        await s.press("slash", *"fork", "enter")
        await s.until(lambda: s.app.chat_id not in (None, chat) and s.app.chat.info, "the copy")

    play(client, story, chat=chat)
    assert client.state(chat)["chat"]["title"] == "Better" and len(client.call("GET", "/api/chats")) == 2


def test_the_palette_finds_chats_and_messages(client):
    one, two = client.new_chat(title="About whales"), client.new_chat(title="About lamps")
    client.send(one, "a rare word: xylophone")

    async def story(s: Screen):
        await s.press("ctrl+p", *"whales", "enter")
        await s.until(lambda: s.app.chat_id == one and s.app.chat.path, "the chat")
        await s.press("ctrl+x", "n")
        assert s.app.chat_id is None
        await s.press("ctrl+p", "number_sign", *"xylo")
        await s.until(lambda: s.app.screen.rows, "the message")
        await s.press("enter")
        await s.until(lambda: s.app.chat_id == one, "the chat of the message")
        await s.press("alt+down")
        await s.until(lambda: s.app.chat_id == two, "the next chat")
        await s.press("f1")
        await s.shows("New temporary chat")

    play(client, story)


def test_a_locked_workspace_shows_nothing_before_its_password(client):
    place = client.call("POST", "/api/workspaces", {"name": "Quiet place"})
    client.call("PUT", f"/api/workspaces/{place['id']}/password", {"password": "let me in"})
    client.new_chat(title="A secret title", workspace_id=place["id"])
    client.call("POST", f"/api/workspaces/{place['id']}/lock")

    async def story(s: Screen):
        s.app.run_command("workspace")
        await s.shows("Locked")
        assert "secret title" not in s.text()
        await s.press(*"quiet", "enter")
        await s.shows("is locked")
        await s.press(*"wrong", "enter")
        await s.until(lambda: isinstance(s.app.screen, Line) and s.app.screen.note, "the problem")
        assert "wrong" not in s.text() and not any(c["title"] == "A secret title" for c in s.app.chats)
        await s.press(*"let", "space", *"me", "space", *"in", "enter")
        await s.shows("A secret title")
        s.app.run_command("lock")
        await s.until(lambda: "secret title" not in s.text() and s.app.workspace_id != place["id"], "the lock")

    play(client, story)


def test_locking_the_terminal(client):
    """Nothing is left on the screen or in it, and the password brings the same chat back."""
    chat = client.new_chat(title="A secret title")
    client.send(chat, "a secret message")

    async def story(s: Screen):
        def gone() -> bool:
            app = s.app
            kept = (
                f"{app.chats}{app.workspaces}{app.drafts}{app.kept_drafts}{app.chat.path}{app.main.query_one(Box).text}"
            )
            return "secret" not in s.text() + kept

        async def locked() -> None:
            await s.until(lambda: isinstance(s.app.screen, Locked) and s.app.focused, "the lock")
            assert gone()

        await s.shows("You said: a secret message")
        await s.write("a secret draft")
        s.app.tell("A secret title: waits for your answer")
        s.app.palette("")  # A window that is open does not stay above it.
        await s.pilot.pause()
        await s.press("escape", "alt+l")
        await locked()
        with pytest.raises(Failed):
            await s.app.client.call("GET", "/chats")
        s.app._lost(Failed("late", 401))  # A late answer does not ask twice.
        await s.press(*"wrong", "enter")
        await s.until(lambda: s.app.screen.query_one("#problem").display, "the problem")
        assert s.app.screen.query_one(Input).value == "" and gone()
        await s.press(*PASSWORD, "enter")
        await s.shows("You said: a secret message")
        await s.until(lambda: s.app.main.query_one(Box).text == "a secret draft", "the draft")
        assert s.app.chat_id == chat and len(s.app.screen_stack) == 1

        # By mouse, from the menu of the user, and then out of it by signing out.
        await s.pilot.click("#side-foot", offset=(2, 0))
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press("l")
        await locked()
        await s.until(lambda: s.app.screen.query_one("#out").region.width, "its place")
        await s.pilot.click("#out")
        await s.until(lambda: isinstance(s.app.screen, SignIn), "the sign-in")
        assert s.app.wanted is None and gone()

    play(client, story, chat=chat)


def test_leaving_a_locked_terminal_leaves_it_locked(client):
    async def story(s: Screen):
        await s.until(lambda: s.app.live, "the connection")
        s.app.run_command("lock-all")
        await s.until(lambda: isinstance(s.app.screen, Locked), "the lock")
        await s.press("escape")
        await s.until(lambda: not s.app.is_running, "the end")

    async def again(s: Screen):
        await s.until(lambda: isinstance(s.app.screen, Locked), "the lock, at the next start")

    play(client, story)
    play(client, again, signed_in=False)


def test_drafts_stay_with_their_chat(client):
    one, two = client.new_chat(title="One"), client.new_chat(title="Two")

    async def story(s: Screen):
        s.app.open(one)
        await s.write("for one")
        s.app.open(two)
        await s.pilot.pause()
        assert s.app.query_one(Box).text == ""
        s.app.open(one)
        await s.pilot.pause()
        assert s.app.query_one(Box).text == "for one"
        await s.press("ctrl+c")
        assert s.app.query_one(Box).text == "" and s.app.is_running
        await s.press("up")
        assert s.app.query_one(Box).text == "for one"

    play(client, story)


def test_new_lines_and_the_key_that_sends(client):
    async def story(s: Screen):
        box = s.app.query_one(Box)
        await s.press("a", "shift+enter", "b", "ctrl+j", "c", "backslash", "enter", "d")
        assert box.text == "a\nb\nc\nd"
        s.app.options.set("send", "ctrl")
        await s.press("enter", "e")
        assert box.text == "a\nb\nc\nd\ne" and not s.app.chat_id
        await s.press("ctrl+enter")
        await s.done()

    play(client, story)
    assert text_of(server_path(client.state(client.call("GET", "/api/chats")[0]["id"]))[0]) == "a\nb\nc\nd\ne"


SIZES = [(20, 6), (30, 8), (40, 12), (60, 15), (80, 24), (100, 30), (160, 45), (320, 90)]


def test_every_size_of_the_window(client):
    """Nothing may break, and one can always write, also after the size changed while a reply comes."""
    chat = client.new_chat(title="A chat with a rather long title that does not fit everywhere")
    client.send(chat, "markdown one")

    async def story(s: Screen):
        await s.done()
        await s.say("slow story")
        for width, height in [*SIZES, *reversed(SIZES)]:
            await s.pilot.resize_terminal(width, height)
            await s.pilot.pause(0.05)
            box = s.app.query_one(Box)
            assert box.region.height >= 1 and s.app.screen.region.contains_region(box.region), (
                width,
                height,
                box.region,
            )
            assert s.app.query_one("#status").region.bottom <= height
            assert all(len(row) <= width for row in s.text().split("\n"))
            assert s.app.query_one("#side").has_class("shown") == (width >= 100), width
            assert s.app.query_one("#right").has_class("shown") == (width >= 160), width
            # It takes all the room there is.
            assert box.region.right >= width - 2 - (34 if width >= 160 else 0), (width, box.region)
            for opened in (
                Look(s.app.options, lambda *_: None),
                Palette(s.app.commands()),
                Line("A title", note="A note"),
            ):
                s.app.push_screen(opened)
                await s.pilot.pause()
                field = opened.query("Input, OptionList").first()
                assert field.region.height >= 1 and opened.region.contains_region(field.region), (
                    width,
                    height,
                    type(opened).__name__,
                    field.region,
                )
                opened.dismiss(None)
                await s.pilot.pause()
        await s.press("escape")
        await s.until(lambda: not s.app.chat.running, "the stop")

    play(client, story, chat=chat)


def test_the_card_fits_small_windows(client):
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    client.wait_server("images")
    client.call("PUT", "/api/permissions", {"server": "images", "tool": "list_images", "policy": "ask"})

    async def story(s: Screen):
        await s.say("call images__list_images {}")
        await s.until(lambda: s.app.query(AskCard), "the question")
        for size in ((120, 40), (80, 24), (40, 14), (30, 10)):
            await s.pilot.resize_terminal(*size)
            await s.pilot.pause(0.1)
            choices, box = s.app.query_one("#ask-choices"), s.app.query_one(Box)
            assert s.app.screen.region.contains_region(choices.region) and choices.region.height >= 2, (
                size,
                choices.region,
            )
            assert s.app.screen.region.contains_region(box.region) and box.region.height, (size, box.region)
        await s.press("escape")
        await s.until(lambda: not s.app.chat.running, "the stop")

    play(client, story)


def test_a_long_chat_reads_on_where_one_was(client):
    chat = client.new_chat(title="Long")
    for n in range(20):
        client.send(chat, f"markdown number {n}")

    async def story(s: Screen):
        log = s.app.query_one(Log)
        await s.done()
        assert len(log.views) == Log.AT_ONCE and log.hidden == 16 and log.is_vertical_scroll_end
        await s.press("pageup", "pageup", "pageup")
        await s.pilot.pause()

        def top() -> MessageView:
            return next(v for v in log.views if v.virtual_region.bottom > log.scroll_y)

        reading = top()
        for width in (70, 140, 50, 120):  # The lines wrap anew, and one is still at the same message.
            await s.pilot.resize_terminal(width, 36)
            await s.pilot.pause(0.2)
            assert top() is reading, width
        at = log.scroll_y
        s.app.do("POST", f"/chats/{chat}/send", {"text": "slow story"})
        await s.until(lambda: s.app.chat.running and text_of(s.app.chat.path[-1]), "the reply")
        await asyncio.sleep(0.4)
        assert log.scroll_y == at  # A reply that comes does not pull the reader down.
        await s.press("escape")
        first = log.views[0]
        log.release_anchor()
        log.scroll_to(y=0, animate=False)
        await s.until(lambda: len(log.views) >= 40, "the older messages")
        await s.pilot.pause(0.3)
        assert first.virtual_region.y - log.scroll_y < 36 and log.scroll_y > 0
        await s.press("ctrl+end")
        await s.pilot.pause(0.1)
        assert log.is_vertical_scroll_end

    play(client, story, chat=chat)


def test_the_look_changes_at_once_and_is_kept(client):
    async def story(s: Screen):
        await s.press("ctrl+x", "t")
        await s.until(lambda: isinstance(s.app.screen, Look), "the look")
        before = s.app.get_css_variables()["bg"]
        await s.press("right")
        await s.pilot.pause()
        assert s.app.options["theme"] == next(iter(THEMES))
        s.app.screen._set("theme", "nord")
        s.app.screen._set("mode", "light")
        await s.pilot.pause(0.1)
        assert s.app.get_css_variables()["bg"] == colours("nord", False)["bg"] != before
        assert s.app.query_one("#log").styles.background.hex.lower() == colours("nord", False)["bg"]
        for key, (_, _, kind, _) in CHOICES.items():  # Each of them, with every value.
            for value in (
                kind
                if isinstance(kind, list) and key != "status"
                else [True, False]
                if kind is bool
                else list(kind)
                if isinstance(kind, tuple)
                else []
            ):
                s.app.screen._set(key, value)
                await s.pilot.pause()

    play(client, story)
    assert Options()["alert"] == "quiet"


def test_the_look_of_the_page_is_the_usual_one(client):
    client.call("PATCH", "/api/settings", {"appearance": {"theme": "nord", "mode": "light", "sendKey": "ctrl"}})

    async def story(s: Screen):
        assert s.app.look["bg"] == colours("nord", False)["bg"] and s.app.send_key == "ctrl"

    play(client, story)


def test_other_keys(client, home):
    home.mkdir()
    (home / "tui.toml").write_text('[keys]\nnew = ["f5"]\npalette = ["ctrl+x p"]\n', "utf-8")
    chat = client.new_chat(title="A")

    async def story(s: Screen):
        await s.press("alt+n")
        assert s.app.chat_id == chat
        await s.press("f5")
        assert s.app.chat_id is None
        await s.press("ctrl+x", "p")
        await s.until(lambda: isinstance(s.app.screen, Palette), "the palette")

    play(client, story, chat=chat)


def test_thoughts_unfold_and_commands_of_a_terminal_do_nothing(client):
    async def story(s: Screen):
        await s.say("long thoughts")
        await s.done()
        step = s.app.query(Step).first()
        assert not step.open and step.size.height == 1
        await s.press("ctrl+o")
        await s.pilot.pause()
        assert step.open and step.size.height > 1

    play(client, story)


def test_a_restart_of_the_server_loses_nothing(start_app, tmp_path):
    client = start_app()
    chat = client.new_chat(title="Here")
    client.send(chat, "hello")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.write("not sent yet")
        port = client.served.port
        await asyncio.to_thread(client.served.stop)
        await s.until(lambda: s.app.trouble, "the word that it is gone")
        await s.press("enter")
        await s.pilot.pause(0.2)
        assert s.app.query_one(Box).text == "not sent yet"
        client.served = Served(create_app(Config(data_dir=tmp_path, port=port, lm_home=tmp_path / "lm-studio")), port)
        await s.until(lambda: not s.app.trouble, "the connection again")

    play(client, story, chat=chat)


def test_the_picture_of_a_reply_in_markdown_is_drawn_in_the_colours_of_the_theme(client):
    async def story(s: Screen):
        await s.say("markdown")
        await s.done()
        assert s.app.query(Prose)
        assert "0178d4" not in s.app.export_screenshot().lower()  # The usual blue of Textual.

    play(client, story)


# --- for scripts ---


def run(client, *words: str, piped: str = "", monkeypatch=None, capsys=None) -> tuple[int, str, str]:
    monkeypatch.setattr(sys, "stdin", io.StringIO(piped))
    args = parser().parse_args(["ask", *words])

    async def go() -> int:
        connection = Connection(client.base)
        await connection.sign_in(MAIL, PASSWORD)
        try:
            return await asking.ask(connection, args, asking.words(args))
        finally:
            await connection.close()

    code = asyncio.run(go())
    said = capsys.readouterr()
    return code, said.out, said.err


def test_ask(client, monkeypatch, capsys):
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    code, out, _ = run(client, "markdown", piped="from a pipe", monkeypatch=monkeypatch, capsys=capsys)
    assert code == 0 and out.strip() and client.call("GET", "/api/chats") == []
    code, out, _ = run(client, "--json", "--save", "markdown", monkeypatch=monkeypatch, capsys=capsys)
    found = json.loads(out)
    assert (
        code == 0
        and found["status"] == "done"
        and text_of(server_path(client.state(found["chat"]))[-1]) == found["text"]
    )
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    client.wait_server("images")
    client.call("PUT", "/api/permissions", {"server": "images", "tool": "list_images", "policy": "ask"})
    code, out, err = run(client, "--json", "call images__list_images {}", monkeypatch=monkeypatch, capsys=capsys)
    assert json.loads(out)["not_allowed"] == 1 and "Not allowed: list_images" in err


def test_the_command_line(client, home):
    def start(*words: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "tui", "--server", client.base, *words],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            stdin=subprocess.DEVNULL,
            timeout=40,
            check=False,
        )

    assert (asked := start("ask", "hello")).returncode == 2 and "calharness login" in asked.stderr
    assert (bare := start()).returncode == 1 and "needs a terminal" in bare.stderr
    assert (told := start("--help")).returncode == 0 and "serve" in told.stdout and "web" in told.stdout
    gone = subprocess.run(
        [sys.executable, "-m", "tui", "ask", "hello", "--server", "http://127.0.0.1:9"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=40,
        check=False,
    )
    assert gone.returncode == 1 and "does not answer" in gone.stderr and "Traceback" not in gone.stderr


def test_it_takes_nothing_from_the_server_code():
    for file in (ROOT / "tui").glob("*.py"):
        assert not re.search(r"^\s*(from|import) server\b", file.read_text("utf-8"), re.M), file
