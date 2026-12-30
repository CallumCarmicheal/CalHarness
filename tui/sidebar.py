"""The two lists beside the chat. Left: the workspace, search, the chats with their folders and sub-agents, and the user, as Sidebar.tsx of the page. Right: what goes with the open chat."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import time
from datetime import datetime, timedelta
from typing import Any, NamedTuple
from urllib.parse import urlencode

from textual import events, on, work
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.content import Content
from textual.events import Event
from textual.geometry import Offset
from textual.style import Style
from textual.widget import Widget
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

from .acting import counted
from .around import Account, Around
from .box import Box
from .chat import one_line
from .client import Failed
from .commands import Command
from .fields import Field
from .options import folder
from .places import at_least, owned, tree
from .themes import from_account
from .windows import Choices, Choose, Menu

ROOMY = 100  # From this width the list of chats is shown by itself,
WIDE = 160  # and from this one the list at the right too.
BESIDE = 72  # Below this it covers the chat.
CHAT_LEAST = 44  # What the chat keeps beside both lists. With less, the right one covers it.
RIGHT = 34
AGENTS = 3  # Shown below their chat. The others are on their page.
KEPT = 300  # Folds that are remembered.


class Row(NamedTuple):
    kind: str  # head, place, chat, agent, more, hit, text, go, or say for words that cannot be chosen.
    id: str
    text: str
    deep: int = 0
    open: bool | None = None  # None: nothing to fold.
    count: int = 0
    what: Any = None


def age(at: float, now: float) -> str:
    """As chatAge in Sidebar.tsx."""
    minutes = int((now - at) // 60_000)
    return (
        "now"
        if minutes < 1
        else f"{minutes}m"
        if minutes < 60
        else f"{minutes // 60}h"
        if minutes < 1440
        else f"{minutes // 1440}d"
        if minutes < 525_600
        else f"{minutes // 525_600}y"
    )


def day_of(chat: dict[str, Any], now: float, recent: bool = False) -> str:
    """The heading a chat stands below. The list by last use has weeks from Monday and months."""
    if chat.get("temporary"):
        return "Not saved"
    today, used = datetime.fromtimestamp(now / 1000).date(), datetime.fromtimestamp(chat["updated_at"] / 1000).date()
    if recent:
        return (
            "Today"
            if used >= today
            else "This week"
            if used >= today - timedelta(days=today.weekday())
            else "This month"
            if used >= today.replace(day=1)
            else "Earlier"
        )
    days = (today - used).days
    return (
        "Today"
        if days <= 0
        else "Yesterday"
        if days == 1
        else "Last 7 days"
        if days <= 7
        else "Last 30 days"
        if days <= 30
        else "Older"
    )


def listed(
    place: dict[str, Any] | None,
    chats: list[dict[str, Any]],
    recent: bool,
    folded: set[str],
    agents_open: dict[str, bool],
    current: str | None,
    now: float,
    dated: bool = True,
) -> list[Row]:
    """The rows of the list of chats. Each head and each place folds, and so do the sub-agents of a chat."""
    known = {c["id"] for c in chats}
    family = next(
        (c["parent_id"] if c.get("parent_id") in known else c["id"] for c in chats if c["id"] == current), None
    )
    agents: dict[str, list[dict[str, Any]]] = {}
    mothers = []
    for c in chats:
        if c.get("parent_id") in known:
            agents.setdefault(c["parent_id"], []).append(c)
        else:
            mothers.append({**c, "parent_id": None})
    out: list[Row] = []

    def head(name: str, count: int = 0) -> bool:
        key = f"{'recent' if recent else 'head'}:{name}"
        out.append(Row("head", key, name, 0, key not in folded, count))
        return key not in folded

    def put(c: dict[str, Any], deep: int) -> None:
        mine = agents.get(c["id"], [])
        chosen = agents_open.get(c["id"])
        opened = chosen if chosen is not None else c["id"] == family
        out.append(
            Row(
                "chat",
                c["id"],
                c["title"],
                deep,
                opened if mine else None,
                len(mine),
                {**c, "busy": any(a.get("running") for a in mine)},
            )
        )
        # Those at work show by themselves.
        some = mine if opened else [] if chosen is False else [a for a in mine if a.get("running")]
        first = sorted(some, key=lambda a: (-(a["id"] == current), -bool(a.get("running")), -a["created_at"]))[:AGENTS]
        out.extend(
            Row("agent", a["id"], a["title"], deep + below, what=a)
            for a, below in owned(sorted(first, key=lambda a: a["created_at"]))
        )
        if len(some) > len(first):
            out.append(Row("more", f"more:{c['id']}", f"See all {len(mine)}", deep))

    def dates(some: list[dict[str, Any]]) -> None:
        groups: dict[str, list[dict[str, Any]]] = {"Not saved": []}
        for c in some:
            groups.setdefault(day_of(c, now, recent), []).append(c)
        for name, inside in groups.items():
            if inside and head(name, len(inside)):
                for c in inside:
                    put(c, 0)

    if recent:
        dates(
            sorted((c for c in mothers if place and c["workspace_id"] == place["id"]), key=lambda c: -c["updated_at"])
        )
        return out
    loose, under, shown = [], "", True
    rows = tree(place, mothers, folded)
    for kind, what, deep in rows:
        if kind == "head":
            under, shown = what, True
            if what == "Pinned":
                shown = head(what, sum(1 for k, c, d in rows if k == "chat" and c["pinned"]))
        elif kind == "place":
            if not deep and under != (name := "Mounts" if "path" in what else "Folders"):
                like_it = [w for k, w, d in rows if k == "place" and not d and ("path" in w) == ("path" in what)]
                under, shown = name, head(name, len(like_it))
            if shown:
                out.append(Row("place", f"place:{what['id']}", what["name"], deep, what["open"], what["count"], what))
        elif under == "Chats":
            loose.append(what)
        elif shown:
            put(what, deep)
    if dated:
        dates(loose)
    elif loose and (not out or head("Chats", len(loose))):
        for c in loose:
            put(c, 0)
    return out


def marked(text: str, words: list[str], room: int, colour: str) -> Content:
    """The part of a text that has the first word in it, with all the words in another colour."""
    find = re.compile("|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) or "(?!)", re.I)
    text = one_line(text, 2000)
    if (first := find.search(text)) and first.end() > room - 2:
        text = "…" + text[max(0, first.start() - room // 4) :]
    line = Content(text).truncate(max(1, room), ellipsis=True)
    for m in find.finditer(line.plain):
        line = line.stylize(colour, m.start(), m.end())
    return line


def seen(line: Content) -> tuple[Any, ...]:
    """What tells two lines apart. Contents are the same to Textual when their letters are, whatever their colours."""
    return line.plain, tuple(line.spans)


class Rows(Choices):
    """A list with parts of a row that do something of their own under the mouse."""

    class Part(Choices.Clicked):
        def __init__(self, rows: Choices, at: Offset, part: str):
            super().__init__(rows, at)
            self.part = part

    def on_resize(self) -> None:
        self.app.draw_list()  # type: ignore[attr-defined]  # Every row is as wide as the list.
        if self.has_focus:  # The keys below it take room, and what is chosen stays in sight.
            self.app.call_after_refresh(self.scroll_to_highlight)

    async def on_click(self, event: events.Click) -> None:
        if event.button == 1 and not event.ctrl and (part := event.style.meta.get("part")):
            event.stop()
            event.prevent_default()
            self.post_message(self.Part(self, event.screen_offset, part))


class Buttons(Static, can_focus=True):
    """A line of buttons: ← and → choose one, Enter presses it, and so does a click."""

    class Pressed(Event):
        def __init__(self, id: str, at: Offset, menu: bool = False):
            super().__init__()
            self.id, self.at, self.menu = id, at, menu

    def __init__(self, id: str):
        super().__init__(id=id)
        self.items: list[tuple[str, Content, bool]] = []  # Id, words, and whether it stands at the right.
        self.now = 0

    def put(self, *items: tuple[str, Content, bool]) -> None:
        if [(i, seen(w), e) for i, w, e in items] != [(i, seen(w), e) for i, w, e in self.items]:
            self.items, self.now = list(items), min(self.now, max(0, len(items) - 1))
            self.draw()

    def draw(self) -> None:
        left, right = Content(""), Content("")
        for n, (id, words, end) in enumerate(self.items):
            one = Content(" ") + words + Content(" ")
            one = one.stylize_before(Style.from_meta({"button": id}))
            if self.has_focus and n == self.now:
                one = one.stylize_before("on $hover")
            left, right = (left, right + one) if end else (left + one, right)
        gap = self.content_size.width - left.cell_length - right.cell_length
        self.update(left + Content(" " * max(0, gap)) + right)

    def on_focus(self) -> None:
        self.draw()

    def on_blur(self) -> None:
        self.draw()

    def on_resize(self) -> None:
        self.draw()

    def key(self, key: str) -> bool:
        if key in ("left", "right"):
            self.now = max(0, min(len(self.items) - 1, self.now + (1 if key == "right" else -1)))
            self.draw()
        elif key in ("enter", "space") and self.items:
            self.post_message(self.Pressed(self.items[self.now][0], self.region.offset + Offset(0, 1)))
        else:
            return False
        return True

    def on_click(self, event: events.Click) -> None:
        event.stop()
        id = event.style.meta.get("button") or (self.items[0][0] if len(self.items) == 1 or event.button == 3 else "")
        if id:
            self.now = next(n for n, i in enumerate(self.items) if i[0] == id)
            self.draw()
            self.post_message(self.Pressed(id, event.screen_offset, event.button == 3))


OFFLINE = "Model server not connected"


class Side(Vertical):
    """The list of chats with what is above and below it."""

    def compose(self) -> ComposeResult:
        yield Buttons("side-top")
        yield Buttons("side-place")
        yield Field(placeholder="Search", id="side-find", select_on_focus=False)
        yield Buttons("side-view")
        yield Rows(id="list")
        yield Static(id="side-hint")
        yield Buttons("side-offline")
        yield Buttons("side-foot")

    def on_descendant_focus(self) -> None:
        self.app.call_after_refresh(self.app.draw_list)  # type: ignore[attr-defined]

    def on_descendant_blur(self) -> None:
        self.app.call_after_refresh(self.app.draw_list)  # type: ignore[attr-defined]
        self.app.call_after_refresh(self.app.put_away)  # type: ignore[attr-defined]


class Right(Vertical):
    """What goes with the open chat."""

    def on_descendant_focus(self) -> None:
        self.app.call_after_refresh(self.app.draw_list)  # type: ignore[attr-defined]

    def on_descendant_blur(self) -> None:
        self.app.call_after_refresh(self.app.draw_list)  # type: ignore[attr-defined]

    def compose(self) -> ComposeResult:
        yield Buttons("right-top")
        yield Rows(id="right-list")


class Folds:
    """What is folded in the list of chats, kept on this computer. Only ids and the names of dates."""

    def __init__(self) -> None:
        self.file = folder() / "folds.json"
        self.places: set[str] = set()
        self.agents: dict[str, bool] = {}
        with contextlib.suppress(OSError, ValueError, AttributeError, TypeError):
            found = json.loads(self.file.read_text("utf-8"))
            self.places = {str(x) for x in found["places"][:KEPT]}
            self.agents = {str(k): v for k, v in list(found["agents"].items())[-KEPT:] if isinstance(v, bool)}

    def save(self) -> None:
        self.agents = dict(list(self.agents.items())[-KEPT:])
        with contextlib.suppress(OSError):  # Then it is only for now.
            self.file.parent.mkdir(parents=True, exist_ok=True)
            new = self.file.with_suffix(".new")
            new.write_text(json.dumps({"places": sorted(self.places), "agents": self.agents}), "utf-8")
            new.replace(self.file)


class Siding(Around):
    """The part of Terminal that has the two lists."""

    def _begin_side(self: Any) -> None:
        self.folds = Folds()
        self.folded_places = self.folds.places
        self.side: bool | None = None  # Shown or hidden by hand.
        self.right: bool | None = None
        self.peek = False  # The hidden list of chats lies over the chat until something is chosen in it.
        self.shown_rows: dict[str, list[Any]] = {}
        self.in_rows: dict[str, list[Row]] = {}
        # What was looked for where, and what came.
        self.found: tuple[tuple[str, str], list[Any] | str] = (("", ""), [])
        self.tasks: dict[str, Any] = {"items": [], "more": 0}

    # --- what is shown ---

    def fit(self: Any) -> None:
        """What has room in this size of the window."""
        side, right, width, o = self.main.query_one(Side), self.main.query_one(Right), self.size.width, self.options
        shown = (
            {"shown": width >= BESIDE, "hidden": False}.get(o["chats"], width >= ROOMY)
            if self.side is None
            else self.side
        )
        self.peek = self.peek and not shown
        floats = self.peek and width >= BESIDE
        over = (shown or self.peek) and width < BESIDE
        wide = min(o["chats_width"], max(20, width // 2))
        beside = (
            {"shown": width >= ROOMY, "hidden": False}.get(o["right"], width >= WIDE)
            if self.right is None
            else self.right
        )
        alone = beside and width - RIGHT - (wide if shown else 0) < CHAT_LEAST
        for widget, on_, whole, size in ((side, shown or self.peek, over, wide), (right, beside, alone, RIGHT)):
            widget.set_class(on_, "shown")
            widget.set_class(whole, "over")
            widget.styles.width = "100%" if whole else size
        side.set_class(floats, "floats")
        self.main.query_one("#main").display = not (over or alone)
        for card in self.main.query("AskCard"):
            card.fit(self.size.height)
        self.call_after_refresh(self.draw_list)
        self.call_after_refresh(self.say)  # The bottom line names the key of a hidden list.
        if beside:
            self.look_at_tasks()

    def on_resize(self: Any) -> None:
        self.call_later(self._resized)  # Textual takes over the new size after this.

    def _resized(self: Any) -> None:
        if self.main.query("#right"):
            self.fit()
            self.say()

    @property
    def aside_list(self: Any) -> Widget | None:
        """The one of the two that has the keys."""
        at = self.main.focused
        return next((w for w in self.main.query("Side, Right") if at is not None and w in at.ancestors), None)

    def shown_list(self: Any, right: bool = False) -> bool:
        return bool(self.main.query("#right.shown" if right else "#side.shown"))

    @property
    def floating(self: Any) -> bool:
        return bool(self.main.query("#side.floats"))

    def toggle_side(self: Any, right: bool = False) -> None:
        """Shows it with the keys in it, or hides it. One that only lies over the chat stays from then on."""
        shown = not self.shown_list(right) or (self.floating and not right)
        self.peek = False
        if right:
            self.right = shown
            self.side = False if self.side and self.size.width < BESIDE else self.side
        else:
            self.side = shown
            if self.size.width >= BESIDE:  # In a narrow window it covers the chat, and only for a moment.
                self._keep_side("shown" if shown else "hidden")
            self.right = None if self.main.query_one(Right).has_class("over") else self.right
        self.fit()
        self.main.query_one(("#right-list" if right else "#list") if shown else Box).focus()

    def _keep_side(self: Any, how: str) -> None:
        """Hidden by hand it stays hidden, also after the next start."""
        if self.options["chats"] == how:
            return
        try:
            self.options.set("chats", how)
        except OSError:
            self.options.values["chats"] = how  # Then it is only for now.

    def action_toggle_list(self: Any, right: bool) -> None:
        self.toggle_side(right)

    def enter_side(self: Any, right: bool = False) -> None:
        """The keys go into this list, and from inside it back to the message. A hidden list of chats lies over the chat for as long."""
        if isinstance(self.aside_list, Right if right else Side):
            self.leave_side()
        elif self.shown_list(right):
            self.main.query_one("#right-list" if right else "#list").focus()
        elif right:
            self.toggle_side(True)
        else:
            self.peek = True
            self.fit()
            self.main.query_one("#list").focus()
            self.call_after_refresh(self.to_open_chat)

    def to_open_chat(self: Any) -> None:
        """A list that was not there could not follow the open chat."""
        rows = self.main.query_one("#list", Rows)
        at = next((n for n, r in enumerate(self.in_rows.get("#list", [])) if r.id == self.chat_id), None)
        if at is not None and at < rows.option_count:
            rows.highlighted = at
            rows.scroll_to_highlight()

    def put_away(self: Any) -> None:
        """A list that only lies over the chat goes when the keys are somewhere else. A window above it does not count."""
        if self.peek and self.app_focus and len(self.screen_stack) == 1 and self.aside_list is None:
            self.peek = False
            self.fit()

    def from_menu(self: Any, c: Command | None) -> None:
        """What was chosen in a menu of the list of chats. That is all one wanted from a list that lies over the chat."""
        if c:
            if self.peek and c.id not in ("view", "hide"):
                self.leave_side()
            self.start(c)

    def go_side(self: Any) -> None:
        """Into the list of chats, then the one at the right, then back to the message."""
        at = self.aside_list
        if at is None:
            self.enter_side()
        elif isinstance(at, Side) and self.shown_list(True):
            self.main.query_one("#right-list").focus()
        else:
            self.leave_side()

    def leave_side(self: Any) -> None:
        """Back to the message. A list that covers it goes."""
        self.peek = False
        if self.main.query_one(Side).has_class("over"):
            self.side = None if self.options["chats"] != "shown" else False
        if self.main.query_one(Right).has_class("over"):
            self.right = False if self.options["right"] == "shown" else None
        self.fit()
        self.main.query_one(Box).focus()

    # --- drawing ---

    @property
    def is_recent(self: Any) -> bool:
        return self.options["chats_view"] == "recent"

    @property
    def looked_for(self: Any) -> str:
        return self.main.query_one("#side-find", Input).value.strip() if self.main.query("#side-find") else ""

    def rows(self: Any) -> list[Row]:
        w, words = self.workspace, self.looked_for
        if not w:
            return []
        if w["locked"]:
            return [Row("go", "unlock", "Locked. Open it…")]
        if words:
            if self.found[0] != (words, w["id"]):
                self.search_side()
            if isinstance(self.found[1], str):
                return [Row("say", "", self.found[1])]
            out = []
            for h in self.found[1]:
                out.append(Row("hit", f"hit:{h['chat_id']}", h["title"]))
                out += [
                    Row(
                        "text",
                        f"text:{h['chat_id']}:{m['id']}",
                        ("You: " if m["role"] == "user" else "") + m["snippet"],
                    )
                    for m in h["messages"]
                ]
            return out or ([Row("say", "", "Nothing found")] if self.found[0] == (words, w["id"]) else [])
        return listed(
            w,
            self.chats,
            self.is_recent,
            self.folded_places,
            self.folds.agents,
            self.chat_id,
            time.time() * 1000,
            from_account(self.settings.get("appearance"))["group"],
        ) or [Row("say", "", "No chats yet")]

    @work(exclusive=True, group="find")
    async def search_side(self: Any) -> None:
        await asyncio.sleep(0.15)
        if not self.looked_for or not self.workspace_id:
            return
        want = (self.looked_for, self.workspace_id)
        try:
            got: Any = await self.client.call("GET", "/search?" + urlencode({"q": want[0], "workspace": want[1]}))
        except Failed as error:
            got = str(error)
        if want == (self.looked_for, self.workspace_id):
            self.found = (want, got)
            self.draw_list()

    def draw_list(self: Any) -> None:
        if not self.main.query("#list") or not self.is_mounted:
            return
        # Without a width it is not laid out yet.
        if self.main.query("#side.shown") and self.main.query_one("#list").size.width:
            self._draw_around()
            self.fill("#list", self.rows())
        if self.main.query("#right.shown") and self.main.query_one("#right-list").size.width:
            inside, key = isinstance(self.aside_list, Right), self.options.key("right")
            self.main.query_one("#right-top", Buttons).put(
                *([("enter", Content.styled(key, "$muted"), False)] if key and not inside else []),
                (
                    "hide",
                    Content.assemble(("H  " if inside else "", "$ink"), (f"Hide {self.signs['right']}", "$muted")),
                    True,
                ),
            )
            self.fill("#right-list", self.right_rows())

    def _draw_around(self: Any) -> None:
        """What is above and below the list."""

        def put(id, *items):
            return self.main.query_one(id, Buttons).put(*items)

        room, signs, w = max(8, self.main.query_one("#list").size.width - 2), self.signs, self.workspace
        put(
            "#side-top",
            ("new", Content.styled("+ New chat", "$ink"), False),
            ("hide", Content.styled("Keep open" if self.floating else f"{signs['left']} Hide", "$muted"), True),
        )
        name = Content(one_line((w or {}).get("name") or "Workspaces")).truncate(max(1, room - 2), ellipsis=True)
        put("#side-place", ("place", Content.assemble((name.plain, "$ink"), (f" {signs['open']}", "$muted")), False))
        put(
            "#side-view",
            *(
                (id, Content.styled(name, "$accent bold" if (id == "recent") == self.is_recent else "$muted"), False)
                for id, name in (("folders", "Folders"), ("recent", "Recent"))
            ),
        )
        me = Content(one_line(self.me.get("name") or "You")).truncate(max(1, room - 15), ellipsis=True)
        fine = not self.trouble and not self.model_problem
        offline = self.main.query_one("#side-offline", Buttons)
        offline.display = bool(self.model_problem)
        words = Content(f"{signs['bad']} {OFFLINE}").truncate(room, ellipsis=True)
        offline.put(("server", Content.styled(words.plain, "$danger"), False))
        put(
            "#side-foot",
            ("user", Content.assemble((me.plain, "$ink"), (f" {signs['open']}", "$muted")), False),
            ("settings", Content.styled("Settings", "$muted"), True),
            ("server", Content.styled(signs["run"] if fine else signs["bad"], "$good" if fine else "$danger"), True),
        )
        self.main.query_one(Side).set_class(bool(self.looked_for), "finding")
        self.main.query_one("#side-hint", Static).update(self._side_hint())

    def _side_hint(self: Any) -> Content:
        """The letters while the list has the keys, and before that the key that gives them to it."""
        lines, room = [Content("")], self.main.query_one("#list").size.width - 1
        if not isinstance(self.aside_list, Side):
            key = self.options.key("chats")
            if not key:
                return Content("")
            words = "to focus the sidebar" if len(key) + 21 <= room else "focus sidebar"
            what = Content.styled(words, Style.from_meta({"@click": "app.side_do('enter')"}))
            return Content.styled(f"{key} ", "$ink") + what
        words = [
            ("n", "new", "new"),
            ("w", "place", "workspace"),
            ("/", "find", "find"),
            ("r", "view", "folders" if self.is_recent else "recent"),
            ("m", "menu", "menu"),
            ("u", "user", "you"),
            ("s", "settings", "settings"),
            *([("o", "server", "model server")] if self.model_problem else []),
            ("h", "hide", "keep open" if self.floating else "hide"),
        ]
        for key, id, name in words:
            one = Content.styled(f"{key} ", "$ink") + Content.styled(
                name, Style.from_meta({"@click": f"app.side_do('{id}')"})
            )
            if lines[-1].cell_length and lines[-1].cell_length + one.cell_length + 2 > room:
                lines.append(Content(""))
            lines[-1] = lines[-1] + Content("  ") + one if lines[-1].cell_length else one
        return Content("\n").join(lines)

    def line(self: Any, r: Row, room: int, now: float) -> Content:
        """One row, as wide as the list."""
        signs, words = self.signs, self.looked_for.split()
        if r.kind == "say":
            return Content.styled(one_line(r.text, 300), "$muted")
        if r.kind == "hit":
            return marked(r.text, words, room, "$accent bold")
        if r.kind == "text":
            return Content("  ") + marked(r.text, words, room - 2, "$accent").stylize_before("$muted")

        def part(text, what, style="$muted"):
            return Content.styled(text, style).stylize_before(Style.from_meta({"part": what}))

        # A deep folder leaves room for its names.
        before, end, style = Content("  " * min(r.deep, max(0, room // 2 - 8) // 2)), "", "$ink"
        if r.kind == "head":
            name = one_line(r.text) + ("" if r.open else f" {signs['shut']}")
            return Content.assemble(
                (Content(name).truncate(max(1, room - 5), ellipsis=True, pad=True).plain, "$muted bold"),
                (f"{r.count or '':>5}" if not r.open else "", "$muted"),
            )
        if r.kind == "place":
            end, style = str(r.count or ""), "$ink bold" if "path" in r.what else "$ink"
            before += part(f"{signs['open' if r.open else 'shut']} ", r.id)
        elif r.kind == "go":
            before, end = (
                before + Content.styled(f"{r.what[0]} ", r.what[1]) if r.what else before,
                r.what[2] if r.what else "",
            )
        else:
            c = r.what or {}
            style = "$accent" if r.id == self.chat_id else "$muted" if r.kind == "more" else "$ink"
            end = age(c["updated_at"], now) if c else ""
            sign, colour = (
                (signs["ask"], "$accent bold")
                if c.get("needs_answer")
                else (signs["run"], "$accent")
                if c.get("running")
                else (signs["robot"] if r.kind != "chat" else " ", "$muted")
            )
            if r.kind in ("agent", "more"):
                before += Content.styled(f"  {signs['dots']} ", "$muted")
            before += Content.styled(f"{sign} ", colour) if r.kind != "more" else Content("")
            if r.count:
                before += part(
                    f" {signs['robot']}{r.count} ",
                    f"agents:{r.id}",
                    "$accent on $raised" if c.get("busy") else "$ink on $raised" if r.open else "$muted on $raised",
                ) + Content(" ")
        name = (
            Content(one_line(r.text))
            .truncate(max(1, room - before.cell_length - len(end) - bool(end)), ellipsis=True, pad=True)
            .plain
        )
        return Content.assemble(before, (name, style), (f" {end}" if end else "", "$muted"))

    def fill(self: Any, id: str, wanted: list[Row]) -> None:
        rows, now = self.main.query_one(id, Rows), time.time() * 1000
        if self.options["spacing"] == "roomy" and self.size.height >= 24:
            wanted = [
                x for n, r in enumerate(wanted) for x in ((Row("say", "", ""), r) if n and r.kind == "head" else (r,))
            ]
        self.in_rows[id] = wanted
        room = max(10, rows.size.width - 2)
        lines = [self.line(r, room, now) for r in wanted]
        want = [
            room,
            self.theme,
            tuple(self.look.values()),
            self.chat_id,
            [seen(line) for line in lines],
            [r.id for r in wanted],
        ]
        if want == self.shown_rows.get(id):
            return
        old, top = (
            (rows.get_option_at_index(rows.highlighted).id, rows.highlighted)
            if rows.highlighted is not None and rows.option_count
            else (None, 0),
            rows.scroll_y,
        )
        other = (self.shown_rows.get(id) or [None] * 4)[3] != self.chat_id
        self.shown_rows[id] = want
        rows.clear_options()
        rows.add_options([Option(line, id=r.id or None, disabled=r.kind == "say") for line, r in zip(lines, wanted)])
        stay = old[0] if rows.has_focus and old[0] else self.chat_id
        at = next((i for i, r in enumerate(wanted) if r.id and r.id == stay), None)
        if at is None and rows.has_focus and wanted:  # What was chosen is gone.
            at = min(old[1], len(wanted) - 1)
        rows.highlighted = at if at is None or wanted[at].kind != "say" else None
        if rows.has_focus or not other:
            rows.scroll_to(y=top, animate=False)

    # --- the right list ---

    def right_rows(self: Any) -> list[Row]:
        signs, chat = self.signs, self.chat.info
        if not self.workspace or self.workspace["locked"]:
            return []

        def head(name, key):
            return Row("head", f"right:{key}", name, 0, f"right:{key}" not in self.folded_places)

        def go(what, name):
            return Row("go", f"go:{what}", name, what=(" ", "", self.options.key(what)))

        out = [go("library", "Library"), go("made", "Generated images")]
        if chat:
            out += [
                go("context", "What the model sees"),
                *([go("cards", "Cards of plugins")] if self.card_labels else []),
            ]
        family = next((c.get("parent_id") or c["id"] for c in self.chats if c["id"] == self.chat_id), None)
        if agents := sorted(
            (c for c in self.chats if family and c.get("parent_id") == family),
            key=lambda c: (-bool(c.get("running")), -c["created_at"]),
        ):
            out.append(head(f"Sub-agents  {len(agents)}", "agents"))
            if out[-1].open:
                mother = next((c for c in self.chats if c["id"] == family), None)
                if mother and family != self.chat_id:
                    out.append(Row("go", family, mother["title"], what=(signs["left"], "$muted", "")))
                out += [Row("side", c["id"], c["title"], int(below), what=c) for c, below in owned(agents[:8])]
                out.append(go("agents", f"See all {len(agents)}" if len(agents) > 8 else "What each did"))
        items = self.tasks.get("items") or []
        running, failed = [t for t in items if t["state"] == "running"], sum(t["state"] == "failed" for t in items)
        waiting = sum(t["state"] == "waiting" for t in items) + (self.tasks.get("more") or 0)
        out.append(head("Tasks", "tasks"))
        if out[-1].open:
            out += [
                Row("go", f"task:{n}", t["what"], what=(signs["run"], "$accent", "")) for n, t in enumerate(running[:5])
            ]
            state = ", ".join(
                filter(
                    None,
                    [
                        f"{len(running)} running" if len(running) > 5 else "",
                        f"{waiting} waiting" if waiting else "",
                        f"{failed} failed" if failed else "",
                    ],
                )
            )
            out.append(
                go("tasks", state[:1].upper() + state[1:] if state else "All of them" if running else "Nothing runs")
            )
        return out

    @work(exclusive=True, group="right")
    async def look_at_tasks(self: Any) -> None:
        with contextlib.suppress(Failed):
            if self.live and self.shown_list(True):
                self.tasks = await self.client.call("GET", "/tasks")
                self.draw_list()

    # --- what is pressed ---

    @on(OptionList.OptionSelected, "#list, #right-list")
    def _picked(self: Any, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.pick_row(event.option_id or "")

    def pick_row(self: Any, id: str) -> None:
        kind, _, rest = id.partition(":")
        if kind == "unlock":
            return self.unlock()
        if rest and kind in ("place", "head", "recent", "right"):
            return self.fold_place(rest if kind == "place" else id)
        if kind == "more":
            if self.chat_id != rest and self.chat.info.get("parent_id") != rest:
                self.open(rest)
            self.leave_side()
            return self.show_agents(rest)
        self.leave_side()
        if kind == "text":
            chat, _, message = rest.partition(":")
            self.go_to(chat, message)
        elif kind == "go":
            self.press(rest)
        elif kind == "task":
            self.press("tasks")
        else:
            self.go_to_chat(rest or id)
        self.main.query_one(Box).focus() if not self.pages else None
        return None

    @on(Rows.Part)
    def _part(self: Any, event: Rows.Part) -> None:
        event.stop()
        kind, _, rest = event.part.partition(":")
        self.fold_agents(rest) if kind == "agents" else self.pick_row(event.part)

    @on(Buttons.Pressed)
    def _button(self: Any, event: Buttons.Pressed) -> None:
        event.stop()
        if event.menu and event.id not in ("place", "user"):
            return self.side_menu(event.at)
        if isinstance(self.aside_list, Right):
            return self.toggle_side(True) if event.id == "hide" else self.main.query_one("#right-list").focus()
        self.action_side_do(event.id, event.at)
        return None

    def action_side_do(self: Any, what: str, at: Offset | None = None) -> None:
        if not self.live:
            return
        if what in ("place", "user") and at is None:
            at = self.main.query_one("#side-place" if what == "place" else "#side-foot").region.offset + Offset(0, 1)
        if what == "new":
            self.leave_side()
            self.open_new()
        elif what == "hide":
            self.toggle_side()
        elif what == "enter":
            self.main.query_one("#list").focus()
        elif what == "place":
            self.workspace_menu(at)
        elif what == "user":
            self.user_menu(at)
        elif what == "find":
            self.main.query_one("#side-find").focus()
        elif what in ("view", "folders", "recent"):
            self.show_view(("folders" if self.is_recent else "recent") if what == "view" else what)
        elif what == "menu":
            self.open_menu()
        elif what == "settings":
            self.leave_side()
            self.open_settings()
        elif what == "server":
            self.leave_side()
            if self.model_problem and self.me.get("admin"):
                self.show_section("Model server")
            elif self.model_problem or self.trouble:
                self.tell(self.trouble or self.model_problem, bad=True)
            else:
                self.run_command("models")

    def show_view(self: Any, view: str) -> None:
        self.options.keep("chats_view", view)
        self.draw_list()

    def fold_place(self: Any, id: str) -> None:
        self.folded_places ^= {id}
        self.folds.save()
        self.draw_list()

    def fold_agents(self: Any, id: str, on: bool | None = None) -> None:
        now = next((r.open for r in self.rows() if r.id == id and r.kind == "chat"), False)
        self.folds.agents.pop(id, None)  # The newest stand at the end.
        self.folds.agents[id] = not now if on is None else on
        self.folds.save()
        self.draw_list()

    @on(Input.Changed, "#side-find")
    def _typed_in_find(self: Any, event: Input.Changed) -> None:
        event.stop()
        self.draw_list()

    # --- keys ---

    def _side_key(self: Any, key: str) -> bool:
        """True when it was for one of the two lists. Every button of them can be reached with ↑ and ↓."""
        side, at = self.aside_list, self.main.focused
        if side is None:
            return False
        stops = [w for w in side.children if w.focusable]
        here, finding = stops.index(at) if at in stops else 0, isinstance(at, Input)
        if key == "escape":
            if finding and at.value:
                at.value = ""
            else:
                self.leave_side()
            return True
        if key in ("tab", "shift+tab"):
            to = here + (1 if key == "tab" else -1)
            stops[to].focus() if 0 <= to < len(stops) else self.leave_side()
            return True
        if key in ("up", "down"):
            step = 1 if key == "down" else -1
            if isinstance(at, Rows) and at.option_count:
                free = [n for n in range(at.option_count) if not at.get_option_at_index(n).disabled]
                if at.highlighted is None and free:
                    at.highlighted = free[0 if step > 0 else -1]
                    return True
                if free and at.highlighted != free[-1 if step > 0 else 0]:
                    return False  # The list does it.
            if 0 <= here + step < len(stops):
                to = stops[here + step]
                to.focus()
                if isinstance(to, Rows):
                    free = [n for n in range(to.option_count) if not to.get_option_at_index(n).disabled]
                    to.highlighted = free[0 if step > 0 else -1] if free else None
            return True
        if finding:
            if key == "enter":
                return self._side_key("down")
            return False
        if isinstance(at, Buttons):
            if at.id == "side-view" and key in ("left", "right"):
                self.show_view("recent" if key == "right" else "folders")
                at.now = key == "right"
                at.draw()
                return True
            if at.key(key):
                return True
        elif key in ("left", "right"):
            self._fold_key(at, key == "right")
            return True
        if key in ("m", "shift+f10"):
            self.open_menu()
            return True
        if key == "h":
            self.toggle_side(isinstance(side, Right))
            return True
        if (
            key == "delete"
            and isinstance(at, Rows)
            and (chat := next((c for c in self.chats if c["id"] == self.chosen_in_list()), None))
        ):
            self.delete(chat)
            return True
        done = {"n": "new", "w": "place", "slash": "find", "r": "view", "u": "user", "s": "settings"}.get(key)
        if key == "o" and self.model_problem:
            done = "server"
        if done and not isinstance(side, Side) and not self.shown_list():
            return False
        if done:
            self.action_side_do(done)
        return bool(done)

    def _fold_key(self: Any, rows: Rows, out: bool) -> None:
        """→ unfolds a row or goes into it, ← folds it or goes to what it is in."""
        shown = self.in_rows.get(f"#{rows.id}", [])
        if rows.highlighted is None or rows.highlighted >= len(shown):
            return
        n = rows.highlighted
        r = shown[n]
        if r.open is not None and r.open != out:
            self.fold_agents(r.id, out) if r.kind == "chat" else self.pick_row(r.id)
        elif out and r.open and n + 1 < len(shown):
            rows.highlighted = next((i for i in range(n + 1, len(shown)) if shown[i].kind != "say"), n)
        elif not out:
            up = next(
                (
                    i
                    for i in range(n - 1, -1, -1)
                    if shown[i].open
                    and (
                        shown[i].kind == "head"
                        or shown[i].deep < r.deep
                        or r.kind in ("agent", "more")
                        and shown[i].kind == "chat"
                    )
                ),
                None,
            )
            rows.highlighted = n if up is None else up

    # --- menus ---

    def chosen_in_list(self: Any) -> str:
        """The id of the row that is chosen in the list with the keys."""
        at = self.main.focused
        rows = at if isinstance(at, Rows) else self.main.query_one("#list", Rows)
        return (
            (rows.get_option_at_index(rows.highlighted).id or "")
            if rows.highlighted is not None and rows.option_count
            else ""
        )

    def beside_row(self: Any) -> Offset | None:
        """Below the chosen row, for a menu without a mouse."""
        rows = self.main.focused
        if not isinstance(rows, Rows) or rows.highlighted is None:
            return None
        return rows.region.offset + Offset(
            2, max(0, min(rows.size.height, rows.highlighted - round(rows.scroll_y) + 1))
        )

    def more_of_chat(self: Any, c: dict[str, Any]) -> list[Command]:
        """What the menu of a chat has besides, as on the page."""
        full, out = at_least(c.get("level") or "own", "full"), []
        if some := sum(x.get("parent_id") == c["id"] for x in self.chats):
            is_open = next((r.open for r in self.rows() if r.id == c["id"] and r.kind == "chat"), False)
            out += [
                Command(
                    "agents",
                    "",
                    "Fold its sub-agents" if is_open else "Show its sub-agents",
                    lambda: self.fold_agents(c["id"]),
                    keys="A",
                ),
                Command(
                    "what",
                    "",
                    f"What {'it' if some == 1 else 'they'} did",
                    lambda: self.pick_row(f"more:{c['id']}"),
                    keys="W",
                ),
            ]
        if c.get("temporary") and full:
            out.append(
                Command(
                    "keep",
                    "",
                    "Keep this chat",
                    lambda: self.do("POST", f"/chats/{c['id']}/keep", said="The chat is kept"),
                    keys="K",
                )
            )
        elif not c.get("parent_id") and at_least((self.workspace or {}).get("level"), "full"):
            out.append(
                Command(
                    "fork",
                    "",
                    "Fork",
                    lambda: (self.leave_side(), self.fork(c["active_leaf_id"])),
                    keys="F",
                    off="Wait for the reply"
                    if c.get("running")
                    else ""
                    if c.get("active_leaf_id")
                    else "It is still empty",
                )
            )
        return out

    def chat_menu(self: Any, at: Offset | None = None) -> None:
        at = at or self.beside_row()
        kind, _, rest = (id := self.chosen_in_list()).partition(":")
        if kind == "go":
            return self.push_screen(
                Menu(
                    [
                        Command("open", "", "Open", lambda: self.pick_row(id), keys="O"),
                        Command("hide", "", "Hide this list", lambda: self.toggle_side(True), keys="H"),
                    ],
                    at,
                ),
                lambda c: self.start(c) if c else None,
            )
        if kind == "place" or not rest and any(c["id"] == id for c in self.chats):
            return super().chat_menu(at)
        self.side_menu(at)
        return None

    def side_menu(self: Any, at: Offset | None = None) -> None:
        """Where the mouse is on nothing of its own."""
        w = self.workspace
        may = bool(w and not w["locked"] and at_least(w["level"], "full"))
        self.push_screen(
            Menu(
                [
                    Command("new", "", "New chat", lambda: self.action_side_do("new"), keys="N"),
                    *self._adding(may),
                    Command("import", "", "Import a chat…", lambda: self.run_command("import"), keys="I"),
                    Command(
                        "view",
                        "a",
                        "Folders" if self.is_recent else "Recent",
                        lambda: self.action_side_do("view"),
                        keys="R",
                    ),
                    Command(
                        "hide",
                        "a",
                        "Keep this list open" if self.floating else "Hide this list",
                        lambda: self.toggle_side(isinstance(self.aside_list, Right)),
                        keys="H",
                    ),
                ],
                at,
            ),
            self.from_menu,
        )

    def _adding(self: Any, may: bool, group: str = "") -> list[Command]:
        w = self.workspace
        return [
            *([Command("folder", group, "New folder…", lambda: self.make_folder(w, None), keys="F")] if may else []),
            *(
                [Command("mount", group, "Add a mount…", lambda: self.add_mount(w), keys="D")]
                if w and not w["locked"] and w["level"] == "own" and self.me.get("computer")
                else []
            ),
        ]

    def workspace_menu(self: Any, at: Offset | None = None) -> None:
        """As the menu of the workspace on the page: the last ones, and what can be done in this one."""
        w, used = self.workspace, {}
        for c in self.chats:
            if not c.get("parent_id"):
                used.setdefault(c["workspace_id"], []).append(c["updated_at"])
        last = sorted(self.workspaces, key=lambda x: (x["id"] != self.workspace_id, -max(used.get(x["id"], [0]))))

        def about(x: dict[str, Any]) -> str:
            more = [
                x.get("owner"),
                "locked" if x["locked"] else counted(len(used.get(x["id"], [])), "chat"),
                counted(len(x["mounts"]), "mount") if x["mounts"] and not x["locked"] else "",
            ]
            return f"{one_line(x['name'], 30)}  {', '.join(one_line(m, 30) for m in more if m)}"

        own, may = (
            bool(w and w["level"] == "own" and not w["locked"]),
            bool(w and not w["locked"] and at_least(w["level"], "full")),
        )
        self.push_screen(
            Menu(
                [
                    *(
                        Command(
                            x["id"],
                            "",
                            about(x),
                            lambda x=x: self.enter(x),
                            keys=str(n),
                            on=x["id"] == self.workspace_id,
                        )
                        for n, x in enumerate(last[:3], 1)
                    ),
                    Command("all", "", f"All workspaces  {len(last)}", lambda: self.run_command("workspace"), keys="A"),
                    Command("new", "", "New workspace…", lambda: self.run_command("new-workspace"), keys="W"),
                    *self._adding(may, "in"),
                    *([Command("open", "in", "Mounts and settings", self.open_workspace, keys="M")] if may else []),
                    *(
                        [
                            Command(
                                "share",
                                "in",
                                "Share this workspace…",
                                lambda: (self.back_to(0), self.open_people("workspace", w["id"], w["name"])),
                                keys="S",
                            )
                        ]
                        if own
                        else []
                    ),
                    *(
                        [Command("lock", "in", "Lock it now", self.lock, keys="L")]
                        if w and w["has_password"] and not w["locked"]
                        else []
                    ),
                ],
                at,
                "Workspaces",
            ),
            lambda c: self.start(c) if c else None,
        )

    def user_menu(self: Any, at: Offset | None = None) -> None:
        me = self.me
        others = [
            Command(
                f"to {x['id']}",
                "b",
                f"Switch to {one_line(x['name'], 40)}",
                lambda x=x: self.switch_user(x),
                keys=str(n),
            )
            for n, x in enumerate(self.waiting[:8], 1)
        ]
        self.push_screen(
            Menu(
                [
                    Command("account", "a", "Your account", lambda: self.go_only(Account(self.workspace_id)), keys="Y"),
                    Command("settings", "a", "Settings", self.open_settings, keys="S"),
                    *(
                        [
                            Command(
                                "admin",
                                "a",
                                "Admin center, in the browser",
                                lambda: self.open_url(f"{self.client.address}/#/admin"),
                                keys="C",
                            )
                        ]
                        if me.get("admin")
                        else []
                    ),
                    *(
                        []
                        if self.looking
                        else [
                            *others,
                            Command(
                                "switch",
                                "b",
                                "Someone else…" if others else "Switch user…",
                                lambda: self.switch_user(),
                                keys="W",
                            ),
                            *(
                                [
                                    Command(
                                        "add",
                                        "b",
                                        "Add a user, in the browser",
                                        lambda: self.open_url(f"{self.client.address}/#/admin"),
                                        keys="A",
                                    )
                                ]
                                if me.get("admin")
                                else []
                            ),
                            Command("lock", "b", "Lock", self.lock_all, keys="L", hint=self.options.key("lock")),
                            Command("out", "b", "Sign out", self.sign_out, keys="O"),
                        ]
                    ),
                ],
                at,
                me.get("email") or me.get("name") or "You",
            ),
            self.from_menu,
        )

    @work(exclusive=True, group="switch")
    async def switch_user(self: Any, to: dict[str, Any] | None = None) -> None:
        """Someone else goes on here. Whether the one who leaves stays signed in is theirs to say."""
        name = one_line(self.me.get("name") or "You", 40)
        stay = await self.push_screen_wait(
            Choose(
                "Switch user",
                f"{name} is signed in now. Who stays signed in comes back without a password, and so could anyone else at this computer.",
                [("out", f"Sign {name} out"), ("park", f"{name} stays signed in here"), ("no", "Leave it as it is")],
            )
        )
        if stay not in ("out", "park"):
            return
        await self.save_draft()
        try:
            await (self.client.park() if stay == "park" else self.client.sign_out())
            if to:
                await self.client.resume(to["id"])
        except Failed as error:
            self.tell(error, bad=True)
            if error.code != 403:
                return
        self._forget_all()
        self.someone = not to
        self.connect()
