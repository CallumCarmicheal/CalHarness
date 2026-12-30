"""Pages in the place of the chat, such as the Library, and the path to them in the first line: "Chat name › Library › Notes". What the sidebar on the right is on the web page."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from textual import events, on, work
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.content import Content
from textual.geometry import Offset
from textual.style import Style
from textual.widget import Widget
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

from . import files as local
from .acting import Acting, counted
from .box import Box
from .chat import clean, duration, one_line, roughly, tokens
from .client import Failed
from .commands import Command
from .fields import Field
from .parts import Prose
from .pictures import Gallery, Picture, Shown, of_extra
from .windows import Choices, Choose, Line, Menu, Write

SHARED = "All workspaces"  # A folder that is there in every workspace of the user. As ROOT in LibraryView.tsx.


def name_of(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def folder_of(path: str) -> str:
    return path.rpartition("/")[0]


def below(path: str, folder: str) -> bool:
    return not folder or path.lower().startswith(f"{folder.lower()}/")


def same(a: str, b: str) -> bool:
    return a.lower() == b.lower()


def in_shared(path: str) -> bool:
    return below(f"{path}/", SHARED)


def ago(when: float, now: float | None = None) -> str:
    """As in unread.ts."""
    past = max(0, (time.time() if now is None else now) - when)
    for size, one in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if past >= size:
            return (
                f"{counted(int(past // size), one)} ago"
                if past < 30 * 86400
                else time.strftime("%d %b %Y", time.localtime(when))
            )
    return "just now"


def weight(size: int) -> str:
    return (
        f"{-(-size // 1024):,} KB"
        if size < 1024**2
        else f"{size / 1024**2:.1f} MB"
        if size < 1024**3
        else f"{size / 1024**3:.2f} GB"
    )


def path_line(names: list[str], width: int, sep: str = " › ") -> list[str]:
    """The names of a path, cut so that all of them fit. The last one is where one is, so it is cut last."""
    names = [one_line(n) or "…" for n in names]

    def cut(at: int, most: int) -> None:
        names[at] = Content(names[at]).truncate(max(1, most), ellipsis=True).plain

    def wide() -> int:
        return sum(Content(n).cell_length for n in names) + len(sep) * (len(names) - 1)

    while wide() > width:
        long = [i for i in range(len(names) - 1) if Content(names[i]).cell_length > 4]
        if not long:
            cut(-1, Content(names[-1]).cell_length - (wide() - width))
            break
        at = max(long, key=lambda i: Content(names[i]).cell_length)
        cut(at, Content(names[at]).cell_length - 1)
    return names


class Page(Vertical):
    """One step of the path. The chat stays as it is behind it."""

    EVERY = 10.0  # Seconds between two looks at the server.

    def __init__(self, title: str, place: str):
        super().__init__(classes="page")
        self.title, self.place = title, place

    def on_mount(self) -> None:
        self.load()
        self.set_interval(self.EVERY, self.again)

    def again(self) -> None:
        if self.display and self.app.screen is self.screen:
            self.load(quiet=True)

    def load(self, quiet: bool = False) -> None:
        """Asks the server and shows what it says."""

    def commands(self) -> list[Command]:
        """What can be done here, each with its letter."""
        return []

    def target(self) -> Widget:
        """What gets the keys."""
        return self

    def key(self, key: str) -> bool:
        """For keys that are no letter of a command."""
        return False

    def ask(self, method: str, path: str, body: Any = None, said: str = "") -> Any:
        """About the Library of the workspace this page is for."""
        return self.app.ask(method, f"/library{path}{'&' if '?' in path else '?'}workspace={self.place}", body, said)  # type: ignore[attr-defined]

    def act(self, *calls: tuple[Any, ...], said: str = "", then: Callable[[], Any] | None = None) -> None:
        """Does it, and then shows how things are now."""

        async def go() -> None:
            for call in calls:
                if await self.ask(*call) is None:
                    break
            else:
                if said:
                    self.app.tell(said)  # type: ignore[attr-defined]
                if then:
                    then()
            self.app.pages_changed()  # type: ignore[attr-defined]

        self.app.run_worker(go())


class Hint(Static):
    """What can be done, below the page. Each is a key, and also a place to click."""

    def __init__(self) -> None:
        super().__init__(classes="page-hint")

        self.items: list[tuple[str, str, str]] = []
        self.first: str | None = None

    def show(self, items: list[tuple[str, str, str]], first: str | None = None) -> None:
        """Each with its key, its words and the id of the command."""
        self.items, self.first = [*items, ("M", "more", "menu"), ("Esc", "back", "back")], first
        self.lay()

    def on_resize(self) -> None:
        self.lay()

    def lay(self) -> None:
        """Broken only between two of them, never inside one."""
        width, used = self.content_size.width or 80, 0
        out = Content("") if self.first is None else Content.styled(self.first + "\n", "$ink")
        for key, words, id in self.items:
            one = Content(f"{key} {words}")
            if used and used + 3 + one.cell_length > width:
                out, used = out + Content("\n"), 0
            out += Content("   " if used else "") + one.stylize(Style.from_meta({"@click": f"app.page_do('{id}')"}))
            used += one.cell_length + (3 if used else 0)
        self.update(out)


# --- what plugins made ---


class Queue(Static):
    """What is being made and what waits, each on a line that can be chosen, clicked and dragged to another."""

    ALLOW_SELECT = False  # Pulling at a line moves it.

    def __init__(self) -> None:
        super().__init__(id="made-now", classes="page-line")
        self.held = ""  # The one that the mouse went down on.
        self.dropped = False  # The click that comes after a drag is none.

    @property
    def page(self) -> Made:
        return next(a for a in self.ancestors if isinstance(a, Made))

    def on_mouse_down(self, event: events.MouseDown) -> None:
        self.held, self.dropped = event.style.meta.get("made", "") if event.button == 1 else "", False

    def on_mouse_up(self, event: events.MouseUp) -> None:
        held, self.held, id = self.held, "", event.style.meta.get("made", "")
        if held and id and held != id:
            self.dropped = True
            self.page.drop_on(held, id)

    def on_click(self, event: events.Click) -> None:
        if self.dropped or not (id := event.style.meta.get("made", "")):
            return
        event.stop()
        self.page.target().focus()
        self.page.choose_waiting(id)
        if event.button == 3:
            self.app.page_menu(event.screen_offset)  # type: ignore[attr-defined]


class Made(Page):
    """All pictures of a chat or of a whole workspace, with those that are being made."""

    QUEUE = 4  # Lines for those that are being made or wait. The pictures below need the room.

    def __init__(self, place: str, chat: str | None):
        super().__init__("Generated images", place)
        self.chat, self.whole = chat, not chat
        self.items: list[dict[str, Any]] = []
        self.all: list[Shown] = []
        self.at, self.limit, self.more, self.known = 0, 60, False, False
        self.busy: list[tuple[dict[str, Any], dict[str, Any]]] = []
        self.paused = False  # Whether what waits is held back.
        self.on = ""  # The chosen one of those that are being made or wait. Without one a picture is chosen.
        self.first = 0  # The first of them that is shown.

    def compose(self) -> ComposeResult:
        yield Static(id="made-of", classes="page-line")
        yield Queue()
        with VerticalScroll(classes="page-body"):
            yield Gallery([])
        yield Hint()

    def on_mount(self) -> None:
        super().on_mount()
        self.set_interval(2.0, lambda: self.busy and self.again())

    def on_resize(self) -> None:
        if self.known:
            self.say()  # The lines of the queue are cut to the width.

    def target(self) -> Widget:
        return self.query_one(VerticalScroll)

    @work(exclusive=True)
    async def load(self, quiet: bool = False) -> None:
        app: Any = self.app
        of = f"/workspaces/{self.place}/made" if self.whole else f"/chats/{self.chat}/made"
        try:
            got = await app.client.call("GET", f"{of}?limit={self.limit}")
            running = [e for e in got["items"] if e["status"] == "running"]
            running = self.in_turn(running)
            now: dict[str, Any] = {}
            for id in dict.fromkeys(e["message"] for e in running):
                how = await app.client.call("GET", f"/messages/{id}/progress")
                now[id] = how
            busy = [(e, now[e["message"]].get(e["id"]) or {}) for e in running]
        except Failed as error:
            return None if quiet else app.tell(error, bad=True)
        chosen, was = self.picked, [e["id"] for e, _ in self.busy]
        self.items, self.more, self.busy, self.known = got["items"], got["more"], busy, True
        self.paused = bool(got.get("paused"))
        ids = [e["id"] for e, _ in busy]
        if self.on and self.on not in ids:  # It is done or taken out. The one that came after it is next.
            at = was.index(self.on) if self.on in was else 0
            self.on = next((id for id in was[at:] if id in ids), ids[-1] if ids else "")
        self.all = [
            s
            for e in self.items
            if e["status"] != "running"
            for s in of_extra(e, e["message"], "" if e["chat_id"] == app.chat_id else e["chat_id"], failed=True)
        ]
        self.at = self.all.index(chosen) if chosen in self.all else min(self.at, max(0, len(self.all) - 1))
        for gallery in self.query(Gallery):  # None when the page was closed meanwhile.
            await gallery.show(self.all)
        self.say()
        return None

    @staticmethod
    def in_turn(running: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """They come newest first. The user can change the order of what waits, and then `turn` counts."""
        oldest_first = running[::-1]
        return sorted(oldest_first, key=lambda e: e.get("turn") or 0)

    @property
    def picked(self) -> Shown | None:
        return self.all[self.at] if self.at < len(self.all) else None

    @property
    def chosen(self) -> Shown | None:
        """The picture that the keys are for."""
        return None if self.on else self.picked

    # --- what waits ---

    @property
    def waiting(self) -> list[dict[str, Any]]:
        return [e for e, _ in self.busy if e.get("turn")]

    def choose_waiting(self, id: str) -> None:
        self.on = id
        self.say()

    def move(self, id: str, before: str | None) -> None:
        """In front of another one. "" is the front of all, None the end."""
        app: Any = self.app
        app.then_pages(app.ask("POST", "/made/move", {"id": id, "before": before}))

    def drop_on(self, id: str, on: str) -> None:
        """Dropped on one further down it goes behind that one, else in front. As in MadeQueue.tsx."""
        ids = [e["id"] for e in self.waiting]
        if id not in ids:
            return None
        self.on = id
        if on not in ids:  # Nothing goes before the one that is being made.
            return self.move(id, "")
        at = ids.index(on)
        after = ids[at + 1] if at + 1 < len(ids) else None
        self.move(id, after if ids.index(id) < at else on)
        return None

    def shift(self, by: int) -> None:
        """One place earlier or later."""
        ids = [e["id"] for e in self.waiting]
        if self.on in ids and 0 <= (to := ids.index(self.on) + by) < len(ids):
            self.drop_on(self.on, ids[to])

    def pause(self) -> None:
        app: Any = self.app
        app.then_pages(app.ask("POST", "/made/pause", {"paused": not self.paused}))

    @staticmethod
    def clock(ends: float) -> str:
        return time.strftime("%H:%M", time.localtime(ends / 1000))

    def queue_lines(self) -> Content:
        """How many wait and until when, then those around the chosen one."""
        app: Any = self.app
        lines, waiting, sep = [], self.waiting, f" {app.signs['sep']} "
        if waiting or self.paused:
            ends = waiting[-1].get("ends") if waiting else None
            how = (
                "Paused"
                if self.paused
                else f"All done in {roughly(ends / 1000 - time.time())} ({self.clock(ends)})"
                if ends
                else ""
            )
            lines.append(
                Content.assemble(
                    ("Waiting ", "$ink bold"),
                    (str(len(waiting)), "$muted"),
                    (f"{sep}{how}" if how else "", "$accent" if self.paused else "$muted"),
                    "   ",
                )
                + Content.styled("Go on" if self.paused else "Hold back", "underline").stylize(
                    Style.from_meta({"@click": "app.page_do('pause')"})
                )
            )
        ids = [e["id"] for e, _ in self.busy]
        if self.on in ids:
            at = ids.index(self.on)
            self.first = min(max(self.first, at - self.QUEUE + 1), at)
        self.first = max(0, min(self.first, len(ids) - self.QUEUE))
        for e, how in self.busy[self.first : self.first + self.QUEUE]:
            share, turn, ends, on = how.get("share"), e.get("turn"), e.get("ends"), e["id"] == self.on
            other = e.get("chat_title") or "New chat" if self.whole and e.get("chat_id") != app.chat_id else ""
            line = Content.assemble(
                (f"{turn} " if turn else f"{app.signs['run']} ", "$muted" if turn else "$accent"),
                (one_line(e.get("label") or e["title"], 60), "$accent bold" if on else ""),
                (f"  {share:.0%}" if isinstance(share, (int, float)) else "", "$accent"),
                (f"  {self.clock(ends) if turn else f'Done about {self.clock(ends)}'}" if ends else "", "$muted"),
                (f"  {one_line(other, 40)}" if other else "", "$muted"),
                (f"  {one_line(how.get('note') or '', 80)}" if not turn else "", "$muted"),
            )
            line = line.truncate(max(12, (self.size.width or 80) - 2), ellipsis=True)
            lines.append(line.stylize(Style.from_meta({"made": e["id"]})))
        if len(ids) > self.QUEUE:
            lines.append(
                Content.styled(f"  and {len(ids) - self.QUEUE} more", "").stylize(
                    Style.from_meta({"@click": "app.page_do('more-waiting')"})
                )
            )
        return Content("\n").join(lines)

    def about_waiting(self, e: dict[str, Any]) -> str:
        """What is said of the chosen one."""

        name, takes = one_line(e.get("label") or e["title"], 200), e.get("takes")
        if not takes:
            return name
        if takes.get("rough"):
            return f"{name}. None like it was made yet. Others took about {duration(takes['avg'])}."
        span = f", from {duration(takes['min'])} to {duration(takes['max'])}" if takes.get("of", 1) > 1 else ""
        return f"{name}. Usually {duration(takes['avg'])}{span}."

    def say(self) -> None:
        app: Any = self.app
        sep, on, off = f" {app.signs['sep']} ", "$accent bold", "$muted"
        times = [e["seconds"] for e in self.items if e.get("seconds") and e["images"]]
        count = sum(bool(s.url) for s in self.all)
        about = [
            counted(count, "picture") if count else "",
            f"about {round(sum(times) / len(times))} s each time" if sum(times) >= len(times) > 0 else "",
            "O shows older ones" if self.more else "",
        ]
        which = (
            (
                Content.assemble(
                    ("This chat", off if self.whole else on), sep, ("Workspace", on if self.whole else off)
                ).stylize(Style.from_meta({"@click": "app.page_do('which')"}))
                + Content("   ")
            )
            if self.chat
            else Content("")
        )
        self.query_one("#made-of", Static).update(
            which
            + Content.styled(
                sep.join(a for a in about if a)
                or (
                    ""
                    if not self.known or self.busy
                    else "Nothing yet. What you generate from a reply is collected here."
                ),
                "$muted",
            )
        )
        now = self.query_one(Queue)
        now.display = bool(self.busy or self.paused)
        now.update(self.queue_lines())
        one = self.chosen
        for n, picture in enumerate(self.query(Picture)):
            picture.choose(n == self.at and not self.on)
        words = {
            "open": "large",
            "name": "name it",
            "attach": "attach",
            "go": "to the reply",
            "again": "try again",
            "which": "this chat only" if self.whole else "whole workspace",
            "older": "older ones",
            "next": "make it next",
            "earlier": "earlier",
            "later": "later",
            "end": "to the end",
            "stop": "stop" if any(e["id"] == self.on and not e.get("turn") for e, _ in self.busy) else "take it out",
            "queue": "what waits",
            "pause": "go on" if self.paused else "hold back",
        }
        waits = next((e for e, _ in self.busy if e["id"] == self.on), None)
        self.query_one(Hint).show(
            [(c.keys, words[c.id], c.id) for c in self.commands() if c.id in words],
            f"{one.name}{sep if one.name and (one.note or one.about) else ''}{one_line(one.note or one.about, 300)}"
            if one
            else self.about_waiting(waits)
            if waits
            else "",
        )

    def step(self, across: int, down: int) -> None:
        tiles, ids = list(self.query(Picture)), [e["id"] for e, _ in self.busy]
        if self.on in ids:
            to = ids.index(self.on) + (down or across)
            # Below the last one are the pictures.
            return self.choose_waiting("" if to >= len(ids) and tiles else ids[max(0, min(len(ids) - 1, to))])
        if not tiles:
            return self.choose_waiting(ids[0]) if ids else None
        if across:
            self.at = max(0, min(len(tiles) - 1, self.at + across))
        else:
            here = tiles[self.at].virtual_region
            rows = sorted(
                {t.virtual_region.y for t in tiles if (t.virtual_region.y - here.y) * down > 0},
                key=lambda y: abs(y - here.y),
            )
            if rows:
                self.at = min(
                    (n for n, t in enumerate(tiles) if t.virtual_region.y == rows[0]),
                    key=lambda n: abs(tiles[n].virtual_region.center[0] - here.center[0]),
                )
            elif down < 0 and ids:
                return self.choose_waiting(ids[-1])
        tiles[self.at].scroll_visible(animate=False)
        self.say()
        return None

    def key(self, key: str) -> bool:
        move = {
            "left": (-1, 0),
            "right": (1, 0),
            "up": (0, -1),
            "down": (0, 1),
            "home": (-len(self.all), 0),
            "end": (len(self.all), 0),
        }.get(key)
        if key in ("shift+up", "shift+down"):
            self.shift(1 if key == "shift+down" else -1)
            return True
        if move:
            self.step(*move)
        elif key in ("pageup", "pagedown"):
            self.query_one(VerticalScroll).scroll_relative(
                y=(1 if key == "pagedown" else -1) * max(1, self.size.height - 6), animate=False
            )
        return bool(move) or key in ("pageup", "pagedown")

    def pick(self, shown: Shown) -> None:
        if shown in self.all:
            self.at, self.on = self.all.index(shown), ""
            self.say()

    def waiting_commands(self) -> list[Command]:
        """For the chosen one of those that are being made or wait."""
        app: Any = self.app
        if not (e := next((e for e, _ in self.busy if e["id"] == self.on), None)):
            return []
        ids = [x["id"] for x in self.waiting]
        first, last = e["id"] == ids[0] if ids else True, e["id"] == ids[-1] if ids else True
        return [
            *(
                [
                    *(
                        []
                        if first
                        else [Command("next", "", "Make this one next", lambda: self.move(e["id"], ""), keys="F")]
                    ),
                    *([] if first else [Command("earlier", "", "One earlier", lambda: self.shift(-1), keys="Shift+↑")]),
                    *(
                        []
                        if last
                        else [
                            Command(
                                "later",
                                "",
                                "One later",
                                lambda: self.shift(1),
                                keys="Shift+↓",
                            )
                        ]
                    ),
                    *([] if last else [Command("end", "", "To the end", lambda: self.move(e["id"], None), keys="E")]),
                ]
                if e.get("turn")
                else []
            ),
            Command(
                "go",
                "",
                "Go to the reply",
                lambda: app.go_to(e["chat_id"], e["message"]),
                keys="G",
                hint="" if e["chat_id"] == app.chat_id else one_line(e.get("chat_title") or "", 40),
            ),
            Command(
                "stop",
                "",
                "Take it out" if e.get("turn") else "Stop",
                lambda: app.then_pages(app.ask("POST", f"/messages/{e['message']}/extras/{e['id']}/stop")),
                keys="X",
            ),
        ]

    def commands(self) -> list[Command]:
        app: Any = self.app
        one, out = self.chosen, self.waiting_commands()

        def which() -> None:
            self.whole, self.at, self.limit = not self.whole, 0, 60
            self.load()

        def older() -> None:
            self.limit += 60
            self.load()

        if one:
            e = next(e for e in self.items if e["id"] == one.extra)
            path = f"/messages/{one.message}/extras/{one.extra}"

            def drop(what: str) -> None:
                many = what == "all" and len(e["images"]) > 1
                text = f"{'They are' if many else 'It is'} removed from this chat and from the Library. This cannot be undone. What Forge or another program saved in its own folder stays there."
                app.sure(
                    f"Delete these {len(e['images'])} pictures?" if many else "Delete this picture?",
                    text,
                    "Delete",
                    lambda: app.then_pages(app.ask("DELETE", f"{path}/pictures/{what}")),
                )

            here, seen = not one.chat, bool(one.url)
            out += [
                *([Command("open", "", "Large", lambda: app.show_pictures(one), keys="Enter")] if seen else []),
                *(
                    [
                        Command("name", "", "Name it in your message", lambda: app.put_in(f"#{one.tag}"), keys="N"),
                        Command(
                            "attach",
                            "",
                            "Attach",
                            lambda: app.attach_made(
                                {"message": one.message, "extra": one.extra, "tag": one.tag, "label": one.name}
                            ),
                            keys="A",
                        ),
                    ]
                    if seen and here and one.tag
                    else []
                ),
                Command(
                    "go",
                    "",
                    "Go to the reply",
                    lambda: app.go_to(e["chat_id"], one.message),
                    keys="G",
                    hint="" if here else one_line(e.get("chat_title") or "", 40),
                ),
                *([Command("save", "", "Save…", lambda: app.save_picture(one), keys="S")] if seen else []),
                *(
                    [
                        Command(
                            "again", "", "Try again", lambda: app.then_pages(app.ask("POST", f"{path}/again")), keys="R"
                        )
                    ]
                    if e["status"] == "error" and e.get("again")
                    else []
                ),
                *(
                    [Command("drop", "", "Delete the picture…", lambda: drop(one.url.rsplit("/", 1)[-1]), keys="X")]
                    if seen
                    else [
                        Command(
                            "drop", "", "Remove this note", lambda: app.then_pages(app.ask("DELETE", path)), keys="X"
                        )
                    ]
                ),
                *(
                    [Command("drop-all", "", f"Delete these {len(e['images'])} pictures…", lambda: drop("all"))]
                    if len(e["images"]) > 1
                    else []
                ),
            ]
        ids = [e["id"] for e, _ in self.busy]

        def more_waiting() -> None:
            """A click on "and 5 more": the next lines, and after the last ones the first again."""
            self.first = 0 if self.first + self.QUEUE >= len(ids) else self.first + self.QUEUE
            self.choose_waiting(ids[self.first])

        if ids and not self.on:
            out.append(Command("queue", "", "Choose from what waits", lambda: self.choose_waiting(ids[0]), keys="Q"))
        if len(ids) > self.QUEUE:
            out.append(Command("more-waiting", "", "More of what waits", more_waiting))
        if self.waiting or self.paused:
            words = "Go on with what waits" if self.paused else "Hold back what waits"
            out.append(Command("pause", "", words, self.pause, keys="P"))
        if self.chat:
            out.append(Command("which", "", "Only this chat" if self.whole else "Whole workspace", which, keys="W"))
        if self.more:
            out.append(Command("older", "", "Show older ones", older, keys="O"))
        return out


# --- the Library ---


class Shelf(Page):
    """What the pages of the Library have in common: what can be done with an item or a folder. They all read the same list."""

    def __init__(self, title: str, place: str):
        super().__init__(title, place)
        self.all: dict[str, Any] = {"items": [], "folders": [], "knowledge": [], "shared": False}
        self.used: dict[str, Any] = {"uses": {}, "hidden": {}, "chats": {}}
        self.known = False

    async def look_up(self) -> None:
        """The Library, and which chats use what."""
        client = self.app.client  # type: ignore[attr-defined]
        self.all = await client.call("GET", f"/library?workspace={self.place}")
        try:
            self.used = await client.call("GET", f"/library/uses?workspace={self.place}")
        except Failed:
            pass  # The list is of use without it.

    def chats_of(self, id: str) -> list[tuple[str, str]]:
        return [(c, self.used["chats"][c]) for c in self.used["uses"].get(id, [])]

    def warning(self, ids: list[str]) -> str:
        """What to know before these go."""
        names = list(dict.fromkeys(title for id in ids for _, title in self.chats_of(id)))
        where = (
            [f"“{one_line(n, 60)}”" for n in names[:3]]
            + ([counted(len(names) - 3, "other chat")] if len(names) > 3 else [])
            + (["chats that you cannot open now"] if any(self.used["hidden"].get(i) for i in ids) else [])
        )
        return (
            f"{'It is' if len(ids) == 1 else 'They are'} deleted from the Library and from the disk, with all older versions. This cannot be undone."
            + (
                f" Still used in {', '.join(where)}: what was sent there stays there until that is deleted too."
                if where
                else ""
            )
        )

    def drop_items(self, gone: list[dict[str, Any]]) -> None:
        ids = [i["id"] for i in gone]
        self.app.sure(
            f"Delete {name_of(gone[0]['path']) if len(gone) == 1 else counted(len(gone), 'file')}?",
            self.warning(ids),
            "Delete",
            lambda: self.act(("POST", "/remove", {"ids": ids}), then=self.moved_away),
        )  # type: ignore[attr-defined]

    def size_of(self, i: dict[str, Any]) -> str:
        return f"{i['size'] // 1024 + 1:,} KB" if i["kind"] == "image" else f"{tokens(i['size'] / 3.7)} tokens"

    def weigh(self, items: list[dict[str, Any]]) -> list[tuple[str, str]]:
        """What these take on the drive and when a model reads them, each with its colour: grey up to the limits in the settings."""
        s, disk = self.app.settings, sum(i.get("disk") or 0 for i in items)  # type: ignore[attr-defined]
        read = sum(1000 if i["kind"] == "image" else i["size"] / 3.7 for i in items)

        def colour(kind: str, n: float) -> str:
            if not s.get(f"library_{kind}_colours"):
                return "$muted"
            return (
                "$error"
                if n >= s[f"library_{kind}_red"]
                else "$warning"
                if n >= s[f"library_{kind}_yellow"]
                else "$muted"
            )

        return [(weight(disk), colour("size", disk / 1024**3)), (f"{tokens(read)} tokens", colour("token", read))]

    @staticmethod
    def coloured(line: Content, told: list[tuple[str, str]]) -> Content:
        for text, colour in told:
            if colour != "$muted" and (at := line.plain.rfind(text)) >= 0:
                line = line.stylize(colour, at, at + len(text))
        return line

    def ways_to(self, path: str, folder: bool, copy: bool = False, id: str = "") -> list[Command]:
        """Where something can go: the folders here, and other workspaces."""
        app: Any = self.app
        here = folder_of(path)
        inside = [
            f for f in self.all["folders"] if not same(f, here) and not (folder and (same(f, path) or below(f, path)))
        ]
        out = [
            Command(f"to {f}", "", f or "Library, in no folder", lambda f=f: self.put_into(path, f, folder, copy, id))
            for f in (["", *inside] if here else inside)
        ]
        if not copy:
            out += [
                Command(
                    f"place {w['id']}",
                    "",
                    f"Workspace {one_line(w['name'], 60)}",
                    lambda w=w: self.act(
                        (
                            "POST",
                            "/move",
                            {**({"folder": path} if folder else {"id": id}), "to": w["id"], "clash": "number"},
                        ),
                        said=f"Moved to {w['name']}",
                        then=self.moved_away,
                    ),
                )
                for w in app.workspaces
                if w["id"] != self.place and not w["locked"] and not w.get("shared")
            ]
        return out or [Command("none", "", "There is no other folder yet", off="Make one with F")]

    def moved_away(self) -> None:
        """What this page is about is not here any more."""

    def put_into(
        self, path: str, parent: str, folder: bool, copy: bool = False, id: str = "", name: str = "", sure: bool = False
    ) -> None:
        """Nothing is ever replaced: the user says what becomes of something with a name that is taken."""
        app: Any = self.app
        to = "/".join(p for p in (parent, name or name_of(path)) if p)
        what, done = ("Copy", "Copied") if copy else ("Move", "Moved")
        if to == path:
            return None
        if (app.workspace or {}).get("has_password") and in_shared(to) and not in_shared(path) and not sure:
            return app.sure(
                f"{what} {name_of(path)} to {SHARED}?",
                "This workspace has a password. What is there can be seen in your other workspaces without it.",
                what,
                lambda: self.put_into(path, parent, folder, copy, id, name, True),
            )

        def go(clash: str | None = None) -> None:
            more = {"clash": clash} if clash else {}
            if copy:
                call = ("POST", "/copy", {**({"folder": path} if folder else {"id": id}), "to": to, **more})
            else:
                call = (
                    ("PATCH", "/folders", {"path": path, "to": to, **more})
                    if folder
                    else ("PATCH", f"/{id}", {"path": to, **more})
                )
            self.act(call, said=f"{done} to {to}")

        taken = any(
            same(p, to) and not (same(p, path) and not copy)
            for p in (self.all["folders"] if folder else [i["path"] for i in self.all["items"]])
        )
        if not taken:
            return go()
        answers = [
            ("no", "Leave it"),
            *([("merge", "Merge them: a file whose name is taken gets a number")] if folder else []),
            ("number", "Keep both: this one gets a number"),
        ]
        app.push_screen(
            Choose(
                f"There is already {'a folder' if folder else 'a file'} {name_of(to)}", "Nothing is replaced.", answers
            ),
            lambda a: go(a) if a in ("merge", "number") else None,
        )
        return None

    def rename(self, path: str, folder: bool, id: str = "") -> None:
        def go(to: str | None) -> None:
            if to and (to := to.strip().strip("/")) and to != path:
                self.put_into(path, folder_of(to), folder, id=id, name=name_of(to))

        self.app.push_screen(Line("Name, with its folders", path), go)

    def item_commands(self, i: dict[str, Any], opened: bool = False) -> list[Command]:
        app: Any = self.app
        text, path, id = i["kind"] == "text", i["path"], i["id"]

        async def attach() -> None:
            chat = app.chat_id
            if part := await self.ask("POST", f"/{id}/attach"):
                app.add_file(chat, part)
                app.tell(f"{name_of(path)} goes along with your message")

        async def bytes_of() -> bytes:
            if not text:
                return await app.pictures.file(i["url"])  # type: ignore[no-any-return]
            return str((await app.client.call("GET", f"/library/{id}?workspace={self.place}"))["text"]).encode()

        def whole() -> None:
            app.marks[id] = {"whole": True}
            app.put_in(f"#lib:{app.name_of_item(id, path)}")
            app.files_changed()

        async def about(said: str) -> None:
            self.act(("PATCH", f"/{id}", {"about": said}), said="Saved")

        base = next((b for b in self.all["knowledge"] if below(path, b["path"])), None)
        return [
            *(
                []
                if opened
                else [Command("open", "", "Open", lambda: app.go(Item(self.place, id, name_of(path))), keys="Enter")]
            ),
            *([Command("edit", "", "Edit", lambda: app.run_worker(self.edit(id)), keys="E")] if text else []),
            Command(
                "name",
                "",
                "Name it in your message",
                lambda: app.put_in(f"#lib:{app.name_of_item(id, path)}"),
                keys="N",
            ),
            *([Command("whole", "", "Put all of it in your message", whole, keys="W")] if text else []),
            Command("attach", "", "Attach", lambda: app.run_worker(attach()), keys="A"),
            Command(
                "save", "", "Save as a file…", lambda: app.save_as(name_of(path), bytes_of, picture=not text), keys="S"
            ),
            Command("rename", "", "Rename…", lambda: self.rename(path, False, id), keys="R"),
            Command("move", "", "Move to…", keys="V", list=lambda: self.ways_to(path, False, id=id)),
            Command("copy", "", "Copy to…", list=lambda: self.ways_to(path, False, True, id)),
            Command(
                "about",
                "",
                "Say what it is…",
                lambda: app.push_screen(
                    Line("One sentence about it, for you and the model", i["about"]),
                    lambda said: app.run_worker(about(said)) if said is not None else None,
                ),
            ),
            Command(
                "describe",
                "",
                "Write its summary again" if i["summary"] else "Write a summary",
                lambda: self.act(("POST", f"/{id}/describe"), said="The model writes it when nothing else is to do"),
            ),
            *(
                [
                    Command(
                        "always",
                        "",
                        "Always give the model all of this",
                        lambda: self.act(("PATCH", f"/{id}", {"always": not i.get("always")})),
                        on=bool(i.get("always")),
                        switch=True,
                        hint=f"In every chat that uses {name_of(base['path'])}",
                    )
                ]
                if base and text
                else []
            ),
            *(
                [
                    Command(
                        "used",
                        "",
                        "Go to a chat that uses it…",
                        list=lambda: [
                            Command(c, "", one_line(title, 60), lambda c=c: app.go_to_chat(c))
                            for c, title in self.chats_of(id)
                        ],
                    )
                ]
                if self.chats_of(id)
                else []
            ),
            Command("share", "", "Share it with a link…", lambda: app.share_file(id, name_of(path))),
            Command("drop", "", "Delete…", lambda: self.drop_items([i]), keys="X"),
        ]

    async def edit(self, id: str) -> None:
        app: Any = self.app
        if not (item := await self.ask("GET", f"/{id}")):
            return
        ending = "." + item["path"].rsplit(".", 1)[-1] if "." in name_of(item["path"]) else ".txt"

        def save(answer: tuple[str, str] | None) -> None:
            if answer and answer[1] != item["text"]:
                self.act(("PATCH", f"/{id}", {"text": answer[1]}), said="Saved. The version before is kept")

        app.push_screen(Write(name_of(item["path"]), item["text"], [("save", "Save")], ending=ending, empty=True), save)

    def folder_commands(self, path: str, opened: bool = False) -> list[Command]:
        app: Any = self.app
        base = next((b for b in self.all["knowledge"] if same(b["path"], path)), None)
        above = next((b for b in self.all["knowledge"] if below(path, b["path"])), None)
        count = sum(below(i["path"], path) for i in self.all["items"])

        def drop() -> None:
            def go():
                return self.act(("DELETE", "/folders", {"path": path}), then=self.moved_away)

            inside = [i["id"] for i in self.all["items"] if below(i["path"], path)]
            app.sure(
                f"Delete the folder {name_of(path)}?",
                f"It holds {counted(count, 'file')}. {self.warning(inside)}",
                "Delete",
                go,
            ) if count else go()

        def mark(**changes: Any) -> None:
            self.act(("PUT", "/knowledge", {"path": path, **changes}))

        async def write_about() -> None:
            app.tell("The model reads the list of what is in it")
            if found := await self.ask("POST", "/knowledge/suggest", {"path": path}):
                mark(about=found["about"])

        def use(where: str, off: list[str]) -> None:
            left = [p for p in off if not same(p, path)] if any(same(p, path) for p in off) else [*off, path]
            call = (
                app.ask("PATCH", f"/workspaces/{self.place}", {"knowledge_off": left})
                if where == "place"
                else app.ask("PATCH", f"/chats/{app.chat_id}", {"overrides": {"knowledge_off": left or None}})
            )
            app.then_pages(call)

        out = [
            *([] if opened else [Command("open", "", "Open", lambda: app.go(Folder(self.place, path)), keys="Enter")]),
            Command(
                "name",
                "",
                "Name it in your message",
                lambda: app.put_in(f"#kb:{app.name_of_item('', path)}"),
                keys="N",
                off="" if count else "It is empty",
            ),
        ]
        if path == SHARED:
            return out
        out += [
            Command("rename", "", "Rename…", lambda: self.rename(path, True), keys="R"),
            Command("move", "", "Move to…", keys="V", list=lambda: self.ways_to(path, True)),
            Command("copy", "", "Copy to…", list=lambda: self.ways_to(path, True, True)),
        ]
        if not above:
            out.append(
                Command(
                    "base",
                    "",
                    "Knowledge Base",
                    lambda: mark(on=not base),
                    on=bool(base),
                    switch=True,
                    keys="K",
                    hint="The model can search the texts in it, and looks here first",
                )
            )
        if base:
            off_here, off_chat = (
                (app.workspace or {}).get("knowledge_off") or [],
                (app.chat.info.get("overrides") or {}).get("knowledge_off") or [],
            )
            used = not any(same(p, path) for p in off_here)
            out += [
                Command(
                    "base-about",
                    "",
                    "Say what it is about…",
                    lambda: app.push_screen(
                        Line("What it is about, so the model knows when to look here", base["about"]),
                        lambda said: mark(about=said.strip()) if said is not None else None,
                    ),
                ),
                Command(
                    "base-write", "", "Let the model write what it is about", lambda: app.run_worker(write_about())
                ),
                Command(
                    "base-listed",
                    "",
                    "Always show the model the list of articles",
                    lambda: mark(listed=not base["listed"]),
                    on=bool(base["listed"]),
                    switch=True,
                ),
                *(
                    [
                        Command(
                            "base-here",
                            "",
                            "Use it in this workspace",
                            lambda: use("place", off_here),
                            on=used,
                            switch=True,
                        )
                    ]
                    if in_shared(path)
                    else []
                ),
                *(
                    [
                        Command(
                            "base-chat",
                            "",
                            "Use it in this chat",
                            lambda: use("chat", off_chat),
                            on=not any(same(p, path) for p in off_chat),
                            switch=True,
                        )
                    ]
                    if used and app.chat_id
                    else []
                ),
            ]
        return [*out, Command("drop", "", "Delete the folder…" if count else "Delete the folder", drop, keys="X")]


SORTS = {"own": "My order", "newest": "Newest first", "oldest": "Oldest first"}


class Folder(Shelf):
    """A folder of the Library, or all of it."""

    def __init__(self, place: str, folder: str = ""):
        super().__init__(name_of(folder) or "Library", place)
        self.folder = folder
        self.shown: list[tuple[str, Any]] = []
        self.found: list[dict[str, Any]] | None = None
        self.left: dict[str, Any] = {}
        self.marked: set[str] = set()  # Chosen files, for doing something with all of them.
        self.wide = 0

    def compose(self) -> ComposeResult:
        search = Field(placeholder="Search names, tags and contents", compact=True, classes="page-search")
        note = Static(classes="page-line", id="shelf-note")
        # Not there from the start, or the list would jump up under the mouse once it is filled.
        search.display = note.display = False
        yield search
        yield note
        yield Choices(classes="page-body")
        yield Hint()

    def target(self) -> Widget:
        search = self.query_one(Input)
        return search if search.display and not self.found else self.query_one(Choices)

    @work(exclusive=True)
    async def load(self, quiet: bool = False) -> None:
        app: Any = self.app
        try:
            await self.look_up()
            self.left = await app.client.call("GET", f"/library/describing?workspace={self.place}")
        except Failed as error:
            return None if quiet else app.tell(error, bad=True)
        self.known = True
        if self.folder and not any(same(f, self.folder) for f in self.all["folders"]):
            return self.app.leave(self)  # type: ignore[attr-defined]  # It is gone or has another name.
        self.fill()
        return None

    def on_resize(self) -> None:
        if self.size.width != self.wide:
            self.wide = self.size.width
            self.fill()

    def fill(self) -> None:
        if not self.known or not self.query(Choices):
            return
        rows = self.query_one(Choices)
        items = {i["id"]: i for i in self.all["items"]}
        if self.found is not None:
            shown: list[tuple[str, Any]] = [
                ("item", {**items[h["id"]], "hit": h}) for h in self.found if h["id"] in items
            ]
        else:
            folders = [f for f in self.all["folders"] if same(folder_of(f), self.folder)]
            files = [i for i in items.values() if same(folder_of(i["path"]), self.folder)]
            if self.sort != "own":
                folders, files = self.by_date(folders, files)
            shown = [("folder", f) for f in folders] + [("item", i) for i in files]
        self.keep_choice()  # The event of the last key can still be on its way.
        stay, self.shown = self.chosen_key, shown
        self.marked &= {w["id"] for k, w in shown if k == "item"}
        width = max(20, rows.size.width - 4)
        options = [Option(self.row(kind, what, width), id=str(n)) for n, (kind, what) in enumerate(shown)]
        top = rows.scroll_y
        rows.clear_options()
        rows.add_options(options)
        if shown:
            rows.highlighted = next(
                (n for n, (kind, what) in enumerate(shown) if (what if kind == "folder" else what["id"]) == stay),
                min(self.last, len(shown) - 1),
            )
            rows.scroll_to(y=top, animate=False)
        now, left = self.left.get("now"), self.left.get("left") or 0
        note = ""
        if self.found is not None:
            note = "" if shown else "Nothing in the Library has that."
        elif not shown:
            note = (
                "This folder is empty. A adds files, T writes a text."
                if self.folder
                else "Files you attach and texts the model writes are kept here. A adds files, T writes a text."
            )
        elif self.folder == SHARED:
            note = "What is in here is there in each of your workspaces. Nobody else sees it."
        elif base := next((b for b in self.all["knowledge"] if same(b["path"], self.folder)), None):
            note = (
                f"Knowledge Base. {base['about'] or 'Say what it is about, so the model knows when to look here: M.'}"
            )
        elif now:
            note = f"Describing {name_of(now)}" + (f", {left - 1} more to go" if left > 1 else "")
        line = self.query_one("#shelf-note", Static)
        line.display = bool(note)
        line.update(Content.styled(one_line(note, 300), "$muted"))
        self.say()

    last = 0
    chosen_key = ""

    @property
    def sort(self) -> str:
        return self.app.options["library_sort"]  # type: ignore[attr-defined]

    def by_date(self, folders: list[str], files: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
        """A folder is as new as what is in it. What all workspaces share stays at the top, and an empty one comes last."""
        way = -1 if self.sort == "newest" else 1

        def place(folder: str) -> tuple[int, float]:
            if folder == SHARED:
                return 0, 0
            dates = [i["updated_at"] for i in self.all["items"] if below(i["path"], folder)]
            return (1, way * max(dates)) if dates else (2, 0)

        return sorted(folders, key=place), sorted(files, key=lambda i: way * i["updated_at"])

    def sort_by(self, sort: str) -> None:
        self.app.options.keep("library_sort", sort)  # type: ignore[attr-defined]
        self.fill()

    def row(self, kind: str, what: Any, width: int) -> Content:
        signs, sep = self.app.signs, f" {self.app.signs['sep']} "  # type: ignore[attr-defined]
        if kind == "folder":
            within = [i for i in self.all["items"] if below(i["path"], what)]
            base = any(same(b["path"], what) for b in self.all["knowledge"])
            told = self.weigh(within) if within else []
            count = counted(len(within), "item") if within else "Empty"
            right = sep.join(t for t in ("Knowledge Base" if base else "", count, *(t for t, _ in told)) if t)
            return self.coloured(self.line(f"{signs['folder']} {name_of(what)}/", "$accent", right, width), told)
        i, hit = what, what.get("hit")
        by = (
            "Attached" if i["origin"] == "attached" and i["versions"] == 1 else "Model" if i["by"] == "model" else "You"
        )
        chats = len(self.used["uses"].get(i["id"], [])) + self.used["hidden"].get(i["id"], 0)
        told = self.weigh([i])
        right = sep.join(
            t
            for t in (
                f"In {counted(chats, 'chat')}" if chats else "",
                "Not finished" if (i.get("made") or {}).get("partial") else "",
                "Always whole" if i.get("always") else "",
                *(t for t, _ in told),
                by,
                ago(i["updated_at"]),
            )
            if t
        )
        sign = signs["done"] if i["id"] in self.marked else signs["picture" if i["kind"] == "image" else "file"]
        first = self.line(
            f"{sign} {i['path'] if hit else name_of(i['path'])}",
            "$accent" if i["id"] in self.marked else "$ink",
            right,
            width,
        )
        first = self.coloured(first, told)
        about = (
            " … ".join(one_line(line["text"], 200) for line in hit["lines"] if line["hit"])
            if hit
            else one_line(i["about"] or i["summary"] or i["start"], 300)
        )
        about = about or i["tags"]
        return (
            first + Content.styled("\n  " + Content(about).truncate(width - 2, ellipsis=True).plain, "$muted")
            if about
            else first
        )

    @staticmethod
    def line(left: str, style: str, right: str, width: int) -> Content:
        if Content(right).cell_length > width // 2:
            right = right.rsplit(" ", 0)[0] if width > 60 else ""
        room = width - Content(right).cell_length - 2
        return Content.assemble(
            (Content(one_line(left)).truncate(max(8, room), ellipsis=True, pad=True).plain, style),
            ("  " + right, "$muted"),
        )

    @property
    def chosen(self) -> tuple[str, Any] | None:
        at = self.query_one(Choices).highlighted if self.query(Choices) else None
        return self.shown[at] if at is not None and at < len(self.shown) else None

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        event.stop()
        self.keep_choice()
        self.say()

    def keep_choice(self) -> None:
        if self.chosen:
            kind, what = self.chosen
            self.last, self.chosen_key = (
                self.query_one(Choices).highlighted or 0,
                what if kind == "folder" else what["id"],
            )

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if event.option_index < len(self.shown):
            self.open_row(event.option_index)

    def open_row(self, at: int) -> None:
        kind, what = self.shown[at]
        self.app.go(
            Folder(self.place, what) if kind == "folder" else Item(self.place, what["id"], name_of(what["path"]))
        )  # type: ignore[attr-defined]

    def say(self) -> None:
        chosen = self.chosen
        kind = chosen[0] if chosen else ""
        mine = {
            "item": [
                ("Enter", "open", "open"),
                ("N", "name it", "name"),
                ("W", "all of it", "whole"),
                ("E", "edit", "edit"),
            ],
            "folder": [("Enter", "open", "open"), ("N", "name it", "name")],
        }.get(kind, [])
        if chosen and kind == "item" and chosen[1]["kind"] == "image":
            mine = mine[:2]
        if self.marked:
            n = len(self.marked)
            return self.query_one(Hint).show(
                [
                    ("Space", "choose", "mark"),
                    ("P", f"attach {n}", "attach"),
                    ("V", f"move {n}", "move"),
                    ("X", f"delete {n}", "drop"),
                    ("C", "choose nothing", "mark-none"),
                ]
            )
        self.query_one(Hint).show(
            [
                *mine,
                ("A", "add files", "add"),
                ("T", "text", "text"),
                ("F", "folder", "folder"),
                ("O", "sort", "sort"),
                *([("Space", "choose", "mark")] if kind == "item" else []),
                ("/", "search", "search"),
            ]
        )
        return None

    # --- searching ---

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        self.search(event.value.strip())

    @work(exclusive=True, group="search")
    async def search(self, words: str) -> None:
        if not words:
            self.found = None
            return self.fill()
        await asyncio.sleep(0.18)
        from urllib.parse import quote

        if answer := await self.ask("GET", f"/search?q={quote(words)}"):
            self.found = answer["found"]
            self.query_one(Choices).highlighted, self.last, self.chosen_key = None, 0, ""  # The best one is first.
            self.fill()
        return None

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.query_one(Choices).focus()

    def close_search(self) -> bool:
        search = self.query_one(Input)
        if not search.display:
            return False
        search.value, search.display, self.found = "", False, None
        self.fill()
        self.query_one(Choices).focus()
        return True

    def mark(self) -> None:
        if self.chosen and self.chosen[0] == "item":
            self.marked ^= {self.chosen[1]["id"]}
            self.fill()

    def marked_commands(self) -> list[Command]:
        """For several files at once."""
        app: Any = self.app
        files = [w for k, w in self.shown if k == "item" and w["id"] in self.marked]
        n = counted(len(files), "file")

        async def attach() -> None:
            chat = app.chat_id
            for i in files:
                if part := await self.ask("POST", f"/{i['id']}/attach"):
                    app.add_file(chat, part)
            none()

        def move(to: str, sure: bool = False) -> None:
            """A name that is taken there gets a number."""
            if (
                (app.workspace or {}).get("has_password")
                and in_shared(to)
                and not sure
                and any(not in_shared(i["path"]) for i in files)
            ):
                return app.sure(
                    f"Move {n} to {SHARED}?",
                    "This workspace has a password. What is there can be seen in your other workspaces without it.",
                    "Move",
                    lambda: move(to, True),
                )
            self.act(
                *(
                    (
                        "PATCH",
                        f"/{i['id']}",
                        {"path": "/".join(p for p in (to, name_of(i["path"])) if p), "clash": "number"},
                    )
                    for i in files
                    if not same(folder_of(i["path"]), to)
                ),
                said=f"Moved to {to or 'Library'}",
            )
            return None

        def none() -> None:
            self.marked = set()
            self.fill()

        def all_here() -> None:
            self.marked = {w["id"] for k, w in self.shown if k == "item"}
            self.fill()

        return [
            Command("mark", n, "Choose or not", self.mark, keys="Space"),
            Command("mark-all", n, "Choose all here", all_here),
            Command("mark-none", n, "Choose nothing", none, keys="C"),
            Command("attach", n, f"Attach {n}", lambda: app.run_worker(attach()), keys="P"),
            Command(
                "move",
                n,
                f"Move {n} to…",
                keys="V",
                list=lambda: [
                    Command(f"to {f}", "", f or "Library, in no folder", lambda f=f: move(f))
                    for f in ["", *self.all["folders"]]
                ],
            ),
            Command("drop", n, f"Delete {n}…", lambda: self.drop_items(files), keys="X"),
        ]

    def key(self, key: str) -> bool:
        if key == "space":
            self.mark()
            return True
        if key == "slash":
            search = self.query_one(Input)
            search.display = True
            search.focus()
            return True
        if key in ("alt+up", "alt+down") and self.chosen and self.found is None:
            self.shift(-1 if key == "alt+up" else 1)
            return True
        return False

    def shift(self, by: int) -> None:
        """Up or down among those of its kind, as folders stay above files."""
        if self.sort != "own":
            return self.app.tell("The files stand by date. O goes back to your own order.")  # type: ignore[attr-defined]
        kind, what = self.chosen  # type: ignore[misc]
        names = [name_of(w if k == "folder" else w["path"]) for k, w in self.shown]
        at = names.index(name_of(what if kind == "folder" else what["path"]))
        if 0 <= at + by < len(names) and self.shown[at + by][0] == kind:
            names[at], names[at + by] = names[at + by], names[at]
            self.act(("PUT", "/order", {"folder": self.folder, "items": names}))
        return None

    # --- what can be done ---

    def commands(self) -> list[Command]:
        app: Any = self.app
        chosen, here = self.chosen, self.folder

        def new_text(name: str | None) -> None:
            async def go(name: str) -> None:
                if made := await self.ask(
                    "POST",
                    "",
                    {"name": name if re.search(r"\.\w+$", name) else f"{name}.md", "folder": here, "text": ""},
                ):
                    app.pages_changed()
                    app.go(Item(self.place, made["id"], name_of(made["path"])))
                    await self.edit(made["id"])

            if name and name.strip():
                app.run_worker(go(name.strip()))

        def new_folder(name: str | None) -> None:
            if name and name.strip():
                self.act(("POST", "/folders", {"path": "/".join(p for p in (here, name.strip()) if p)}))

        def add(said: str | None) -> None:
            async def go(paths: list[Path]) -> None:
                done = 0
                for path in paths:
                    try:
                        body = await asyncio.to_thread(local.body_of, path)
                    except local.Unusable as error:
                        app.tell(error, bad=True)
                        continue
                    done += await self.ask("POST", "", {**body, "folder": here}) is not None
                if done:
                    app.tell(f"{counted(done, 'file')} added")
                app.pages_changed()

            if said and said.strip():
                app.run_worker(go(local.dropped(said) or [local.full(said.strip().strip("\"'"))]))

        own = (
            self.marked_commands()
            if self.marked
            else []
            if not chosen
            else self.folder_commands(chosen[1])
            if chosen[0] == "folder"
            else self.item_commands(chosen[1])
        )
        used = {c.keys for c in own}
        if own and not self.marked:
            if chosen and chosen[0] == "item":
                own.append(Command("mark", "", "Choose, to do something with several", self.mark, keys="Space"))
            for c in own:
                c.group = name_of(chosen[1] if chosen[0] == "folder" else chosen[1]["path"])  # type: ignore[index]
        place = self.title
        out = [
            Command(
                "add",
                place,
                "Add files…",
                lambda: app.push_screen(Line("Files to add", placeholder="A path, or drop files here"), add),
                keys="A",
            ),
            Command(
                "text",
                place,
                "New text…",
                lambda: app.push_screen(Line("New text", placeholder="Name, such as notes.md"), new_text),
                keys="T",
            ),
            Command(
                "folder",
                place,
                "New folder…",
                lambda: app.push_screen(Line("New folder", placeholder="Name of the folder"), new_folder),
                keys="F",
            ),
            Command(
                "sort",
                place,
                "Sort…",
                keys="O",
                list=lambda: [
                    Command(f"sort-{id}", "", name, lambda id=id: self.sort_by(id), on=self.sort == id)
                    for id, name in SORTS.items()
                ],
            ),
            *(
                [
                    Command(
                        "by-name",
                        place,
                        "Put my order in that of the names",
                        lambda: self.act(("PUT", "/order", {"folder": here, "items": []})),
                        hint="Alt+↑ and Alt+↓ move one",
                    )
                ]
                if self.sort == "own"
                else []
            ),
            Command("unused", place, "Clean up unused files…", lambda: app.go(Cleaning(self.place)), keys="U"),
            Command("disk", place, "Clean up removed files…", lambda: app.go(Cleaning(self.place, disk=True))),
        ]
        if "A" in used:  # Adding is what people look for here. Attaching one has its place in the menu.
            next(c for c in own if c.keys == "A").keys = "P"
        if here:
            out += [
                Command(f"here-{c.id}", place, c.title, c.run, hint=c.hint, on=c.on, switch=c.switch)
                for c in self.folder_commands(here, True)
                if c.id.startswith("base")
            ]
        return [*own, *out]


class Item(Shelf):
    """A text or a picture of the Library, with its older versions."""

    def __init__(self, place: str, id: str, title: str):
        super().__init__(title, place)
        self.id_, self.version = id, ""
        self.item: dict[str, Any] | None = None
        self.said: Any = None

    def compose(self) -> ComposeResult:
        yield Static(classes="page-line", id="item-facts")
        with VerticalScroll(classes="page-body"):
            yield Gallery([])
            yield Prose("")
            yield Static(id="item-text")
        yield Hint()

    def target(self) -> Widget:
        return self.query_one(VerticalScroll)

    def moved_away(self) -> None:
        self.app.leave(self)  # type: ignore[attr-defined]

    @work(exclusive=True)
    async def load(self, quiet: bool = False) -> None:
        app: Any = self.app
        try:
            item = await app.client.call(
                "GET",
                f"/library/{self.id_}?workspace={self.place}" + (f"&version={self.version}" if self.version else ""),
            )
            if not quiet or not self.known:
                await self.look_up()
        except Failed as error:
            if error.code == 404:
                app.tell(error, bad=True)
                return self.moved_away()
            return None if quiet else app.tell(error, bad=True)
        self.known = True
        if (item, self.version) == self.said:
            return None
        self.said, self.item = (item, self.version), item
        if self.title != name_of(item["path"]):
            self.title = name_of(item["path"])
            app.say_path()
        text, ending = (
            item["text"],
            name_of(item["path"]).rpartition(".")[2].lower() if "." in name_of(item["path"]) else "",
        )
        picture, prose, plain = self.query_one(Gallery), self.query_one(Prose), self.query_one("#item-text", Static)
        old = bool(self.version) and self.version != item["version"]
        shown = [Shown(item["url"], self.title)] if item["url"] else []
        await picture.show(shown)
        picture.display, prose.display = bool(shown), ending == "md" and bool(text)
        if prose.display:
            await prose.show(text)
        body = self.made(item["made"]) if item.get("made") else Content("")
        if text is not None and ending != "md":
            most = 200_000
            body = Content(clean(text[:most])) + Content.styled(
                "\n… There is more. S saves all of it as a file." if len(text) > most else "", "$muted"
            )
        if text == "":
            body = Content.styled("It is empty. E writes in it.", "$muted")
        plain.update(body)
        sep = f" {app.signs['sep']} "
        at = next((n for n, v in enumerate(item["history"]) if v["id"] == (self.version or item["version"])), 0)
        version = (
            item["history"][at]
            if item["history"]
            else {"size": item["size"], "by": item["by"], "created_at": item["updated_at"]}
        )
        facts = [
            folder_of(item["path"]) and f"In {folder_of(item['path'])}",
            self.size_of({**item, "size": version["size"]}),
            f"Version {len(item['history']) - at} of {len(item['history'])}, U uses it again"
            if old
            else counted(len(item["history"]), "version")
            if len(item["history"]) > 1
            else "",
            f"{'by the model' if version['by'] == 'model' else 'by you'} {ago(version['created_at'])}",
            "Always whole" if item.get("always") else "",
        ]
        lines = [Content.styled(sep.join(f for f in facts if f), "$muted")]
        lines += [
            Content.styled(one_line(t, 400), s)
            for t, s in ((item["about"], "$ink"), (item["summary"], "$muted"), (item["tags"], "$muted italic"))
            if t
        ]
        chats, hidden = [title for _, title in self.chats_of(item["id"])], self.used["hidden"].get(item["id"], 0)
        where = (
            [one_line(t, 60) for t in chats[:5]]
            + ([counted(len(chats) - 5, "other chat")] if len(chats) > 5 else [])
            + ([f"{counted(hidden, 'chat')} that you cannot open now"] if hidden else [])
        )
        lines.append(Content.styled(f"Used in {', '.join(where)}" if where else "No chat uses it.", "$muted"))
        self.query_one("#item-facts", Static).update(Content("\n").join(lines))
        self.query_one(Hint).show(
            [
                ("Enter", "large", "large") if shown else ("E", "edit", "edit"),
                ("N", "name it", "name"),
                *([] if shown else [("W", "all of it", "whole")]),
                ("A", "attach", "attach"),
                ("S", "save", "save"),
                *([("U", "use this version", "use")] if old else []),
                *([("H", "versions", "versions")] if len(item["history"]) > 1 else []),
            ]
        )
        return None

    @staticmethod
    def made(how: dict[str, Any]) -> Content:
        """The prompt, the seed and the rest."""
        facts = {
            **(how.get("data") or {}),
            **({"Time taken": f"{how['seconds']} seconds"} if how.get("seconds") else {}),
            **(
                {"Edited from": ", ".join(f"#{p['tag']}" for p in how["from"] if p.get("tag"))}
                if how.get("from")
                else {}
            ),
        }
        lines = [Content.styled("How it was made", "bold")]
        if how.get("prompt"):
            lines += [Content(clean(str(how["prompt"]))), Content("")]
        lines += [
            Content.assemble((f"{one_line(str(k), 40)}  ", "$muted"), one_line(str(v), 400)) for k, v in facts.items()
        ]
        return Content("\n").join(lines)

    def commands(self) -> list[Command]:
        app: Any = self.app
        if not (i := self.item):
            return []

        def show(version: str) -> None:
            self.version = "" if version == i["version"] else version
            self.load()

        def use() -> None:
            old, self.version = self.version, ""
            self.act(("PATCH", f"/{i['id']}", {"version": old}), said="This version counts again. The others are kept")

        history = i["history"]
        versions = [
            Command(
                v["id"],
                "",
                f"Version {len(history) - n}" if n else "Newest version",
                lambda v=v: show(v["id"]),
                hint=f"{self.size_of({**i, 'size': v['size']})}  {'by the model' if v['by'] == 'model' else 'by you'}  {ago(v['created_at'])}",
                on=v["id"] == (self.version or i["version"]) or None,
            )
            for n, v in enumerate(history)
        ]
        return [
            *(
                [
                    Command(
                        "large", "", "Large", lambda: app.show_pictures(self.query_one(Gallery).shown[0]), keys="Enter"
                    )
                ]
                if i["url"]
                else []
            ),
            *([Command("use", "", "Use this version again", use, keys="U")] if self.version else []),
            *self.item_commands(i, opened=True),
            *(
                [Command("versions", "", "Older versions…", keys="H", list=lambda: versions)]
                if len(history) > 1
                else []
            ),
        ]


class Cleaning(Shelf):
    """Files with a tick each, which go for good: those that no chat uses, or what the disk and the Library do not agree about. As Files.tsx."""

    EVERY = 3600.0  # It looks through all chats, and nobody wants the list to move while ticking.

    def __init__(self, place: str, disk: bool = False):
        super().__init__("Removed files" if disk else "Unused files", place)
        self.disk = disk
        self.files: list[dict[str, Any]] = []
        self.ticked: set[str] = set()
        self.others = False  # There may be files that only an administrator is told about.

    def compose(self) -> ComposeResult:
        yield Static(classes="page-line", id="cleaning-note")
        yield Choices(classes="page-body")
        yield Hint()

    def target(self) -> Widget:
        return self.query_one(Choices)

    @work(exclusive=True)
    async def load(self, quiet: bool = False) -> None:
        app: Any = self.app
        if not self.known:
            self.query_one("#cleaning-note", Static).update(Content.styled("Looking through your chats…", "$muted"))
        if (found := await self.ask("GET", "/disk" if self.disk else "/unused")) is None:
            return
        came, own = "Left from chats", "In no chat, but yours"
        nowhere, lost = "On the disk, but known nowhere", "In the Library, but not on the disk"
        if self.disk:
            files = [
                {
                    "id": f["name"],
                    "name": f"{'Picture' if f['kind'] == 'image' else 'Text'} {f['name'][:8]}",
                    "kind": f["kind"],
                    "size": f["size"],
                    "at": f["changed"],
                    "heap": nowhere,
                    "tick": True,
                }
                for f in found["strays"]
            ]
            files += [
                {
                    "id": i["id"],
                    "name": i["path"],
                    "kind": i["kind"],
                    "size": 0,
                    "at": i["updated_at"],
                    "heap": lost,
                    "tick": True,
                }
                for i in found["missing"]
            ]
            self.others = not found["all"]
        else:
            files = [
                {
                    "id": i["id"],
                    "name": i["path"],
                    "kind": i["kind"],
                    "size": i["size"],
                    "at": i["updated_at"],
                    "why": i["keep"],
                    "heap": own if i["keep"] else came,
                    "tick": not i["keep"] and i["kind"] == "image",
                }
                for i in found["items"]
            ]
            files.sort(key=lambda f: f["heap"] == own)
        before = {f["id"] for f in self.files}
        self.ticked = {f["id"] for f in files if (f["id"] in self.ticked if f["id"] in before else f["tick"])}
        self.files, self.known = files, True
        self.fill()
        if app.page is self and not self.app.main.focused:
            self.target().focus()

    def fill(self) -> None:
        rows, width, sep = self.query_one(Choices), max(20, self.size.width - 6), f" {self.app.signs['sep']} "  # type: ignore[attr-defined]
        at, options, heap = rows.highlighted, [], ""
        for f in self.files:
            if f["heap"] != heap:
                heap = f["heap"]
                options.append(Option(Content.styled(heap, "$muted bold"), disabled=True))
            mark = self.app.signs["done"] if f["id"] in self.ticked else " "  # type: ignore[attr-defined]
            options.append(
                Option(
                    Folder.line(
                        f"[{mark}] {f['name']}",
                        "$ink",
                        sep.join(t for t in (f.get("why"), weight(f["size"]) if f["size"] else "", ago(f["at"])) if t),
                        width,
                    ),
                    id=f["id"],
                )
            )
        rows.clear_options()
        rows.add_options(options)
        if options:
            rows.highlighted = min(at or 1, len(options) - 1)
        note = (
            {
                False: "What is ticked goes for good. Pictures that came from a chat are ticked, and nothing that you added, moved or changed.",
                True: "Files that nothing knows any more, and entries whose file is gone.",
            }[self.disk]
            if self.files
            else "Nothing is left over."
        )
        if self.others:
            note += " Files on the disk that nothing knows are shown to an administrator."
        self.query_one("#cleaning-note", Static).update(Content.styled(note, "$muted"))
        self.query_one(Hint).show(
            [("Space", "tick", "tick"), ("A", "all or none", "all"), ("X", self.sum_of(), "drop")] if self.files else []
        )

    def on_resize(self) -> None:
        if self.known:
            self.fill()

    def sum_of(self) -> str:
        size = sum(f["size"] for f in self.files if f["id"] in self.ticked)
        return (
            f"delete {counted(len(self.ticked), 'file')}" + (f", {weight(size)}" if size else "")
            if self.ticked
            else "delete"
        )

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.tick(event.option_id)

    def tick(self, id: str | None) -> None:
        if id:
            self.ticked ^= {id}
            self.fill()

    def key(self, key: str) -> bool:
        if key == "space":
            rows = self.query_one(Choices)
            if rows.highlighted is not None:
                self.tick(rows.get_option_at_index(rows.highlighted).id)
        return key == "space"

    def commands(self) -> list[Command]:
        app: Any = self.app
        if not self.files:
            return []
        rows, ids = self.query_one(Choices), [f["id"] for f in self.files if f["id"] in self.ticked]
        chosen = rows.get_option_at_index(rows.highlighted).id if rows.highlighted is not None else None

        def all_or_none() -> None:
            self.ticked = set() if len(self.ticked) == len(self.files) else {f["id"] for f in self.files}
            self.fill()

        def drop() -> None:
            stray = {f["id"] for f in self.files if f["heap"].startswith("On the disk")}
            call = (
                (
                    "POST",
                    "/disk",
                    {"files": [i for i in ids if i in stray], "items": [i for i in ids if i not in stray]},
                )
                if self.disk
                else ("POST", "/remove", {"ids": ids, "unused": True})
            )
            app.sure(
                f"Delete {counted(len(ids), 'file')} for good?",
                "This cannot be undone.",
                "Delete for good",
                lambda: self.act(call, said="They are gone"),
            )

        look = (
            [Command("open", "", "Open", lambda: app.go(Item(self.place, chosen, "")), keys="O")]
            if chosen and not self.disk
            else []
        )
        return [
            Command("tick", "", "Untick" if chosen in self.ticked else "Tick", lambda: self.tick(chosen), keys="Space"),
            *look,
            Command("all", "", "All or none", all_or_none, keys="A"),
            Command(
                "drop", "", f"{self.sum_of().capitalize()}…", drop, keys="X", off="" if ids else "Nothing is ticked"
            ),
        ]


# --- where one is ---


class Paging(Acting):
    """The part of Terminal that has the pages and the path to them."""

    def _begin_pages(self: Any) -> None:
        self.pages: list[Page] = []
        self.links = ""
        self.wanted_message: tuple[str, str] | None = None  # The chat and the message to go to, once they are there.

    @property
    def page(self: Any) -> Page | None:
        return self.pages[-1] if self.pages else None

    def go(self: Any, page: Page) -> None:
        """One step further."""
        if self.page:
            self.page.display = False
        self.pages.append(page)
        self.main.query_one("#pages").display = True
        self.main.query_one("#talk").display = False
        self.leave_message()

        async def there() -> None:
            await self.main.query_one("#pages").mount(page)
            if page is self.page:
                page.target().focus()

        self.run_worker(there())
        self.say_path()

    def back_to(self: Any, step: int) -> None:
        """0 is the chat."""
        gone, self.pages = self.pages[step:], self.pages[:step]
        for page in gone:
            if page.is_attached:
                page.remove()
        if self.page:
            self.page.display = True
            self.page.load(quiet=True)
            self.page.target().focus()
        elif gone:
            self.main.query_one("#pages").display = False
            self.main.query_one("#talk").display = True
            self.main.query_one(Box).focus()
        self.say_path()

    def leave(self: Any, page: Page) -> None:
        if page in self.pages:
            self.back_to(self.pages.index(page))

    def pages_changed(self: Any) -> None:
        self.library_of = ("", 0.0)  # Names can be others now.
        self.names_for_box()
        if self.page:
            self.page.load(quiet=True)

    def then_pages(self: Any, call: Awaitable[Any]) -> None:
        async def go() -> None:
            await call
            self.pages_changed()

        self.run_worker(go())

    def open_library(self: Any) -> None:
        self.go_only(Folder(self.workspace_id))

    def open_made(self: Any) -> None:
        self.go_only(Made(self.workspace_id, self.chat_id))

    def go_only(self: Any, page: Page) -> None:
        if not self.workspace_id:
            return self.tell("There is no open workspace.")

        def same(p):
            return (type(p), getattr(p, "chat", None), getattr(p, "kind", None))

        if self.pages and same(self.pages[0]) == same(page):
            return self.back_to(1 if len(self.pages) > 1 else 0)  # The same key goes back.
        self.back_to(0)
        self.go(page)
        return None

    def say_path(self: Any) -> None:
        """The first line. Every name leads there, and on the right are the pages one can go to."""
        if not (line := next(iter(self.main.query("#title")), None)):
            return
        chat, o = self.chat.info, self.options
        width = line.content_size.width or self.size.width
        made = any(e.get("images") or e["status"] == "running" for m in self.chat.path for e in m.get("extras") or [])
        # A list that is hidden has a button for the mouse here.
        side, beside = self.shown_list(), self.shown_list(True)
        sign = self.signs["list"]
        links = (
            []
            if beside
            else [("Library", "library"), *([("Images", "made")] if made or isinstance(self.page, Made) else [])]
            if o["page_links"] and self.workspace_id and width >= 60
            else []
        )
        right = sum(len(n) + 3 for n, _ in links) + (0 if beside or not self.live else len(sign) + 3)
        width -= 0 if side or not self.live else len(sign) + 2
        arrow = " > " if o["symbols"] == "ascii" else " › "
        names = [chat["title"] if chat else "New chat" if self.pages else "", *(p.title for p in self.pages)]
        names = path_line(names, max(10, width - right), arrow) if any(names) else names
        out = Content("")
        for n, name in enumerate(names):
            last = n == len(names) - 1
            out += (
                Content.styled(name, "$ink" if last and self.pages else "$muted")
                if last
                else Content.styled(name, Style.from_meta({"@click": f"app.back_to({n})"}))
                + Content.styled(arrow, "$muted")
            )
        if right:
            out += Content(" " * max(1, width - out.cell_length - right + 3))
        ends = [(name, f"app.open_page('{what}')") for name, what in links] + (
            [] if beside or not self.live else [(sign, "app.toggle_list(True)")]
        )
        for n, (name, what) in enumerate(ends):
            out += Content("   " if n else "") + Content.styled(name, Style.from_meta({"@click": what}))
        if not side and self.live:
            out = Content.styled(sign, Style.from_meta({"@click": "app.toggle_list(False)"})) + Content("  ") + out
        if out != getattr(self, "_path", None):
            self._path = out
            line.update(out)

    def action_back_to(self: Any, step: int) -> None:
        self.back_to(step)

    def action_open_page(self: Any, what: str) -> None:
        (self.open_library if what == "library" else self.open_made)()

    # --- keys ---

    def _page_key(self: Any, key: str) -> bool:
        """True when it was for the page. The box keeps all of its own."""
        page, box, focused = self.page, self.main.query_one(Box), self.main.focused
        if key == "escape":
            if isinstance(page, Folder) and focused is not box and page.close_search():
                return True
            if focused is box and box.close_items():
                return True
            self.back_to(len(self.pages) - 1)
            return True
        if key == "tab" and (focused is not box or not box.items):
            (page.target() if focused is box else box).focus()
            return True
        if focused is None or page not in focused.ancestors_with_self:
            return False
        if isinstance(focused, Input):
            if key == "down":
                page.query_one(Choices).focus()
                return True
            return False
        if key == "backspace":
            self.back_to(len(self.pages) - 1)
        elif key in ("m", "full_stop", "shift+f10"):
            self.page_menu()
        elif page.key(key):
            pass
        elif c := next(
            (c for c in page.commands() if c.keys and c.keys.lower() == {"delete": "x"}.get(key, key)), None
        ):
            self.start(c)
        else:
            return len(key) == 1
        return True

    def page_menu(self: Any, at: Offset | None = None) -> None:
        if self.page and (found := self.page.commands()):
            self.push_screen(Menu(found, at, found[0].group), lambda c: self.start(c) if c else None)

    def action_page_do(self: Any, id: str) -> None:
        """A click on what stands below the page."""
        if id == "back":
            self.back_to(len(self.pages) - 1)
        elif id == "menu":
            self.page_menu()
        elif id == "search":
            self.page.key("slash")
        elif id == "step":
            self.page.key("right")
        elif c := next((c for c in self.page.commands() if c.id == id), None):
            self.start(c)

    def open_menu(self: Any) -> None:
        """The same as the right button, for what is chosen."""
        if self.aside_list is not None:
            self.chat_menu()
        elif self.page:
            self.page_menu()
        elif self.inside:
            self.visual_menu(self.inside, self.inside.chosen)
        elif self.chat.path:
            m = next((m for m in self.chat.path if m["id"] == self.chosen), self.chat.path[-1])
            self.choose(m["id"])
            self.push_screen(Menu(self.message_commands(m)), lambda c: self.start(c) if c else None)

    @on(Choices.Menu)
    def _row_menu(self: Any, event: Choices.Menu) -> None:
        event.stop()
        self.chat_menu(event.at) if event.rows.id in ("list", "right-list") else self.page_menu(event.at)

    @on(Choices.Tick)
    def _row_tick(self: Any, event: Choices.Tick) -> None:
        event.stop()
        if self.page and event.rows.id not in ("list", "right-list"):
            self.page.key("space")

    def go_to_chat(self: Any, id: str) -> None:
        self.back_to(0)
        self.open(id)

    def chat_menu(self: Any, at: Offset | None = None) -> None:
        """For a row of the list of chats, whichever chat is open."""
        id = self.chosen_in_list()
        if not (c := next((c for c in self.chats if c["id"] == id), None)):
            return

        async def rename(title: str) -> None:
            await self.ask("PATCH", f"/chats/{id}", {"title": title}, "Renamed")

        def named(said: str | None) -> None:
            if said and said.strip():
                self.run_worker(rename(said.strip()))

        self.push_screen(
            Menu(
                [
                    Command("open", "", "Open", lambda: self.pick_row(id), keys="O"),
                    Command(
                        "rename",
                        "",
                        "Rename…",
                        lambda: self.push_screen(Line("Rename this chat", c["title"]), named),
                        keys="R",
                    ),
                    Command(
                        "pin",
                        "",
                        "Unpin" if c["pinned"] else "Pin",
                        lambda: self.do("PATCH", f"/chats/{id}", {"pinned": not c["pinned"]}),
                        keys="P",
                    ),
                    Command("move", "", "Move to…", lambda: self.move_chat(c), keys="V"),
                    Command(
                        "share",
                        "",
                        "Share…",
                        lambda: self.share_chat(c),
                        keys="S",
                        off="" if (c.get("level") or "own") == "own" else "Only its owner can share it.",
                    ),
                    *self.more_of_chat(c),
                    *(self.step_commands("chat", group="") if id == self.chat_id else []),
                    Command(
                        "browser",
                        "",
                        "Open in the browser",
                        lambda: self.open_url(f"{self.client.address}/#/chat/{id}"),
                        keys="B",
                    ),
                    Command("delete", "", "Delete…", lambda: self.delete(c), keys="X"),
                ],
                at,
                c["title"],
            ),
            self.from_menu,
        )

    # --- what the pages need ---

    def sure(self: Any, title: str, text: str, action: str, run: Callable[[], Any]) -> None:
        self.push_screen(
            Choose(title, text, [("no", "Leave it"), ("yes", action)]), lambda a: run() if a == "yes" else None
        )

    def put_in(self: Any, text: str) -> None:
        """Names something in the message that is being written."""
        box = self.main.query_one(Box)
        before = box.document.get_line(box.cursor_location[0])[: box.cursor_location[1]]
        box.insert(f"{' ' if before and not before[-1].isspace() else ''}{text} ")
        self.tell(f"{text} is in your message")
        if self.inside:  # It goes on there.
            self.leave_inside()

    def name_of_item(self: Any, id: str, path: str) -> str:
        """What stands for it in a message. The last part of its path, unless two have the same."""
        return next((str(i["name"]) for i in self.library if (i["id"] == id if id else same(i["path"], path))), path)

    def go_to(self: Any, chat: str, message: str) -> None:
        self.back_to(0)
        self.wanted_message = (chat, message)
        if chat != self.chat_id:
            return self.open(chat)
        self.reach()
        return None

    def reach(self: Any) -> None:
        """Goes to the wanted message as soon as its chat is there."""
        if not self.wanted_message or self.wanted_message[0] != self.chat_id or not self.chat.info:
            return None
        id, self.wanted_message = self.wanted_message[1], None
        if id not in [m["id"] for m in self.chat.path]:
            return self.tell("This reply is in another version of the chat.")
        self.chosen = id
        self.run_worker(self._move(0), exclusive=True, group="moving")
        self.say()
        return None

    @on(Picture.Opened)
    def _picture(self: Any, event: Picture.Opened) -> None:
        event.stop()
        if self.page and hasattr(self.page, "pick"):
            self.page.pick(event.shown)
        self.show_pictures(event.shown)

    @on(Picture.Menu)
    def _picture_menu(self: Any, event: Picture.Menu) -> None:
        event.stop()
        shown = event.shown
        if self.page and hasattr(self.page, "pick"):
            self.page.pick(shown)
            return self.page_menu(event.at)
        if self.page or not shown.message:
            return self.page_menu(event.at)
        self.push_screen(
            Menu(
                [
                    Command("open", "", "Large", lambda: self.show_pictures(shown), keys="L"),
                    *(
                        [Command("name", "", "Name it in your message", lambda: self.put_in(f"#{shown.tag}"), keys="N")]
                        if shown.tag
                        else []
                    ),
                    *(
                        [
                            Command(
                                "attach",
                                "",
                                "Attach",
                                lambda: self.attach_made(
                                    {
                                        "message": shown.message,
                                        "extra": shown.extra,
                                        "tag": shown.tag,
                                        "label": shown.name,
                                    }
                                ),
                                keys="A",
                            )
                        ]
                        if shown.extra and shown.tag
                        else []
                    ),
                    *(
                        [
                            Command(
                                "stop",
                                "",
                                "Stop it",
                                lambda: self.action_stop_making(shown.message, shown.extra),
                                keys="S",
                            )
                        ]
                        if shown.live
                        else [Command("save", "", "Save…", lambda: self.save_picture(shown), keys="S")]
                    ),
                    *(
                        [
                            Command(
                                "play",
                                "",
                                "Let it stand still" if self.pictures.films.plays(shown.url) else "Play it",
                                lambda: self.play_picture(shown),
                                keys="P",
                            )
                        ]
                        if self.pictures.films.moving.get(shown.url)
                        else []
                    ),
                    Command("browser", "", "Open in the browser", lambda: self.with_picture("o", shown), keys="O"),
                    Command("message", "", "Menu of the message", self.open_menu, keys="M"),
                ],
                event.at,
                shown.caption,
            ),
            lambda c: self.start(c) if c else None,
        )
        return None
