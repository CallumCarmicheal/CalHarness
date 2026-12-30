"""The first start of a new CalHarness in the terminal: the account, the model server, the look."""

from __future__ import annotations

import asyncio

import pytest
from textual.widgets import Input, OptionList

from server.app import create_app
from server.config import Config
from tui.app import Terminal
from tui.client import Client as Connection
from tui.options import Options
from tui.themes import THEMES
from tui.welcome import Welcome, problem_of

from .conftest import MAIL, PASSWORD, Served, free_port
from .test_tui import Screen, home


def start(fake, tmp_path, story, size=(120, 36), options=None, before=None) -> None:
    """With a server nobody has used yet. There is a code to type, as on another computer."""
    port = free_port()
    served = Served(create_app(Config(data_dir=tmp_path, port=port, lm_home=tmp_path / "lm")), port)
    if before:
        before(served)

    async def go() -> None:
        app = Terminal(Connection(f"http://127.0.0.1:{port}"), options=options)
        async with app.run_test(size=size) as pilot:
            s = Screen(app, pilot)
            await s.until(lambda: isinstance(app.screen, Welcome) and app.focused, "the welcome")
            await story(s, served.app.state.api.users.code, f"http://127.0.0.1:{fake.port}/v1")

    try:
        asyncio.run(go())
    finally:
        served.stop()


def box(s: Screen, id: str) -> Input:
    return s.app.screen.query_one(f"#{id}", Input)


async def account(s: Screen, code: str) -> None:
    for id, value in (
        ("code", code),
        ("name", "Ada Smith"),
        ("login", MAIL),
        ("password", PASSWORD),
        ("again", PASSWORD),
    ):
        box(s, id).value = value
    box(s, "again").focus()
    await s.press("enter")
    await s.until(lambda: s.app.screen.step == 1, "the models")


def test_the_first_start_by_keyboard(fake, tmp_path, home):
    async def story(s: Screen, code: str, address: str):
        await s.shows("Welcome to CalHarness")
        # Enter goes to the next one, the arrows go back and forth.
        await s.press(*code.replace("-", ""), "enter", *"Ada", "space", *"Smith", "enter", *"nobody", "enter")
        for word in (PASSWORD, PASSWORD + "x"):
            await s.press(*("space" if c == " " else c for c in word), "enter")
        await s.shows("Give an email address")
        assert s.app.focused is box(s, "login")
        box(s, "login").value = MAIL
        await s.press("down", "down", "enter")
        await s.shows("The two passwords are not the same")
        assert PASSWORD not in s.text() and s.app.focused is box(s, "again")
        await s.press(*("space" if c == " " else c for c in PASSWORD), "enter")  # In place of the wrong one.
        await s.until(lambda: s.app.screen.step == 1, "the models")
        assert not box(s, "password").value and not box(s, "again").value

        # One that does not answer, then the right one.
        await s.until(lambda: box(s, "address").value, "the usual address")
        box(s, "address").value = f"http://127.0.0.1:{free_port()}/v1"
        await s.shows("Enter checks this address")
        await s.press("enter")
        await s.until(lambda: "✗" in s.text(), "that nothing answers")
        await s.shows("Do this later")
        box(s, "address").value = address
        await s.press("enter")
        await s.shows("Connected to")
        await s.until(lambda: s.app.focused.id == "first-next", "Next")
        await s.press("enter")

        # The look shows at once, behind the window too.
        await s.shows("Ember")
        before = s.app.look["bg"]
        await s.press("down", "down")
        await s.until(lambda: s.app.settings["appearance"].get("theme") == "black", "the theme")
        assert s.app.look["bg"] != before
        await s.press("right")
        assert s.app.screen.mode == "light" and s.app.look["bg"] == "#ffffff"
        assert s.app.screen.query_one("#first-themes", OptionList).highlighted == 2
        await s.press("enter", "enter")
        await s.shows("You are all set, Ada")
        await s.shows("Ctrl+P finds every chat")
        await s.shows("Start chatting")
        # A button takes no second press within 0.2 seconds.
        await s.until(lambda: not s.app.focused.has_class("-active"), "the button")
        await s.press("enter")
        await s.until(lambda: s.app.live, "the app")
        assert s.app.look["bg"] == "#ffffff" and not s.app.model_problem
        kept = await s.app.client.call("GET", "/settings")
        assert kept["appearance"]["theme"] == "black" and kept["lmstudio_url"] == address

    start(fake, tmp_path, story)


