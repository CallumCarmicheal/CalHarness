"""The other side of live.py: one block of HTML of a reply, in a process of its own that ends with it.

It draws with Ultralight and says what the screen lines that changed look like. What comes from a model runs here, so this process knows nothing: no session, no address of the
server, no environment. The block is in the same frame as on the page (server/live.html, which the app hands over), inside a page that lets it go nowhere.
Both sides talk in lines of JSON.
"""

from __future__ import annotations

import base64
import contextlib
import ctypes
import faulthandler
import html
import io
import json
import os
import queue
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any

if __name__ == "__main__":
    sys.path[0] = str(Path(__file__).resolve().parents[1])  # The names of our files are not to hide those of Python.

from PIL import Image

STUCK = 6  # Seconds a script may take at once.
MOST_MEMORY = 1_200_000_000
FRAME, CALM = 1 / 60, 1 / 12  # Seconds between two steps, while something moves and when nothing does.
SHOWN = 1 / 24  # Between two pictures.
AT_ONCE = 6  # Lines that get all their colours in one step. More would be felt.
KEYS = {
    "enter": ("RETURN", "\r"),
    "tab": ("TAB", ""),
    "shift+tab": ("TAB", ""),
    "backspace": ("BACK", ""),
    "delete": ("DELETE", ""),
    "space": ("SPACE", " "),
    "left": ("LEFT", ""),
    "right": ("RIGHT", ""),
    "up": ("UP", ""),
    "down": ("DOWN", ""),
    "home": ("HOME", ""),
    "end": ("END", ""),
    "pageup": ("PRIOR", ""),
    "pagedown": ("NEXT", ""),
    "insert": ("INSERT", ""),
}
SHIFTED = dict(zip("!@#$%^&*()", "1234567890", strict=True))
SIGNS = {
    ";:": "1",
    "=+": "PLUS",
    ",<": "COMMA",
    "-_": "MINUS",
    ".>": "PERIOD",
    "/?": "2",
    "`~": "3",
    "[{": "4",
    "\\|": "5",
    "]}": "6",
    "'\"": "7",
}
# What the engine lacks and pages often ask for: sound, which is silent here, which key it was (`code`), and arrows in a closed list of choices.
STAND_INS = """<script>(() => {
  if (!window.AudioContext) {
    const quiet = () => { const all = new Proxy(function () {}, { get: (_, k) => k === Symbol.toPrimitive ? () => 0 : k === "then" ? undefined : k === "currentTime" ? performance.now() / 1000 : all, set: () => true, apply: () => all, construct: () => all }); return all; };
    window.AudioContext = window.webkitAudioContext = quiet();
  }
  const SIGNS = { 186: "Semicolon", 187: "Equal", 188: "Comma", 189: "Minus", 190: "Period", 191: "Slash", 192: "Backquote", 219: "BracketLeft", 220: "Backslash", 221: "BracketRight", 222: "Quote", 32: "Space" };
  const code = Object.getOwnPropertyDescriptor(KeyboardEvent.prototype, "code");
  Object.defineProperty(KeyboardEvent.prototype, "code", { ...code, get() {
    const n = this.keyCode;
    return code.get.call(this) || SIGNS[n] || (n > 64 && n < 91 ? "Key" + String.fromCharCode(n) : n > 47 && n < 58 ? "Digit" + (n - 48) : this.key === "Unidentified" ? "" : this.key);
  } });
  addEventListener("keydown", (e) => {
    const list = e.target, way = { ArrowDown: 1, ArrowUp: -1, ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (e.defaultPrevented || !way || !(list instanceof HTMLSelectElement) || list.multiple || list.size > 1) return;
    e.preventDefault();
    let to = list.selectedIndex + way;
    while (list.options[to]?.disabled) to += way;
    if (!list.options[to]) return;
    list.selectedIndex = to;
    for (const kind of ["input", "change"]) list.dispatchEvent(new Event(kind, { bubbles: true }));
  });
})()</script>"""
OUTSIDE = """<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; frame-src 'none'">
<style>html, body {{ margin: 0; height: 100%; overflow: hidden; background: {ground}; color-scheme: {scheme} }} iframe {{ display: block; border: 0; width: 100%; height: 100% }}</style></head>
<body><iframe id="frame" sandbox="allow-scripts" srcdoc="{inside}"></iframe><script>
const frame = document.getElementById("frame"), heard = [];
addEventListener("message", (e) => {{ if (e.source === frame.contentWindow && e.data && e.data.live && heard.length < 500) heard.push(e.data); }});
const post = (m) => frame.contentWindow.postMessage(m, "*");
const picture = (src, type, data) => {{ if (!data) return post({{ picture: src }}); const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0)); post({{ picture: src, blob: new Blob([bytes], {{ type }}) }}); }};
</script></body></html>"""


