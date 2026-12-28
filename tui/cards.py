"""Cards of plugins, such as Forge's image card: what stands in a reply in place of their code, and the page where one is filled in.

The plugin says what a card holds (server/panels.py). Here it is only drawn. What was changed and which button was pressed goes back, and the plugin works out what comes of it.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, unquote

from textual import events, work
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.content import Content
from textual.style import Style
from textual.widget import Widget
from textual.widgets import Static

from .chat import Message, clean, one_line
from .client import Failed
from .commands import Command
from .fences import wanted
from .pages import Hint, Page, Paging
from .pictures import Gallery, Picture, Shown, of_extra, of_message
from .windows import Line, Palette, Write

TONES = {"": "$ink", "muted": "$muted", "bad": "$danger", "good": "$good"}
MARKS = {"added": "$good", "gone": "$danger strike", "name": "$accent", "special": "$code-n"}
KEEP = object()


def shown_number(n: Any) -> str:
    return f"{n:g}" if isinstance(n, float) else str(n)


def stepped(f: dict[str, Any], way: int) -> Any:
    """The value one step further, or KEEP."""
    if f["kind"] == "switch":
        return not f["value"]
    if f["kind"] == "picture":  # The first one counts most, so another becomes the first.
        have = list(f["value"] or [])
        return have[way:] + have[:way] if len(have) > 1 else KEEP
    if f["kind"] in ("choice", "tabs"):
        values = [o["value"] for o in f.get("options") or [] if not o.get("off")]
        if not values:
            return KEEP
        at = values.index(f["value"]) + way if f["value"] in values else 0
        return values[at] if 0 <= at < len(values) and values[at] != f["value"] else KEEP
    if f["kind"] == "number":
        low, high = f.get("min"), f.get("max")
        size = f.get("step") or (1 if f.get("whole") else 0.05 if low is not None and high is not None and high - low <= 2 else 0.1 if low is not None and high is not None and high - low <= 10 else 0.5)
        begin = next((v for v in (f["value"], f.get("usual"), low) if isinstance(v, (int, float)) and not isinstance(v, bool)), 0)
        to = round(begin + way * size, 6)
        to = max(low, to) if low is not None else to
        to = min(high, to) if high is not None else to
        return KEEP if to == f["value"] else int(to) if f.get("whole") else to
    return KEEP


def number_in(text: str, f: dict[str, Any]) -> tuple[Any, str]:
    """What was typed as a number, or what is wrong with it."""
    if not text.strip():
        return "" if f.get("empty") else None, ""
    try:
        n = float(text.strip().replace(",", "."))
        if n != n or abs(n) == float("inf") or f.get("whole") and n != int(n):
            raise ValueError
    except ValueError:
        return KEEP, "This needs a whole number." if f.get("whole") else "This needs a number."
    low, high = f.get("min"), f.get("max")
    if low is not None and n < low or high is not None and n > high:
        return KEEP, f"From {shown_number(low)} to {shown_number(high)}." if low is not None and high is not None else f"At least {shown_number(low)}." if low is not None and n < low else f"At most {shown_number(high)}."
    return int(n) if n == int(n) else n, ""


class Row(Static):
    """One line of a card: a text, a field or a button."""

    def __init__(self, item: tuple[str, dict[str, Any]]):
        super().__init__(classes="card-row")
        self.item = item

    @property
    def usable(self) -> bool:
        kind, what = self.item
        return kind in ("field", "action") or what["kind"] == "tabs" or bool(what.get("fold")) or what["kind"] == "pictures"

    @property
    def page(self) -> Card:
        return next(a for a in self.ancestors if isinstance(a, Card))

    def on_resize(self) -> None:
        self.page.paint(self)

    def on_click(self, event: events.Click) -> None:
        page = self.page
        event.stop()
        if not self.usable or self.screen.get_selected_text():
            return page.menu(event.screen_offset) if event.button == 3 else None
        page.choose(self)
        if event.button == 3:
            page.menu(event.screen_offset)
        elif event.button == 1:
            option = event.style.meta.get("option")
            page.put(self.item[1], lambda _: option) if option is not None else page.use(self.item, event.style.meta.get("way", 0))


class Card(Page):
    """One card, filled in by arrows and Enter or with the mouse."""

    def __init__(self, place: str, message: str, one: dict[str, Any]):
        super().__init__(one["panel"]["title"] if one["panel"] else "Card", place)
        self.message, self.one = message, one
        self.unfolded: set[str] = set()
        self.at: tuple[str, str] | None = None  # Which row or picture is chosen, by its name, as rows come and go.
        self.all: list[Shown] = []
        self.busy: dict[str, dict[str, Any]] = {}
        self.said: Any = None
        self.lock = asyncio.Lock()
        self.pressing = False

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="page-body"):
            yield Static(classes="card-now")
            yield Gallery([])
        yield Hint()

    def on_mount(self) -> None:
        self.run_worker(self.draw(), group="draw", exclusive=True)
        super().on_mount()
        self.set_interval(1.0, self.look)

    def target(self) -> Widget:
        return self.query_one(VerticalScroll)

    @property
    def path(self) -> str:
        return f"/messages/{self.message}/panels/{quote(self.one['id'], safe='')}"

    @property
    def extras(self) -> list[dict[str, Any]]:
        m = next((m for m in self.app.chat.path if m["id"] == self.message), None)  # type: ignore[attr-defined]
        return [e for e in (m or {}).get("extras") or [] if str(e.get("source") or "").startswith(self.one["scope"])]

    # --- what the server says ---

    def look(self) -> None:
        """What was started shows by itself: the chat already gets it."""
        now = [(e["id"], e["status"], len(e.get("images") or [])) for e in self.extras]
        if now != self.said:
            self.said = now
            self.load(quiet=True)
        elif any(s == "running" for _, s, _ in now):
            self.progress()

    @work(exclusive=True, group="load")
    async def load(self, quiet: bool = False) -> None:
        app: Any = self.app
        try:
            found = (await app.client.call("GET", f"/messages/{self.message}/panels"))["panels"]
        except Failed as error:
            if error.code == 404:
                return app.leave(self)
            return None if quiet else app.tell(error, bad=True)
        app.keep_cards(self.message, found)
        if one := next((c for c in found if c["id"] == self.one["id"]), None):
            await self.take(one)
        else:
            app.tell("This card is not there any more.")
            app.leave(self)

    @work(exclusive=True, group="progress")
    async def progress(self) -> None:
        try:
            self.busy = await self.app.client.call("GET", f"/messages/{self.message}/progress")  # type: ignore[attr-defined]
        except Failed:
            return
        self.say_busy()

    async def take(self, one: dict[str, Any]) -> None:
        self.one = one
        self.app.keep_card(self.message, one)  # type: ignore[attr-defined]
        if one["panel"] and self.title != one["panel"]["title"]:
            self.title = one["panel"]["title"]
            self.app.say_path()  # type: ignore[attr-defined]
        await self.draw()

    # --- drawing ---

    def items(self) -> list[tuple[str, dict[str, Any]]]:
        panel, out, hidden = self.one["panel"], [], False
        if not panel:
            return [("element", {"kind": "text", "text": self.one.get("error") or "The plugin could not show this.", "tone": "bad"})]
        if panel.get("problem"):
            out.append(("element", {"kind": "text", "text": panel["problem"], "tone": "bad"}))
        for one in panel.get("body") or []:
            if one["kind"] == "heading":
                hidden = bool(one.get("fold")) and one["text"] not in self.unfolded
            elif hidden:
                continue
            out.append(("element" if one["kind"] in ("facts", "pictures", "tabs", "heading") or one["kind"] == "text" and "name" not in one else "field", one))
        return out + [("action", {**a, "kind": "button"}) for a in panel.get("actions") or [] if not a.get("more") and not panel.get("problem")]

    @staticmethod
    def name_of(item: tuple[str, dict[str, Any]]) -> tuple[str, str]:
        kind, what = item
        return (kind, what["id"]) if kind == "action" else (kind, f"{what.get('name') or what.get('text') or what['kind']}\0{what.get('part', '')}")

    async def draw(self) -> None:
        if not self.is_attached or not (body := next(iter(self.query(VerticalScroll)), None)):
            return
        items, rows, now = self.items(), list(self.query(Row)), self.query_one(".card-now", Static)
        if len(items) > len(rows):
            new = [Row(i) for i in items[len(rows):]]
            await body.mount_all(new, before=now)
            rows += new
        for row in rows[len(items):]:
            await row.remove()
        for row, item in zip(rows, items):
            row.item = item
        self.all = [s for e in reversed(self.extras) if e["status"] != "running" for s in of_extra(e, self.message, failed=True)]
        await self.query_one(Gallery).show(self.all)
        if not self.chosen_row() and not self.chosen_picture():
            first = next((r for r in rows[:len(items)] if r.usable), None)
            self.at = self.name_of(first.item) if first else None
        self.say()
        self.say_busy()

    def say_busy(self) -> None:
        if not (found := self.query(".card-now")):
            return
        lines = []
        for e in self.extras:
            if e["status"] == "running":
                how = self.busy.get(e["id"]) or {}
                share = how.get("share")
                lines.append(Content.assemble((f"{self.app.signs['run']} ", "$accent"), one_line(e.get("label") or e["title"], 60), (f"  {share:.0%}" if isinstance(share, (int, float)) else "", "$accent"), (f"  {one_line(how.get('note') or 'Being made', 80)}", "$muted")))  # type: ignore[attr-defined]
        found.first(Static).display = bool(lines)
        found.first(Static).update(Content("\n").join(lines))

    def rows(self) -> list[Row]:
        return [r for r in self.query(Row) if r.usable]

    def chosen_row(self) -> Row | None:
        return next((r for r in self.rows() if self.name_of(r.item) == self.at), None)

    def chosen_picture(self) -> Shown | None:
        return next((s for s in self.all if ("picture", s.url or s.extra) == self.at), None)

    def paint(self, row: Row) -> None:
        kind, what = row.item
        width = max(12, row.content_size.width or self.size.width - 6)
        on = self.name_of(row.item) == self.at and row.usable
        row.set_class(on, "chosen")
        row.set_class(self.leads(row), "leads")
        row.update(self.button(what, width) if kind == "action" else self.field(what, width, on) if kind == "field" else self.element(what, width))

    def leads(self, row: Row) -> bool:
        """Whether a new part begins with it, which has a line of room above."""
        rows = list(self.query(Row))
        before, kind = rows[max(0, rows.index(row) - 1)], lambda r: "action" if r.item[0] == "action" else r.item[1]["kind"] if r.item[1]["kind"] in ("heading", "facts") else ""
        return before is not row and kind(row) != "" and kind(before) != kind(row)

    def button(self, a: dict[str, Any], width: int) -> Content:
        """On one line. All of its hint is below the page when it is chosen."""
        letter = next((k for k, x in self.letters().items() if x["id"] == a["id"]), "")
        style = "$muted" if a.get("off") else "$danger" if a.get("danger") else "$accent bold" if a.get("main") else "$ink"
        said = Content.assemble(("[ ", "$muted"), (one_line(a["label"], 80), style), (" ]", "$muted"), (f"  {letter.upper()}" if letter else "", "$accent"), (f"  {one_line(a.get('off') or a.get('hint') or '', 200)}", "$muted"))
        return said.truncate(width, ellipsis=True)

    def element(self, e: dict[str, Any], width: int) -> Content:
        signs = self.app.signs  # type: ignore[attr-defined]
        if e["kind"] == "heading":
            fold = f"{'▾' if e['text'] in self.unfolded else '▸'} " if e.get("fold") else ""
            return Content.styled((fold if signs["sep"] != "-" else fold.replace("▾", "-").replace("▸", "+")) + one_line(e["text"], 200), "$ink bold")
        if e["kind"] == "facts":
            return Content.styled(f"  {signs['sep'].strip()}  ", "$muted").join([Content.assemble((f"{one_line(str(k), 60)} ", "$muted"), one_line(str(v), 300)) for k, v in (e.get("facts") or {}).items()])
        if e["kind"] == "pictures":
            return Content.styled("   ".join(f"{signs['picture']} {one_line(p['label'] or p['tag'], 60)}" for p in e.get("pictures") or []) or "No pictures", "$muted")
        if e["kind"] == "tabs":
            return Content("   ").join([Content.styled(one_line(o["label"], 40), "$muted strike" if o.get("off") else "$accent bold underline" if o["value"] == e["value"] else "$muted").stylize(Style.from_meta({"option": o["value"]})) + Content.styled(f" ({one_line(o['hint'], 40)})" if o.get("hint") else "", "$muted") for o in e.get("options") or []])
        text = Content(e.get("text", ""))  # Marks count the letters as they came, so it is cleaned piece by piece.
        out, last, tone = Content(""), 0, TONES.get(e.get("tone", ""), "$ink")
        for start, end, mark in sorted(e.get("marks") or []):
            if start >= last:
                out += Content.styled(clean(text.plain[last:start]), tone) + Content.styled(clean(text.plain[start:end]), MARKS.get(mark, tone))
                last = end
        out += Content.styled(clean(text.plain[last:]), tone)
        return Content.styled(f"{one_line(e['label'], 60)}\n", "$muted") + out if e.get("label") else out

    def field(self, f: dict[str, Any], width: int, on: bool) -> Content:
        value, kind, usual = f["value"], f["kind"], f.get("usual")
        labels = {o["value"]: o["label"] for o in f.get("options") or []}
        grey = "$muted" if f.get("off") else "$ink"
        nothing = one_line(str(shown_number(usual) if usual not in (None, "") else f.get("placeholder") or "Empty"), 200)
        if kind == "switch":
            said = Content.styled("on" if value else "off", "$muted" if f.get("off") else "$accent" if value else "$ink")
        elif kind in ("choice", "number"):
            option = next((o for o in f.get("options") or [] if o["value"] == value), {})
            text = one_line(labels.get(value, str(value or "")), 200) if kind == "choice" else "" if value in (None, "") else shown_number(value)
            said = Content.styled(text or nothing, grey if text else "$muted") + Content.styled(f"  {one_line(option.get('hint', ''), 60)}" if option.get("hint") else "", "$muted")
            if on and not f.get("off"):
                back, on_ = ("‹ ", " ›") if self.app.signs["sep"] != "-" else ("< ", " >")  # type: ignore[attr-defined]
                said = Content.styled(back, "$accent").stylize(Style.from_meta({"way": -1})) + said + Content.styled(on_, "$accent").stylize(Style.from_meta({"way": 1}))
        elif kind in ("choices", "picture"):
            text = ", ".join(one_line(labels.get(v, str(v)), 80) for v in value or [])
            said = Content.styled(text or "None", grey if text else "$muted")
            if on and kind == "picture" and len(value or []) > 1 and not f.get("off"):
                said += Content.styled("  first ›" if self.app.signs["sep"] != "-" else "  first >", "$accent").stylize(Style.from_meta({"way": 1}))  # type: ignore[attr-defined]
        else:
            text = clean(str(value or "")).strip("\n")
            said = Content.styled(text or nothing, grey if text else "$muted")
        label, wide = one_line(f["label"], 60), min(24, max([Content(one_line(x["label"], 60)).cell_length for k, x in self.items() if k == "field"] or [0]))
        if kind == "long" or width < 44:
            out = Content.styled(label + "\n", "$muted") + Content("\n").join([Content("  ") + part for line in said.split("\n") for part in (line.wrap(width - 2) or [line])])
        else:
            out = Content.styled(Content(label).truncate(wide, ellipsis=True, pad=True).plain + "  ", "$muted") + said
        if f.get("problem"):
            out += Content.styled(f"\n  {one_line(f['problem'], 400)}", "$danger")
        return out

    def say(self) -> None:
        for row in self.query(Row):
            self.paint(row)
        picture, row = self.chosen_picture(), self.chosen_row()
        for tile in self.query(Picture):
            tile.choose(tile.shown == picture)
        words, first = [], ""
        if picture:
            words = [(c.keys, w, c.id) for c in self.commands() if (w := {"open": "large", "name": "name it", "attach": "attach", "save": "save"}.get(c.id))]
            first = f"{picture.name}  {one_line(picture.note or picture.about, 300)}"
        elif row:
            kind, what = row.item
            first = one_line(what.get("off") or what.get("hint") or "", 300)
            words = [("Enter", "press" if kind == "action" else "open" if what["kind"] in ("heading", "pictures") else "turn" if what["kind"] == "switch" else "change", "use")]
            if what["kind"] in ("choice", "number", "tabs"):
                words.append(("← →", "step", "step"))
            elif what["kind"] == "picture" and len(what["value"] or []) > 1:
                words.append(("← →", "another first", "step"))
            if kind == "field" and not what.get("off"):
                words.append(("Z", "as it was", "reset"))
        main = next(((k.upper(), one_line(a["label"], 30).lower(), f"press {a['id']}") for k, a in self.letters().items() if a.get("main") and not a.get("off")), None)
        self.query_one(Hint).show([*words, *([main] if main else [])], first)

    # --- moving ---

    def choose(self, row: Row) -> None:
        self.at = self.name_of(row.item)
        self.say()

    def pick(self, shown: Shown) -> None:
        self.at = ("picture", shown.url or shown.extra)
        self.say()

    def step(self, by: int) -> None:
        """Through the rows, and then through the pictures below them."""
        rows, tiles = self.rows(), list(self.query(Picture))
        all: list[Widget] = [*rows, *tiles]
        if not all:
            return
        here = self.chosen_row() or next((t for t in tiles if t.shown == self.chosen_picture()), None)
        at = all.index(here) + by if here in all else 0
        to = all[max(0, min(len(all) - 1, at))]
        self.pick(to.shown) if isinstance(to, Picture) else self.choose(to)  # type: ignore[arg-type]
        self.call_after_refresh(to.scroll_visible, animate=False)

    def key(self, key: str) -> bool:
        row = self.chosen_row()
        if key in ("up", "down", "home", "end"):
            self.step({"up": -1, "down": 1, "home": -9999, "end": 9999}[key])
        elif key in ("left", "right"):
            if row and row.item[0] != "action" and row.item[1]["kind"] in ("choice", "number", "tabs", "switch", "picture"):
                self.put(row.item[1], lambda f: stepped(f, -1 if key == "left" else 1))
            elif self.chosen_picture():
                self.step(-1 if key == "left" else 1)
        elif key in ("pageup", "pagedown"):
            self.query_one(VerticalScroll).scroll_relative(y=(1 if key == "pagedown" else -1) * max(1, self.size.height - 6), animate=False)
        elif key in ("enter", "space") and row:
            self.use(row.item)
        else:
            return False
        return True

    # --- changing ---

    def now(self, f: dict[str, Any]) -> dict[str, Any] | None:
        """The same field as it is by now."""
        return next((x for x in (self.one["panel"] or {}).get("body") or [] if x.get("name") == f.get("name") and x.get("part") == f.get("part")), None)

    def put(self, f: dict[str, Any], change: Callable[[dict[str, Any]], Any], then: Callable[[], Any] | None = None) -> None:
        """One change after the other, each from what counts then."""
        if f.get("off"):
            return self.app.tell(f["off"])  # type: ignore[attr-defined]

        async def go() -> None:
            async with self.lock:
                now = self.now(f)
                if now is None or (value := change(now)) is KEEP:
                    return
                body = {f["name"]: {f["part"]: value} if f.get("part") else value}
                if (one := await self.app.ask("PATCH", self.path, {"state": body})) and self.is_attached:  # type: ignore[attr-defined]
                    await self.take(one)
                    if then:
                        then()

        self.app.run_worker(go())  # Also when the page closes meanwhile.

    def use(self, item: tuple[str, dict[str, Any]], way: int = 0) -> None:
        """Enter, or a click."""
        app: Any = self.app
        kind, f = item
        if kind == "action":
            return self.press(f)
        if way:
            return self.put(f, lambda now: stepped(now, way))
        what, label = f["kind"], one_line(f.get("label", ""), 80)
        if what == "heading":
            self.unfolded ^= {f["text"]}
            self.run_worker(self.draw(), group="draw", exclusive=True)
        elif what == "pictures":
            shown = [Shown(p["url"], one_line(p["label"] or p["tag"], 80), one_line(p["tag"], 90)) for p in f.get("pictures") or [] if p.get("url")]
            if shown:
                app.push_screen(app.viewer_of(shown))
        elif f.get("off"):
            app.tell(f["off"])
        elif what == "switch":
            self.put(f, lambda now: not now["value"])
        elif what in ("choice", "tabs"):
            rows = [Command(f"o {o['value']}", one_line(o.get("group", ""), 60), one_line(o["label"], 200), lambda v=o["value"]: self.put(f, lambda _: v), hint=one_line(o.get("hint", ""), 60), on=o["value"] == f["value"] or None, off=o.get("off", "")) for o in f.get("options") or []]
            if f.get("other"):
                own = "" if any(o["value"] == f["value"] for o in f.get("options") or []) else str(f["value"] or "")
                rows.append(Command("other", "", "Something else…", lambda: self.line(f, label, own)))
            app.push_screen(Palette(rows, title=label or "Choose"), lambda c: app.start(c) if c else None)
        elif what in ("choices", "picture"):
            self.several(f, label)
        elif what == "long":
            def check(text: str) -> str:
                return f"At most {f['limit']:,} letters." if f.get("limit") and len(text) > f["limit"] else ""

            app.push_screen(Write(label, str(f["value"] or ""), [("save", "Save")], check=check, ending=".txt", empty=True), lambda got: self.put(f, lambda now: KEEP if got[1] == (now["value"] or "") else got[1]) if got else None)
        else:
            self.line(f, label, "" if f["value"] is None else shown_number(f["value"]) if what == "number" else str(f["value"]))

    def line(self, f: dict[str, Any], label: str, text: str) -> None:
        number = f["kind"] == "number"

        def check(said: str) -> str:
            return number_in(said, f)[1] if number else f"At most {f['limit']} letters." if f.get("limit") and len(said) > f["limit"] else ""

        usual = f.get("usual")
        placeholder = one_line(f.get("placeholder") or (f"As usual: {shown_number(usual)}" if usual not in (None, "") else ""), 100)
        self.app.push_screen(Line(label, text, placeholder, check=check, empty=True), lambda said: self.put(f, lambda _: number_in(said, f)[0] if number else said) if said is not None else None)

    def several(self, f: dict[str, Any], label: str) -> None:
        """A list where each can be on or off. It comes back after each one, until Esc."""
        app: Any = self.app
        if not (now := self.now(f)):
            return
        have = list(now["value"] or [])
        if f["kind"] == "picture":
            seen = {s.tag: s for m in app.chat.path for s in of_message(m) if s.tag}
            options = [{"value": tag, "label": f"#{tag}", "hint": s.name} for tag, s in reversed(seen.items())]
            options += [{"value": v, "label": f"#{v}"} for v in have if v not in seen]
        else:
            options = now.get("options") or []
        if not options:
            return app.tell("There are no pictures in this chat.")
        most = now.get("most") or 0

        def turn(value: str) -> None:
            def change(x: dict[str, Any]) -> Any:
                old = list(x["value"] or [])
                if value in old:
                    return [v for v in old if v != value]
                if most > 1 and len(old) >= most:
                    app.tell(f"At most {most}. Take one out first.")
                    return KEEP
                return [value] if most == 1 else [*old, value]

            self.put(f, change, then=lambda: self.several(f, label) if most != 1 else None)

        if f["kind"] == "picture":  # In their order, those that are in it first.
            options = sorted(options, key=lambda o: have.index(o["value"]) if o["value"] in have else len(have))
        rows = [Command(f"o {o['value']}", one_line(o.get("group", ""), 60), (f"{have.index(o['value']) + 1}. " if f["kind"] == "picture" and o["value"] in have else "") + one_line(o["label"], 200), lambda v=o["value"]: turn(v), hint=one_line(o.get("hint", ""), 60), on=o["value"] in have, off=o.get("off", "")) for o in options]
        app.push_screen(Palette(rows, title=label, note=f"At most {most}" if most > 1 else ""), lambda c: app.start(c) if c else None)

    # --- the buttons ---

    def letters(self) -> dict[str, dict[str, Any]]:
        """A letter for each button, out of its own words. The others belong to the page."""
        out: dict[str, dict[str, Any]] = {}
        for a in (self.one["panel"] or {}).get("actions") or []:
            if letter := next((c for c in a["label"].lower() if c in "bcdefghijklpqrtuvwy" and c not in out), None):
                out[letter] = a
        return out

    def press(self, a: dict[str, Any], said: str | None = None, sure: bool = False) -> None:
        app: Any = self.app
        if a.get("off"):
            return app.tell(a["off"])
        if a.get("asks") and said is None:
            return app.push_screen(Line(one_line(a["asks"], 200)), lambda text: self.press(a, text, sure) if text else None)
        if a.get("danger") and not sure:
            return app.sure(f"{one_line(a['label'], 80)}?", one_line(a.get("hint", ""), 300), one_line(a["label"], 80), lambda: self.press(a, said, True))
        if self.pressing:
            return app.tell("The last button is still at work.")
        self.pressing, chat = True, app.chat_id

        async def go() -> None:
            try:
                async with self.lock:  # After the changes that are on their way.
                    pass
                if said:  # A model can be asked for it, which takes a while. The card can be used meanwhile.
                    app.tell(f"{one_line(a['label'], 60)}: at work")
                got = await app.ask("POST", f"{self.path}/press", {"action": a["id"], **({"said": said} if said is not None else {})}, wait=900)
            finally:
                self.pressing = False
            if not got:
                return
            if self.is_attached:  # Something may have been changed since, so it is asked again.
                self.load(quiet=True)
            begun = got["started"]
            app.tell(got["note"] or (f"{one_line(a['label'], 60)}: {len(begun)} started" if len(begun) > 1 else f"{one_line(a['label'], 60)}: started" if begun else "Done"))
            if chat != app.chat_id:
                return
            for one in begun:
                if one.get("attach") == "reference":
                    app.put_in(f"#{one['tag']}")
                elif one.get("attach"):
                    app.attach_made({"message": self.message, "extra": one["extra"], "tag": one["tag"], "label": self.title})
            if got["write"]:
                app.put_in(clean(got["write"]))
            if got["send"]:
                app.send(got["send"][0], context=got["send"][1])

        app.run_worker(go())

    def commands(self) -> list[Command]:
        app: Any = self.app
        out, row, picture = [], self.chosen_row(), self.chosen_picture()
        if picture and picture.url:
            out += [Command("open", "Picture", "Large", lambda: app.show_pictures(picture), keys="Enter"), Command("save", "Picture", "Save…", lambda: app.save_picture(picture), keys="S")]
            if picture.tag:
                out[1:1] = [Command("name", "Picture", "Name it in your message", lambda: app.put_in(f"#{picture.tag}"), keys="N"), Command("attach", "Picture", "Attach", lambda: app.attach_made({"message": self.message, "extra": picture.extra, "tag": picture.tag, "label": picture.name}), keys="A")]
        elif row and row.item[0] == "field":
            f = row.item[1]
            name = one_line(f["label"], 60)
            out += [Command("use", name, "Change", lambda: self.use(row.item), keys="Enter", off=f.get("off", "")), Command("reset", name, "Back to what it was", lambda: self.put(f, lambda _: None), keys="Z", off=f.get("off", ""))]
            if f["kind"] == "picture" and len(f["value"] or []) > 1:
                out.append(Command("turn", name, "Put another one first", lambda: self.put(f, lambda now: stepped(now, 1)), keys="→", off=f.get("off", "")))
            if f.get("empty"):
                out.append(Command("empty", name, "Empty it", lambda: self.put(f, lambda _: ""), off=f.get("off", "")))
        elif row and row.item[0] == "element":
            out.append(Command("use", "", "Open", lambda: self.use(row.item), keys="Enter"))
        elif row:
            out.append(Command("use", "Buttons", one_line(row.item[1]["label"], 80), lambda: self.use(row.item), keys="Enter"))
        given, off = {a["id"]: k.upper() for k, a in self.letters().items()}, (self.one["panel"] or {}).get("problem", "")
        out += [Command(f"press {a['id']}", "Buttons", one_line(a["label"], 80), lambda a=a: self.press(a), hint=one_line(a.get("hint", ""), 80), keys=given.get(a["id"], ""), off=a.get("off") or off) for a in (self.one["panel"] or {}).get("actions") or [] if not (row and row.item[0] == "action" and row.item[1]["id"] == a["id"])]
        running = [e for e in self.extras if e["status"] == "running"]
        out += [Command(f"stop {e['id']}", "Card", f"Stop {one_line(e.get('label') or e['title'], 60)}", lambda e=e: app.do("POST", f"/messages/{self.message}/extras/{e['id']}/stop")) for e in running]
        return [*out, Command("browser", "Card", "Open the chat in the browser", app.browse, keys="O")]

    def menu(self, at: Any) -> None:
        self.app.page_menu(at)  # type: ignore[attr-defined]


class Carding(Paging):
    """The part of Terminal that knows the cards of the open chat."""

    def _begin_cards(self: Any) -> None:
        self.cards: dict[str, tuple[str, list[dict[str, Any]]]] = {}  # By message: what it was asked for, and what came.

    @property
    def card_labels(self: Any) -> set[str]:
        return {str(x).lower() for p in self.plugins if p.get("enabled") and p.get("ready") for x in (p.get("panels") or {}).get("labels") or []}

    def cards_of(self: Any, message: Message) -> list[dict[str, Any]]:
        """Those that are known. Asks for them when that was not done yet, and the message is drawn again then."""
        labels = self.card_labels
        if not wanted(message, labels):
            return []
        # Not the state: it is not told anew when it changes, and the page asks itself.
        mark = f"{sorted(labels)} {hash(json.dumps(message['parts'], sort_keys=True, default=str))}"
        known = self.cards.get(message["id"])
        if not known or known[0] != mark:
            self.cards[message["id"]] = (mark, known[1] if known else [])
            self.run_worker(self._ask_cards(message["id"], mark))
        return self.cards[message["id"]][1]

    async def _ask_cards(self: Any, id: str, mark: str) -> None:
        try:
            found = (await self.client.call("GET", f"/messages/{id}/panels"))["panels"]
        except Failed:  # Their code stays, and an older server has none.
            return
        if (self.cards.get(id) or ("",))[0] == mark:
            self.keep_cards(id, found)

    def keep_cards(self: Any, id: str, found: list[dict[str, Any]]) -> None:
        if (known := self.cards.get(id)) and known[1] != found:
            self.cards[id] = (known[0], found)
            self.dirty.add(id)
            self.redraw.set()

    def keep_card(self: Any, id: str, one: dict[str, Any]) -> None:
        if known := self.cards.get(id):
            self.keep_cards(id, [one if c["id"] == one["id"] else c for c in known[1]])

    def open_card(self: Any, message: str, id: str) -> None:
        if one := next((c for c in (self.cards.get(message) or ("", []))[1] if c["id"] == id), None):
            self.back_to(0)
            self.go(Card(self.workspace_id, message, one))
        else:
            self.tell("This card is not there any more.")

    def card_link(self: Any, message: str, href: str) -> None:
        self.open_card(message, unquote(href.removeprefix("card:")))

    def action_open_card(self: Any, message: str, n: int) -> None:
        cards = (self.cards.get(message) or ("", []))[1]
        if n < len(cards):
            self.open_card(message, cards[n]["id"])

    def card_commands(self: Any, message: str) -> list[Command]:
        return [Command(f"card {n}", "", one_line(c["panel"]["title"] if c["panel"] else "Card", 100), lambda c=c: self.open_card(message, c["id"]), hint=one_line((c["panel"] or {}).get("about", ""), 60)) for n, c in enumerate((self.cards.get(message) or ("", []))[1])]

    @work(exclusive=True, group="cards")
    async def open_cards(self: Any) -> None:
        """The last card of the chat, or a list when there are several."""
        if isinstance(self.page, Card):
            return self.back_to(0)
        labels, chat = self.card_labels, self.chat_id
        mine = [m for m in reversed(self.chat.path) if wanted(m, labels)][:20]
        for m in mine:
            self.cards_of(m)
            if not self.cards[m["id"]][1]:
                await self._ask_cards(m["id"], self.cards[m["id"]][0])
        if chat != self.chat_id:
            return
        found = [c for m in mine for c in reversed(self.card_commands(m["id"]))]
        if not found:
            return self.tell("There are no cards in this chat.")
        if len(found) == 1:
            return self.start(found[0])
        for n, c in enumerate(found):
            c.id = f"card {n}"
        self.push_screen(Palette(found, title="Cards of this chat"), lambda c: self.start(c) if c else None)
