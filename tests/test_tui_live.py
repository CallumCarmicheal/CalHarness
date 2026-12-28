"""Live HTML in the terminal: what is drawn, how it is used by keyboard and by mouse, that it can reach nothing, and that nothing of it stays."""

from __future__ import annotations

import asyncio
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from textual import events

from tui.live import UNSEEN, Large, Live, address_of, there
from tui.windows import Menu

from .test_plugins import reply_with
from .test_tui import Screen, home, play  # noqa: F401
from .test_tui_pictures import read_sixel

BLOCKS = Path(__file__).parent / "live"
needed = pytest.mark.skipif(not there(), reason="ultralight-py is not installed")


def block(code: str, label: str = "html-live") -> str:
    return f"```{label}\n{code}\n```"


async def drawn(s: Screen, count: int = 1) -> list[Live]:
    """The live blocks of the chat, once each has a picture. In a test the terminal can do nothing, so it is told that it can."""
    s.app.pictures.can = "sixel"
    s.app.fresh = True
    s.app.redraw.set()
    await s.until(
        lambda: len(found := list(s.app.main.query(Live))) == count and all(v.run.dots for v in found),
        "the picture",
        25,
    )
    return list(s.app.main.query(Live))


def colour(live: Live, x: float, y: float) -> tuple[int, ...]:
    """At a place of what is drawn, as parts of its size."""
    cols, rows = live.run.size
    line = min(rows - 1, int(y * rows))
    at = min(cols - 1, int(x * cols)) * 3
    return tuple(live.run.dots[line][at : at + 3])


def near(a: tuple[int, ...], b: tuple[int, ...]) -> bool:
    return all(abs(x - y) < 24 for x, y in zip(a, b, strict=True))


RED, GREEN, BLUE = (200, 30, 30), (30, 160, 60), (30, 60, 200)
SWITCH = """<div id=b style="height:120px;background:rgb(200,30,30)"></div>
<script>b.onclick = () => b.style.background = "rgb(30,160,60)"; addEventListener("keydown", (e) => { if (e.code === "KeyG") b.style.background = "rgb(30,60,200)"; });</script>"""


def test_which_pictures_a_block_may_name():
    assert address_of("C:\\Pictures\\a b.png") == "/api/local-image?path=C%3A%5CPictures%5Ca%20b.png"
    assert address_of("file:///C:/a%20b.png") == "/api/local-image?path=C%3A%2Fa%20b.png"
    assert address_of("/api/media/abc.png") == "/api/media/abc.png" == address_of("http://elsewhere/api/media/abc.png")
    assert address_of("/api/local-image?path=C%3A%5Ca.png&x=1") == "/api/local-image?path=C%3A%5Ca.png"
    assert not any(
        address_of(x)
        for x in (
            "/api/settings",
            "https://example.org/a.png",
            "/api/media/../settings",
            "/api/local-image",
            "a.png",
            "/api/media/a.png/b",
        )
    )


def test_without_real_pictures_it_stays_code(client):
    chat, _ = reply_with(client, "Look:\n\n" + block("<b>hello</b>"))

    async def story(s: Screen):
        await s.shows("<b>hello</b>")
        assert not s.app.main.query(Live) and not s.app.lives.all

    play(client, story, chat=chat)


@needed
def test_every_sample_is_drawn(client):
    files = sorted(BLOCKS.glob("*.html"))
    chat, _ = reply_with(client, "\n\n".join(block(f.read_text("utf-8")) for f in files))

    async def story(s: Screen):
        found = await drawn_all(s, len(files))
        assert not [v.problems for v in found if v.problems]
        for v in found:
            cols, rows = v.run.size
            assert (
                cols == v.pane.size.width
                and rows == v.pane.size.height == v.run.rows
                and len({bytes(d) for d in v.run.dots.values()}) > 3
            )
            assert read_sixel(v.run.fine[0]).size == (cols * 10, 20)

    play(client, story, size=(110, 240), chat=chat)


async def drawn_all(s: Screen, count: int) -> list[Live]:
    found = await drawn(s, count)
    await s.until(
        lambda: all(v.run.size == (v.pane.size.width, v.run.rows) and len(v.run.dots) == v.run.rows for v in found),
        "all lines",
    )
    return found


