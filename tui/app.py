"""The app in the terminal: what is on the screen, the keys, and what is asked of the server."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from textual import events, on, work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.geometry import Offset
from textual.style import Style
from textual.widgets import Markdown, Static
from textual.widgets.text_area import Selection

from . import server
from .acting import Suggest, counted
from .asking import AskCard
from .box import Box, Offers
from .chat import Chat, clean, duration, one_line, plan_of, text_of, tokens, versions_of
from .chords import Chords, as_shown, as_written
from .client import Client, Failed, remember_address, tidy_address
from .commands import Command
from .fields import Area, Field
from .live import Lives
from .named import hide
from .options import KEYS, Options
from .parts import ASCII, UNICODE, Log
from .pictures import Pictures
from .places import place_name
from .reading import Reading
from .settings import WEB, WEB_SEARCH, effort_name, web_of
from .sidebar import BESIDE, OFFLINE, Right, Side, Siding, listed
from .themes import colours, from_account, theme_for
from .welcome import Welcome
from .windows import Choose, Line, Locked, Look, Menu, Palette, Reader, SignIn, Write

PHASES = {
    "waiting": "Waiting for the model",
    "thinking": "Thinking",
    "writing": "Writing",
    "calling": "Preparing a tool call",
    "approval": "Waiting for your answer",
    "checking": "Checking a tool call",
    "tool": "Using a tool",
    "compacting": "Making room",
    "queued": "Waiting for another sub-agent",
}
STOPPED = {
    "user": "you paused it",
    "stopped": "a reply was stopped",
    "error": "a reply failed",
    "restart": "CalHarness was restarted",
    "made": "pictures are being made",
}


class Terminal(Reading, Siding):
    CSS_PATH = "style.tcss"
    TITLE = "CalHarness"
    ENABLE_COMMAND_PALETTE = False
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (BESIDE, "-wide")]
    VERTICAL_BREAKPOINTS = [(0, "-low"), (16, "-high")]

    def __init__(self, client: Client, chat: str | None = None, last: bool = False, options: Options | None = None):
        super().__init__()
        self.client, self.options = client, options or Options()
        self.wanted, self.last = chat, last
        self.me: dict[str, Any] = {}
        self.settings: dict[str, Any] = {}
        self.models: list[dict[str, Any]] = []
        self.model_problem = ""
        self.model_server: dict[str, Any] = {}  # The program that runs the models, as it was last known.
        self.workspaces: list[dict[str, Any]] = []
        self.plugins: list[dict[str, Any]] = []
        self.chats: list[dict[str, Any]] = []
        self.workspace_id = ""
        self.chat_id: str | None = None
        self.chat = Chat()
        self.offers: dict[
            str, dict[str, str]
        ] = {}  # What a file had besides an entry that was read from it, by its id.
        self.new: dict[str, Any] = {}  # What the next new chat gets: model, approval, temporary.
        self.drafts: dict[str | None, tuple[str, list[Any], dict[str, Any]]] = {}  # Text, files, and how much of each.
        self.recent: list[str] = []
        self.chord = ""
        self.leaving = 0.0
        self.trouble = ""  # Why nothing comes from the server.
        self.sending = False
        self.asked: set[str] = set()  # Calls the user was told about.
        self.window_id = uuid.uuid4().hex
        self.dirty: set[str] = set()
        self.redraw = asyncio.Event()
        self.fresh = False
        self.started = time.monotonic()
        self.frame = 0
        self.live = self.edged = False
        self.pictures = Pictures(self)
        self._begin_work()
        self._begin_pages()
        self._begin_cards()
        self._begin_around()
        self._begin_side()
        self._begin_inside()
        self.lives = Lives(self)
        self.register_theme(theme_for(self.look))  # The stylesheet needs its names from the start.
        self.theme = "calharness"

    @property
    def main(self) -> Any:
        """The screen with the chat, also while a window is open above it."""
        if self.screen_stack:
            self._first = self.screen_stack[0]
        return self._first  # Also while the app closes, when there is no stack any more.

    # --- the look ---

    @property
    def signs(self) -> dict[str, str]:
        return ASCII if self.options["symbols"] == "ascii" else UNICODE

    @property
    def look(self) -> dict[str, Any]:
        look, o = from_account(self.settings.get("appearance")), self.options
        dark = {"dark": True, "light": False}.get(o["mode"] if o["mode"] != "auto" else look["mode"], True)
        theme = (
            (look["dark_theme"] if dark and look["dark_theme"] else look["theme"])
            if o["theme"] == "account"
            else o["theme"]
        )
        accent = o["accent"] or (look["accent"] if o["theme"] == "account" else "")
        return colours(
            theme, dark, look["contrast"] if o["contrast"] == "account" else o["contrast"], accent, look["own"]
        )

    @property
    def send_key(self) -> str:
        return (
            from_account(self.settings.get("appearance"))["send"]
            if self.options["send"] == "account"
            else self.options["send"]
        )

    @property
    def paste_limit(self) -> int:
        return from_account(self.settings.get("appearance"))["paste"]

    def dress(self) -> None:
        """Puts every option on the screen. Also while it runs."""
        o = self.options
        self.register_theme(theme_for(self.look))
        if self.theme == "calharness":
            self._watch_theme("calharness")
        else:
            self.theme = "calharness"
        self.colour_edges(o["edges"])
        self.animation_level = "full" if o["animation"] else "none"
        body, main, side, box = (
            self.main.query_one("#body"),
            self.main.query_one("#main"),
            self.main.query_one("#side"),
            self.main.query_one(Box),
        )
        side.set_class(o["chats_side"] == "right", "right")
        self.main.query_one(Right).set_class(o["chats_side"] == "right", "left")
        main.set_class(o["align"] == "centre", "centre")
        for name in ("bar", "card", "plain"):
            main.set_class(o["messages"] == name, name)
        for name in ("line", "heavy", "plain"):
            box.set_class(o["box"] == name, name)
        main.set_class(o["spacing"] == "compact", "compact")
        body.refresh(layout=True)
        self.widths()
        self.fit()
        self.say()

    def colour_edges(self, on: bool) -> None:
        """A terminal leaves a border around the letters, in its own background colour. That one can be changed while the app runs, and is put back after it."""
        if self._driver and (on or self.edged):
            self._driver.write(f"\x1b]11;{self.look['bg']}\x1b\\" if on else "\x1b]111\x1b\\")
            self._driver.flush()
        self.edged = on

    def widths(self) -> None:
        most = self.options["text_width"]
        for widget in self.main.query(Log).first().views:
            widget.styles.max_width = most
        # The box takes the whole width, unless it stands in the middle below the chat.
        for widget in self.main.query_one("#under").children:
            widget.styles.max_width = most if self.options["align"] == "centre" else None

    def compose(self) -> ComposeResult:
        with Horizontal(id="body"):
            yield Side(id="side")
            with Vertical(id="main"):
                yield Static(id="title")
                with Vertical(id="talk"):
                    yield Static(id="welcome")
                    yield Log()
                yield Vertical(id="pages")
                with Vertical(id="under"):
                    yield Suggest(id="suggest")
                    yield Static(id="busy")
                    yield Static(id="goal")
                    yield Static(id="plan")
                    yield Static(id="waiting")
                    yield Static(id="files")
                    yield Offers()
                    yield Box()
                yield Static(id="status")
            yield Right(id="right")
        yield Chords()

    def on_mount(self) -> None:
        self.main.query_one(Log).display = False
        self.main.query_one(Box).focus()
        self.dress()
        for problem in self.options.problems:
            self.tell(problem, bad=True)
        self.drawing()
        self.connect()
        self.set_interval(0.1, self.tick)
        self.set_interval(0.5, self.lives.tick)
        self.set_interval(3, self.look_at_tasks)

    def tell(self, text: Any, bad: bool = False) -> None:
        self.notify(clean(text), severity="error" if bad else "information", timeout=8 if bad else 4, markup=False)

    # --- the connection ---

    @work(exclusive=True, group="connect")
    async def connect(self) -> None:
        offered = False
        while True:
            try:
                me = await self.client.me()
                self.called = one_line(me.get("title") or "", 80) or self.TITLE
                if me.get("locked"):
                    if not await self._locked(me["locked"]["name"]):
                        return self.exit(0)
                    offered = False
                    continue
                if not me["user"]:
                    self.trouble = ""
                    self.say()
                    offered = False
                    if (some := me.get("waiting") or []) and not self.someone:
                        who = await self.push_screen_wait(
                            Choose(
                                "Who goes on?",
                                "They are still signed in here.",
                                [*((w["id"], one_line(w["name"], 60)) for w in some), ("", "Someone else")],
                            )
                        )
                        if who is None:
                            return self.exit(0)
                        if who:
                            await self.client.resume(who)
                            continue
                        self.someone = True
                    if me["setup"] and self.client.own and not self.setup_code:
                        # It runs already, without a window that shows the code. This only asks it.
                        self.setup_code = server.code_in((await asyncio.to_thread(server.begin))[1])
                    what = await self.push_screen_wait(
                        Welcome(self.client, self.setup_code if self.client.own else "", short=not me.get("new", True))
                        if me["setup"]
                        else SignIn(self.client, self.called)
                    )
                    if what == "server":
                        await self.other_server()
                    elif not what:
                        return self.exit(0)
                    continue
                self.me, self.waiting, self.looking = me["user"], me.get("waiting") or [], bool(me.get("looking"))
                self.settings, status, places = await asyncio.gather(
                    self.client.call("GET", "/settings"),
                    self.client.call("GET", "/status"),
                    self.client.call("GET", "/workspaces"),
                )
                self._take_status(status)
                self.workspaces = places["workspaces"]
                self.chats = await self.client.call("GET", "/chats")
                break
            except Failed as error:
                if error.code == 401:
                    continue
                self.trouble = str(error)
                self.say()
                if not offered:
                    offered = True
                    here = error.code == 0 and self.client.own
                    if here and not self.begun:
                        self.begun, offered = True, False
                        await self._start_server()
                        continue
                    picked = await self.push_screen_wait(
                        Choose(
                            "CalHarness is not running" if here else "No connection",
                            str(error),
                            [
                                ("wait", "Wait for it"),
                                *([("start", "Start it now")] if here else []),
                                ("server", "Change the server address"),
                                ("leave", "Leave"),
                            ],
                        )
                    )
                    if picked == "server":
                        offered = not await self.other_server()
                        continue
                    if picked == "leave":
                        return self.exit(0)
                    if picked == "start":
                        await self._start_server()
                await asyncio.sleep(1)
        self.begun = True  # One that is stopped later was meant to stop, so then it is a question.
        self.trouble, self.live, self.someone = "", True, False
        if self.moved:
            self.moved = False
            try:
                remember_address(self.client.address)
            except OSError as error:
                self.tell(f"The address could not be kept for the next start: {error}", bad=True)
        with contextlib.suppress(Failed):
            await self._look_at_servers()
            self.plugins = (await self.client.call("GET", "/plugins"))["plugins"]
            self.dirty |= {m["id"] for m in self.chat.path}  # Their cards are known only now.
            self.redraw.set()
        self.workspace_id = (
            self.workspace_id
            if any(w["id"] == self.workspace_id for w in self.workspaces)
            else next((w["id"] for w in self.workspaces if not w["locked"]), "")
        )
        self.dress()
        if self.last and (
            newest := max(
                (c for c in self.chats if not c.get("parent_id")), key=lambda c: c["updated_at"], default=None
            )
        ):
            self.wanted = newest["id"]
        wanted, self.wanted, self.last = self.wanted or self.chat_id, None, False
        self.open(wanted)
        self.watch_chats()
        self.watch_rest()
        if self.me.get("admin"):
            with contextlib.suppress(Failed):
                if (known := await self.client.call("GET", "/updates"))["notice"]:
                    self.tell(f"CalHarness {known['newer']['version']} is out. See /settings, About CalHarness.")
        return None

    async def other_server(self) -> bool:
        """Asks for the address of another CalHarness. True if there is a new one. It is kept once somebody signed in there."""

        def problem(text: str) -> str:
            try:
                tidy_address(text)
            except (Failed, ValueError):
                return "It looks like http://127.0.0.1:8765 or https://192.168.1.20:8766"
            return ""

        text = await self.push_screen_wait(
            Line(
                "The address of CalHarness",
                self.client.address,
                "http://127.0.0.1:8765",
                check=problem,
                note="Your password goes to whoever answers at this address.",
            )
        )
        if not text or tidy_address(text) == self.client.address:
            return False
        try:
            new = Client(text, self.client.certificate)
        except Failed as error:
            self.tell(error, bad=True)
            return False
        old, self.client = self.client, new
        await old.close()
        self._forget_all()
        self.moved = True
        self.say()
        return True

    def _forget_all(self) -> None:
        """Nothing of one server is shown or sent to another."""
        self.servers, self.called = [], self.TITLE
        self.offers.clear()
        self.live, self.trouble, self.me, self.settings = False, "", {}, {}
        self.back_to(0)
        self.leave_side()
        self.chats, self.plugins, self.workspaces, self.models, self.recent, self.files, self.library = (
            [],
            [],
            [],
            [],
            [],
            [],
            [],
        )
        self.library_of, self.workspace_id, self.wanted, self.last, self.marks, self.new = (
            ("", 0.0),
            "",
            None,
            False,
            {},
            {},
        )
        for kept in (
            self.drafts,
            self.kept_drafts,
            self.asked,
            self.cards,
            self.link_passwords,
            self.asides,
            self.picked,
        ):
            kept.clear()
        self.pictures.forget()
        self.run_worker(self.lives.forget())
        if self.draft_timer:
            self.draft_timer.stop()
        self.unsaved = None
        self.put_draft(("", [], {}))
        self.open(None)
        self.drafts.clear()
        self.draw_list()

    begun = False  # Whether the server was started by itself already, which happens only at the beginning.
    setup_code = ""  # For the first account, from a server that was started here.
    moved = someone = looking = False  # Someone: a user who is not signed in here yet is to sign in.
    waiting: list[dict[str, Any]] = []

    @work(exclusive=True, group="connect")
    async def change_server(self) -> None:
        await self.other_server()
        self.connect()

    async def _start_server(self) -> None:
        """Without a window. It ends by itself when no terminal and no page is open any more."""
        self.trouble = "Starting CalHarness …"
        self.say()
        worked, said = await asyncio.to_thread(server.begin)
        self.setup_code = server.code_in(said)
        self.trouble = "" if worked else "CalHarness did not start"
        self.say()
        if not worked:
            self.tell(said, bad=True)

    def _take_status(self, status: dict[str, Any]) -> None:
        before = self.model_problem
        self.models, self.model_problem = (
            status.get("models") or [],
            "" if status.get("connected") else clean(status.get("error") or "The model server does not answer."),
        )
        self.model_server = status.get("server") or self.model_server
        if self.model_problem != before:
            self.draw_list()

    @work(exclusive=True, group="chats")
    async def watch_chats(self) -> None:
        while True:
            await asyncio.sleep(2)
            try:
                chats = await self.client.call("GET", "/chats")
            except Failed as error:
                if self._lost(error):
                    return
                continue
            if self.trouble:
                self.trouble = ""
                self.say()
            if chats != self.chats:
                self.chats = chats
                self.draw_list()
                if (place := self.workspace) and place["has_password"]:  # It may be locked, which takes them away.
                    await self._look_at_places()
            self._alert()

    @work(exclusive=True, group="rest")
    async def watch_rest(self) -> None:
        """The models, and that somebody is here, for workspaces that lock themselves."""
        while True:
            with contextlib.suppress(Failed):
                self._take_status(await self.client.call("GET", "/status"))
                if (place := self.workspace) and place["has_password"] and not place["locked"]:
                    await self.client.call(
                        "POST",
                        "/session/here",
                        {
                            "window": self.window_id,
                            "workspace": place["id"],
                            "active": time.monotonic() - self.touched < 60,
                        },
                    )
                await self._look_at_places()
                await self._look_at_servers()
                self.say()
            await asyncio.sleep(15)

    called = TITLE  # What the server is called.
    servers: list[dict[str, Any]] = []  # The sources of tools.

    async def _look_at_servers(self) -> None:
        self.servers = (await self.client.call("GET", "/servers"))["servers"] if self.me.get("computer") else []

    @property
    def tools_here(self) -> list[str]:
        """The sources that this chat uses, or the next new one."""
        chosen = (self.chat.info if self.chat_id else self.new).get("servers")
        return [s["id"] for s in self.servers if s["enabled"] and s["by_default"]] if chosen is None else chosen

    @property
    def on_the_web(self) -> bool:
        """Whether the model can reach the web from this chat."""
        return bool((web := web_of(self.servers)) and web["enabled"]) and WEB in self.tools_here

    @work(group="web")
    async def turn_web(self) -> None:
        """The globe of the page: the web for this chat only."""
        try:
            await self._look_at_servers()
        except Failed as error:
            return self.tell(error, bad=True)
        if not (web := web_of(self.servers)) or not web["enabled"]:
            if not self.me.get("admin"):
                return self.tell("Web search is off. An administrator can turn it on.")
            self.tell("Web search is off everywhere. Turn it on here first.")
            return self.show_section(WEB_SEARCH)
        on, chat = not self.on_the_web, self.chat_id
        servers = [*self.tools_here, WEB] if on else [s for s in self.tools_here if s != WEB]
        if not chat:
            self.new["servers"] = servers
        elif (got := await self.ask("PATCH", f"/chats/{chat}", {"servers": servers})) is None:
            return None
        elif self.chat_id == chat:
            self.chat.info = {**self.chat.info, **got}
        self.say()
        return self.tell(
            "The model can search the web and open pages from this chat"
            if on
            else "Nothing of this chat goes to the web"
        )

    async def _look_at_places(self) -> None:
        """A workspace also locks by itself, after some time or when it is left."""
        with contextlib.suppress(Failed):
            self.workspaces = (await self.client.call("GET", "/workspaces"))["workspaces"]
            if (place := self.workspace) and place["locked"]:
                self.unlock()

    touched = 0.0

    def _lost(self, error: Failed) -> bool:
        """True when somebody has to sign in anew."""
        if error.code == 401 and self.covered:  # The password is being asked for already.
            return True
        if error.code == 401:
            self.live = False
            self.connect()
            return True
        if error.code == 0:
            self.trouble = str(error)
            self.say()
        return False

    def _alert(self) -> None:
        waiting = {str(c["waits_for"]): c for c in self.chats if c.get("needs_answer") and c.get("waits_for")}
        for call, c in waiting.items():
            if call not in self.asked and (c["id"] != self.chat_id or not self.app_focus):
                if self.options["alert"] == "bell":
                    self.bell()
                if c["id"] != self.chat_id:
                    self.tell(
                        f"{one_line(c['title'], 60)}: {one_line(c.get('waits_text') or 'waits for your answer', 120)}"
                    )
        self.asked = set(waiting)

    async def ask(self, method: str, path: str, body: Any = None, said: str = "", wait: float = 30) -> Any:
        """One request. What goes wrong is said, and gives None."""
        try:
            answer = await self.client.call(method, path, body, wait)
        except Failed as error:
            if error.code == 423:
                self.unlock()
            else:
                self._lost(error)
            self.tell(error, bad=True)
            return None
        if said:
            self.tell(said)
        return answer if answer is not None else {}

    def do(self, method: str, path: str, body: Any = None, said: str = "") -> None:
        self.run_worker(self.ask(method, path, body, said))

    # --- the open chat ---

    @property
    def workspace(self) -> dict[str, Any] | None:
        return next((w for w in self.workspaces if w["id"] == self.workspace_id), None)

    def open(self, id: str | None) -> None:
        box = self.main.query_one(Box)
        self.chosen = None
        other = id != self.chat_id
        if other:
            self.drafts[self.chat_id] = (box.text, self.files, self.marks)
        self.chat_id, self.chat, self.fresh = id, Chat(), True
        if other:
            self.put_draft(self.drafts.pop(id, ("", [], {})))
        listed = next((c for c in self.chats if c["id"] == id), None)
        if listed and listed["workspace_id"] != self.workspace_id:
            self.workspace_id = listed["workspace_id"]
        if self.side and self.size.width < BESIDE:
            self.side = None
            self.fit()
        if self.pages and (other or self.pages[0].place != self.workspace_id):
            self.back_to(0)
        self.workers.cancel_group(self, "follow")
        self.draw_list()
        if id:
            self.follow(id)
        else:
            self.redraw.set()
        self.fetch_draft()
        self.say()
        if self.aside_list is None or self.size.width < BESIDE:
            box.focus()

    @work(exclusive=True, group="follow")
    async def follow(self, id: str) -> None:
        wait = 0.5
        while True:
            try:
                async for event in self.client.events(f"/chats/{id}/events"):
                    wait = 0.5
                    self._event(event)
                    if event["type"] == "deleted":
                        self.tell("This chat was deleted.")
                        return self.open(None)
            except Failed as error:
                if error.code == 423:
                    return self.unlock()
                if error.code == 404:
                    self.tell("There is no such chat.", bad=True)
                    return self.open(None)
                if self._lost(error):
                    return None
            await asyncio.sleep(wait)  # After that it starts with the whole chat again, so nothing is missed.
            wait = min(5, wait * 2)

    def _event(self, event: dict[str, Any]) -> None:
        was = self.chat.running
        kind, message = self.chat.take(event)
        if kind == "all":
            self.trouble = ""
            self.dirty.add("all")
        elif kind == "message" and message:
            self.dirty.add(message["id"])
        elif kind == "notice" and event.get("text"):
            self.tell(event["text"])
        if self.chat.running != was:
            self.started = time.monotonic()
        self.redraw.set()

    @work(exclusive=True, group="drawing")
    async def drawing(self) -> None:
        """Draws what changed, at most 25 times a second, however fast the model writes."""
        while True:
            await self.redraw.wait()
            self.redraw.clear()
            dirty, self.dirty = self.dirty, set()
            fresh = self.fresh and (not self.chat_id or bool(self.chat.info))
            if not (found := self.main.query(Log)):
                return  # The app closes.
            log = found.first()
            if fresh:
                self.fresh = False
                self.draw_list()
            path = self.chat.path
            try:
                if fresh or "all" in dirty:
                    log.display = bool(path)
                    self.main.query_one("#welcome").display = not path
                    await log.show(path, versions_of(self.chat.messages), fresh)
                    self.widths()
                else:
                    for view in log.views:
                        if view.message["id"] in dirty:
                            await view.show(view.message, view.versions)
                if self.chosen and "all" in dirty and self.chosen not in {m["id"] for m in path}:
                    self.chosen = None
                self.mark()
                self.reach()
                await self._show_ask()
            except Exception as error:
                if not self.is_running or not self.main.query(Log):
                    return
                self.log.error(repr(error))
                if "PYTEST_CURRENT_TEST" in os.environ:
                    raise
                self.tell(f"Something could not be shown: {error}", bad=True)
            self.say()
            await asyncio.sleep(0.04)

    async def _show_ask(self) -> None:
        part, old, box = self.chat.waiting, next(iter(self.main.query(AskCard)), None), self.main.query_one(Box)
        if old and part and old.part["call_id"] == part["call_id"]:
            return old.show(part)
        if old:
            had = old.has_focus_within
            await old.remove()
            if had and not part:
                box.focus()
        if part:
            card = AskCard(part, bool(self.me.get("admin")))
            card.styles.max_width = self.options["text_width"] if self.options["align"] == "centre" else None
            card.fit(self.size.height)
            await self.main.query_one("#under").mount(card, before=self.main.query_one(Offers))
            # Whoever is writing or reading goes on with it.
            if self.main.focused in (None, box) and not box.text.strip() and not self.in_chat:
                card.focus_first()
            if not self.app_focus and self.options["alert"] == "bell":
                self.bell()
        return None

    @on(Log.Older)
    async def _older(self) -> None:
        log = self.main.query_one(Log)
        await log.older(self.chat.path, versions_of(self.chat.messages))
        self.widths()

    # --- words around the chat ---

    def name_of(self, model: str | None) -> str:
        return clean(next((m["name"] for m in self.models if m["id"] == model), model or ""))

    @property
    def model(self) -> tuple[str, bool]:
        """The model that answers next, and whether the user has to choose first. The same rule as on the page."""
        place = self.workspace or {}
        chat = self.chat.info if self.chat_id else {}
        usual = (chat.get("usual") or place.get("defaults") or {}) if self.chat_id else place.get("defaults") or {}
        wanted = (
            (chat.get("model") if self.chat_id else self.new.get("model"))
            or usual.get("model")
            or self.settings.get("default_model")
            or ""
        )
        if wanted:
            return wanted, False
        loaded = [m["id"] for m in self.models if m.get("loaded") is not False]
        last = next((m["model"] for m in reversed(self.chat.path) if m.get("model")), None)
        if last in loaded:
            return str(last), False
        return (loaded[0], False) if len(loaded) == 1 else ("", len(loaded) > 1)

    @property
    def effort(self) -> tuple[list[str], str]:
        """The levels of the model that answers next, and the one that counts. The same rule as in server/efforts.py."""
        levels = next((m.get("efforts") or [] for m in self.models if m["id"] == self.model[0]), [])
        own = self.chat.info.get("overrides") or {} if self.chat_id else self.new
        wanted = own.get("reasoning_effort", self.settings.get("reasoning_effort") or "")
        return levels, wanted if wanted in levels else "high" if "high" in levels else ""

    def say(self) -> None:
        """The lines above and below the chat."""
        if not self.is_mounted or not self.main.query("#status"):
            return
        chat, sep, o = self.chat.info, f"  {self.signs['sep']}  ", self.options
        self.say_path()
        box = self.main.query_one(Box)
        box.placeholder = (
            "Write to go on, the model gets it as soon as it can"
            if self.chat.running
            else "Write a message, or / for commands"
        )
        said: dict[str, str] = {}
        model, choose = self.model
        said["model"] = "Choose a model: /model" if choose else self.name_of(model) or self.model_problem or "No model"
        if level := self.effort[1]:
            said["model"] += f"{sep}{effort_name(level)}"
        if self.model_problem and not self.shown_list():  # The list of chats says it otherwise.
            said["model"] = OFFLINE
        size = next((m["size"] for m in reversed(self.chat.path) if m.get("size")), None)
        if size and size.get("context_length"):
            said["context"] = f"{tokens(size['tokens'])} of {tokens(size['context_length'])}"
        usage = next((m["usage"] for m in reversed(self.chat.path) if m.get("usage")), None)
        if usage and usage.get("tokens_per_second"):
            said["speed"] = f"{usage['tokens_per_second']:.0f} tokens/s"
        if len(self.workspaces) > 1 and self.workspace:
            said["workspace"] = one_line(self.workspace["name"], 30)
        if (chat or self.new).get("temporary"):
            said["model"] += f"{sep}Temporary"
        if self.on_the_web:
            said["model"] += f"{sep}Web"
        first = self.first_of_pairs
        hints = Content(sep).join(
            Content(f"{key} {what}").stylize(Style.from_meta({"@click": f"app.{does}"}))
            for key, what, does in (
                *(
                    [(o.key("read" if self.chat.running else "stop"), "scroll", "key_name('read')")]
                    if self.chat.path and not self.pages
                    else []
                ),
                *([] if self.shown_list() else [(o.key("chats"), "chats", "key_name('chats')")]),
                (o.key("palette"), "find", "key_name('palette')"),
                (o.key("commands"), "commands", "key_name('commands')"),
                (as_shown(first), "more keys", "pairs"),
            )
            if key
        )
        text: Any = (
            Content.styled(
                ("" if self.live else "F2 another server   ") + f"{self.signs['bad']} {self.trouble} Trying again…",
                "$danger",
            )
            if self.trouble
            else Content(sep).join(
                hints if k == "hints" else Content(clean(said[k])) for k in o["status"] if said.get(k) or k == "hints"
            )
        )
        for one in (self.main.query_one(Log), self.main.query_one("#status")):
            one.set_class(self.in_chat, "reading")
        if self.in_chat:
            text = self.reading_hint()
        if self.chosen:
            text = Content.styled(
                "Esc back   ↑ ↓ others   "
                + ("Tab into it   " if self.visuals(self.chosen) else "")
                + "Enter all of it   C copy   E edit   R regenerate   X delete",
                "$accent",
            )
        if self.inside:
            text = Content.styled(self.inside_hint(), "$accent")
        if self.chord:
            text = Content.styled(
                f"{self.chord}, then one of these keys   ↑ ↓ ← → choose   Enter does it   Esc back", "$accent"
            )
        self.main.query_one("#status", Static).update(text)
        self._say_queue()
        self.say_around()
        self._say_welcome()
        self.tick()

    def approval(self) -> str:
        """Who decides about calls here: "ask", "auto" or "plan"."""
        chat = self.chat.info
        own = chat.get("overrides", {}).get("approval") if chat else self.new.get("approval")
        return own or self.settings.get("approval") or "ask"

    def plan_waits(self) -> bool:
        """Whether there is a reply that can be accepted as a plan."""
        chat, path = self.chat.info, self.chat.path
        return bool(
            chat
            and self.approval() == "plan"
            and not chat.get("parent_id")
            and not self.chat.running
            and self.me.get("computer")
            and path
            and path[-1]["role"] == "assistant"
            and path[-1]["status"] == "done"
        )

    def accept_plan(self, way: str) -> None:
        self.do("POST", f"/chats/{self.chat_id}/accept", {"approval": way}, "Accepted. It starts now")

    def _say_queue(self) -> None:
        queue, paused, line = (
            self.chat.queue,
            self.chat.info.get("queue_paused"),
            self.main.query_one("#waiting", Static),
        )
        commands = self.chat.commands
        planning = self.approval() == "plan"
        line.display = bool(queue or commands or planning)
        rows = [
            Content.styled(f"{self.signs['run']} {c['title']}  runs in the background", "$muted") for c in commands[:3]
        ]
        if len(commands) > 3:
            rows.append(Content.styled(f"{len(commands) - 3} more commands", "$muted"))
        if commands:
            rows.append(Content.styled("/commands to read or stop them", "$muted"))
        if planning:
            waits = self.plan_waits()
            rows.append(
                Content.styled(
                    "Plan first: nothing is changed until you accept"
                    + (". /accept to start the work" if waits else ""),
                    "$accent" if waits else "$muted",
                )
            )
        if queue:
            rows += [
                Content.styled(
                    f"{self.signs['wait']} {one_line(q['text'] or 'Files', 160)}{'  · at the next step' if q.get('soon') and self.chat.running else ''}",
                    "$muted",
                )
                for q in queue[:3]
            ]
            more = f"{len(queue) - 3} more. " if len(queue) > 3 else ""
            rows.append(
                Content.styled(
                    more
                    + (f"The queue waits: {STOPPED.get(paused, 'it is paused')}. " if paused else "")
                    + f"{self.options.key('queue')} to change it",
                    "$accent" if paused else "$muted",
                )
            )
        if rows:
            line.update(Content("\n").join(rows))

    def _say_welcome(self) -> None:
        if not (label := self.main.query_one("#welcome", Static)).display:
            return None
        if not self.live:
            return label.update(Content.styled("Connecting…", "$muted") if not self.trouble else "")
        if self.chat_id:
            return label.update(Content.styled("This chat is still empty" if self.chat.info else "Opening…", "$muted"))
        o, low = self.options, self.size.height < 20
        rows = [
            ("palette", "find a chat or a command"),
            ("commands", "all commands"),
            ("chats", "into the list of chats"),
            ("right", "into the list at the right"),
            ("look", "colours and layout"),
        ]
        head = Content.styled(one_line(self.settings.get("title") or "", 80) or self.called, "bold $accent")
        if self.new.get("temporary"):
            head = Content.assemble(head, ("\nThis chat will not be saved", "$muted"))
        if where := place_name(self.workspace, self.new):
            head = Content.assemble(head, (f"\nA new chat in {one_line(where, 80)}", "$muted"))
        width = max(len(o.key(k)) for k, _ in rows)
        lines = [
            Content.assemble((o.key(k).rjust(width), "$ink"), "  ", (what.ljust(26), "$muted"))
            for k, what in rows
            if o.key(k)
        ]
        label.update(head if low else Content("\n").join([head, Content(""), *lines]))
        return None

    def tick(self) -> None:
        busy = self.main.query("#busy")
        if not busy:
            return
        line, running = busy.first(Static), self.chat.running or self.chat.compacting
        line.display = bool(running)
        if not running:
            return
        self.frame += 1
        spin = self.signs["busy"]
        sign = spin[self.frame % len(spin)] if self.options["animation"] else self.signs["run"]
        m = next((m for m in reversed(self.chat.messages) if m["id"] == self.chat.running), {})
        phase = (
            PHASES.get(m.get("phase") or "waiting", "Working")
            if self.chat.running
            else "Making notes, so that there is room again"
        )
        read = m.get("reading") or {}
        if read.get("total") and m.get("phase") == "waiting":
            phase = f"Reading, {min(99, 100 * (read.get('read') or 0) / read['total']):.0f} %"
        stop = f"  {self.options.key('stop')} stops it" if self.options.key("stop") else ""
        line.update(
            Content.assemble(
                (f"{sign} ", "$accent"), (f"{phase}  {duration(time.monotonic() - self.started)}{stop}", "$muted")
            )
        )

    # --- the list of chats ---

    # --- keys ---

    async def on_event(self, event: events.Event) -> None:
        if isinstance(event, events.Key) and not event.is_forwarded:
            self.touched, self.typed = time.monotonic(), event.character or ""
            if self._take_key(event.key):
                return
        elif (
            isinstance(event, events.MouseDown)
            and self.peek
            and len(self.screen_stack) == 1
            and not self.main.query_one(Side).region.contains(event.screen_x, event.screen_y)
        ):
            self.leave_side()  # A click beside it, which also does what it does there.
        elif isinstance(event, (events.Paste, events.MouseDown)) and self._live_event(event):
            return
        elif isinstance(event, events.Paste) and len(self.screen_stack) == 1 and self.in_chat:
            self.to_box(box_only=True)
        elif (
            isinstance(event, events.MouseDown)
            and self.chord
            and not self.main.query_one(Chords).region.contains(event.screen_x, event.screen_y)
        ):
            self.end_pairs()
        await super().on_event(event)

    def _take_key(self, key: str) -> bool:
        keys = {k: name for name, given in self.options.keys.items() for k in given}
        if self.chord:
            shown = self.main.query_one(Chords)
            second = shown.at if key == "enter" and shown.at else as_written(key)
            does = keys.get(f"{self.chord_key} {second}")
            if not does and shown.key(key):
                return True
            self.end_pairs()
            if does:
                self.press(does)
            return True  # A key that means nothing here does not end up in the text.
        if len(self.screen_stack) > 1:
            if keys.get(key) == "quit":
                self.exit(0)
                return True
            # At once: what a password manager types right after it must not land in the box before.
            if key in ("tab", "shift+tab"):
                (self.screen.focus_next if key == "tab" else self.screen.focus_previous)()
                return True
            return False
        if key == "f2" and not self.live:
            self.change_server()
            return True
        if self._side_key(key):
            return True
        if self.pages and self._page_key(key):
            return True
        if self.inside and self._inside_key(key):
            return True
        if self.chosen and self._message_key(key):
            return True
        if self.in_chat and not self.chosen and self._reading_key(key):
            return True
        if key == "ctrl+c":
            self._ctrl_c()
            return True
        if (
            key[:4] == "alt+"
            and key[4:].isdecimal()
            and not self.writing.strip()
            and self.take_suggestion(int(key[4:]) - 1)
        ):
            return True
        box = self.main.query_one(Box)
        at = self.main.focused if isinstance(self.main.focused, (Area, Field)) else box
        if any(k.startswith(f"{key} ") for k in keys) and not (key == "ctrl+x" and at.has_focus and at.selected_text):
            self.begin_pairs(key)
            return True
        if key not in keys:
            return False
        if key == "escape" and self._escape():
            return True
        # First within what is written, and from its end through the chat.
        if key in ("ctrl+home", "ctrl+end") and isinstance(at, Area) and at.has_focus and at.text:
            there = at.document.end if key == "ctrl+end" else (0, 0)
            if at.selection != Selection.cursor(there):
                return False
        return self.press(keys[key])

    chord_key = typed = ""

    @property
    def first_of_pairs(self) -> str:
        """The key that most of the others follow, usually Ctrl+X."""
        firsts = [k.split()[0] for given in self.options.keys.values() for k in given if " " in k]
        return max(firsts, key=firsts.count, default="")

    def begin_pairs(self, first: str) -> None:
        self.chord_key, self.chord = first, as_shown(first)
        self.main.query_one(Chords).open(first)
        self.say()

    def end_pairs(self) -> None:
        self.chord = ""
        self.main.query_one(Chords).close()
        self.say()

    def action_pairs(self) -> None:
        self.end_pairs() if self.chord else self.begin_pairs(self.first_of_pairs)

    def action_key_name(self, name: str) -> None:
        """A click on what a key does."""
        if self.chord:
            self.end_pairs()
        self.press(name)

    def _page(self, by: int) -> None:
        """The chat, or what a question is about while the user is at it."""
        card = next(iter(self.main.query(AskCard)), None)
        if not (card and card.page(by)):
            self.main.query_one(Log).page(by)

    def _escape(self) -> bool:
        """What is open closes first, and only then a reply is stopped."""
        box = self.main.query_one(Box)
        if box.has_focus and box.close_items():
            return True
        if self.screen.get_selected_text():
            self.screen.clear_selection()
            return True
        if (card := next(iter(self.main.query(AskCard)), None)) and card.query_one("#ask-reason").has_focus:
            card.query_one("#ask-reason").display = False
            card.query_one("#ask-choices").focus()
            return True
        if self.main.query("Side.over, Right.over"):
            self.leave_side()
            return True
        return False

    def _ctrl_c(self) -> None:
        box, at = self.main.query_one(Box), self.main.focused
        if isinstance(at, Field) and at.secret:
            at = box
        chosen = at.selected_text if isinstance(at, (Area, Field)) else box.selected_text
        if text := self.screen.get_selected_text() or chosen:
            self.copy(text)
            self.screen.clear_selection()
        elif box.text.strip():
            box.past.append(box.text)
            box.put("")
            self.tell("Put away. The up arrow brings it back.")
        elif time.monotonic() - self.leaving < 2:
            self.exit(0)
        else:
            self.leaving = time.monotonic()
            self.tell("Ctrl+C once more to leave. A reply goes on without you.")

    def copy(self, text: str, said: str = "Copied") -> None:
        """Through the terminal, which also works over SSH, and with the program of the system where there is one."""
        self.copy_to_clipboard(text)
        for command in (
            (["clip"],)
            if sys.platform == "win32"
            else (["pbcopy"],)
            if sys.platform == "darwin"
            else (["wl-copy"],)
            if os.environ.get("WAYLAND_DISPLAY")
            else (["xclip", "-selection", "clipboard"],)
            if os.environ.get("DISPLAY")
            else ()
        ):
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                subprocess.run(
                    command,
                    input=text.encode("utf-16" if command == ["clip"] else "utf-8"),
                    timeout=3,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
        self.tell(said)

    def text_menu(self, box: Area | Field, at: Offset) -> None:
        """The right button in a text box. The rows have the letters of the keys that do the same."""

        def do(what: str) -> Callable[[], Any]:
            return lambda: self.run_worker(box.run_action(what))

        nothing = "A password is not copied." if box.secret else "" if box.selected_text else "Nothing is selected."
        self.push_screen(
            Menu(
                [
                    Command("cut", "", "Cut", do("cut"), keys="X", off=nothing),
                    Command("copy", "", "Copy", do("copy"), keys="C", off=nothing),
                    Command("paste", "", "Paste", do("paste"), keys="V"),
                    Command("all", "", "Select all", do("select_all"), keys="A"),
                    Command("undo", "a", "Undo", do("undo"), keys="Z"),
                    Command("redo", "a", "Redo", do("redo"), keys="Y"),
                ],
                at,
            ),
            lambda c: self.start(c) if c else None,
        )

    def press(self, name: str) -> bool:
        log = self.main.query_one(Log)
        if not self.live and name not in ("quit", "look"):
            return True
        done: dict[str, Callable[[], Any]] = {
            "palette": lambda: self.palette(),
            "commands": lambda: self.palette(">"),
            "find_chat": lambda: self.palette("@"),
            "lock": self.lock_all,
            "quit": lambda: self.exit(0),
            "new": lambda: self.open_new(),
            "chats": self.enter_side,
            "hide_chats": self.toggle_side,
            "to_lists": self.go_side,
            "right": lambda: self.enter_side(True),
            "hide_right": lambda: self.toggle_side(True),
            "next_chat": lambda: self.beside(1),
            "previous_chat": lambda: self.beside(-1),
            "retry": lambda: self.run_command("regenerate"),
            "model": lambda: self.run_command("model"),
            "details": log.fold_all,
            "copy_reply": self.copy_reply,
            "editor": self.edit_outside,
            "browser": self.browse,
            "queue": self.change_queue,
            "look": self.change_look,
            "message": self.choose,
            "files": self.change_files,
            "pictures": self.show_pictures,
            "library": self.open_library,
            "made": self.open_made,
            "cards": self.into_cards,
            "steps": self.open_steps,
            "menu": self.open_menu,
            "inside": self.go_inside,
            "settings": self.open_settings,
            "tools": lambda: self.run_command("tools"),
            "tasks": self.open_tasks,
            "agents": self.open_agents,
            "paste_picture": self.paste_picture,
            "plan": self.fold_around,
            "changes": self.changed_files,
            "context": lambda: self.run_command("context"),
            "page_up": lambda: self._page(-1),
            "page_down": lambda: self._page(1),
            "top": lambda: (log.release_anchor(), log.scroll_home(animate=False)),
            "bottom": log.follow_end,
            "read": self.to_chat,
            "stop": self.stop,
        }
        done[name]()
        return True

    def stop(self) -> None:
        if self.chat.running:
            self.do("POST", f"/chats/{self.chat_id}/stop")
        elif self.chat.compacting:
            self.do("DELETE", f"/chats/{self.chat_id}/compact")
        else:
            self.to_chat()

    def box_changed(self) -> None:
        self.say_around()
        self.keep_draft()

    def beside(self, way: int) -> None:
        # Also in folders that are folded.
        ids = [
            r.id
            for r in listed(self.workspace, self.chats, self.is_recent, set(), {}, None, time.time() * 1000)
            if r.kind == "chat"
        ]
        if ids:
            at = ids.index(self.chat_id) + way if self.chat_id in ids else 0 if way > 0 else -1
            self.open(ids[at % len(ids)])

    def open_new(self, temporary: bool = False) -> None:
        self.new = {"temporary": True} if temporary else {}
        self.open(None)

    def copy_reply(self) -> None:
        reply = next((m for m in reversed(self.chat.path) if m["role"] == "assistant" and text_of(m)), None)
        if reply:
            self.copy(clean(text_of(reply)), "The reply is copied")
        else:
            self.tell("There is no reply yet.")

    def browse(self) -> None:
        self.open_url(f"{self.client.address}/#/" + (f"chat/{self.chat_id}" if self.chat_id else ""))

    @on(Markdown.LinkClicked)
    def _link(self, event: Markdown.LinkClicked) -> None:
        """Nothing from a reply opens before the user saw where it leads."""
        event.stop()
        href = clean(event.href)
        if href.startswith("/"):
            href = self.client.address + href
        self.ask_link(href)
        return

    def ask_link(self, href: str) -> None:
        href = clean(href)
        if not href.startswith(("http://", "https://", "mailto:")):
            return self.tell(f"This link is not opened: {one_line(href)}")
        self.push_screen(
            Choose("Open this in the browser?", href, [("open", "Open it"), ("copy", "Copy it"), ("no", "Leave it")]),
            lambda a: self.open_url(href) if a == "open" else self.copy(href) if a == "copy" else None,
        )
        return None

    def write_outside(self, text: str, ending: str) -> str | None:
        """The editor of the user, from VISUAL or EDITOR."""
        editor = (
            os.environ.get("VISUAL") or os.environ.get("EDITOR") or ("notepad" if sys.platform == "win32" else "nano")
        )
        handle, name = tempfile.mkstemp(ending, "calharness-")
        file = Path(name)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                out.write(text)
            parts = [p.strip('"') for p in shlex.split(editor, posix=sys.platform != "win32")]
            self.colour_edges(False)
            with self.suspend():
                code = subprocess.run([*parts, name], check=False).returncode
            self.colour_edges(self.options["edges"])
            self.refresh(layout=True)
            if code:
                self.tell(f"The editor ended with {code}, so nothing was changed.", bad=True)
                return None
            return file.read_text("utf-8-sig")
        except (OSError, ValueError) as error:
            self.tell(f"{editor} could not be used: {error}. Set EDITOR to another one.", bad=True)
            return None
        finally:
            file.unlink(missing_ok=True)

    def edit_outside(self) -> None:
        box = self.main.query_one(Box)
        if (text := self.write_outside(box.text, ".md")) is not None:
            box.put(text.rstrip("\n"))
        box.focus()

    @on(AskCard.Edit)
    def _edit_call(self, event: AskCard.Edit) -> None:
        if (text := self.write_outside(json.dumps(event.input, indent=2, ensure_ascii=False), ".json")) is not None:
            event.card.change(text)

    @on(AskCard.Advise)
    def _advise(self, event: AskCard.Advise) -> None:
        self.do("POST", f"/chats/{self.chat_id}/recommend", {"call_id": event.call})

    @on(AskCard.Answered)
    async def _answered(self, event: AskCard.Answered) -> None:
        if (
            await self.ask("POST", f"/chats/{self.chat_id}/approve", {"call_id": event.call, **event.body}) is None
            or event.body["decision"] == "hold"
        ):
            for card in self.main.query(AskCard):
                card.failed()

    # --- sending ---

    async def begin(self) -> str | None:
        """The new chat, once something is said in it."""
        body = {
            **({"model": self.new["model"]} if self.new.get("model") else {}),
            **({"temporary": True} if self.new.get("temporary") else {}),
            **({"workspace_id": self.workspace_id} if self.workspace_id else {}),
            **{k: self.new[k] for k in ("mount_id", "folder_id") if self.new.get(k)},
            **({"servers": self.new["servers"]} if self.new.get("servers") is not None else {}),
            "overrides": {k: self.new[k] for k in ("approval", "tool_policy", "reasoning_effort") if self.new.get(k)},
        }
        made = await self.ask("POST", "/chats", body)
        return made["id"] if made else None

    @work(exclusive=True, group="set-up")
    async def set_up(self) -> None:
        """Makes the chat before its first message, so that all its settings can be changed. What was typed goes along."""
        if self.chat_id or not self.live:
            return
        place, box = self.workspace_id, self.main.query_one(Box)
        temporary = bool(self.new.get("temporary"))
        if not (id := await self.begin()):
            return
        kept = (box.text, self.files, self.marks)
        if not temporary:
            self.unsaved = (place, id, hide(self.writing, self.library), list(self.files))
            await self.save_draft()
        self.unsaved = (place, None, "", [])
        await self.save_draft()
        if self.chat_id or self.workspace_id != place:  # The user went on to another chat meanwhile.
            return
        self.put_draft(("", [], {}))
        self.drafts[id], self.new = kept, {}
        with contextlib.suppress(Failed):
            self.chats = await self.client.call("GET", "/chats")
        self.open(id)
        for _ in range(200):
            if self.chat.info or self.chat_id != id:
                break
            await asyncio.sleep(0.05)
        if self.chat_id == id and self.chat.info:
            self.open_settings(True)

    def _may_send(self) -> bool:
        if not self.live:
            self.tell(self.trouble or "Not connected yet.", bad=True)
            return False
        if self.model[1]:
            self.tell("Several models are loaded. Choose the one that should answer.")
            self.run_command("model")
            return False
        return True

    @on(Box.Sent)
    def _sent(self, event: Box.Sent) -> None:
        if not self.sending and self._may_send():
            self.sending = True
            self.send(event.text)

    @work
    async def send(
        self,
        text: str,
        command: dict[str, str] | None = None,
        files: bool = True,
        context: str = "",
        about: dict[str, str] | None = None,
    ) -> None:
        """The text and its files leave the box only when the server has them."""
        try:
            box, given, was = self.main.query_one(Box), list(self.files), self.chat_id
            along = await self.gather(text) if files else []
            id = (was or await self.begin()) if along is not None else None
            answer = id and await self.ask(
                "POST",
                f"/chats/{id}/send",
                {
                    "text": hide(text, self.library),
                    "attachments": along,
                    "queue": True,
                    **({"command": command} if command else {}),
                    **({"context": context} if context else {}),
                    **({"about": about} if about else {}),
                },
            )
            if not answer:
                if command and not box.text:
                    box.put(text)
                if id and self.chat_id is None:  # The chat is there by now, so what was written goes on in it.
                    kept = (box.text, self.files, self.marks)
                    self.put_draft(("", [], {}))
                    self.new = {}
                    self.open(id)
                    self.put_draft(kept)
                return
            if self.chat_id != was:  # The user went on to another chat meanwhile.
                self.drafts.pop(was, None)
                return
            self.back_to(0)  # To the reply.
            box.past.append(text)
            if box.text.strip("\n") == text:
                box.put("")
            if files:
                self.files, self.marks = [f for f in self.files if f not in given], {}
            self.files_changed()
            if was is None:
                self.new = {}
                await self.save_draft()
                self.open(id)
            log = self.main.query_one(Log)
            log.scroll_end(animate=False)
            log.anchor()
        finally:
            self.sending = False

    @on(Box.Picked)
    def _command(self, event: Box.Picked) -> None:
        self.start(event.command, event.text)

    @on(Box.Unknown)
    def _unknown(self, event: Box.Unknown) -> None:
        self.tell(f"There is no command /{event.name}. To send this as it is, put a space in front.", bad=True)

    # --- commands ---

    def start(self, c: Command, text: str | None = None) -> None:
        if c.off:
            return self.tell(c.off)
        self.recent = [c.id, *(r for r in self.recent if r != c.id)][:20]
        if c.list:
            self.push_screen(
                Palette(c.list(), title=c.title.rstrip("…")), lambda found: self.start(found) if found else None
            )
        elif c.ask and (text or "").strip() == "" and (text is None or not c.empty):
            self.push_screen(
                Line(c.title, placeholder=c.placeholder),
                lambda said: self.run_worker(c.ask(said)) if said and c.ask else None,
            )
        elif c.ask:
            self.run_worker(c.ask((text or "").strip()))
        elif c.run:
            c.run()
        return None

    def run_command(self, id: str) -> None:
        if c := next((c for c in self.commands() if c.id == id), None):
            self.start(c)
        else:
            self.tell("That is not possible now.")

    def palette(self, start: str = "") -> None:
        self.push_screen(
            Palette(self.commands() + self.chat_commands(), start, recent=self.recent, search=self.search),
            lambda c: self.start(c) if c else None,
        )

    def chat_commands(self) -> list[Command]:
        names = {w["id"]: w["name"] for w in self.workspaces}
        return [
            Command(
                c["id"],
                "Chats",
                one_line(c["title"]),
                lambda id=c["id"]: self.open(id),
                hint="Waits for you"
                if c.get("needs_answer")
                else ""
                if c["workspace_id"] == self.workspace_id
                else one_line(names.get(c["workspace_id"], ""), 30),
                quiet=i >= 5,
                on=c["id"] == self.chat_id or None,
            )
            for i, c in enumerate(
                sorted((c for c in self.chats if not c.get("parent_id")), key=lambda c: -c["updated_at"])
            )
        ]

    async def search(self, words: str) -> list[Command]:
        try:
            found = await self.client.call("GET", "/search?" + urlencode({"q": words}))
        except Failed as error:
            self.tell(error, bad=True)
            return []
        return [
            Command(
                f"hit {i}",
                "",
                one_line(h["messages"][0]["snippet"]) if h["messages"] else one_line(h["title"]),
                lambda id=h["chat_id"]: self.open(id),
                hint=one_line(h["title"], 40),
            )
            for i, h in enumerate(found)
        ]

    def commands(self) -> list[Command]:
        """Named and ordered as on the page. What is not here yet is still in the browser."""
        chat, path, running, o, group, this = (
            self.chat.info,
            self.chat.path,
            bool(self.chat.running),
            self.options,
            "Actions",
            "This chat",
        )
        id, last, wait = self.chat_id, path[-1] if path else None, "Wait for the reply" if running else ""
        now = self.approval()

        async def rename(title: str) -> None:
            await self.ask("PATCH", f"/chats/{id}", {"title": title}, "Renamed")

        async def goal(text: str) -> None:
            if not text:
                return await self.goal_menu()
            if (
                self._may_send()
                and (to := id or await self.begin())
                and await self.ask("PUT", f"/chats/{to}/goal", {"text": text}) is not None
                and not id
            ):
                self.new = {}
                self.open(to)
            return None

        def approve(way: str) -> None:
            new = "ask" if now == way else way
            said = {
                "ask": "Tool calls in this chat ask you first again",
                "auto": "Tool calls in this chat are now approved automatically",
                "plan": "Nothing is changed in this chat until you accept a plan",
            }[new]
            if chat:
                self.do("PATCH", f"/chats/{id}", {"overrides": {"approval": new}}, said)
            else:
                self.new["approval"] = new
                self.tell(said)

        def pick(model: str) -> None:
            if chat:
                self.do("PATCH", f"/chats/{id}", {"model": model})
            else:
                self.new["model"] = model
                self.say()

        def think(level: str) -> None:
            if chat:
                self.do("PATCH", f"/chats/{id}", {"overrides": {"reasoning_effort": level}})
            else:
                self.new["reasoning_effort"] = level
                self.say()

        out = [
            Command("new", group, "New chat", self.open_new, keys=o.key("new"), slash=["new", "clear"]),
            Command(
                "new-temporary",
                group,
                "New temporary chat",
                lambda: self.open_new(True),
                hint="Not saved",
                words="private incognito secret unsaved",
                slash=["temporary", "temp"],
            ),
        ]
        out += [c for m in self.chat.path for c in self.making_commands(m, group, False)]
        if running:
            out.append(Command("stop", group, "Stop this reply", self.stop, keys=o.key("stop"), slash=["stop"]))
        elif last:
            out.append(
                Command(
                    "regenerate",
                    group,
                    "Regenerate the last reply",
                    lambda: self.do("POST", f"/messages/{last['id']}/regenerate"),
                    keys=o.key("retry"),
                    words="again retry",
                    slash=["retry", "regenerate"],
                )
            )
            if last["role"] == "assistant":
                out.append(
                    Command(
                        "continue",
                        group,
                        "Continue the last reply",
                        lambda: self.do("POST", f"/messages/{last['id']}/continue"),
                        quiet=True,
                        slash=["continue"],
                    )
                )
            if len(self.chat.messages) > len(path):
                out.append(
                    Command(
                        "versions",
                        group,
                        "Other versions of a message…",
                        list=self.version_list,
                        words="branch sibling",
                        quiet=True,
                        slash=["versions"],
                    )
                )
            out.append(Command("edit", group, "Edit your last message", self.edit_last, quiet=True, slash=["edit"]))
        if not (chat or {}).get("parent_id"):
            out.append(
                Command(
                    "goal",
                    group,
                    "Change the goal" if (chat or {}).get("goal") else "Set a goal",
                    ask=goal,
                    hint="Works on it until it is reached",
                    words="until done autonomous loop target",
                    placeholder="What is to be true at the end",
                    empty=bool((chat or {}).get("goal")),
                    slash=["goal"],
                )
            )
        if self.chat.queue:
            out.append(
                Command("queue", group, "Queued messages", self.change_queue, keys=o.key("queue"), slash=["queue"])
            )
        if self.chat.commands:
            out.append(
                Command(
                    "commands",
                    group,
                    "Commands in the background",
                    self.show_commands,
                    words="output running stop server",
                    slash=["commands"],
                )
            )
        current, (levels, level) = self.model[0], self.effort
        if levels:
            out.append(
                Command(
                    "effort",
                    group,
                    "Change the reasoning effort…",
                    hint=effort_name(level) if level else "",
                    words="thinking level think longer",
                    slash=["effort"],
                    list=lambda: [
                        Command(x, "Reasoning effort", effort_name(x), lambda x=x: think(x), on=x == level or None)
                        for x in levels
                    ],
                )
            )
        out += [
            Command(
                "model",
                group,
                "Change the model…",
                hint=self.name_of(current),
                keys=o.key("model"),
                words="switch llm",
                slash=["model"],
                list=lambda: [
                    Command(
                        m["id"],
                        "Models",
                        clean(m["name"]),
                        lambda x=m["id"]: pick(x),
                        hint="Loaded" if m.get("loaded") else "",
                        words=m["id"],
                        on=m["id"] == current or None,
                    )
                    for m in self.models
                ],
            ),
            *(
                [
                    Command(
                        "web",
                        group,
                        "Web search in this chat",
                        self.turn_web,
                        words="internet browse globe search online",
                        on=self.on_the_web,
                        switch=True,
                        quiet=True,
                        slash=["web"],
                    )
                ]
                if self.me.get("computer")
                else []
            ),
            Command(
                "approval",
                group,
                "Auto-approve tool calls in this chat",
                lambda: approve("auto"),
                words="permission ask judge",
                on=now == "auto",
                switch=True,
                quiet=True,
                slash=["auto"],
            ),
            Command(
                "plan-first",
                group,
                "Plan first in this chat",
                lambda: approve("plan"),
                words="permission read only look change nothing accept",
                on=now == "plan",
                switch=True,
                quiet=True,
                slash=["plan-first"],
            ),
            *(
                [
                    Command(
                        "accept-plan",
                        group,
                        "Accept the plan…",
                        words="start work carry out",
                        slash=["accept"],
                        list=lambda: [
                            Command(
                                f"accept-{way}",
                                "Accept the plan",
                                title,
                                lambda way=way: self.accept_plan(way),
                                hint=hint,
                            )
                            for way, title, hint in (
                                (
                                    "ask",
                                    "Accept, and ask me as usual",
                                    "You are asked about calls that are not allowed yet",
                                ),
                                ("auto", "Accept, auto-approve", "Calls that are clearly safe run by themselves"),
                            )
                        ],
                    )
                ]
                if self.plan_waits()
                else []
            ),
            Command(
                "workspace",
                group,
                "Switch workspace…",
                hint=one_line((self.workspace or {}).get("name") or "", 40),
                words="project folder",
                slash=["workspace"],
                list=lambda: [
                    Command(
                        w["id"],
                        "Workspaces",
                        clean(w["name"]),
                        lambda x=w: self.enter(x),
                        hint="Locked" if w["locked"] else "",
                        on=w["id"] == self.workspace_id or None,
                    )
                    for w in self.workspaces
                ],
            ),
            Command(
                "details",
                group,
                "Unfold or fold thoughts and tool calls",
                self.main.query_one(Log).fold_all,
                keys=o.key("details"),
                slash=["details"],
            ),
            Command(
                "look",
                group,
                "Look and layout",
                self.change_look,
                keys=o.key("look"),
                words="theme colours colors appearance settings dark light",
                slash=["look", "theme"],
            ),
            Command("keys", group, "Keys", self.show_keys, words="shortcuts keyboard bindings", slash=["keys"]),
            Command(
                "chat-list",
                group,
                "Show or hide the list of chats",
                self.toggle_side,
                keys=o.key("hide_chats"),
                words="sidebar",
                quiet=True,
                slash=["chats"],
            ),
            Command(
                "right-list",
                group,
                "Show or hide the list at the right",
                lambda: self.toggle_side(True),
                keys=o.key("hide_right"),
                hint="Library, images, sub-agents, tasks",
                words="sidebar rail panel",
                quiet=True,
                slash=["side"],
            ),
            Command(
                "editor",
                group,
                "Write in your own editor",
                self.edit_outside,
                keys=o.key("editor"),
                words="vim nano code",
                quiet=True,
                slash=["editor"],
            ),
            *(
                [
                    Command(
                        "library",
                        group,
                        "Library",
                        self.open_library,
                        keys=o.key("library"),
                        words="files folders texts knowledge base documents deleted",
                        slash=["library"],
                    ),
                    Command(
                        "made",
                        group,
                        "Generated images",
                        self.open_made,
                        keys=o.key("made"),
                        words="pictures made plugins forge photos",
                        slash=["generated", "made"],
                    ),
                ]
                if self.workspace_id
                else []
            ),
            *(
                [
                    Command(
                        "cards",
                        group,
                        "Into the last card of a plugin",
                        self.into_cards,
                        keys=o.key("cards"),
                        words="forge image generate prompt form panel",
                        slash=["card"],
                    ),
                    Command(
                        "all-cards",
                        group,
                        "Cards of this chat",
                        self.open_cards,
                        words="forge image generate prompt form panel plugins",
                        slash=["cards"],
                    ),
                ]
                if self.card_labels and self.chat_id
                else []
            ),
            Command(
                "browser",
                group,
                "Open in the browser",
                self.browse,
                keys=o.key("browser"),
                words="web page pictures",
                slash=["browser", "web"],
            ),
            Command(
                "help",
                group,
                "All commands",
                lambda: self.palette(">"),
                keys=o.key("commands"),
                quiet=True,
                slash=["help", "commands"],
            ),
            *(
                []
                if self.looking
                else [
                    Command(
                        "lock-all",
                        group,
                        "Lock CalHarness",
                        self.lock_all,
                        keys=o.key("lock"),
                        hint="In this terminal, until your password is given",
                        words="password close away screen",
                        quiet=True,
                        slash=["lock"],
                    )
                ]
            ),
            Command(
                "sign-out",
                group,
                "Sign out",
                self.sign_out,
                hint=one_line(self.me.get("name") or "", 40),
                words="log out",
                quiet=True,
                slash=["logout"],
            ),
            Command(
                "quit",
                group,
                "Leave",
                lambda: self.exit(0),
                keys=o.key("quit"),
                words="exit close",
                quiet=True,
                slash=["quit", "exit"],
            ),
        ]
        if (w := self.workspace) and w["has_password"] and not w["locked"]:
            out.append(
                Command(
                    "lock",
                    group,
                    "Lock this workspace",
                    self.lock,
                    hint=one_line(w["name"], 40),
                    words="password close",
                    quiet=True,
                )
            )
        out.append(
            Command(
                "attach",
                group,
                "Attach a file",
                ask=self.attach_path,
                keys=o.key("files"),
                words="upload picture document file",
                placeholder="Its path, or nothing to find one with @",
                empty=True,
                slash=["attach", "file"],
            )
        )
        out.append(
            Command(
                "paste-picture",
                group,
                "Attach the picture in the clipboard",
                self.paste_picture,
                keys=o.key("paste_picture"),
                words="paste image screenshot",
                quiet=True,
                slash=["paste"],
            )
        )
        if chat and path:
            out += [
                Command(
                    "message",
                    this,
                    "Choose a message",
                    self.choose,
                    hint="Edit, pin, delete, raw data",
                    keys=o.key("message"),
                    words="select timeline rewind back older history",
                    slash=["messages", "rewind"],
                ),
                Command(
                    "pictures",
                    this,
                    "Pictures, large",
                    self.show_pictures,
                    keys=o.key("pictures"),
                    words="images photos view gallery zoom",
                    slash=["pictures", "images"],
                ),
                Command(
                    "context",
                    this,
                    "What the model sees",
                    self.show_context,
                    keys=o.key("context"),
                    words="context tokens request prompt",
                    slash=["context"],
                ),
                *(
                    [Command("aside-open", this, "Back to your question on the side", self.open_aside, words="btw")]
                    if id in self.asides
                    else []
                ),
                Command(
                    "aside",
                    this,
                    "Ask something on the side",
                    ask=self.ask_aside,
                    hint="Not part of the chat",
                    words="question btw throwaway quick",
                    placeholder="Your question",
                    files=True,
                    empty=id in self.asides,
                    slash=["aside", "btw"],
                ),
                Command(
                    "plan",
                    this,
                    "Change the plan" if plan_of(path) else "Write a plan",
                    self.edit_plan,
                    words="steps todo list",
                    quiet=True,
                    slash=["plan"],
                ),
                Command(
                    "changes",
                    this,
                    "Changed files",
                    self.changed_files,
                    keys=o.key("changes"),
                    words="diff edits undo",
                    quiet=True,
                    slash=["diff", "changes"],
                ),
                Command(
                    "undo-files",
                    this,
                    "Undo the last changes to files…",
                    self.undo_last,
                    off=wait,
                    words="revert back",
                    quiet=True,
                    slash=["undo"],
                ),
                *([notes] if (notes := self.notes_command()) else []),
            ]
            if self.suggestions:
                out.append(
                    Command(
                        "suggestions",
                        this,
                        "What to say next…",
                        list=lambda: [
                            Command(str(i), "", clean(s), lambda i=i: self.take_suggestion(i))
                            for i, s in enumerate(self.suggestions)
                        ],
                        words="suggested ideas",
                        quiet=True,
                        slash=["suggestions"],
                    )
                )
        if chat:
            answered = last is not None and last["role"] == "assistant"
            out += [
                Command(
                    "copy",
                    this,
                    "Copy the last reply",
                    self.copy_reply,
                    keys=o.key("copy_reply"),
                    words="clipboard",
                    slash=["copy"],
                ),
                *(
                    [
                        Command(
                            "keep",
                            this,
                            "Keep this chat",
                            lambda: self.do("POST", f"/chats/{id}/keep", said="The chat is kept"),
                            hint="Saves it",
                            off=wait,
                            slash=["keep"],
                        )
                    ]
                    if chat.get("temporary")
                    else []
                ),
                Command(
                    "compact",
                    this,
                    "Compact this chat",
                    lambda: self.do("POST", f"/chats/{id}/compact"),
                    hint="Notes in place of older messages",
                    words="room context shorten summarise",
                    quiet=True,
                    off=wait or ("" if answered else "Nothing to shorten yet"),
                    slash=["compact"],
                ),
                Command(
                    "fork",
                    this,
                    "Fork this chat",
                    self.fork,
                    hint="A copy to go on with",
                    words="branch copy duplicate",
                    quiet=True,
                    off=wait or ("" if last else "It is still empty"),
                    slash=["fork", "branch"],
                ),
                Command(
                    "rename",
                    this,
                    "Rename this chat",
                    ask=rename,
                    words="title name",
                    placeholder="New title",
                    quiet=True,
                    slash=["rename", "title"],
                ),
                Command(
                    "export",
                    this,
                    "Save this chat as a file…",
                    self.export,
                    words="download export markdown html pdf json zip",
                    quiet=True,
                    off="" if path else "It is still empty",
                    slash=["export"],
                ),
                *(
                    []
                    if running
                    else [
                        Command(
                            "post-process",
                            this,
                            "Post process this chat",
                            lambda: self.do("POST", f"/chats/{id}/post-process"),
                            hint="Recap and summaries of all replies",
                            quiet=True,
                            slash=["summarise", "summarize"],
                        )
                    ]
                ),
                *(
                    []
                    if chat.get("temporary")
                    else [
                        Command(
                            "pin",
                            this,
                            "Unpin this chat" if chat["pinned"] else "Pin this chat",
                            lambda: self.do(
                                "PATCH",
                                f"/chats/{id}",
                                {"pinned": not chat["pinned"]},
                                "Unpinned" if chat["pinned"] else "Pinned to the top of the list",
                            ),
                            quiet=True,
                            slash=["pin"],
                        )
                    ]
                ),
                Command("delete", this, "Delete this chat…", self.delete, words="remove", quiet=True, slash=["delete"]),
            ]
        out += self.around_commands()
        for p in self.plugins:
            for c in p.get("commands") or [] if p.get("enabled") and p.get("ready") else []:
                out.append(self._plugin_command(p, c, wait))
        return out

    def _plugin_command(self, p: dict[str, Any], c: dict[str, Any], wait: str) -> Command:
        name = f"{p['id']}:{c['id']}"

        async def go(text: str) -> None:
            if c.get("shows"):
                self.send(f"/{name} {text}".strip(), {"plugin": p["id"], "command": c["id"]}, bool(c.get("files")))
            else:
                await self.ask(
                    "POST",
                    f"/chats/{self.chat_id}/command",
                    {"plugin": p["id"], "command": c["id"], "text": hide(text, self.library)},
                )

        off = (
            wait
            if c.get("shows")
            else "Open a chat first"
            if not self.chat_id
            else wait
            or ("" if self.chat.path and self.chat.path[-1]["role"] == "assistant" else "Needs a reply to go below")
        )
        return Command(
            f"plugin {p['id']} {c['id']}",
            "Plugins",
            clean(c["label"]),
            hint=one_line(c.get("hint") or p["name"], 60),
            words=f"{p['name']} {name}",
            ask=go,
            placeholder=clean(c.get("placeholder") or "Text"),
            empty=True,
            files=True,
            off=off,
            slash=[name],
        )

    async def goal_menu(self) -> None:
        goal, id = self.chat.info.get("goal") or {}, self.chat_id
        on = goal.get("state") == "on"
        state = {
            "on": "It works on it.",
            "paused": "It is paused.",
            "done": "It is reached.",
            "blocked": "It cannot go on.",
            "limit": "It came to its limit.",
        }.get(goal.get("state", ""), "")
        rows = [
            ("back", "Leave it"),
            ("change", "Set another goal" if goal.get("state") in ("done", "blocked", "limit") else "Change it"),
            *([("pause", "Pause it")] if on else [("go", "Go on with it")] if goal.get("state") != "done" else []),
            ("clear", "Take the goal away"),
        ]

        def answer(picked: str | None) -> None:
            if picked == "change":
                self.push_screen(
                    Write("The goal of this chat", goal.get("text", ""), [("save", "Set it")]),
                    lambda given: self.do("PUT", f"/chats/{id}/goal", {"text": given[1].strip()}) if given else None,
                )
            elif picked in ("pause", "go"):
                self.do("PATCH", f"/chats/{id}/goal", {"paused": picked == "pause"})
            elif picked == "clear":
                self.do("DELETE", f"/chats/{id}/goal")

        self.push_screen(
            Choose(
                "The goal of this chat",
                "\n".join(t for t in (goal.get("text", ""), state, goal.get("said") or "") if t),
                rows,
            ),
            answer,
        )

    def version_list(self) -> list[Command]:
        versions, out = versions_of(self.chat.messages), []
        known = {m["id"]: m for m in self.chat.messages}
        for m in self.chat.path:
            for n, other in enumerate(versions[m["id"]], 1):
                if len(versions[m["id"]]) > 1:
                    whose = "Yours" if m["role"] == "user" else "Reply"
                    out.append(
                        Command(
                            other,
                            "",
                            f"{whose} {n}: {one_line(text_of(known[other]) or 'No text', 120)}",
                            lambda x=other: self.do("POST", f"/messages/{x}/activate"),
                            on=other == m["id"] or None,
                        )
                    )
        return out[::-1]

    def edit_last(self) -> None:
        mine = next((m for m in reversed(self.chat.path) if m["role"] == "user"), None)
        self.edit_message(mine) if mine else self.tell("There is no message of yours yet.")

    @work
    async def fork(self, message: str = "") -> None:
        if made := await self.ask("POST", f"/messages/{message or self.chat.path[-1]['id']}/branch"):
            self.open(made["id"])

    def delete(self, chat: dict[str, Any] | None = None) -> None:
        """Says what it has in the Library, and whether that goes too. As DeleteChat in Files.tsx."""
        id, title = (chat or self.chat.info)["id"], one_line((chat or self.chat.info)["title"], 80)

        async def go(files: bool) -> None:
            if await self.ask("DELETE", f"/chats/{id}", {"files": files}) is not None and self.chat_id == id:
                self.open(None)

        async def ask() -> None:
            try:
                found = await self.client.call("GET", f"/chats/{id}/files")
                gone, stay, said = len(found["go"]), len(found["stay"]), ""
            except Failed as error:
                gone, stay, said = 0, 0, f"\nIts files could not be looked up, so they stay: {error}"
            if stay:
                said = f"\n{counted(stay, 'file')} of it {'is' if stay == 1 else 'are'} used elsewhere or yours, and {'stays' if stay == 1 else 'stay'} in the Library."
            answers = [
                ("no", "Keep it"),
                *([("files", f"Delete it, and {counted(gone, 'file')} that nothing else uses")] if gone else []),
                ("yes", "Delete it, and keep its files in the Library" if gone else "Delete it"),
            ]
            answer = await self.push_screen_wait(
                Choose("Delete this chat?", f"{title}, with all its versions. This cannot be undone.{said}", answers)
            )
            if answer in ("yes", "files"):
                await go(answer == "files")

        self.run_worker(ask())

    def change_queue(self) -> None:
        chat, queue = self.chat_id, self.chat.queue
        if not queue:
            return self.tell("Nothing waits in the queue.")

        def one(q: dict[str, Any]) -> None:
            def answer(a: str | None) -> None:
                if a == "now":
                    self.do("POST", f"/queue/{q['id']}/send")
                elif a == "remove":
                    self.do("DELETE", f"/queue/{q['id']}")
                elif a == "edit" and (text := self.write_outside(q["text"], ".md")) and text.strip():
                    self.do("PATCH", f"/queue/{q['id']}", {"text": text.rstrip("\n")})

            self.push_screen(
                Choose(
                    "Queued message",
                    one_line(q["text"], 400),
                    [
                        ("back", "Leave it"),
                        ("now", "Send it now, which stops the reply"),
                        ("edit", "Change it, in the editor"),
                        ("remove", "Take it out"),
                    ],
                ),
                answer,
            )

        paused = bool(self.chat.info.get("queue_paused"))
        rows = [
            Command(
                "pause",
                "",
                "Go on with the queue" if paused else "Pause the queue",
                lambda: self.do("PATCH", f"/chats/{chat}/queue", {"paused": not paused}),
            )
        ]
        rows += [Command(q["id"], "", one_line(q["text"] or "Files", 200), lambda x=q: one(x)) for q in queue]
        self.push_screen(Palette(rows, title="Queued messages"), lambda c: self.start(c) if c else None)
        return None

    def show_commands(self) -> None:
        rows = [
            Command(c["id"], "Read the output", c["title"], lambda c=c: self.read_command(c))
            for c in self.chat.commands
        ]
        rows += [
            Command(
                f"stop {c['id']}",
                "Stop",
                f"Stop {c['title']}",
                lambda c=c: self.do("POST", f"/chats/{self.chat_id}/commands/{c['id']}/stop"),
            )
            for c in self.chat.commands
        ]
        self.push_screen(Palette(rows, title="Commands in the background"), lambda c: self.start(c) if c else None)

    def read_command(self, command: dict[str, Any]) -> None:
        """Its output, which grows while it runs."""
        path, said = f"/chats/{self.chat_id}/commands/{command['id']}", {"output": "One moment…"}
        window = Reader(command["title"], lambda: said["output"], live=True)

        async def follow() -> None:
            while window.is_attached or said["output"] == "One moment…":
                try:
                    now = await self.client.call("GET", path)
                except Failed as error:
                    said["output"] = str(error)
                    return
                end = "" if now["state"] == "running" else f"\n\nIt does not run any more ({now['state']})."
                said["output"] = (now["output"] or "It wrote nothing so far.") + end
                if end:
                    return
                await asyncio.sleep(1)

        self.push_screen(window)
        self.run_worker(follow())

    def change_look(self) -> None:
        def change(key: str, value: Any) -> None:
            self.options.set(key, value)
            self.side = None if key == "chats" else self.side
            self.right = None if key == "right" else self.right
            self.dress()
            if key in (
                "thoughts",
                "tools",
                "show_model",
                "visuals",
                "symbols",
                "pictures",
                "picture_height",
                "letter_width",
                "live",
                "moving",
            ):
                self.fresh = True
                self.redraw.set()

        self.push_screen(Look(self.options, change))

    def show_keys(self) -> None:
        rows = [
            Command(name, "", what, lambda n=name: self.press(n), keys=self.options.key(name) or "none")
            for name, (_, what) in KEYS.items()
        ]
        rows += [
            Command(f"fixed {i}", "", what, keys=keys)
            for i, (what, keys) in enumerate(
                (
                    ("Send", "Ctrl+Enter" if self.send_key == "ctrl" else "Enter"),
                    ("New line", "Enter" if self.send_key == "ctrl" else "Shift+Enter, Ctrl+J"),
                    ("What you wrote before", "Up, in an empty box"),
                    ("Between the text box and the chat", "Esc"),
                    ("Scroll the chat, after Esc", "Up, Down, Home, End"),
                    ("Choose the message you read, after Esc", "Enter"),
                    ("Select everything in a text box", "Ctrl+A"),
                    ("Copy, cut and paste", "Ctrl+C, Ctrl+X, Ctrl+V"),
                    ("Undo and redo in a text box", "Ctrl+Z, Ctrl+Y"),
                    ("Go by word, with Shift to select", "Ctrl+Left, Ctrl+Right"),
                    ("Delete a word", "Ctrl+Backspace, Ctrl+Delete"),
                    ("Delete up to the start or the end of the line", "Ctrl+U, Ctrl+K"),
                    ("Start and end of the line, then of the text", "Home, End, Ctrl+Home, Ctrl+End"),
                )
            )
        ]
        self.push_screen(
            Palette(rows, title=f"Keys. Change them in {self.options.file}"), lambda c: self.start(c) if c else None
        )

    # --- workspaces and the user ---

    def enter(self, place: dict[str, Any]) -> None:
        self.workspace_id = place["id"]
        if place["locked"]:
            self.unlock()
        self.open(None)

    unlocking = False  # The password is being asked for.

    async def _put_away(self) -> None:
        """Nothing of a chat stays on the screen or is kept here once its workspace is locked. Its draft is on the server."""
        while len(self.screen_stack) > 1:  # A picture, a menu or an editor of it, closed as with Esc.
            self.screen.dismiss(None)

        self.back_to(0)
        self.put_draft(("", [], {}))
        self.open(None)
        self.drafts.clear()
        self.kept_drafts.clear()
        self.pictures.forget()
        await self.lives.forget()

    @work(group="unlock")
    async def unlock(self) -> None:
        """Hides what is locked and asks for its password. More than one thing can find out about it at the same time."""
        if self.unlocking:
            return
        self.unlocking = True
        try:
            await self._ask_password()
        finally:
            self.unlocking = False

    async def _ask_password(self) -> None:
        with contextlib.suppress(Failed):
            self.workspaces = (await self.client.call("GET", "/workspaces"))["workspaces"]
        place, note, chat = self.workspace, "", self.chat_id
        if not place or not place["locked"]:
            return None
        self.chats = [c for c in self.chats if c["workspace_id"] != place["id"]]
        await self._put_away()
        while password := await self.push_screen_wait(
            Line(f"{one_line(place['name'], 50)} is locked", placeholder="Its password", secret=True, note=note)
        ):
            try:
                await self.client.call("POST", f"/workspaces/{place['id']}/unlock", {"password": password})
                self.workspaces, self.chats = (
                    (await self.client.call("GET", "/workspaces"))["workspaces"],
                    await self.client.call("GET", "/chats"),
                )
                return self.open(chat)
            except Failed as error:
                note = str(error)
        self.workspace_id = next((w["id"] for w in self.workspaces if not w["locked"]), "")
        self.open(None)
        return None

    @work
    async def lock(self) -> None:
        await self.save_draft()
        if (place := self.workspace) and await self.ask("POST", f"/workspaces/{place['id']}/lock") is not None:
            with contextlib.suppress(Failed):
                self.workspaces, self.chats = (
                    (await self.client.call("GET", "/workspaces"))["workspaces"],
                    await self.client.call("GET", "/chats"),
                )
            self.workspace_id = next((w["id"] for w in self.workspaces if not w["locked"]), "")
            await self._put_away()

    covered = False  # Locked: nothing is shown but the question for the password.

    @work(exclusive=True, group="lock")
    async def lock_all(self) -> None:
        """All of CalHarness in this terminal, until the password is given. What runs goes on."""
        if not self.live or self.looking:
            return None
        await self.save_draft()
        try:
            await self.client.lock()
        except Failed as error:
            return self.tell(error, bad=True)
        self.connect()
        return None

    async def _locked(self, name: str) -> bool:
        """Takes everything off the screen and out of here, and asks for the password. False to leave."""
        self.covered = True
        try:
            for group in ("chats", "rest", "follow"):  # An answer that is still on its way would bring some of it back.
                self.workers.cancel_group(self, group)
            while len(self.screen_stack) > 1:
                self.screen.dismiss(None)
            called, chat, place, new = self.called, self.chat_id or self.wanted, self.workspace_id, self.new
            self._forget_all()
            self.called = called
            self.clear_notifications()  # They name chats.
            self.say()
            what = await self.push_screen_wait(Locked(self.client, name, called))
            if what == "open":  # Whoever signs in after a sign-out can be someone else.
                self.wanted, self.workspace_id, self.new = chat, place, new
        finally:
            self.covered = False
        return bool(what)

    @work
    async def sign_out(self) -> None:
        await self.save_draft()
        try:
            await self.client.sign_out()
        except Failed as error:
            return self.tell(error, bad=True)
        self.pictures.forget()
        await self.lives.forget()
        self.exit(0)
        return None

    async def _shutdown(self) -> None:
        """What still runs beside is stopped first. It would ask a closed connection or draw on a screen that is gone, and leave its error in the terminal."""
        self.workers.cancel_all()

        for _ in range(3):
            try:
                return await super()._shutdown()
            except asyncio.CancelledError:
                # One of them was just taking something off the screen, and Textual hands that on to its own closing.
                # The rest is closed with another go, unless it is this that somebody wants to stop.
                if (task := asyncio.current_task()) and task.cancelling():
                    raise

        return None

    async def on_unmount(self) -> None:
        await self.lives.forget()
        self.pictures.forget()
        self.colour_edges(False)
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self.save_draft(), 2)
        await self.client.close()