def able(code: str) -> str:
    """The engine makes grids nothing wide when they are containers. Without that only the rules for some widths are missing."""
    return re.sub(r"(?i)(?<![\w-])container(?:-type)?\s*:\s*[^;}<]+", "", code)


class Engine:
    def __init__(self, tell: Any, heard: queue.Queue[dict[str, Any] | None], first: dict[str, Any]):
        import ultralight_py as ul

        self.ul, self.tell, self.heard = ul, tell, heard
        # Whatever a page asks for as a file is empty. "Not there" would let the engine look on the disk.
        self.runtime = ul.Runtime(assets_root=".", cache_path="./cache", resource_loader=lambda _: b"")
        self._fonts(Path(ul.__file__).parent)
        self.way, self.ground = first["way"], first["ground"]
        self.room(first)
        self.view = self.runtime.create_view(self.wide, self.high, session=self.runtime.create_session("block"))
        self.view.set_callbacks(console=self._console)
        self.wrong = ""  # What went wrong last in a script. The page itself is only told that something did.
        self.waiting = [first]
        tell({"is": "up"})
        self.old: list[bytes] = []
        self.rough: dict[int, Image.Image] = {}  # Lines that were drawn with few colours.
        self.seen, self.free, self.begun = True, True, False
        self.moved = self.drawn = 0.0
        self.ups: list[tuple[float, Any]] = []
        self.view.load_html(
            OUTSIDE.format(
                ground=self.ground,
                scheme=first["scheme"],
                inside=html.escape(first["frame"].replace("<style id=", STAND_INS + "<style id=", 1)),
            )
        )

    def _console(self, m: dict[str, Any]) -> None:
        if m.get("source") == 1 and m.get("level") == 2:
            self.wrong = str(m.get("message") or "") + (f" (line {m['line']})" if m.get("line") else "")

    def _fonts(self, folder: Path) -> None:
        """The engine brings one font for plain letters. With those of the system it knows every script and emoji too."""
        for file in [folder / "AppCore.dll", *sorted(folder.parent.glob("ultralight_py*/**/libAppCore*"))]:
            with contextlib.suppress(OSError, AttributeError):
                if file.exists():
                    return ctypes.CDLL(str(file)).ulEnablePlatformFontLoader()  # type: ignore[no-any-return]
        return None

    def room(self, m: dict[str, Any]) -> None:
        """`wider`: how much the terminal squeezes what it draws, so that much less wide is the page."""
        self.cols, self.rows, self.cell = m["cols"], m["rows"], tuple(m["cell"])
        self.wide, self.high = max(40, round(self.cols * self.cell[0] / m["wider"])), max(20, self.rows * self.cell[1])
        self.old, self.rough = [], {}

    # --- what the app says ---

    def hear(self, m: dict[str, Any]) -> None:
        do = m["do"]
        if do == "free":
            self.free = True
            return
        self.moved = time.monotonic()
        if do == "seen":
            self.seen = m["on"]
        elif do == "room":
            self.room(m)
            self.view.resize(self.wide, self.high)
        elif not self.begun:
            self.waiting.append(m)
        elif do in ("start", "look", "code", "tall"):
            said: dict[str, Any] = {"tall": m["tall"]}
            if "look" in m:
                said |= {"look": m["look"], "scheme": m["scheme"]}
                if do == "look":
                    self.ground = m["ground"]
                    self.run(
                        f"document.body.style.background = document.documentElement.style.background = {json.dumps(m['ground'])}"
                    )
            if "code" in m:
                said |= {"code": able(m["code"]), "done": m["done"]}
            self.run(f"post({json.dumps(said)})")
        elif do == "picture":
            self.run(
                f"picture({json.dumps(m['src'])}, {json.dumps(m.get('type', ''))}, {json.dumps(m.get('data', ''))})"
            )
        elif do == "mouse":
            x, y = round(m["x"] * self.wide), round(m["y"] * self.high)
            if m["kind"] == "scroll":
                self.view.scroll(delta_y=-m["way"] * 60, x=x, y=y)
            else:
                button = self.ul.MouseButton.LEFT if m.get("held") else self.ul.MouseButton.NONE
                if m["kind"] == "down":
                    self.view.focus()
                    self.view.mouse_move(x, y)
                getattr(self.view, f"mouse_{m['kind']}")(
                    x, y, button=self.ul.MouseButton.LEFT if m["kind"] != "move" else button
                )
        elif do == "focus":
            self.take() if m["on"] else self.view.unfocus()
        elif do == "text":
            self.take()
            self.view.input_text(m["text"])
        elif do == "key":
            self.key(m["key"], m["text"])

    def take(self) -> None:
        """The keys go into the block and not to the page around it."""
        if not self.view.has_focus:
            self.view.focus()
        self.run("document.activeElement === frame || frame.focus()")

    def run(self, code: str) -> Any:
        return self.view.evaluate(code, copy=True)

    def key(self, key: str, text: str) -> None:
        """A terminal does not say when a key is let go, so that happens by itself a little later. Games look for how long it is down."""
        ul, shift = self.ul, key.startswith("shift+")
        name, said = KEYS.get(key) or KEYS.get(key.removeprefix("shift+")) or ("", text)
        if not name and len(text) == 1:
            name = (
                text.upper()
                if text.isascii() and text.isalnum()
                else SHIFTED.get(text) or next((f"OEM_{n}" for both, n in SIGNS.items() if text in both), "UNKNOWN")
            )
            shift = shift or text.isupper() or text in SHIFTED
        if not name:
            return
        code = getattr(ul.KeyCode, f"GK_{name}", ul.KeyCode.GK_UNKNOWN)

        def event(kind):
            return ul.KeyEvent(
                kind, code, 0, ul.Modifiers.SHIFT if shift else ul.Modifiers.NONE, text=said, unmodified_text=said
            )

        again = any(c == code for _, c, _ in self.ups)
        self.ups = [u for u in self.ups if u[1] != code]
        self.take()
        self.view.fire_key_event(
            ul.KeyEvent(
                ul.KeyEventType.RAW_KEY_DOWN,
                code,
                0,
                ul.Modifiers.SHIFT if shift else ul.Modifiers.NONE,
                text=said,
                unmodified_text=said,
                is_auto_repeat=again,
            )
        )
        if said:
            self.view.fire_key_event(event(ul.KeyEventType.CHAR))
        self.ups.append((time.monotonic() + 0.12, code, event(ul.KeyEventType.KEY_UP)))

    # --- what the block says ---

    def listen(self) -> None:
        if not self.view.is_ready:
            return
        for m in json.loads(self.run("typeof heard === 'undefined' ? '[]' : JSON.stringify(heard.splice(0))")):
            kind = m.get("type")
            if kind == "ready" and not self.begun:
                self.begun = True
                waiting, self.waiting = self.waiting, []
                for w in waiting:
                    self.hear(w)
            elif kind == "height" and isinstance(m.get("height"), (int, float)):
                self.tell({"is": "height", "height": m["height"]})
            elif kind == "error" and str(m.get("text")).startswith("Script error"):
                self.tell({"is": "error", "text": (self.wrong or "Script error.")[:20_000]})
            elif kind in ("error", "send", "link", "picture"):
                self.tell({"is": kind, "text": str(m.get("text") or m.get("url") or m.get("src") or "")[:20_000]})

    # --- pictures ---

    def show(self) -> None:
        now = time.monotonic()
        if not self.begun or not self.free or now - self.drawn < SHOWN:
            return None
        got = self.view.copy_pixels()
        left, top, right, bottom = got.dirty_bounds
        fresh = not self.old
        if not fresh and (right <= left or bottom <= top):
            return self.settle() if self.rough and now - self.moved > 0.2 else None
        self.view.clear_dirty_bounds()
        whole = Image.frombuffer("RGB", (got.width, got.height), got.data, "raw", "BGRX", got.row_bytes, 1)
        cw, ch = self.cell
        size = self.cols * cw, self.rows * ch
        # A little below and above it too, as making it another size mixes neighbours.
        some = (
            range(self.rows)
            if fresh or whole.size != size
            else range(max(0, top // ch), min(self.rows, (bottom - 1) // ch + 1))
        )
        if whole.size != size:
            whole = whole.resize(
                size, Image.Resampling.BICUBIC if whole.height == size[1] else Image.Resampling.LANCZOS
            )
        if fresh:
            self.old = [b""] * self.rows
        new: dict[int, Image.Image] = {}
        for y in some:
            part = whole.crop((0, y * ch, size[0], (y + 1) * ch))
            if (said := part.tobytes()) != self.old[y]:
                self.old[y], new[y] = said, part
        if not new:
            return None
        quick = len(new) > AT_ONCE and now - self.moved < 1 and not fresh
        self.moved = now
        self.send(new, quick, whole)
        for y, part in new.items():
            self.rough.pop(y, None)
            if quick:
                self.rough[y] = part
        return None

    def settle(self) -> None:
        """Nothing moves any more, so the lines get all their colours, a few at a time."""
        some = dict(list(self.rough.items())[:AT_ONCE])
        for y in some:
            del self.rough[y]
        self.send(some, False, None)

    def send(self, new: dict[int, Image.Image], quick: bool, whole: Image.Image | None) -> None:
        rows = [
            [
                y,
                "" if self.way == "kitty" else "\x1b" + sixel.line(part, quick)[1:],
                base64.b64encode(part.resize((self.cols, 2), Image.Resampling.BOX).tobytes()).decode(),
            ]
            for y, part in new.items()
        ]
        said: dict[str, Any] = {"is": "picture-lines", "cols": self.cols, "rows": self.rows, "lines": rows}
        if self.way == "kitty":
            self.rough = {}
            if whole is None:
                return
            out = io.BytesIO()
            whole.save(out, "PNG", compress_level=1)
            said["png"] = base64.b64encode(out.getvalue()).decode()
        self.free, self.drawn = False, time.monotonic()
        self.tell(said)

    # --- for ever ---

    def go(self) -> None:
        armed = 0.0
        while True:
            now = time.monotonic()
            if now - armed > 1:  # Ends this process when a script does not come back, whatever it holds on to.
                armed = now
                faulthandler.dump_traceback_later(STUCK, exit=True, file=NOWHERE)
                if _memory() > MOST_MEMORY:
                    self.tell({"is": "ended", "text": "It took too much memory."})
                    return
            calm = not self.seen or now - self.moved > 1.5 and not self.ups and not self.rough
            try:
                m = self.heard.get(timeout=0.5 if not self.seen else CALM if calm else FRAME)
                while m is not None:
                    self.hear(m)
                    m = self.heard.get_nowait()
                return
            except queue.Empty:
                pass
            for up in [u for u in self.ups if u[0] <= time.monotonic()]:
                self.ups.remove(up)
                self.view.fire_key_event(up[2])
            if not self.seen and self.begun:
                continue
            self.runtime.update()
            self.runtime.refresh_display()
            self.runtime.render()
            self.listen()
            self.show()


def _memory() -> int:
    try:
        import psutil

        return int(psutil.Process().memory_info().rss)
    except Exception:  # noqa: BLE001 - Then nobody looks.
        return 0


NOWHERE: Any = None


def main() -> None:
    global NOWHERE
    # The engine writes about itself to the usual places, so ours is another one.
    out = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    NOWHERE = open(os.devnull, "w")
    os.dup2(NOWHERE.fileno(), 1)
    os.dup2(NOWHERE.fileno(), 2)

    def tell(m: dict[str, Any]) -> None:
        out.write(json.dumps(m) + "\n")
        out.flush()

    heard: queue.Queue[dict[str, Any] | None] = queue.Queue()
    lines = io.TextIOWrapper(sys.stdin.buffer, "utf-8")
    first = json.loads(lines.readline())

    def read() -> None:
        with contextlib.suppress(ValueError, OSError):
            for line in lines:
                heard.put(json.loads(line))
        heard.put(None)
        time.sleep(2)
        os._exit(0)  # The app is gone, and this did not notice.

    threading.Thread(target=read, daemon=True).start()
    try:
        Engine(tell, heard, first).go()
    except Exception as error:  # noqa: BLE001 - Whatever it is, the app says so and goes on.
        with contextlib.suppress(OSError):
            tell({"is": "ended", "text": f"{type(error).__name__}: {error}"[:300]})
    with contextlib.suppress(OSError):
        out.flush()
    os._exit(0)  # Leaving in the usual way takes the engine a while.


if __name__ == "__main__":
    from tui import sixel

    main()
