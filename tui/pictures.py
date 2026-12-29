"""Pictures in the chat. Real ones where the terminal can draw them (Sixel, kitty), coloured blocks elsewhere, also wherever something covers a part of one."""

from __future__ import annotations

import asyncio
import base64
import io
import math
import os
import random
import re
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError
from rich.segment import ControlType, Segment
from rich.style import Style
from textual import events, work
from textual.app import ComposeResult
from textual.content import Content
from textual.dom import NoScreen
from textual.errors import NoWidget
from textual.geometry import Offset, Region, Size, Spacing
from textual.layout import Layout, WidgetPlacement
from textual.message import Message as Event
from textual.strip import Strip
from textual.widget import Widget

from . import sixel
from .chat import Message, one_line
from .client import Failed
from .moving import Films, Shot, moves

OURS = re.compile(r"/api/media/[0-9a-f]{32}\.[a-z]+")  # Nothing else is ever loaded, whatever a message says.
DOTS = 60_000_000  # Of a file that is opened. Small files can hold huge pictures.
KINDS = ("PNG", "JPEG", "WEBP", "GIF", "BMP", "AVIF")
LIVE = "live:"  # The address of a preview, which came with the progress and is never asked for.
LIVE_MOST = 8_000_000  # Letters.
KEEP_BYTES, KEEP_DRAWN = 96 * 1024 * 1024, 96
_CONTROL = [(ControlType.CURSOR_FORWARD, 0)]
_HOLD, _BACK = "\x1b7", "\x1b8"
# The marks with which kitty counts lines and columns, in the order of its protocol.
_MARKS = [
    chr(n)
    for part in """305 30d-30e 310 312 33d-33f 346 34a-34c 350-352 357 35b 363-36f 483-487 592-595 597-599 59c-5a1 5a8-5a9 5ab-5ac 5af 5c4 610-617 657-65b 65d-65e 6d6-6dc 6df-6e2 6e4 6e7-6e8 6eb-6ec 730 732-733 735-736 73a 73d 73f-741 743 745 747 749-74a 7eb-7f1 7f3 816-819 81b-823 825-827 829-82d 951 953-954 f82-f83 f86-f87 135d-135f 17dd 193a 1a17 1a75-1a7c 1b6b 1b6d-1b73 1cd0-1cd2 1cda-1cdb 1ce0 1dc0-1dc1 1dc3-1dc9 1dcb-1dcc 1dd1-1de6 1dfe 20d0-20d1 20d4-20d7 20db-20dc 20e1 20e7 20e9 20f0 2cef-2cf1 2de0-2dff a66f a67c-a67d a6f0-a6f1 a8e0-a8f1 aab0 aab2-aab3 aab7-aab8 aabe-aabf aac1 fe20-fe26 10a0f 10a38 1d185-1d189 1d1aa-1d1ad 1d242-1d244""".split()
    for a, _, b in [part.partition("-")]
    for n in range(int(a, 16), int(b or a, 16) + 1)
]


@dataclass(frozen=True)
class Look:
    """Which part of a picture is shown, and how."""

    cols: int
    rows: int
    grow: float = 1.0  # How many times larger than it is it may get.
    zoom: float = 1.0
    x: float = 0.5  # The middle of what is shown.
    y: float = 0.5


@dataclass
class Drawn:
    plain: list[Strip]
    fine: list[Strip]


class Piece(Strip):
    """One line of a real picture. It can only be shown whole, so any part of it is taken from the coloured blocks."""

    __slots__ = ("plain", "cut")

    def __init__(self, segments: Iterable[Segment], width: int, plain: Strip, cut: Callable[[], None] | None = None):
        super().__init__(segments, width)
        self.plain, self.cut = plain, cut

    def crop(self, start: int, end: int | None = None) -> Strip:
        if start <= 0 and (end is None or end >= self.cell_length):
            return self
        if self.cut:
            self.cut()
        return self.plain.crop(start, end)

    def divide(self, cuts: Iterable[int]) -> Sequence[Strip]:
        cuts = list(cuts)
        return [self] if [c for c in cuts if c <= self.cell_length] == [self.cell_length] else self.plain.divide(cuts)

    def crop_extend(self, start: int, end: int, style: Style | None) -> Strip:
        return self if start <= 0 and end == self.cell_length else self.plain.crop_extend(start, end, style)

    def adjust_cell_length(self, cell_length: int, style: Style | None = None) -> Strip:
        return self if cell_length == self.cell_length else self.plain.adjust_cell_length(cell_length, style)

    def apply_style(self, style: Style) -> Strip:
        return self.plain.apply_style(style)

    def over(self) -> Piece:
        """The same for a place where a picture stands already. Wiping that first would be seen as a flicker."""
        return Piece([s for s in self._segments if s.control or s.text.strip()], self.cell_length, self.plain, self.cut)