def test_the_first_start_by_mouse(fake, tmp_path, home):
    options = Options()
    options.set("theme", "nord")  # Of this terminal alone. What is picked here counts more.

    async def story(s: Screen, code: str, address: str):
        async def click(id: str, **where) -> None:
            await s.pilot.pause()
            assert await s.pilot.click(s.app.screen.query_one(id), **where)

        await s.pilot.click(offset=(0, 0))  # Beside it: nothing that was typed is lost.
        await s.pilot.pause()
        assert isinstance(s.app.screen, Welcome)
        await click("#first-next")
        await s.shows("Give the code")
        await account(s, code)
        box(s, "address").value = address
        await click("#first-check")
        await s.shows("Connected to")
        await click("#first-next")
        await s.until(lambda: s.app.screen.step == 2, "the look")
        await click("#mode-light")
        await s.until(lambda: s.app.screen.mode == "light", "light")
        await click("#first-themes", offset=(3, 1))
        await s.until(lambda: s.app.settings["appearance"].get("theme") == list(THEMES)[1], "the theme")
        assert s.app.options["theme"] == "account"
        await click("#first-back")
        await s.until(lambda: s.app.screen.step == 1, "back")
        await s.press("escape")
        await s.until(lambda: s.app.live, "the app")

    start(fake, tmp_path, story, options=options)


def test_leaving_the_look_keeps_it(fake, tmp_path, home):
    async def story(s: Screen, code: str, address: str):
        await account(s, code)
        s.app.screen.query_one("#first-next").press()
        await s.until(lambda: s.app.screen.step == 2, "the look")
        await s.press("down", "escape")
        await s.until(lambda: s.app.live, "the app")
        assert s.app.settings["appearance"]["theme"] == list(THEMES)[1]

    start(fake, tmp_path, story)


@pytest.mark.parametrize("size", [(60, 22), (40, 14), (200, 60)])
def test_the_first_start_in_every_size(fake, tmp_path, home, size):
    async def story(s: Screen, code: str, address: str):
        def seen(id: str) -> bool:
            widget = s.app.screen.query_one(id)
            return widget.region.height > 0 and s.app.screen.region.contains_region(widget.region)

        for id in ("code", "again"):  # The field at hand is always seen.
            box(s, id).focus()
            await s.until(lambda id=id: seen(f"#{id}"), id)
        assert seen("#first-next")
        await account(s, code)
        for step in (2, 3):
            s.app.screen.query_one("#first-next").press()
            await s.until(lambda step=step: s.app.screen.step == step, str(step))
            await s.pilot.pause()
            assert seen("#first-next")
            if step == 2:
                assert s.app.screen.query_one("#first-themes").region.height >= 2

    start(fake, tmp_path, story, size)


def test_one_that_was_used_before_only_asks_for_the_account(fake, tmp_path, home):
    async def story(s: Screen, code: str, address: str):
        await s.shows("Your account")
        assert "Models" not in s.text()
        for id, value in (
            ("code", code),
            ("name", "Ada"),
            ("login", MAIL),
            ("password", PASSWORD),
            ("again", PASSWORD),
        ):
            box(s, id).value = value
        s.app.screen.query_one("#first-next").press()
        await s.until(lambda: s.app.live, "the app")

    start(fake, tmp_path, story, before=lambda served: setattr(served.app.state.api.users, "fresh", False))


def test_what_is_wrong_with_an_account():
    good = {"code": "A", "name": "Ada", "login": MAIL, "password": "12345678", "again": "12345678"}
    assert problem_of(good) == ("", "")
    for id, bad in (("code", " "), ("name", ""), ("login", "ada"), ("password", "short"), ("again", "other")):
        assert problem_of({**good, id: bad})[0] == id