@needed
def test_by_mouse_and_by_keyboard(client):
    chat, _ = reply_with(client, block(SWITCH) + "\n\nand\n\n" + block(SWITCH))

    async def story(s: Screen):
        first, second = await drawn_all(s, 2)
        assert near(colour(first, 0.5, 0.4), RED)
        await s.pilot.click(first.pane, offset=(20, 2))
        await s.until(lambda: near(colour(first, 0.5, 0.4), GREEN), "the click")
        assert s.app.inside is first and first.has_class("inside")  # The keys go there too now.
        await s.shows("Esc back")
        await s.press("g")
        await s.until(lambda: near(colour(first, 0.5, 0.4), BLUE), "the key")
        assert near(colour(second, 0.5, 0.4), RED)
        await s.press("escape")
        assert not s.app.inside and s.app.chosen
        await s.press("tab")  # And on to the next one.
        await s.until(lambda: s.app.inside is second, "the second")
        await s.press("g")
        await s.until(lambda: near(colour(second, 0.5, 0.4), BLUE), "its key")
        await s.press("escape", "escape")
        await s.press("ctrl+x", "tab")
        assert isinstance(s.app.inside, Live)
        await s.pilot.click("Box")
        assert not s.app.inside and not s.app.chosen  # What is typed goes into the message again.
        await s.press("g")
        assert s.app.main.query_one("Box").text == "g"

    play(client, story, chat=chat)


@needed
def test_its_menu_and_as_large_as_the_terminal(client):
    chat, _ = reply_with(client, block(SWITCH))

    async def story(s: Screen):
        (live,) = await drawn_all(s, 1)
        await s.pilot.click(live.pane, offset=(5, 2), button=3)
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.shows("Copy its code")
        await s.press("escape")
        await s.press("ctrl+x", "tab")
        await s.press("shift+f10")
        await s.shows("As large as the terminal")
        await s.press("l")
        await s.until(
            lambda: (
                isinstance(s.app.screen, Large)
                and live.run.size == (s.app.screen.pane.size.width, s.app.screen.pane.size.height)
            ),
            "the large one",
        )
        process = live.run.process
        await s.press("g")
        await s.until(lambda: near(colour(live, 0.5, 0.05), BLUE), "the key")
        await s.press("escape")
        await s.until(lambda: live.run.size == (live.pane.size.width, live.run.rows), "the small one")
        assert live.run.process is process and near(colour(live, 0.5, 0.4), BLUE)  # The same one goes on.

    play(client, story, chat=chat)


@needed
def test_fields_and_what_a_block_sends(client):
    code = """<input id=t style="width:300px"><select id=s><option>one<option>two</select><p id=x></p><script>chat.send("by itself"); t.onkeydown = (e) => { if (e.key === "Enter") { chat.send(t.value + " " + s.value); chat.send("twice"); } }</script>"""
    chat, _ = reply_with(client, block(code))

    async def story(s: Screen):
        (live,) = await drawn_all(s, 1)
        await s.press("ctrl+x", "tab")
        await s.press("tab", *"Hi", "space", "x", "backspace")
        s.app.post_message(events.Paste("there é"))
        await s.pilot.pause()
        await s.press("tab", "down", "shift+tab", "end", "enter")
        await s.until(
            lambda: [m for m in s.app.chat.path if m["role"] == "user" and m["parts"][0]["text"] == "Hi there é two"],
            "the message",
        )
        await s.done()
        # Nothing by itself, and one for each key.
        assert not s.app.inside and len([m for m in s.app.chat.path if m["role"] == "user"]) == 2

    play(client, story, chat=chat)


@needed
def test_an_error_is_said_and_an_endless_script_ends(client):
    chat, message = reply_with(
        client,
        block("<p>a</p><script>nothing.here()</script>")
        + "\n\n"
        + block("<p>b</p><script>setTimeout(() => { for (;;); }, 300)</script>"),
    )

    async def story(s: Screen):
        await drawn(s, 2)
        first, second = s.app.main.query(Live)
        await s.shows("nothing")
        assert [c.id for c in s.app.live_commands(first)].count("fix") == 1
        await s.until(lambda: second.run.trouble, "the end of it", 20)
        await s.shows("did not come to an end")
        assert not second.run.runs and first.run.runs and "Start again" in s.text()
        s.app.action_live_again(message, second.block)
        await s.until(lambda: second.run.runs and not second.run.trouble, "another start")

    play(client, story, chat=chat)


@needed
def test_nothing_of_it_stays(client, monkeypatch):
    chat, _ = reply_with(client, block(SWITCH))
    ended = []

    async def story(s: Screen):
        (live,) = await drawn_all(s, 1)
        run = live.run
        process, folder = run.process, run.folder
        assert os.path.isdir(folder)
        s.app.open(None)
        await s.until(lambda: not live.is_attached, "another chat")
        s.app.lives.tick()
        assert run.runs  # Not at once, as one often comes back.
        run.last_seen -= UNSEEN + 1
        s.app.lives.tick()
        await s.until(lambda: process.returncode is not None and not os.path.exists(folder), "the end")
        s.app.open(chat)
        await s.until(lambda: s.app.main.query(Live) and s.app.main.query_one(Live).run.process, "it again")
        new = s.app.main.query_one(Live).run
        s.app.options.values["live"] = False  # Turned off, it ends at once.
        process = new.process
        s.app.lives.tick()
        await s.until(lambda: process.returncode is not None, "the end of the second")
        s.app.options.values["live"] = True
        s.app.lives.tick()
        await s.until(lambda: new.process, "the third")
        ended.append((new.process, new.folder))

    play(client, story, chat=chat)
    process, folder = ended[0]
    assert process.returncode is not None and not os.path.exists(folder)