def shape(
    size: tuple[int, int], cell: tuple[int, int], cols: int, rows: int, grow: float = 1.0, wider: float = 1.0
) -> tuple[int, int]:
    """The letters and lines a picture takes when it has at most so many."""
    w, h = max(1.0, size[0] * wider), max(1, size[1])
    scale = min(cols * cell[0] / w, rows * cell[1] / h, grow)
    return max(1, min(cols, math.ceil(w * scale / cell[0] - 0.05))), max(
        1, min(rows, math.ceil(h * scale / cell[1] - 0.05))
    )


def opened(data: bytes) -> Image.Image:
    try:
        picture = Image.open(io.BytesIO(data), formats=KINDS)
        if picture.width * picture.height > DOTS:
            raise Failed("It is too large to show here.")
        picture = ImageOps.exif_transpose(picture)
        return picture.convert("RGBA" if "A" in picture.getbands() or "transparency" in picture.info else "RGB")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise Failed("It cannot be shown here.") from None


def framed(picture: Image.Image, look: Look, cell: tuple[int, int], ground: str, wider: float = 1.0) -> Image.Image:
    """What is seen, in the middle of all the room there is. `wider` makes up for a terminal that squeezes it."""
    room = (look.cols * cell[0], look.rows * cell[1])
    scale = min(room[0] / picture.width / wider, room[1] / picture.height, look.grow) * look.zoom
    wide, high = min(picture.width, room[0] / scale / wider), min(picture.height, room[1] / scale)
    left = min(max(0.0, look.x * picture.width - wide / 2), picture.width - wide)
    top = min(max(0.0, look.y * picture.height - high / 2), picture.height - high)
    size = max(1, min(room[0], round(wide * scale * wider))), max(1, min(room[1], round(high * scale)))
    small = picture.resize(
        size,
        Image.Resampling.LANCZOS if scale < 1 else Image.Resampling.BICUBIC,
        (left, top, left + wide, top + high),
        reducing_gap=3.0,
    )
    out = Image.new("RGB", room, ground)
    out.paste(small, ((room[0] - size[0]) // 2, (room[1] - size[1]) // 2), small if small.mode == "RGBA" else None)
    return out


def blocks(seen: Image.Image, cols: int, rows: int) -> list[Strip]:
    """Two dots for each letter, one above the other."""
    dots, out, known = seen.resize((cols, rows * 2), Image.Resampling.BOX).tobytes(), [], {}
    for y in range(rows):
        line: list[Segment] = []
        above, below, last, run = y * 2 * cols * 3, (y * 2 + 1) * cols * 3, None, 0
        for x in range(cols * 3 + 1)[::3]:
            here = dots[above + x : above + x + 3] + dots[below + x : below + x + 3] if x < cols * 3 else None
            if here == last:
                run += 1
                continue
            if last is not None:
                if last not in known:
                    known[last] = Style(color=f"#{last[:3].hex()}", bgcolor=f"#{last[3:].hex()}")
                line.append(Segment("▀" * run, known[last]))
            last, run = here, 1
        out.append(Strip(line, cols))
    return out


def with_sixel(
    seen: Image.Image, plain: list[Strip], cell: tuple[int, int], ground: str, cut: Callable[[], None] | None = None
) -> list[Strip]:
    """Each line first wipes its place, or letters from before would stay below the picture. The cursor goes back by itself afterwards, as terminals leave it in different places."""
    return [
        sixel_piece(line, below, ground, cut) for line, below in zip(sixel.lines(seen, cell[1]), plain, strict=True)
    ]


def can_be_seen(widget: Widget) -> bool:
    """Whether any of it is inside what is scrolled to. Textual's `is_on_screen` is also true for what is above and below."""
    try:
        return bool(widget.screen.find_widget(widget).visible_region.area)
    except (NoScreen, NoWidget):
        return False


def sixel_piece(line: str, below: Strip, ground: str, cut: Callable[[], None] | None = None) -> Piece:
    wide = below.cell_length
    return Piece(
        [
            Segment(_HOLD, None, _CONTROL),
            Segment(" " * wide, Style(bgcolor=ground)),
            Segment(f"{_BACK}{line}{_BACK}\x1b[{wide}C", None, _CONTROL),
        ],
        wide,
        below,
        cut,
    )  # type: ignore[list-item]


def for_kitty(seen: Image.Image, id: int, cols: int, rows: int) -> str:
    """Sends a picture, to stand wherever its marks are."""
    out = io.BytesIO()
    seen.save(out, "PNG", compress_level=3)
    return said_to_kitty(base64.b64encode(out.getvalue()).decode(), id, cols, rows)


def said_to_kitty(said: str, id: int, cols: int, rows: int) -> str:
    parts = [said[i : i + 4096] for i in range(0, len(said), 4096)]
    head = f"a=T,U=1,q=2,f=100,i={id},c={cols},r={rows},"
    return "".join(
        f"\x1b_G{head if n == 0 else 'q=2,'}m={int(n < len(parts) - 1)};{part}\x1b\\" for n, part in enumerate(parts)
    )


def with_kitty(id: int, plain: list[Strip], cut: Callable[[], None] | None = None) -> list[Strip]:
    return [kitty_piece(id, y, below, cut) for y, below in enumerate(plain)]


def kitty_piece(id: int, y: int, below: Strip, cut: Callable[[], None] | None = None) -> Piece:
    wide = below.cell_length
    if wide > len(_MARKS) or y >= len(_MARKS):
        return Piece(below, wide, below)
    return Piece(
        [Segment("".join(f"\U0010eeee{_MARKS[y]}{_MARKS[x]}" for x in range(wide)), Style(color=f"#{id:06x}"))],
        wide,
        below,
        cut,
    )


class Pictures:
    """Loads and draws them, each only once. Everything stays in memory and nothing goes into a file."""

    def __init__(self, app: Any):
        self.app = app
        self.can, self.cell = "blocks", (10, 20)  # What the terminal said, see terminal.py.
        self.sizes: dict[str, tuple[int, int]] = {}
        self.failed: dict[str, str] = {}
        self.files: OrderedDict[str, bytes] = OrderedDict()
        self.drawn: OrderedDict[tuple[Any, ...], Drawn] = OrderedDict()
        self.large: tuple[str, Image.Image] | None = None  # The last one that was opened, for zooming.
        self.sent: dict[tuple[Any, ...], int] = {}
        self.next = random.randrange(1 << 16, 1 << 23)  # Others can have pictures in this terminal too.
        self.few, self.loading = asyncio.Semaphore(3), {}  # type: ignore[var-annotated]
        # The preview of each run: what it was made of, and its address here.
        self.lives: dict[str, tuple[int, str]] = {}
        self.films = Films(self)
        self.time = 0  # Goes up when all is forgotten, so that nothing late comes back.

    @property
    def way(self) -> str:
        wanted = self.app.options["pictures"]
        way = self.can if wanted == "auto" else wanted
        return "names" if way == "blocks" and self.app.options["symbols"] == "ascii" else way

    @property
    def on(self) -> bool:
        return self.way != "names"

    @property
    def wider(self) -> float:
        """Windows Terminal says that a letter is 10 to 20 dots, and then fits them to its own letters, which mostly are narrower."""
        true = self.app.options["letter_width"] or (46 if "WT_SESSION" in os.environ and self.cell == (10, 20) else 0)
        return 100 * self.cell[0] / self.cell[1] / true if true else 1.0

    def key(self, url: str, look: Look) -> tuple[Any, ...]:
        return url, look, self.way, self.app.look["bg"], self.cell, self.wider

    async def file(self, url: str) -> bytes:
        if url in self.files:
            self.files.move_to_end(url)
            return self.files[url]
        if url not in self.loading:
            self.loading[url] = asyncio.ensure_future(self._load(url))
        return await asyncio.shield(self.loading[url])

    async def live(self, run: str, data: str) -> None:
        """How a picture looks so far. The last one stays until the next is drawn, older ones are dropped."""
        head, _, body = data.partition(";base64,")
        was, time = self.lives.get(run, (0, "")), self.time
        if not head.startswith("data:image/") or not body or len(body) > LIVE_MOST or was[0] == (known := hash(data)):
            return

        def read() -> tuple[bytes, tuple[int, int]]:
            got = base64.b64decode(body)
            return got, opened(got).size

        try:
            got, size = await asyncio.to_thread(read)
        except (Failed, ValueError):
            return
        if time != self.time:
            return
        self.next_live += 1
        url = f"{LIVE}{run}:{self.next_live}"
        self.files[url], self.sizes[url], self.lives[run] = got, size, (known, url)
        self._forget_live(run, (was[1], url))

    next_live = 0

    def _forget_live(self, run: str, keep: tuple[str, ...] = ()) -> None:
        for url in [u for u in self.sizes if u.startswith(f"{LIVE}{run}:") and u not in keep]:
            for kept in (self.files, self.sizes, self.failed):
                kept.pop(url, None)
            for key in [k for k in self.drawn if k[0] == url]:
                del self.drawn[key]
                self._drop(key)

    def end_live(self, run: str) -> None:
        """It is over."""
        self.lives.pop(run, None)
        self._forget_live(run)

    async def _load(self, url: str) -> bytes:
        if url.startswith(LIVE):
            raise Failed("This preview is over.", 404)
        time = self.time
        try:
            async with self.few:
                data = await self.app.client.picture(url)
            if time == self.time:
                self.files[url] = data
                while len(self.files) > 1 and sum(map(len, self.files.values())) > KEEP_BYTES:
                    self.files.popitem(last=False)
            return data
        finally:
            self.loading.pop(url, None)

    async def draw(self, url: str, look: Look, first: bool = False) -> Drawn | None:
        """None if it cannot be shown. Then `failed` says why. `first`: it only has to be known if its size is not."""
        key, time = self.key(url, look), self.time
        if found := self.drawn.get(key):
            self.drawn.move_to_end(key)
            return found
        way, ground, cell, wider = key[2:]
        try:
            data = await self.file(url)
            picture = self.large[1] if self.large and self.large[0] == url else await asyncio.to_thread(opened, data)
            if time == self.time and url not in self.sizes:
                self.films.moving[url] = await asyncio.to_thread(moves, data)
                self.sizes[url], self.large = picture.size, (url, picture)
                if first:
                    return None  # Now that its shape is known, it gets another place.
            id = 0
            if way == "kitty":
                self.next = id = (self.next + 1) % (1 << 24) or 1

            def work_() -> tuple[Drawn, str]:
                seen = framed(picture, look, cell, ground, wider)
                plain = blocks(seen, look.cols, look.rows)
                if way == "sixel":
                    return Drawn(plain, with_sixel(seen, plain, cell, ground)), ""
                if way == "kitty" and look.cols <= len(_MARKS) and look.rows <= len(_MARKS):
                    return Drawn(plain, with_kitty(id, plain)), for_kitty(seen, id, look.cols, look.rows)
                return Drawn(plain, plain), ""

            made, send = await asyncio.to_thread(work_)
        except Failed as error:
            if time == self.time and (error.code or url in self.files):  # Without a connection it is tried again.
                self.failed[url] = "It is not there any more." if error.code == 404 else str(error)
            return None
        if time != self.time:
            return None
        self.sizes[url], self.large, self.drawn[key] = picture.size, (url, picture), made
        if send:
            self._write(send)
            self.sent[key] = id
        while len(self.drawn) > KEEP_DRAWN:
            self._drop(self.drawn.popitem(last=False)[0])
        return made

    def _drop(self, key: tuple[Any, ...]) -> None:
        if id := self.sent.pop(key, 0):
            self._write(f"\x1b_Ga=d,d=I,i={id},q=2\x1b\\")

    def _write(self, said: str) -> None:
        if driver := self.app._driver:
            for at in range(0, len(said), 8000):  # Python on Windows cannot write much at once.
                driver.write(said[at : at + 8000])
            driver.flush()

    def forget(self) -> None:
        """When a workspace is locked, when the user leaves, and at the end."""
        self.time += 1
        for key in list(self.sent):
            self._drop(key)
        for kept in (self.sizes, self.failed, self.files, self.drawn, self.lives):
            kept.clear()
        self.films.forget()
        self.large = None


@dataclass
class Shown:
    """A picture of the chat."""

    url: str
    name: str = ""
    tag: str = ""
    about: str = ""
    message: str = ""
    extra: str = ""  # The run of a plugin that made it.
    chat: str = ""  # Only if it is another one than the open one. Then it cannot be named in a message.
    note: str = ""  # What stands there in place of a picture.

    @property
    def live(self) -> bool:
        """Whether it is only a preview."""
        return self.url.startswith(LIVE)

    @property
    def place(self) -> tuple[str, str, str]:
        """By what it is known again. A preview changes all the time and stays where it is."""
        return LIVE if self.live else self.url, self.tag, self.extra

    @property
    def caption(self) -> str:
        return f"#{self.tag}" if self.tag else self.name


def of_extra(e: dict[str, Any], message: str, chat: str = "", failed: bool = False) -> list[Shown]:
    """What one run of a plugin made. `failed`: also when there is no picture."""
    urls = [u for u in e.get("images") or [] if isinstance(u, str)] or ([e["preview"]] if e.get("preview") else [])
    numbers = e.get("numbers") or range(1, len(urls) + 1)
    many, out = len(urls) > 1 or bool(e.get("numbers")), []
    name, begun = (
        one_line(e.get("label") or e.get("title") or "", 80),
        "Not finished. " if e.get("partial") or not e.get("images") else "",
    )
    facts = ", ".join(f"{k} {v}" for k, v in (e.get("data") or {}).items() if isinstance(v, (str, int, float)))
    for n, url in zip(numbers, urls):
        tag = (f"{e['tag']}.{n}" if many else e["tag"]) if e.get("tag") else ""
        if isinstance(url, str) and OURS.fullmatch(url):
            out.append(Shown(url, name, one_line(tag, 90), one_line(begun + facts, 300), message, e["id"], chat))
    if failed and not out:
        out.append(
            Shown(
                "", name, "", one_line(facts, 300), message, e["id"], chat, one_line(e.get("note") or "No picture", 200)
            )
        )
    return out


def of_extras(m: Message) -> list[Shown]:
    return [s for e in m.get("extras") or [] for s in of_extra(e, m["id"])]


def of_part(part: dict[str, Any], message: str) -> list[Shown]:
    if part.get("given"):  # One of the chat that the model got while it wrote. It stands where it was made.
        return []
    urls = [part.get("url")] if part.get("type") == "image" else part.get("images") or []
    name = one_line(part.get("name") or part.get("tool") or "Picture", 80)
    return [
        Shown(u, name, one_line(part.get("tag") or "", 90) if part.get("type") == "image" else "", "", message)
        for u in urls
        if isinstance(u, str) and OURS.fullmatch(u)
    ]


def of_message(m: Message) -> list[Shown]:
    return [s for p in m["parts"] for s in of_part(p, m["id"])] + of_extras(m)


class Picture(Widget):
    """One picture. It is loaded the first time it would be seen."""

    ALLOW_SELECT = False
    can_focus = False

    class Opened(Event):
        def __init__(self, shown: Shown):
            super().__init__()
            self.shown = shown

    class Menu(Event):
        """The right button. Not a kind of `Opened`, or the large picture would open above the menu."""

        def __init__(self, shown: Shown, at: Offset):
            super().__init__()
            self.shown, self.at = shown, at

    def __init__(self, shown: Shown, whole: bool = False):
        super().__init__(classes="picture")
        self.shown, self.whole = shown, whole  # `whole`: it takes all the room there is.
        self.view = Look(1, 1, 3.0)  # Only zoom and place of it count.
        self.wanted: tuple[Any, ...] | None = None
        self.last: Drawn | Shot | None = None  # Shown until the new one is there.
        self.waits = self.healing = self.chosen = self.playing = False
        # The next frame of one that moves, the one that is shown, and how often it was shown to its end.
        self.at = self.frame = self.round = 0
        self.over: set[int] = set()  # Lines that only go on to the next frame.
        self.shot: tuple[tuple[Any, ...], Shot] | None = None  # That frame, and for which place it was made.

    @property
    def store(self) -> Pictures:
        return self.app.pictures  # type: ignore[attr-defined,no-any-return]

    def room(self, width: int) -> tuple[int, int]:
        """Its letters and lines in a chat of this width, with the line below it."""
        store, most = self.store, self.app.options["picture_height"]  # type: ignore[attr-defined]
        most = max(3, min(most, self.app.size.height * 2 // 3))
        size = store.sizes.get(self.shown.url)
        if self.shown.url in store.failed or self.shown.note:
            return min(width, 30), 2
        cols, rows = (
            shape(size, store.cell, width, most, 16.0 if self.shown.live else 1.0, store.wider)
            if size
            else (min(width, most * store.cell[1] // store.cell[0]), most)
        )
        return cols, rows + 1

    def look(self) -> Look:
        if self.whole:
            return Look(
                max(1, self.size.width),
                max(1, self.size.height),
                self.view.grow,
                self.view.zoom,
                self.view.x,
                self.view.y,
            )
        # Previews are small.
        return Look(max(1, self.size.width), max(1, self.size.height - 1), 16.0 if self.shown.live else 1.0)

    def render_lines(self, crop: Region) -> list[Strip]:
        width, height = self.size
        look, store = self.look(), self.store
        key = store.key(self.shown.url, look)
        found = self.shot[1] if self.shot and self.shot[0] == key else store.drawn.get(key)
        if found:
            self.last = found
        elif self.shown.url and self.shown.url not in store.failed and not self.waits and self.size.area:
            self.waits = True
            self.fetch()
        if found and not self.playing and (store.films.plays(self.shown.url) or self.shot and self.shot[0] != key):
            self.playing = True
            self.play()
        ground = Style(bgcolor=self.app.look["bg"])  # type: ignore[attr-defined]
        shown, whole = (
            found
            or (
                self.last
                if self.last and len(self.last.plain) == look.rows and self.last.plain[0].cell_length == width
                else None
            ),
            self.is_attached and self.app.screen is self.screen,
        )
        if shown:
            lines = list(shown.fine if whole and found else shown.plain)
            for y, line in enumerate(lines):
                if isinstance(line, Piece):
                    line.cut = self.heal
                    if y in self.over:
                        lines[y] = line.over()
        else:
            why = self.shown.note or store.failed.get(self.shown.url)
            said = why or f"{self.app.signs['picture']} …"  # type: ignore[attr-defined]
            lines = [Strip.blank(width, ground) for _ in range(look.rows)]
            lines[0 if why else look.rows // 2] = self._words(said, width, not why)
        if not self.whole:
            lines.append(self._words(self.shown.caption, width, chosen=self.chosen))
        lines = (lines + [Strip.blank(width, ground)] * height)[crop.y : crop.bottom]
        return [line if crop.x <= 0 and crop.right >= width else line.crop(crop.x, crop.right) for line in lines]

    def _words(self, text: str, width: int, middle: bool = False, chosen: bool = False) -> Strip:
        look = self.app.look  # type: ignore[attr-defined]
        said = Content(text).truncate(width, ellipsis=True)
        left = (width - said.cell_length) // 2 if middle else 0
        return Strip(
            [
                Segment(
                    " " * left + said.plain + " " * (width - left - said.cell_length),
                    Style(color=look["bg"], bgcolor=look["accent"])
                    if chosen
                    else Style(color=look["accent" if self.mouse_hover else "muted"], bgcolor=look["bg"]),
                )
            ],
            width,
        )

    def turn_to(self, shown: Shown) -> None:
        """The same place with a newer picture. The one before stays until that is drawn."""
        was, self.shown = self.shown, shown
        if was.url != shown.url:
            self.refresh()

    def choose(self, on: bool) -> None:
        if on != self.chosen:
            self.chosen = on
            self.refresh()

    def heal(self) -> None:
        """A part of it was drawn anew, as something beside it changed, or was taken away from above it."""
        if not self.healing:
            self.healing = True

            def again() -> None:
                self.healing = False
                self.refresh()

            self.set_timer(0.1, again)

    @work(exclusive=True)
    async def fetch(self) -> None:
        try:
            while self.is_attached:
                look = self.look()
                known = self.shown.url in self.store.sizes, self.shown.url in self.store.failed
                made = await self.store.draw(self.shown.url, look, not self.whole)
                if (
                    known != (self.shown.url in self.store.sizes, self.shown.url in self.store.failed)
                    and not self.whole
                ):
                    self.refresh(layout=True)
                    if self.parent:
                        self.parent.refresh(layout=True)  # type: ignore[attr-defined]
                    return
                if made is None and self.shown.url not in self.store.failed:
                    await asyncio.sleep(3)
                elif look == self.look():  # Otherwise the size or the place changed meanwhile.
                    return
        finally:
            self.waits = False
            if self.is_attached:
                self.refresh()

    @work(exclusive=True, group="play")
    async def play(self) -> None:
        """Goes on only while it can be seen and nothing covers the chat."""
        films, url, due = self.store.films, self.shown.url, time.monotonic()
        try:
            while self.is_attached and url == self.shown.url:
                stands = not films.plays(url)  # Then only its frame is drawn anew, if it was made for another size.
                if stands and (not self.shot or self.shot[0] == self.store.key(url, self.look())):
                    return
                if self.app.screen is not self.screen or not can_be_seen(self) or not self.store.on:
                    await asyncio.sleep(0.25)
                    due = time.monotonic()
                    continue
                look = self.look()
                film, key = await films.of(url, look), self.store.key(url, look)
                shot = await film.shot(self.frame if stands else self.at)
                if not self.is_attached or url != self.shown.url:
                    return
                if stands:
                    if not shot:
                        self.shot = None
                        return
                    self._turn(key, shot)
                    continue
                if shot is None or film.count < 2 or film.rounds and self.round >= film.rounds:
                    films.chosen[url] = False
                    return
                await asyncio.sleep(max(0.005, due - time.monotonic()))
                if not self.is_attached or url != self.shown.url:
                    return  # Another picture stands here now.
                due = max(due, time.monotonic() - 0.05) + shot.lasts
                self._turn(key, shot)
                self.frame = self.at
                self.at += 1
                if self.at >= film.count:
                    self.at, self.round = 0, self.round + 1
        except Failed:
            return
        finally:
            self.playing = False
            if self.is_attached:
                self.refresh()  # Another picture may stand here now, which goes on by itself.

    def _turn(self, key: tuple[Any, ...], shot: Shot) -> None:
        """Only the lines that are another picture now are drawn."""
        was, self.shot = self.shot, (key, shot)
        if shot.send:
            self.store._write(shot.send)
        if was and was[0] == key and len(was[1].fine) == len(shot.fine):
            if rows := [y for y, (a, b) in enumerate(zip(was[1].fine, shot.fine)) if a is not b]:
                self.over = set(rows)
                self.refresh(*(Region(0, y, self.size.width, 1) for y in rows))
                self.call_after_refresh(lambda: self.over.clear())
        else:
            self.refresh()

    def turn(self) -> None:
        """Plays or stands still."""
        self.store.films.turn(self.shown.url)
        self.round = 0
        self.refresh()

    def watch_mouse_hover(self, value: bool) -> None:
        if not self.whole:
            self.refresh(Region(0, max(0, self.size.height - 1), self.size.width, 1))

    def on_click(self, event: events.Click) -> None:
        if not self.whole and event.button == 1:
            event.stop()
            self.post_message(self.Opened(self.shown))
        elif not self.whole and event.button == 3:
            event.stop()
            self.post_message(self.Menu(self.shown, event.screen_offset))


class Flow(Layout):
    """One beside the other, as many as fit, and then the next line."""

    name = "flow"

    def arrange(self, parent: Widget, children: list[Widget], size: Size, greedy: bool = True) -> list[WidgetPlacement]:
        out, x, y, high = [], 0, 0, 0
        for n, child in enumerate(children):
            wide, tall = child.room(size.width) if isinstance(child, Picture) else (size.width, 1)
            if x and x + wide > size.width:
                x, y, high = 0, y + high + 1, 0
            out.append(WidgetPlacement(Region(x, y, wide, tall), Offset(), Spacing(), child, n))
            x, high = x + wide + 2, max(high, tall)
        return out


class Gallery(Widget):
    """The pictures of a part or of all cards below a message."""

    def __init__(self, shown: list[Shown]):
        super().__init__(classes="gallery")
        self.shown = shown

    @property
    def layout(self) -> Layout:
        return _FLOW

    def get_content_height(self, container: Size, viewport: Size, width: int) -> int:
        # Measured anew each time: the one of Textual keeps the height from before the pictures were loaded.
        return max((p.region.bottom for p in _FLOW.arrange(self, list(self.children), Size(width, 0))), default=0)

    def compose(self) -> ComposeResult:
        for one in self.shown:
            yield Picture(one)

    async def show(self, shown: list[Shown]) -> None:
        if shown == self.shown:
            return
        old, self.shown = {p.shown.place: p for p in self.query(Picture)}, shown
        for n, one in enumerate(shown):
            if there := old.pop(one.place, None):
                there.turn_to(one)
            else:
                await self.mount(Picture(one), before=n if n < len(self.children) else None)
        for gone in old.values():
            await gone.remove()
        self.sort_children(key=lambda p: self.shown.index(p.shown) if p.shown in self.shown else 0)  # type: ignore[attr-defined]
        self.refresh(layout=True)


_FLOW = Flow()
