"""Pictures in the making in the chat of the terminal, with a Forge that draws samples, and the address of the server when signing in."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path

import pytest
from textual.widgets import Input

import tui.server
from server.app import create_app
from server.config import Config
from tui.app import Terminal
from tui.client import Client as Connection
from tui.client import remember_address, tidy_address, usual_address
from tui.making import Making, share_of
from tui.pictures import Picture
from tui.viewer import Viewer
from tui.welcome import Welcome
from tui.windows import Choose, Line, Menu, SignIn

from . import fake_forge
from .conftest import MAIL, PASSWORD, Served, free_port
from .fake_mcp import png
from .test_plugins import reply_with, until
from .test_tui import Screen, home, play
from .test_tui_pages import forge
from .test_tui_pictures import drawing

# Not from test_browser: the terminal is also tested where no browser is.
SHOTS = Path(__file__).parent.parent / "test-output"


@pytest.fixture(autouse=True)
def plain(request, monkeypatch):
    """Previews in one colour, small, and another one each time."""
    if "forge" in request.fixturenames:
        request.getfixturevalue("forge")
        monkeypatch.setattr(fake_forge, "png", png)


def making(client, forge, *prompts: str) -> tuple[str, str]:
    client.call(
        "PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"url": f"http://127.0.0.1:{forge.port}/"}}
    )
    chat = client.new_chat(title="Lighthouses")
    message = client.send(chat, "draw one")
    client.call(
        "PATCH",
        f"/api/messages/{message}",
        {"texts": {"0": "\n\n".join(f"```imagegen.positive\n{p}\n```" for p in prompts)}},
    )
    for prompt in prompts:
        client.call(
            "POST",
            f"/api/messages/{message}/plugin",
            {"plugin": "forge", "action": "generate", "label": "imagegen.positive", "text": prompt},
        )
    return chat, message


def extras(client, chat: str, message: str) -> list[dict]:
    return client.message(chat, message)["extras"]


def previews(s: Screen) -> list[Picture]:
    return [p for m in s.app.main.query(Making) for p in m.query(Picture)]


def test_how_far_a_picture_is(client, forge):
    chat, message = making(client, forge, "an endless sea", "the next one")

    async def story(s: Screen):
        await s.shows("40%")
        await s.shows("about 12 s left")
        await s.shows("Waiting, 1 before it")
        await s.until(lambda: previews(s) and previews(s)[0].last, "the preview")
        [one] = previews(s)
        first = one.shown.url
        # Previews are small, and are shown as large as the picture.
        assert one.region.width >= 20 and first.startswith("live:")
        await s.until(lambda: one.shown.url != first and one.last, "the next preview")
        assert previews(s) == [one]  # At the same place, so nothing flickers.
        assert len([u for u in s.app.pictures.files if u.startswith("live:")]) <= 2
        # Large, and it goes on there.
        await s.pilot.click(one, offset=(2, 1))
        await s.until(lambda: isinstance(s.app.screen, Viewer), "the large one")
        seen = s.app.screen.picture.shown.url
        await s.until(lambda: s.app.screen.picture.shown.url != seen, "that it goes on")
        await s.press("s")
        await s.until(
            lambda: any("still being made" in str(n.message) for n in s.app._notifications), "no file of a preview"
        )
        await s.press("escape")
        # Stopped by keyboard.
        await s.press("ctrl+x", "g")
        await s.press("s")
        await s.until(lambda: extras(client, chat, message)[0]["status"] != "running", "the end of the first")
        await s.until(lambda: not s.app.main.query(Making), "the end of both")
        await s.until(
            lambda: any(p.shown.url.startswith("/api/media/") for p in s.app.main.query(Picture)), "the picture"
        )
        await s.until(
            lambda: not s.app.pictures.lives and not [u for u in s.app.pictures.files if u.startswith("live:")],
            "nothing left of the previews",
        )

    play(client, story, chat=chat)
    assert forge.app.state.interrupts


def test_the_large_view_ends_with_the_picture(client, forge):
    chat, message = making(client, forge, "a very slow lighthouse")

    async def story(s: Screen):
        await s.until(lambda: previews(s) and previews(s)[0].last, "the preview")
        await s.pilot.click(previews(s)[0], offset=(2, 1))
        await s.until(lambda: isinstance(s.app.screen, Viewer), "the large one")
        await s.until(lambda: s.app.screen.picture.shown.url.startswith("/api/media/"), "the picture itself")
        assert not s.app.screen.all[0].live and s.app.screen.all[0].tag

    play(client, story, chat=chat)


def test_stopping_by_mouse(client, forge):
    chat, message = making(client, forge, "an endless sea", "an endless wood")

    async def story(s: Screen):
        await s.until(lambda: previews(s) and previews(s)[0].last, "the preview")
        await s.pilot.click(previews(s)[0], button=3, offset=(2, 1))
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        assert [c.title for c in s.app.screen.commands][-3:] == [
            "Stop it",
            "Open in the browser",
            "Menu of the message",
        ]
        await s.press("s")
        await s.until(lambda: extras(client, chat, message)[0]["status"] != "running", "the end of the first")
        await s.until(lambda: len(s.app.main.query_one(Making).extras) == 1 and "40%" in s.text(), "the second")
        await s.pilot.pause(0.3)  # The preview of the first goes, and the line moves up.
        line = s.app.main.query_one(Making).query_one("Static")
        await s.pilot.click(line, offset=(str(line.render()).index("Stop") + 1, 0))
        await s.until(lambda: extras(client, chat, message)[1]["status"] != "running", "the end of the second")

    play(client, story, chat=chat)


def test_on_its_card_and_with_its_name(client, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"url": f"http://127.0.0.1:{forge.port}/"}}
    )
    chat, message = reply_with(
        client, "```forgeui\n<title>Lighthouse at dusk</title>\n<positive>\nan endless lighthouse\n</positive>\n```"
    )

    async def story(s: Screen):
        await s.shows("Lighthouse at dusk")
        await s.press("ctrl+x", "f")
        await s.shows("an endless lighthouse")
        await s.press("g")
        page = s.app.inside
        await s.until(
            lambda: page.query_one(Making).query(Picture) and page.query_one(Making).query(Picture).first().last,
            "the preview on the card",
        )
        await s.press("escape")
        await s.until(lambda: not s.app.inside, "the chat")
        await s.until(
            lambda: [m for m in s.app.main.query(Making) if "40%" in str(m.query_one("Static").render())],
            "the line in the chat",
        )
        assert "Lighthouse at dusk" in str(s.app.main.query_one(Making).query_one("Static").render())
        await s.press("ctrl+x", "g")
        await s.press("s")
        await s.until(lambda: extras(client, chat, message)[0]["status"] != "running", "the end")

    play(client, story, size=(120, 60), chat=chat)


def test_in_every_size_and_without_pictures(client, forge):
    chat, _ = making(client, forge, "an endless sea with a very long name that goes on and on and on")

    async def story(s: Screen):
        await s.until(lambda: previews(s) and previews(s)[0].last, "the preview")
        for size in ((24, 12), (40, 20), (200, 50), (90, 30)):
            await s.pilot.resize_terminal(*size)
            await s.pilot.pause(0.3)
            line = s.app.main.query_one(Making).query_one("Static")
            assert max(len(x) for x in str(line.render()).split("\n")) <= line.size.width
        s.app.options.set("pictures", "names")
        s.app.fresh = True
        s.app.redraw.set()
        await s.until(lambda: not previews(s) and "40%" in s.text(), "only the line")

    play(client, story, chat=chat)
    client.call(
        "POST",
        f"/api/messages/{client.state(chat)['messages'][-1]['id']}/extras/{client.state(chat)['messages'][-1]['extras'][0]['id']}/stop",
    )


def test_what_did_not_work_is_made_once_more(client, forge):
    chat, message = making(client, forge, "an endless sea")
    until(lambda: forge.app.state.now)
    one = extras(client, chat, message)[0]["id"]
    client.call("POST", f"/api/messages/{message}/extras/{one}/stop")
    until(lambda: extras(client, chat, message)[0]["status"] == "error")
    if not extras(client, chat, message)[0].get("again"):
        pytest.skip("This one cannot be made again")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.press("ctrl+x", "g", "t")
        await s.shows("40%")
        await s.press("s")
        await s.until(lambda: extras(client, chat, message)[0]["status"] == "error", "the end")

    play(client, story, chat=chat)


def test_what_a_plugin_says_is_not_trusted(client):
    async def story(s: Screen):
        store, good = s.app.pictures, "data:image/png;base64," + base64.b64encode(drawing(64, 40)).decode()
        for bad in (
            "https://example.com/a.png",
            "data:text/html;base64,PGI+",
            "data:image/png;base64,!!",
            "data:image/png;base64," + "A" * 9_000_000,
            "/api/me",
            "",
        ):
            await store.live("x", bad)
        assert not store.lives and not store.files
        await store.live("x", good)
        url = store.lives["x"][1]
        await store.live("x", good)
        assert store.lives["x"][1] == url and store.sizes[url] == (64, 40)
        store.forget()
        assert not store.lives and not store.files

    play(client, story)
    assert [share_of({"share": x}) for x in (0.4, 7, -1, None, "1", True, float("nan"))] == [
        0.4,
        1.0,
        0.0,
        None,
        None,
        None,
        None,
    ]


# --- the address of the server ---


def test_another_server_when_signing_in(client, start_app, tmp_path, home, monkeypatch):
    monkeypatch.setenv("CALHARNESS_URL", client.base)
    gone = f"127.0.0.1:{free_port()}"

    async def story(s: Screen):
        await s.until(lambda: isinstance(s.app.screen, SignIn), "the sign-in")
        await s.shows("F2 another server")
        assert client.base in s.text()
        # By mouse, to one that does not answer.
        await s.pilot.click(s.app.screen.query_one("#server"), offset=(3, 0))
        await s.until(lambda: isinstance(s.app.screen, Line), "the line")
        s.app.screen.query_one(Input).value = "ftp://what"
        await s.press("enter")
        await s.shows("It looks like")
        s.app.screen.query_one(Input).value = gone
        await s.press("enter")
        await s.until(lambda: isinstance(s.app.screen, Choose), "that nobody answers")
        await s.shows("Change the server address")
        assert s.app.client.address == f"http://{gone}"
        assert not (home / "server.json").exists()  # Only one that works is kept.
        await s.press("enter")  # Wait for it, and then F2.
        await s.shows("F2 another server")
        await s.press("f2")
        await s.until(lambda: isinstance(s.app.screen, Line), "the line")
        s.app.screen.query_one(Input).value = client.base.replace("127.0.0.1", "localhost")
        await s.press("enter")
        await s.until(lambda: isinstance(s.app.screen, SignIn), "the sign-in there")
        await s.press("f2")
        await s.until(lambda: isinstance(s.app.screen, Line), "the line")
        await s.press("escape")
        await s.until(lambda: isinstance(s.app.screen, SignIn), "the sign-in again")
        s.app.screen.query_one("#login", Input).value = MAIL
        s.app.screen.query_one("#password", Input).value = PASSWORD
        s.app.screen.query_one("#password").focus()
        await s.press("enter")
        await s.until(lambda: s.app.live, "the connection")

    play(client, story, signed_in=False)
    kept = json.loads((home / "server.json").read_text("utf-8"))
    assert kept["address"] == client.base.replace("127.0.0.1", "localhost") == usual_address()
    monkeypatch.setenv("CALHARNESS_URL", "http://127.0.0.1:9999")  # Given anew, so this counts.
    assert usual_address() == "http://127.0.0.1:9999"
    remember_address("http://127.0.0.1:9999")
    assert not (home / "server.json").exists()


def test_the_terminal_starts_a_server_once(fake, tmp_path, home, monkeypatch):
    port, begun = free_port(), []
    monkeypatch.setenv("CALHARNESS_PORT", str(port))
    monkeypatch.delenv("CALHARNESS_URL", raising=False)

    def begin():
        """In place of the real one, which is a program of its own: see test_running.py."""
        begun.append(Served(create_app(Config(data_dir=tmp_path, port=port, lm_home=tmp_path / "lm")), port))
        code = begun[-1].app.state.api.users.code
        return True, f"CalHarness runs\nThere is no account yet. The code to make the first one: {code}"

    monkeypatch.setattr(tui.server, "begin", begin)

    async def go():
        app = Terminal(Connection())
        async with app.run_test(size=(120, 36)) as pilot:
            s = Screen(app, pilot)
            await s.until(lambda: isinstance(app.screen, Welcome) and app.focused, "the first account")
            code, row = app.screen.query_one("#code", Input), app.screen.query_one("#code-row")
            assert code.value == begun[0].app.state.api.users.code and not row.display
            await s.until(lambda: app.focused and app.focused.id == "name", "the first empty field")
            SHOTS.mkdir(exist_ok=True)
            app.save_screenshot(str(SHOTS / "tui-first-account.svg"))
            # An old one, from before a restart: it is asked for, and the rest stays.
            code.value = "OLD1-CODE-HERE"
            for id, value in (("name", "Ada"), ("login", MAIL), ("password", PASSWORD), ("again", PASSWORD)):
                app.screen.query_one(f"#{id}", Input).value = value
            app.screen.query_one("#again").focus()
            await s.press("enter")
            await s.until(lambda: row.display and app.focused is code, "the question for the code")
            assert not code.value and app.screen.query_one("#password", Input).value == PASSWORD
            app.save_screenshot(str(SHOTS / "tui-first-account-code.svg"))
            code.value = begun[0].app.state.api.users.code
            await s.press("enter")
            await s.until(lambda: app.screen.step == 1, "the models")
            await s.press("escape")
            await s.until(lambda: app.live, "the connection")
            # Stopped by somebody, it is not started again without a question.
            await asyncio.to_thread(begun[0].stop)
            await s.until(lambda: app.trouble, "the word that it is gone")
            await s.pilot.pause(1.5)
            assert len(begun) == 1

    asyncio.run(go())


def test_a_server_that_runs_already_tells_the_code(fake, tmp_path, home, monkeypatch):
    """Started with start-web, it has no window in which the code could be read."""
    port = free_port()
    monkeypatch.setenv("CALHARNESS_PORT", str(port))
    monkeypatch.delenv("CALHARNESS_URL", raising=False)
    served = Served(create_app(Config(data_dir=tmp_path, port=port, lm_home=tmp_path / "lm")), port)
    code = served.app.state.api.users.code
    monkeypatch.setattr(tui.server, "begin", lambda: (True, f"The code to make the first one: {code}"))

    async def go():
        app = Terminal(Connection())
        async with app.run_test(size=(120, 36)) as pilot:
            s = Screen(app, pilot)
            await s.until(lambda: isinstance(app.screen, Welcome) and app.focused, "the first account")
            assert app.screen.query_one("#code", Input).value == code
            assert not app.screen.query_one("#code-row").display

    try:
        asyncio.run(go())
    finally:
        served.stop()


def test_nothing_goes_from_one_server_to_another(client):
    chat = client.new_chat(title="Private things")
    client.send(chat, "hello")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.write("not for others")
        s.app._forget_all()
        await s.pilot.pause(0.2)
        assert (
            not s.app.chat.path
            and not s.app.chats
            and not s.app.drafts
            and "Private things" not in s.text()
            and "not for others" not in s.text()
        )

    play(client, story, chat=chat)


@pytest.mark.parametrize("given", ["ftp://x", "http://", "http://me:pw@host", "http://host:port", ""])
def test_no_address(given):
    from tui.client import Failed

    with pytest.raises((Failed, ValueError)):
        tidy_address(given)