@needed
def test_only_what_can_be_seen_runs(client):
    chat, _ = reply_with(
        client, block(SWITCH) + "\n\n" + "\n\n".join(f"line {n}" for n in range(60)) + "\n\n" + block(SWITCH)
    )

    async def story(s: Screen):
        s.app.pictures.can = "sixel"
        s.app.fresh = True
        s.app.redraw.set()
        await s.until(lambda: len(found := list(s.app.main.query(Live))) == 2 and found[1].run.dots, "the last one", 25)
        first, last = (v.run for v in s.app.main.query(Live))
        s.app.lives.tick()
        assert last.seen and not first.seen
        first.last_seen -= UNSEEN + 1
        s.app.lives.tick()
        await s.until(lambda: not first.runs, "the end of the first")
        s.app.main.query_one("Log").scroll_home(animate=False)
        await s.until(lambda: first.seen and first.runs and not last.seen, "the first again")

    play(client, story, chat=chat)


@needed
def test_it_reaches_nothing(client, tmp_path):
    asked: list[str] = []

    class Trap(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    trap = ThreadingHTTPServer(("127.0.0.1", 0), Trap)
    threading.Thread(target=trap.serve_forever, daemon=True).start()
    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET", "utf-8")
    u, f = f"http://127.0.0.1:{trap.server_port}/", secret.as_uri()
    code = f"""<p id=out style="height:80px">x</p><img src="{u}img"><link rel=stylesheet href="{u}css"><iframe src="{u}frame"></iframe><script src="{u}script"></script><style>p {{ background: url({u}bg) }}</style>
<form id=form action="{u}form"></form><script>
const got = []; for (const at of ["{u}fetch", "{f}", "{client.base}/api/me"]) fetch(at).then((r) => r.text()).then((t) => got.push(t), () => got.push("no"));
const x = new XMLHttpRequest(); x.onloadend = () => got.push(x.responseText || "no"); try {{ x.open("GET", "{f}"); x.send(); }} catch {{ got.push("no"); }}
try {{ new WebSocket("{u}".replace("http", "ws")); }} catch {{}}
try {{ got.push(String(parent.document.title)); }} catch {{ got.push("no"); }}
setTimeout(() => {{ out.onclick = () => chat.send(got.join()); out.style.background = "rgb(30,160,60)"; }}, 1200);
</script>"""
    leave = f"""<script>setTimeout(() => form.submit(), 100); setTimeout(() => {{ location.href = "{u}go"; }}, 300); setTimeout(() => {{ top.location = "{u}top"; }}, 200);</script><form id=form action="{u}form"></form><p>x</p>"""
    chat, _ = reply_with(client, block(code) + "\n\n" + block(leave))

    async def story(s: Screen):
        first, _ = await drawn(s, 2)
        await s.until(lambda: first.run.dots and near(colour(first, 0.5, 0.1), GREEN), "the tries")
        await asyncio.sleep(1)
        await s.pilot.click(first.pane, offset=(5, 1))
        await s.until(lambda: len(s.app.chat.path) > 2, "what it got")
        assert (
            next(m for m in s.app.chat.path if m["role"] == "user" and "no" in m["parts"][0]["text"])["parts"][0][
                "text"
            ]
            == "no,no,no,no,no"
        )

    started = time.monotonic()
    try:
        play(client, story, size=(110, 60), chat=chat)
        assert not asked, asked
        import urllib.request

        urllib.request.urlopen(f"{u}works").close()  # The trap itself does.
        assert asked == ["/works"] and time.monotonic() - started < 60
    finally:
        trap.shutdown()


@needed
def test_a_block_grows_while_it_is_written_and_another_size(client):
    chat, _ = reply_with(
        client,
        block("<div style='height:200px;background:rgb(30,60,200)'></div>")
        + "\n\n"
        + block('<svg viewBox="0 0 100 50"><rect width="100" height="50" fill="rgb(30,160,60)"/></svg>', "svg"),
    )

    async def story(s: Screen):
        found = await drawn_all(s, 2)
        assert found[0].run.rows in (10, 11) and near(colour(found[1], 0.5, 0.5), GREEN)
        wide = found[1].run.rows
        await s.pilot.resize_terminal(50, 36)
        await s.until(
            lambda: found[1].run.rows < wide and all(v.run.size == (v.pane.size.width, v.run.rows) for v in found),
            "the smaller one",
        )
        run = s.app.lives.of("written", "0.0")
        run.put("<p>one</p>two <b", False)
        assert run.drawable == "<p>one</p>"
        run.put("<p>one</p><p>two</p>", True)
        assert run.drawable == "<p>one</p><p>two</p>"

    play(client, story, chat=chat)
