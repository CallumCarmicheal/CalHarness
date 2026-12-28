"""Live HTML and SVG of a reply (`html-live`), drawn in the terminal. Each block runs in a process of its own (engine.py), which begins when the block is first seen and ends,
with all its memory, a while after nobody sees it any more.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import importlib.util
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit

from PIL import Image
from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.content import Content
from textual.geometry import Offset, Region
from textual.message import Message as Event
from textual.strip import Strip
from textual.style import Style as Look
from textual.widget import Widget
from textual.widgets import Label, Static

from .chat import Message, clean, one_line
from .client import Failed
from .pictures import Piece, blocks, can_be_seen, kitty_piece, opened, said_to_kitty, sixel_piece
from .windows import Window

UNSEEN, TOUCHED = 30, 600  # Seconds until a block that nobody sees ends, and one that somebody used.
MOST = 6  # That run at the same time.
TALLEST = 60  # Lines of the screen. Longer ones scroll in themselves.
# Content as high as its window grows for ever, so after so many equal steps the block stops following, as on the page.
STEPS = 6
PICTURES = 500
ANSWERS = 5  # Seconds in which what a block sends counts as the answer to a key or a click.
DRAW_EVERY = 0.3
# Of the environment: for the fonts, and to find the engine.
KEPT = (
    "SYSTEMROOT",
    "WINDIR",
    "TEMP",
    "TMP",
    "HOME",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "XDG_DATA_HOME",
    "XDG_CONFIG_HOME",
    "FONTCONFIG_PATH",
    "FONTCONFIG_FILE",
    "PYTHONPATH",
)


def there() -> bool:
    return importlib.util.find_spec("ultralight_py") is not None


def address_of(src: str) -> str | None:
    """Where a picture that a block names is: a file on the computer of CalHarness, or one of a chat. The server checks which of them may be shown. None for everything else."""
    if re.match(r"(?i)file:", src):
        src = re.sub(r"^/+(?=[a-z]:)", "", unquote(urlsplit(src).path), flags=re.I)
    if re.match(r"(?i)[a-z]:[\\/]", src):
        return f"/api/local-image?path={quote(src, safe='')}"
    parts = urlsplit(src)
    if parts.path == "/api/local-image":
        path = (parse_qs(parts.query).get("path") or [""])[0]
        return f"/api/local-image?path={quote(path, safe='')}" if path else None
    return parts.path if re.fullmatch(r"/api/media/[\w.-]+", parts.path) else None


class Run:
    """One block, whether its engine is there or not. What was drawn last stays."""

    def __init__(self, lives: Lives, message: str, block: str):
        self.lives, self.app, self.message, self.block = lives, lives.app, message, block
        self.code, self.done = "", False
        self.process: asyncio.subprocess.Process | None = None
        self.folder = ""
        self.view: Pane | None = None
        self.fine: dict[int, str] = {}
        self.dots: dict[int, bytes] = {}
        self.size = (0, 0)  # Of what was drawn, in letters and lines.
        self.wanted = (0, 0)  # What there is room for.
        self.height = 0.0
        self.grown = self.busy = self.asked_to_end = False
        self.error = self.trouble = ""  # Of a script in it, and why it does not run any more.
        self.used = self.sent = self.last_seen = time.monotonic()
        self.used -= TOUCHED * 2
        self.drawn_code = 0.0
        self.known: tuple[Any, ...] = ()
        self.seen = True
        self.id = 0  # Of kitty.
        self.step = (0.0, 0.0, 0)
        self.pictures = 0
        self.held = False
        self.late: asyncio.TimerHandle | None = None

    @property
    def runs(self) -> bool:
        return self.process is not None or self.busy

    @property
    def tall(self) -> bool:
        return self.grown or bool(self.view and self.view.whole)

    # --- beginning and ending ---

    def look(self) -> dict[str, Any]:
        c, dark = self.app.look, bool(self.app.look["dark"])
        font = '"Segoe UI", system-ui, sans-serif' if sys.platform == "win32" else "system-ui, sans-serif"
        values = {k: c[k] for k in ("bg", "side", "raised", "hover", "line", "text", "muted", "accent", "bubble")} | {
            "radius": "10px",
            "size": "15px",
            "font": font,
            "code-font": "Consolas, monospace" if sys.platform == "win32" else "monospace",
        }
        values |= {f"chart-{n + 1}": c[k] for n, k in enumerate(("accent", "n", "t", "s", "f", "k"))}
        return {
            "look": f":root{{{';'.join(f'--{k}:{v}' for k, v in values.items())}}}",
            "scheme": "dark" if dark else "light",
            "ground": c["bg"],
        }

    def room(self) -> dict[str, Any]:
        store = self.app.pictures
        return {"cols": self.wanted[0], "rows": self.wanted[1], "cell": store.cell, "wider": store.wider}

    async def begin(self) -> None:
        if self.runs or self.trouble or not self.wanted[0] or not self.code:
            return None
        self.busy, self.asked_to_end = True, False
        self.known, self.step, self.pictures, self.grown = (), (0.0, 0.0, 0), 0, False
        try:
            frame = await self.lives.frame()
            self.lives.make_room(self)
            self.folder = await asyncio.to_thread(tempfile.mkdtemp, prefix="calharness-live-")
            # One more wall, if the engine should ever ask for something.
            nowhere = dict.fromkeys(("ALL_PROXY", "HTTPS_PROXY", "http_proxy"), "http://127.0.0.1:9")
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-X",
                "utf8",
                str(Path(__file__).with_name("engine.py")),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                cwd=self.folder,
                env={**{k: v for k, v in os.environ.items() if k.upper() in KEPT}, **nowhere},
                limit=1 << 26,
            )
        except (Failed, OSError, NotImplementedError) as error:
            self.busy, self.trouble = False, f"It could not be started: {error}"
            self.told()
            return None
        self.process, self.busy = process, False
        if self.asked_to_end:
            return await self.end()
        self.known = self._state()
        self.tell(
            do="start",
            way=self.app.pictures.way,
            frame=frame,
            code=self.drawable,
            done=self.done,
            tall=self.tall,
            **self.look(),
            **self.room(),
        )
        self.drawn_code = time.monotonic()
        asyncio.ensure_future(self._read(process))
        return None

    async def end(self) -> None:
        self.asked_to_end = True
        process, self.process = self.process, None
        folder, self.folder = self.folder, ""
        if process:
            with contextlib.suppress(ProcessLookupError, OSError):
                process.kill()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(process.wait(), 3)
            # Or Python complains when the app ends right after.
            process._transport.close()  # type: ignore[attr-defined]
        if folder:

            def gone() -> None:
                for _ in range(20):  # Windows lets go of it a moment later.
                    shutil.rmtree(folder, ignore_errors=True)
                    if not os.path.exists(folder):
                        return
                    time.sleep(0.05)

            await asyncio.to_thread(gone)

    async def again(self) -> None:
        self.trouble = self.error = ""
        await self.end()
        self.fine, self.dots, self.size = {}, {}, (0, 0)
        await self.begin()
        self.told()

    # --- talking ---

    def tell(self, **m: Any) -> None:
        if self.process and self.process.stdin and not self.process.stdin.is_closing():
            self.process.stdin.write((json.dumps(m) + "\n").encode())

    @property
    def drawable(self) -> str:
        """While it is written, a line that is not finished would flicker as text."""
        return self.code if self.done else self.code[: self.code.rfind(">") + 1]

    def put(self, code: str, done: bool) -> None:
        if (code, done) == (self.code, self.done):
            return
        if self.done and code != self.code:  # Another text in the same place, as after an edit.
            self.trouble = self.error = ""
        self.code, self.done = code, done
        if self.process:
            if self.late:
                self.late.cancel()
            wait = 0 if done else max(0.0, self.drawn_code + DRAW_EVERY - time.monotonic())
            self.late = asyncio.get_running_loop().call_later(wait, self._draw_code)

    def _draw_code(self) -> None:
        self.late, self.drawn_code, self.error = None, time.monotonic(), ""
        self.tell(do="code", code=self.drawable, done=self.done, tall=self.tall)

    def _state(self) -> tuple[Any, ...]:
        return tuple(self.look().values()), tuple(self.room().values()), self.tall

    def fit(self) -> None:
        """The room, the colours or the way pictures are drawn may be others."""
        if not self.process:
            return
        look, room, tall = self._state()
        was, self.known = self.known, (look, room, tall)
        if was and was[0] != look:
            self.tell(do="look", tall=tall, **self.look())
        if was and was[1] != room:
            self.tell(do="room", **self.room())
        if was and was[2] != tall:
            self.tell(do="tall", tall=tall)

    def told(self) -> None:
        if self.view and self.view.is_attached:
            self.view.told()

    async def _read(self, process: asyncio.subprocess.Process) -> None:
        said, up = "", False
        try:
            while line := await process.stdout.readline():  # type: ignore[union-attr]
                m = json.loads(line)
                if m["is"] == "ended":
                    said = m["text"]
                elif m["is"] == "up":
                    up = True
                elif process is self.process:
                    self.hear(m)
        except (ValueError, KeyError, OSError) as error:
            said = f"What it said could not be read: {error}"
        if process is not self.process:
            return  # It was us.
        code = await process.wait()
        self.trouble = clean(said) or (
            "The engine that draws it could not be started."
            if not up
            else "A script in it did not come to an end, so it was stopped."
            if code == 1
            else "The engine that draws it ended by itself."
        )
        await self.end()
        self.told()

    def hear(self, m: dict[str, Any]) -> None:
        kind = m["is"]
        if kind == "picture-lines":
            self.tell(do="free")
            self.take(m)
        elif kind == "height":
            self.grow(float(m["height"]))
        elif kind == "error":
            self.error = one_line(clean(m["text"]), 400)
            self.told()
        elif kind == "picture":
            self.app.run_worker(self.fetch(m["text"]))
        elif kind == "link":
            if self.answers():
                self.app.ask_link(clean(m["text"]))
        elif kind == "send" and m["text"].strip() and self.answers():
            self.app.say_from_live(clean(m["text"]).strip())

    def answers(self) -> bool:
        """Whether this can be the answer to a key or a click in the block. Nothing happens by itself, and only once for each."""
        if self.used <= self.sent or time.monotonic() - self.used > ANSWERS:
            return False
        self.sent = time.monotonic()
        return True

    def grow(self, height: float) -> None:
        last, step, same = self.step
        same = same + 1 if height > last and height - last == step else 0
        self.step = (height, height - last, same)
        if same >= STEPS:
            self.grown = True
        else:
            self.height = max(0.0, height)
            self.grown = height > TALLEST * self.app.pictures.cell[1]
        self.told()

    @property
    def rows(self) -> int:
        return max(1, min(TALLEST, math.ceil(self.height / self.app.pictures.cell[1]) if self.height else 3))

    def take(self, m: dict[str, Any]) -> None:
        size = m["cols"], m["rows"]
        if size != self.size:
            self.size, self.fine, self.dots = size, {}, {}
        for y, fine, dots in m["lines"]:
            self.fine[y], self.dots[y] = fine, base64.b64decode(dots)
        if "png" in m:
            store = self.app.pictures
            if not self.id:
                store.next = self.id = (store.next + 1) % (1 << 24) or 1
            store._write(said_to_kitty(m["png"], self.id, *size))
        if self.view and self.view.is_attached:
            self.view.changed([y for y, *_ in m["lines"]] if "png" not in m else list(range(size[1])))

    def drop(self) -> None:
        """What kitty keeps of it."""
        if self.id:
            self.app.pictures._write(f"\x1b_Ga=d,d=I,i={self.id},q=2\x1b\\")
            self.id = 0

    async def fetch(self, src: str) -> None:
        self.pictures += 1
        said: dict[str, Any] = {}
        try:
            url = address_of(src) if self.pictures <= PICTURES else None
            if not url:
                raise Failed("Only pictures from folders of this computer can be shown.")
            data = await self.app.client.picture(url)

            def read() -> dict[str, str]:
                import io

                opened(data)  # Only what is a picture, and not a huge one.
                with Image.open(io.BytesIO(data)) as picture:
                    kind = picture.format or ""
                    if kind in ("PNG", "JPEG", "GIF", "WEBP"):
                        return {"type": f"image/{kind.lower()}", "data": base64.b64encode(data).decode()}
                    out = io.BytesIO()
                    picture.convert("RGBA").save(out, "PNG")
                    return {"type": "image/png", "data": base64.b64encode(out.getvalue()).decode()}

            said = await asyncio.to_thread(read)
        except Failed as error:
            self.error = f"The picture {one_line(clean(src), 200)} was not shown. {error}"
            self.told()
        self.tell(do="picture", src=src, **said)

    # --- keys and the mouse ---

    def touch(self) -> None:
        self.used = time.monotonic()

    def key(self, key: str, text: str) -> None:
        self.touch()
        self.tell(do="key", key=key, text=text if len(text) == 1 and text.isprintable() else "")

    def write(self, text: str) -> None:
        self.touch()
        self.tell(do="text", text=clean(text)[:100_000])


class Lives:
    """All blocks of the open chats that were seen."""

    def __init__(self, app: Any):
        self.app = app
        self.all: OrderedDict[tuple[str, str], Run] = OrderedDict()
        self.page = ""
        self.have = there()

    @property
    def on(self) -> bool:
        return self.have and self.app.options["live"] and self.app.pictures.way in ("sixel", "kitty")

    def of(self, message: str, block: str) -> Run:
        key = message, block
        if key not in self.all:
            self.all[key] = Run(self, message, block)
        self.all.move_to_end(key)
        return self.all[key]

    async def frame(self) -> str:
        """The page of the server that such blocks are in, with its rules. In a frame made of text those stand in it."""
        if not self.page:
            text, rules = await self.app.client.live_page()
            rules = "; ".join(
                r
                for r in (x.strip() for x in rules.split(";"))
                if r and r.split()[0] not in ("sandbox", "frame-ancestors", "report-uri", "report-to")
            )
            if "default-src 'none'" not in rules or '"' in rules or "<meta charset" not in text:
                raise Failed("This CalHarness has no page for it.")
            self.page = text.replace(
                "<meta charset", f'<meta http-equiv="Content-Security-Policy" content="{rules}"><meta charset', 1
            )
        return self.page

    def make_room(self, new: Run) -> None:
        """The one nobody has seen for the longest time ends first."""
        running = sorted((r for r in self.all.values() if r.runs and r is not new), key=lambda r: (r.seen, r.last_seen))
        for old in running[: max(0, len(running) - MOST + 1)]:
            asyncio.ensure_future(old.end())

    def tick(self) -> None:
        now, on = time.monotonic(), self.on
        for key, run in list(self.all.items()):
            seen = on and bool(run.view and run.view.is_attached and can_be_seen(run.view))
            if seen:
                run.last_seen = now
                run.view.sized()  # type: ignore[union-attr]  # It is not always told when it gets its place.
                if not run.runs and not run.trouble:
                    asyncio.ensure_future(run.begin())
            elif (
                run.runs
                and not run.asked_to_end
                and now - run.last_seen > (TOUCHED if now - run.used < TOUCHED and on else UNSEEN if on else 0)
            ):
                asyncio.ensure_future(run.end())
            if seen != run.seen:
                run.seen = seen
                run.tell(do="seen", on=seen)
            if not run.runs and not (run.view and run.view.is_attached) and now - run.last_seen > TOUCHED:
                run.drop()
                del self.all[key]

    async def forget(self) -> None:
        """Nothing of a chat stays when a workspace is locked, when the user leaves, and at the end."""
        runs, self.page = list(self.all.values()), ""
        self.all.clear()
        for run in runs:
            run.drop()
        await asyncio.gather(*(run.end() for run in runs))


class Pane(Widget):
    """What a block looks like, and where the mouse uses it."""

    ALLOW_SELECT = False
    can_focus = False

    class Touched(Event):
        def __init__(self, pane: Pane):
            super().__init__()
            self.pane = pane

    class Menu(Event):
        def __init__(self, pane: Pane, at: Offset):
            super().__init__()
            self.pane, self.at = pane, at

    def __init__(self, run: Run, whole: bool = False):
        super().__init__(classes="live-pane")
        self.run, self.whole = run, whole
        self.lines: dict[int, tuple[Strip, Strip]] = {}
        self.healing = False
        self.over: set[int] = set()  # Lines where a picture stands already.
        self.moving: tuple[float, float] | None = None

    def on_mount(self) -> None:
        self.attach()

    def attach(self) -> None:
        """What the engine draws comes here from now on."""
        self.run.view = self
        self.lines = {}
        self.sized()
        self.refresh(layout=True)

    def on_unmount(self) -> None:
        if self.run.view is self:
            self.run.view = None

    def on_resize(self) -> None:
        self.sized()

    def sized(self) -> None:
        if self.run.view is self and self.size.area:
            self.run.wanted = (self.size.width, self.size.height)
            self.run.fit()

    def get_content_height(self, container: Any, viewport: Any, width: int) -> int:
        return self.run.rows

    def told(self) -> None:
        if not self.whole and self.size.height != self.run.rows:
            self.refresh(layout=True)
        self.run.fit()
        if isinstance(self.parent, Live):
            self.parent.say()

    def changed(self, rows: list[int]) -> None:
        if len(rows) >= self.size.height:
            self.lines = {}
            self.refresh()
            return
        self.over = {y for y in rows if y in self.lines}
        self.call_after_refresh(lambda: self.over.clear())
        for y in rows:
            self.lines.pop(y, None)
        self.refresh(*(Region(0, y, self.size.width, 1) for y in rows))

    def _line(self, y: int) -> tuple[Strip, Strip] | None:
        """The real one, and that of coloured blocks for wherever a part of it is covered."""
        run = self.run
        if found := self.lines.get(y):
            return found
        if y not in run.dots:
            return None
        cols = run.size[0]
        plain = blocks(Image.frombytes("RGB", (cols, 2), run.dots[y]), cols, 1)[0]
        fine = (
            kitty_piece(run.id, y, plain, self.heal)
            if run.id
            else sixel_piece(run.fine[y], plain, self.app.look["bg"], self.heal)
        )  # type: ignore[attr-defined]
        self.lines[y] = plain, fine
        return plain, fine

    def render_lines(self, crop: Region) -> list[Strip]:
        width, ground = self.size.width, Style(bgcolor=self.app.look["bg"])  # type: ignore[attr-defined]
        whole, out = self.is_attached and self.app.screen is self.screen, []
        for y in range(crop.y, crop.bottom):
            both = self._line(y) if self.run.size[0] == width else None
            line = both[int(whole)] if both else Strip.blank(width, ground)
            if y in self.over and isinstance(line, Piece):
                line = line.over()
            out.append(line if crop.x <= 0 and crop.right >= width else line.crop(crop.x, crop.right))
        if not self.run.dots and not self.run.trouble and out and crop.y <= 0:
            said = f"{self.app.signs['picture']} …"  # type: ignore[attr-defined]
            out[0] = Strip(
                [Segment(said.ljust(width)[:width], ground + Style(color=self.app.look["muted"]))], width
            ).crop(crop.x, crop.right)  # type: ignore[attr-defined]
        return out

    def heal(self) -> None:
        """A part of it was drawn anew, as something beside it changed, or was taken away from above it."""
        if not self.healing:
            self.healing = True

            def again() -> None:
                self.healing = False
                self.refresh()

            self.set_timer(0.1, again)

    # --- the mouse ---

    def _at(self, event: events.MouseEvent) -> tuple[float, float]:
        """As parts of the whole. Most terminals only know the letter, and then its middle is meant."""
        x, y = (v + 0.5 if v == int(v) else v for v in (event.pointer_x, event.pointer_y))
        return min(max(x / max(1, self.size.width), 0.0), 1.0), min(max(y / max(1, self.size.height), 0.0), 1.0)

    def _mouse(self, kind: str, at: tuple[float, float], **more: Any) -> None:
        self.run.tell(do="mouse", kind=kind, x=at[0], y=at[1], held=self.run.held, **more)

    def on_mouse_down(self, event: events.MouseDown) -> None:
        event.stop()
        if event.button == 1:
            self.run.touch()
            self.run.held = True
            self.capture_mouse()
            self._mouse("down", self._at(event))
            self.post_message(self.Touched(self))

    def on_mouse_up(self, event: events.MouseUp) -> None:
        event.stop()
        if self.run.held:
            self.run.touch()
            self._mouse("up", self._at(event))
            self.run.held = False
            self.release_mouse()

    def on_mouse_move(self, event: events.MouseMove) -> None:
        event.stop()
        if self.moving is None:
            self.set_timer(0.03, self._moved)
        self.moving = self._at(event)

    def _moved(self) -> None:
        if self.moving:
            self._mouse("move", self.moving)
        self.moving = None

    def on_click(self, event: events.Click) -> None:
        event.stop()
        if event.button == 3:
            self.post_message(self.Menu(self, event.screen_offset))

    def _scrolled(self, event: events.MouseEvent, way: int) -> None:
        if self.run.tall and (self.whole or isinstance(self.parent, Live) and self.app.inside is self.parent):  # type: ignore[attr-defined]
            event.stop()
            event.prevent_default()
            self._mouse("scroll", self._at(event), way=way)

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self._scrolled(event, 1)

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self._scrolled(event, -1)


class Live(Vertical):
    """A live block in a reply. It is entered like a visual reply, and then the keys are its own."""

    controls: list[Any] = []  # What a visual reply has. Here the block knows its parts itself.
    chosen = None

    def __init__(self, message: Message, id: str, code: str, writing: bool, run: Run):
        super().__init__(classes="live")
        self.message, self.block, self.code, self.live, self.run = message, id, code, writing, run
        self.pane, self.foot = Pane(run), Static(classes="live-foot")
        run.put(code, not writing)

    def compose(self) -> ComposeResult:
        yield self.pane
        yield self.foot

    def on_mount(self) -> None:
        self.say()

    async def show(self, message: Message, code: str, writing: bool) -> None:
        self.message, self.code, self.live = message, code, writing
        self.run.put(code, not writing)
        self.say()

    def choose(self, _: Any) -> None:
        inside = self.app.inside is self  # type: ignore[attr-defined]
        self.set_class(inside, "inside")
        self.run.tell(do="focus", on=inside)

    @property
    def problems(self) -> list[str]:
        return [p for p in (self.run.trouble, self.run.error) if p]

    def text(self) -> str:
        return ""

    def say(self) -> None:
        run, signs = self.run, self.app.signs  # type: ignore[attr-defined]
        said = run.trouble or ("" if self.live else run.error)
        self.foot.display = bool(said)
        if said:

            def way(words: str, does: str) -> Content:
                return Content.styled(words, "$accent underline").stylize(
                    Look.from_meta({"@click": f"app.live_{does}('{self.message['id']}', '{self.block}')"})
                )

            self.foot.update(
                Content.assemble(
                    (f"{signs['bad']} ", "$danger"),
                    (one_line(said, 300), "$muted"),
                    "  ",
                    *([way("Start again", "again"), "  "] if run.trouble else []),
                    way("See it in the browser", "browser"),
                )
            )


class Large(Window):
    """One block as large as the terminal. It is the same one that runs in the chat, and goes on there."""

    BINDINGS = []

    def __init__(self, live: Live, name: str):
        super().__init__()
        self.of, self.heading = live, name
        self.pane = Pane(live.run, whole=True)

    def compose(self) -> ComposeResult:
        with Vertical(id="live-large"):
            yield Label(Content(self.heading), id="live-title")
            yield self.pane
            yield Label("Esc close   The other keys and the mouse belong to the block", id="live-hint")

    def on_mount(self) -> None:
        self.of.run.tell(do="focus", on=True)

    def on_unmount(self) -> None:
        if self.of.pane.is_attached:
            self.of.pane.attach()

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        if event.key == "escape":
            self.dismiss(None)
        else:
            self.of.run.key(event.key, event.character or "")

    def on_paste(self, event: events.Paste) -> None:
        event.stop()
        self.of.run.write(event.text)

    def on_click(self, event: events.Click) -> None:
        event.stop()
