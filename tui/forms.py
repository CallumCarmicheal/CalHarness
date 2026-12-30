"""A page of fields, switches, choices, buttons and rows that lead on, by arrows and Enter or with the mouse. The settings, tools, tasks and links are such pages, and the cards of plugins.

What stands on it is a list of dicts. Those of the fields are the ones of server/panels.py, so that a card of a plugin needs no translation. Only here, a field can also have:
`save`, which is given the new value, `reset`, for the way back, and `note`, a line below it. A row of the kind "link" leads on when it is pressed (`run`). It can be on or off (`switch` and `turn`)
and have commands of its own (`menu`). With `whole` its texts take as many lines as they need.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from textual import events, work
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.content import Content
from textual.style import Style
from textual.widget import Widget
from textual.widgets import Static

from .chat import clean, one_line
from .client import Failed
from .commands import Command
from .pages import Hint, Page
from .pictures import Shown, of_message
from .themes import band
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
        size = f.get("step") or (
            1
            if f.get("whole")
            else 0.05
            if low is not None and high is not None and high - low <= 2
            else 0.1
            if low is not None and high is not None and high - low <= 10
            else 0.5
        )
        begin = next(
            (
                v
                for v in (f["value"], f.get("usual"), f.get("begin"), low)
                if isinstance(v, (int, float)) and not isinstance(v, bool)
            ),
            0,
        )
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
        return (
            KEEP,
            f"From {shown_number(low)} to {shown_number(high)}."
            if low is not None and high is not None
            else f"At least {shown_number(low)}."
            if low is not None and n < low
            else f"At most {shown_number(high)}.",
        )
    return int(n) if n == int(n) else n, ""


class Row(Static):
    """One line: a text, a field, a button or what leads on."""

    def __init__(self, item: tuple[str, dict[str, Any]]):
        super().__init__(classes="card-row")
        self.item = item
        self.n = 0  # Which one it is on the page.

    @property
    def usable(self) -> bool:
        kind, what = self.item
        return (
            kind in ("field", "action", "link")
            or what["kind"] == "tabs"
            or bool(what.get("fold"))
            or what["kind"] == "pictures"
        )

    @property
    def page(self) -> Form:
        return next(a for a in self.ancestors if isinstance(a, Form))

    def on_resize(self) -> None:
        self.page.paint(self)

    def on_enter(self) -> None:
        if name := self.item[1].get("part") if "band" in self.item[1] else "":
            self.page.light(name)

    def on_leave(self) -> None:
        if "band" in self.item[1]:
            self.page.light("")

    def on_click(self, event: events.Click) -> None:
        page = self.page
        event.stop()
        if event.button == 1 and (name := event.style.meta.get("band")) and not self.screen.get_selected_text():
            return page.to_band(name)
        if not self.usable or self.screen.get_selected_text():
            return page.menu(event.screen_offset) if event.button == 3 else None
        page.choose(self)
        if event.button == 3:
            page.menu(event.screen_offset)
        elif event.button == 1:
            option = event.style.meta.get("option")
            if option is not None:
                page.put(self.item[1], lambda _: option)
            elif event.style.meta.get("turn"):
                page.turn(self.item[1])
            else:
                page.use(self.item, event.style.meta.get("way", 0))
        return None


class Form(Page):
    """The page itself. What stands on it comes from `parts`, which is asked again whenever something changed."""

    LABELS = 40  # The widest a label may be beside its value.

    def __init__(self, title: str, place: str):
        super().__init__(title, place)
        self.unfolded: set[str] = set()
        self.at: tuple[str, str] | None = None  # Which row is chosen, by its name, as rows come and go.
        self.all: list[Shown] = []  # Pictures below the rows, of a card.
        self.lock, self.drawing = asyncio.Lock(), asyncio.Lock()
        self.changes = 0
        self.trouble = ""
        self.pressing = False
        self.wide, self.beginning = 0, set[int]()

    arrows = False  # Whether every field shows how it is changed, not only the chosen one.
    active = True  # Whether the keys are here. A card in the chat has them only sometimes.

    def box(self) -> Widget | None:
        """What the rows stand in."""
        return next(iter(self.query(VerticalScroll)), None)

    def lost(self, rows: list[Row]) -> None:
        """What was chosen is gone."""
        first = next((r for r in rows if r.usable), None)
        self.at = self.name_of(first.item) if first else None

    # --- what a page says of itself ---

    def parts(self) -> list[dict[str, Any]]:
        """Elements, fields, links and buttons, in their order."""
        return []

    async def fetch(self) -> None:
        """Asks the server for what `parts` needs. May raise Failed."""

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="page-body"):
            pass
        yield Hint()

    def on_mount(self) -> None:
        self.run_worker(self.draw(), group="draw")
        super().on_mount()

    def target(self) -> Widget:
        return self.query_one(VerticalScroll)

    async def get(self, path: str) -> Any:
        return await self.app.client.call("GET", path)  # type: ignore[attr-defined]

    @work(exclusive=True, group="load")
    async def load(self, quiet: bool = False) -> None:
        before = self.changes
        try:
            await self.fetch()
        except Failed as error:
            self.trouble = str(error)
            if error.code == 423:
                self.app.unlock()  # type: ignore[attr-defined]
            else:
                self.app._lost(error)  # type: ignore[attr-defined]
        else:
            self.trouble = ""
        if before != self.changes:  # It was asked before a change, and would show how things were.
            return self.load(quiet=True)
        await self.draw()
        return None

    # --- drawing ---

    def items(self) -> list[tuple[str, dict[str, Any]]]:
        out: list[tuple[str, dict[str, Any]]] = (
            [("element", {"kind": "text", "text": self.trouble, "tone": "bad"})] if self.trouble else []
        )
        hidden = False
        for one in self.parts():
            if one["kind"] == "heading":
                hidden = bool(one.get("fold")) and one["text"] not in self.unfolded
            elif one["kind"] == "button":  # Those belong to the page, not to the part above them.
                hidden = False
            elif hidden:
                continue
            kind = one["kind"]
            out.append(
                (
                    "action"
                    if kind == "button"
                    else "link"
                    if kind == "link"
                    else "element"
                    if kind in ("facts", "pictures", "tabs", "heading") or kind == "text" and "name" not in one
                    else "field",
                    one,
                )
            )
        return out

    @staticmethod
    def name_of(item: tuple[str, dict[str, Any]]) -> tuple[str, str]:
        kind, what = item
        return (
            (kind, what["id"])
            if kind == "action"
            else (kind, f"{what.get('name') or what.get('text') or what['kind']}\0{what.get('part', '')}")
        )

    async def draw(self) -> None:
        async with self.drawing:
            if not self.is_attached or not (body := self.box()):
                return
            items, rows = self.items(), list(self.query(Row))
            if len(items) > len(rows):
                new = [Row(i) for i in items[len(rows) :]]
                after = next((c for c in body.children if not isinstance(c, Row)), None)
                await (body.mount_all(new, before=after) if after else body.mount_all(new))
                rows += new
            if gone := rows[len(items) :]:
                await body.remove_children(gone)
            for n, (row, item) in enumerate(zip(rows, items)):
                row.item, row.n = item, n
            self.measure(items)
            await self.drawn()
            if not self.chosen_row() and not self.chosen_picture():
                self.lost(rows[: len(items)])
            self.say()

    async def drawn(self) -> None:
        """For what a page has beside its rows."""

    def measure(self, items: list[tuple[str, dict[str, Any]]]) -> None:
        """How wide the labels are, and before which rows there is room."""
        self.wide = min(
            self.LABELS,
            max(
                [
                    Content(one_line(x["label"], 80)).cell_length + 2 * bool(x.get("sign"))
                    for k, x in items
                    if k in ("field", "link")
                ]
                or [0]
            ),
        )
        kinds = [
            "action" if k == "action" else x["kind"] if x["kind"] in ("heading", "facts") else "" for k, x in items
        ]
        self.beginning = {n for n in range(1, len(kinds)) if kinds[n] and kinds[n] != kinds[n - 1]}

    def rows(self) -> list[Row]:
        return [r for r in self.query(Row) if r.usable]

    def chosen_row(self) -> Row | None:
        return next((r for r in self.rows() if self.name_of(r.item) == self.at), None)

    def chosen_picture(self) -> Shown | None:
        return next((s for s in self.all if ("picture", s.url or s.extra) == self.at), None)

    # --- the bands: options whose values stand in a text, each in a colour of its own ---

    under = ""  # The band that the mouse is at.

    @property
    def lit(self) -> str:
        """The band whose words have a background: that below the mouse, or else that of the chosen row."""
        row = self.chosen_row() if self.active and not self.under else None
        return self.under or (row.item[1].get("part", "") if row and "band" in row.item[1] else "")

    def light(self, name: str) -> None:
        if name != self.under:
            self.under = name
            self.paint_bands()

    def paint_bands(self) -> None:
        for row in self.query(Row):
            if row.item[1].get("bands"):
                self.paint(row)

    def to_band(self, name: str) -> None:
        """From a word in the text to the option it came from."""
        if row := next((r for r in self.rows() if "band" in r.item[1] and r.item[1].get("part") == name), None):
            self.choose(row)
            self.call_after_refresh(row.scroll_visible, animate=False)

    def paint(self, row: Row) -> None:
        kind, what = row.item
        width = max(12, row.content_size.width or self.size.width - 6)
        on = self.active and self.name_of(row.item) == self.at and row.usable
        row.set_class(on, "chosen")
        row.set_class(row.n in self.beginning, "leads")
        row.update(
            self.button(what, width)
            if kind == "action"
            else self.link(what, width)
            if kind == "link"
            else self.field(what, width, on or self.arrows)
            if kind == "field"
            else self.element(what, width)
        )

    def button(self, a: dict[str, Any], width: int) -> Content:
        """On one line. All of its hint is below the page when it is chosen."""
        letter = next((k for k, x in self.letters().items() if x["id"] == a["id"]), "")
        style = (
            "$muted"
            if a.get("off")
            else "$danger"
            if a.get("danger") or a.get("tone") == "bad"
            else "$accent bold"
            if a.get("main")
            else "$ink"
        )
        said = Content.assemble(
            ("[ ", "$muted"),
            (one_line(a["label"], 80), style),
            (" ]", "$muted"),
            (f"  {letter.upper()}" if letter else "", "$accent"),
            (f"  {one_line(a.get('off') or a.get('hint') or '', 200)}", "$muted"),
        )
        return said.truncate(width, ellipsis=True)

    def link(self, r: dict[str, Any], width: int) -> Content:
        """Its name, how it stands, and what there is to say about it."""
        sign, colour = r.get("sign") or ("", "")
        if r.get("whole"):
            lines = [
                line.stylize("$muted" if n or r.get("tone") == "muted" else "$ink")
                for n, text in enumerate([r["label"], *(r.get("under") or [])])
                for line in (Content(("  " if n else "") + one_line(text, 2000)).wrap(width - 2) or [Content("")])
            ]
            head = Content.styled(f"{sign} " if sign else "", colour)
            return head + Content("\n").join(lines)
        tone = "$muted" if r.get("off") else TONES[r.get("tone", "")]
        name = Content.assemble((f"{sign} " if sign else "", colour), (one_line(r["label"], 200), tone))
        state = Content("")
        if r.get("switch") is not None:
            state = Content.styled("on " if r["switch"] else "off", "$accent" if r["switch"] else "$muted").stylize(
                Style.from_meta({"turn": True})
            ) + Content("  ")
        value = state + Content.styled(one_line(r.get("value") or "", 400), "$muted")
        if width < 44:
            out = name.truncate(width, ellipsis=True) + (
                Content("\n  ") + value.truncate(width - 2, ellipsis=True) if value.plain.strip() else Content("")
            )
        elif value.plain.strip():
            wide = min(self.wide, width // 2)
            out = (name.truncate(wide, ellipsis=True, pad=True) + Content("  ") + value).truncate(width, ellipsis=True)
        else:
            out = name.truncate(width, ellipsis=True)
        for line in r.get("under") or []:
            out += Content("\n") + Content.styled(
                f"  {' ' * r.get('deep', 0)}{one_line(line, 400)}", "$danger" if r.get("tone") == "bad" else "$muted"
            ).truncate(width, ellipsis=True)
        return out

    def element(self, e: dict[str, Any], width: int) -> Content:
        signs = self.app.signs  # type: ignore[attr-defined]
        if e["kind"] == "heading":
            fold = f"{'▾' if e['text'] in self.unfolded else '▸'} " if e.get("fold") else ""
            return Content.styled(
                (fold if signs["sep"] != "-" else fold.replace("▾", "-").replace("▸", "+")) + one_line(e["text"], 200),
                "$ink bold",
            )
        if e["kind"] == "facts":
            return Content.styled(f"  {signs['sep'].strip()}  ", "$muted").join(
                [
                    Content.assemble((f"{one_line(str(k), 60)} ", "$muted"), one_line(str(v), 300))
                    for k, v in (e.get("facts") or {}).items()
                ]
            )
        if e["kind"] == "pictures":
            return Content.styled(
                "   ".join(
                    f"{signs['picture']} {one_line(p['label'] or p['tag'], 60)}" for p in e.get("pictures") or []
                )
                or "No pictures",
                "$muted",
            )
        if e["kind"] == "tabs":
            return Content("   ").join(
                [
                    Content.styled(
                        one_line(o["label"], 40),
                        "$muted strike"
                        if o.get("off")
                        else "$accent bold underline"
                        if o["value"] == e["value"]
                        else "$muted",
                    ).stylize(Style.from_meta({"option": o["value"]}))
                    + Content.styled(f" ({one_line(o['hint'], 40)})" if o.get("hint") else "", "$muted")
                    for o in e.get("options") or []
                ]
            )
        text = Content(e.get("text", ""))  # Marks count the letters as they came, so it is cleaned piece by piece.
        out, last, tone = Content(""), 0, TONES.get(e.get("tone", ""), "$ink")
        look, lit = self.app.look, self.lit if e.get("bands") else ""  # type: ignore[attr-defined]
        styles = {
            f"band {name}": Style.parse(band(n, look)[name == lit]) + Style.from_meta({"band": name})
            for name, n in (e.get("bands") or {}).items()
        }
        for start, end, mark in sorted(e.get("marks") or []):
            if start >= last:
                out += Content.styled(clean(text.plain[last:start]), tone) + Content.styled(
                    clean(text.plain[start:end]), styles.get(mark) or MARKS.get(mark, tone)
                )
                last = end
        out += Content.styled(clean(text.plain[last:]), tone)
        return Content.styled(f"{one_line(e['label'], 60)}\n", "$muted") + out if e.get("label") else out

    def field(self, f: dict[str, Any], width: int, on: bool) -> Content:
        value, kind, usual = f["value"], f["kind"], f.get("usual")
        labels = {o["value"]: o["label"] for o in f.get("options") or []}
        grey = "$muted" if f.get("off") else "$ink"
        colour = band(f["band"], self.app.look)[0] if "band" in f else ""  # type: ignore[attr-defined]
        nothing = one_line(
            str(shown_number(usual) if usual not in (None, "") else f.get("placeholder") or "Empty"), 200
        )
        if kind == "switch":
            said = Content.styled(
                "on" if value else "off", "$muted" if f.get("off") else "$accent" if value else "$ink"
            )
        elif kind in ("choice", "number"):
            option = next((o for o in f.get("options") or [] if o["value"] == value), {})
            text = (
                one_line(labels.get(value, str(value or "")), 200)
                if kind == "choice"
                else ""
                if value in (None, "")
                else shown_number(value)
            )
            said = Content.styled(text or nothing, (colour or grey) if text else "$muted") + Content.styled(
                f"  {one_line(option.get('hint', ''), 60)}"
                if option.get("hint") and option["hint"] != f.get("hint")
                else "",
                "$muted",
            )
            if on and not f.get("off"):
                back, on_ = ("‹ ", " ›") if self.app.signs["sep"] != "-" else ("< ", " >")  # type: ignore[attr-defined]
                said = (
                    Content.styled(back, "$accent").stylize(Style.from_meta({"way": -1}))
                    + said
                    + Content.styled(on_, "$accent").stylize(Style.from_meta({"way": 1}))
                )
        elif kind in ("choices", "picture"):
            text = ", ".join(one_line(labels.get(v, str(v)), 80) for v in value or [])
            said = Content.styled(text or f.get("none") or "None", grey if text else "$muted")
            if on and kind == "picture" and len(value or []) > 1 and not f.get("off"):
                said += Content.styled("  first ›" if self.app.signs["sep"] != "-" else "  first >", "$accent").stylize(
                    Style.from_meta({"way": 1})
                )  # type: ignore[attr-defined]
        elif kind == "secret":
            said = Content.styled("Set" if value else "Not set", grey if value else "$muted")
        else:
            text = clean(str(value or "")).strip("\n")
            # All of it is in the editor. In a card it is what one came for.
            if self.LABELS > 24 and text.count("\n") > 5:
                text = "\n".join([*text.split("\n")[:5], f"… {text.count(chr(10)) - 4} more lines"])
            said = Content.styled(text or nothing, grey if text else "$muted")
        label, wide = one_line(f["label"], 80), min(self.wide, max(24, width // 2))
        name = Content.styled(label, colour or ("$accent" if f.get("changed") else "$muted"))
        if kind == "long" or width < 44 or self.LABELS > 24 and name.cell_length > wide:
            out = (
                name
                + Content("\n")
                + Content("\n").join(
                    [Content("  ") + part for line in said.split("\n") for part in (line.wrap(width - 2) or [line])]
                )
            )
        else:
            lines = said.wrap(max(8, width - wide - 2)) or [said]
            out = name.truncate(wide, ellipsis=True, pad=True) + Content("  ")
            out += Content("\n" + " " * (wide + 2)).join(lines)  # A long value goes on below where it began.
        if f.get("note"):
            out += Content.styled(f"\n  {one_line(f['note'], 300)}", "$muted")
        if f.get("problem"):
            out += Content.styled(f"\n  {one_line(f['problem'], 400)}", "$danger")
        return out

    def words(self) -> tuple[str, list[tuple[str, str, str]]]:
        """What is said of the chosen row, and what the keys do there."""
        if not (row := self.chosen_row()):
            return "", []
        kind, what = row.item
        words = (
            [
                (
                    "Enter",
                    what.get("does")
                    or (
                        "press"
                        if kind == "action"
                        else "open"
                        if kind == "link" or what["kind"] in ("heading", "pictures")
                        else "turn"
                        if what["kind"] == "switch"
                        else "change"
                    ),
                    "use",
                )
            ]
            if kind != "link" or what.get("run")
            else []
        )
        if kind != "link" and what["kind"] in ("choice", "number", "tabs"):
            words.append(("← →", "step", "step"))
        elif what["kind"] == "picture" and len(what["value"] or []) > 1:
            words.append(("← →", "another first", "step"))
        if kind == "link":
            words += [("Space", "turn off" if what["switch"] else "turn on", "turn")] if what.get("turn") else []
            words += [
                (c.keys, one_line(c.title, 40).rstrip("…").lower(), c.id)
                for c in what.get("menu") or []
                if c.keys and not c.off
            ]
        if kind == "field" and not what.get("off") and self.way_back(what):
            words.append(("Z", "as it was", "reset"))
        return what.get("off") or what.get("hint") or "", words

    def say(self) -> None:
        for row in self.query(Row):
            self.paint(row)
        self.say_hint()

    def say_hint(self) -> None:
        first, words = self.words()
        main = next(
            (
                (k.upper(), one_line(a["label"], 30).lower(), f"press {a['id']}")
                for k, a in self.letters().items()
                if a.get("main") and not a.get("off")
            ),
            None,
        )
        # Before it has one of its own.
        size = self.size if self.size.width else self.app.main.query_one("#main").size  # type: ignore[attr-defined]
        most = max(30, size.width - 4) * (3 if size.height >= 20 else 1) - 10
        if not (hint := next(iter(self.query(Hint)), None)):
            return  # The page is just being closed.
        hint.show(
            [*words, *([main] if main else []), *([("/", "find", "search")] if len(self.rows()) > 12 else [])],
            one_line(first, most),
        )

    # --- moving ---

    def choose(self, row: Row) -> None:
        before, self.at = self.chosen_row(), self.name_of(row.item)
        for one in {before, row} - {None}:
            self.paint(one)  # type: ignore[arg-type]
        self.paint_bands()
        self.say_hint()

    def tiles(self) -> list[Widget]:
        """The pictures below the rows."""
        return []

    def step(self, by: int) -> None:
        all: list[Widget] = [*self.rows(), *self.tiles()]
        self.under = ""  # The keys count now, wherever the mouse was left.
        if not all:
            return
        here = self.chosen_row() or next((t for t in self.tiles() if t.shown == self.chosen_picture()), None)  # type: ignore[attr-defined]
        at = all.index(here) + by if here in all else 0
        to = all[max(0, min(len(all) - 1, at))]
        self.choose(to) if isinstance(to, Row) else self.pick(to.shown)  # type: ignore[attr-defined]
        if at <= 0:  # Then also what stands above the first one.
            self.query_one(VerticalScroll).scroll_home(animate=False)
        self.call_after_refresh(to.scroll_visible, animate=False)

    def pick(self, shown: Shown) -> None:
        self.at = ("picture", shown.url or shown.extra)
        self.say()

    def go_to(self, name: str) -> None:
        """To a row by its name, wherever it is."""
        if row := next((r for r in self.rows() if self.name_of(r.item)[1].split("\0")[0] == name), None):
            self.choose(row)
            self.call_after_refresh(row.scroll_visible, animate=False)

    def find(self) -> None:
        """Any row, by what it is called."""

        def row(r: Any) -> Command:
            what = r.item[1]
            name = self.name_of(r.item)[1].split("\0")[0]
            title = one_line(what.get("label") or what.get("text") or "", 200)
            value = what.get("value") if isinstance(what.get("value"), str) else ""
            words = one_line(f"{what.get('hint', '')} {value}", 500)
            return Command(name, "", title, lambda: self.go_to(name), words=words)

        rows = [row(r) for r in self.rows()]
        self.app.push_screen(
            Palette(rows, title=f"Find in {one_line(self.title, 60)}"), lambda c: self.app.start(c) if c else None
        )  # type: ignore[attr-defined]

    def key(self, key: str) -> bool:
        row = self.chosen_row()
        if key in ("up", "down", "home", "end"):
            self.step({"up": -1, "down": 1, "home": -9999, "end": 9999}[key])
        elif key in ("left", "right"):
            if (
                row
                and row.item[0] not in ("action", "link")
                and row.item[1]["kind"] in ("choice", "number", "tabs", "switch", "picture")
            ):
                self.put(row.item[1], lambda f: stepped(f, -1 if key == "left" else 1))
            elif self.chosen_picture():
                self.step(-1 if key == "left" else 1)
        elif key in ("pageup", "pagedown"):
            self.query_one(VerticalScroll).scroll_relative(
                y=(1 if key == "pagedown" else -1) * max(1, self.size.height - 6), animate=False
            )
        elif key == "space" and row and row.item[0] == "link":
            self.turn(row.item[1])
        elif key in ("enter", "space") and row:
            self.use(row.item)
        elif key == "slash":
            self.find()
        elif row and row.item[0] == "action" and row.item[1].get("key") == key:
            self.press(row.item[1])
        else:
            return False
        return True

    # --- changing ---

    def way_back(self, f: dict[str, Any]) -> bool:
        return bool(f.get("reset"))

    async def save(self, f: dict[str, Any], value: Any) -> bool:
        """Gives a value to whoever keeps it. False when that went wrong, which is said by then."""
        return await f["save"](value) is not None

    def now(self, f: dict[str, Any]) -> dict[str, Any] | None:
        """The same field as it is by now."""
        return next(
            (
                x
                for x in self.parts()
                if x["kind"] not in ("link", "button")
                and x.get("name") == f.get("name")
                and x.get("part") == f.get("part")
            ),
            None,
        )

    def put(
        self, f: dict[str, Any], change: Callable[[dict[str, Any]], Any], then: Callable[[], Any] | None = None
    ) -> None:
        """One change after the other, each from what counts then."""
        if f.get("off"):
            return self.app.tell(f["off"])  # type: ignore[attr-defined]

        async def go() -> bool:
            now = self.now(f)
            return now is not None and (value := change(now)) is not KEEP and await self.save(now, value)

        self.at_once(go, then)
        return None

    def at_once(self, go: Callable[[], Awaitable[Any]], then: Callable[[], Any] | None = None) -> None:
        """Does it after what is on its way, and shows how things are then. Goes on when the page closes meanwhile."""

        async def work() -> None:
            async with self.lock:
                good = await go()
                self.changes += 1
            if self.is_attached:
                await self.draw()
            if good not in (None, False) and then:
                then()

        self.app.run_worker(work())

    def act(
        self,
        method: str,
        path: str,
        body: Any = None,
        said: str = "",
        then: Callable[[], Any] | None = None,
        wait: float = 30,
    ) -> None:  # type: ignore[override]
        """One request, and then the page anew."""

        async def go() -> Any:
            return await self.app.ask(method, path, body, said, wait)  # type: ignore[attr-defined]

        def after() -> None:
            if self.is_attached:
                self.load(quiet=True)
            if then:
                then()

        self.at_once(go, after)

    def turn(self, r: dict[str, Any]) -> None:
        if r.get("off"):
            self.app.tell(r["off"])  # type: ignore[attr-defined]
        elif r.get("turn"):
            r["turn"]()
        elif r.get("run"):
            r["run"]()

    def reset(self, f: dict[str, Any]) -> None:
        if f.get("off"):
            return self.app.tell(f["off"])  # type: ignore[attr-defined]
        self.at_once(f["reset"])
        return None

    def use(self, item: tuple[str, dict[str, Any]], way: int = 0) -> None:
        """Enter, or a click."""
        app: Any = self.app
        kind, f = item
        if kind == "action":
            return self.press(f)
        if kind == "link":
            return app.tell(f["off"]) if f.get("off") else f["run"]() if f.get("run") else self.turn(f)
        if way:
            return self.put(f, lambda now: stepped(now, way))
        what, label = f["kind"], one_line(f.get("label", ""), 80)
        if what == "heading":
            self.unfolded ^= {f["text"]}
            self.run_worker(self.draw(), group="draw")
        elif what == "pictures":
            shown = [
                Shown(p["url"], one_line(p["label"] or p["tag"], 80), one_line(p["tag"], 90))
                for p in f.get("pictures") or []
                if p.get("url")
            ]
            if shown:
                app.push_screen(app.viewer_of(shown))
        elif f.get("off"):
            app.tell(f["off"])
        elif what == "switch":
            self.put(f, lambda now: not now["value"])
        elif what in ("choice", "tabs"):
            rows = [
                Command(
                    f"o {o['value']}",
                    one_line(o.get("group", ""), 60),
                    one_line(o["label"], 200),
                    lambda v=o["value"]: self.put(f, lambda _: v),
                    hint=one_line(o.get("hint", ""), 60),
                    on=o["value"] == f["value"] or None,
                    off=o.get("off", ""),
                )
                for o in f.get("options") or []
            ]
            if f.get("other"):
                own = "" if any(o["value"] == f["value"] for o in f.get("options") or []) else str(f["value"] or "")
                rows.append(Command("other", "", "Something else…", lambda: self.line(f, label, own)))
            app.push_screen(Palette(rows, title=label or "Choose"), lambda c: app.start(c) if c else None)
        elif what in ("choices", "picture"):
            self.several(f, label)
        elif what == "secret":
            app.push_screen(
                Line(label, "", f.get("placeholder", ""), secret=True, empty=True),
                lambda said: self.put(f, lambda _: said) if said is not None else None,
            )
        elif what == "long":

            def check(text: str) -> str:
                return f"At most {f['limit']:,} letters." if f.get("limit") and len(text) > f["limit"] else ""

            app.push_screen(
                Write(label, str(f["value"] or ""), [("save", "Save")], check=check, ending=".txt", empty=True),
                lambda got: (
                    self.put(f, lambda now: KEEP if got[1] == (now["value"] or "") else got[1]) if got else None
                ),
            )
        else:
            self.line(
                f,
                label,
                "" if f["value"] is None else shown_number(f["value"]) if what == "number" else str(f["value"]),
            )
        return None

    def line(self, f: dict[str, Any], label: str, text: str) -> None:
        number = f["kind"] == "number"

        def check(said: str) -> str:
            return (
                f["check"](said)
                if f.get("check")
                else number_in(said, f)[1]
                if number
                else f"At most {f['limit']} letters."
                if f.get("limit") and len(said) > f["limit"]
                else ""
            )

        usual = f.get("usual")
        placeholder = one_line(
            f.get("placeholder") or (f"As usual: {shown_number(usual)}" if usual not in (None, "") else ""), 100
        )
        self.app.push_screen(
            Line(label, text, placeholder, check=check, empty=True),
            lambda said: self.put(f, lambda _: number_in(said, f)[0] if number else said) if said is not None else None,
        )

    def several(self, f: dict[str, Any], label: str) -> None:
        """A list where each can be on or off. It comes back after each one, until Esc."""
        app: Any = self.app
        if not (now := self.now(f)):
            return None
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

        def every(on: bool) -> None:
            self.put(f, lambda _: [o["value"] for o in options] if on else [], then=lambda: self.several(f, label))

        if f["kind"] == "picture":  # In their order, those that are in it first.
            options = sorted(options, key=lambda o: have.index(o["value"]) if o["value"] in have else len(have))
        rows = [
            Command(
                f"o {o['value']}",
                one_line(o.get("group", ""), 60),
                (f"{have.index(o['value']) + 1}. " if f["kind"] == "picture" and o["value"] in have else "")
                + one_line(o["label"], 200),
                lambda v=o["value"]: turn(v),
                hint=one_line(o.get("hint", ""), 60),
                on=o["value"] in have,
                off=o.get("off", ""),
            )
            for o in options
        ]
        if f.get("all"):
            rows = [
                Command("all", "", "All", lambda: every(True)),
                Command("none", "", "None", lambda: every(False)),
                *rows,
            ]
        app.push_screen(
            Palette(rows, title=label, note=f"At most {most}" if most > 1 else ""),
            lambda c: app.start(c) if c else None,
        )
        return None

    # --- the buttons ---

    def letters(self) -> dict[str, dict[str, Any]]:
        """The buttons that have a letter."""
        return {x["key"]: x for x in self.parts() if x["kind"] == "button" and x.get("key")}

    def press(self, a: dict[str, Any], said: str | None = None, sure: bool = False) -> None:
        app: Any = self.app
        if a.get("off"):
            app.tell(a["off"])
        elif a.get("danger") and not sure:
            app.sure(
                f"{one_line(a['label'], 80).rstrip('…')}?",
                a.get("warns") or a.get("hint", ""),
                one_line(a["label"], 80).rstrip("…"),
                lambda: self.press(a, said, True),
            )
        else:
            a["run"]()

    def commands(self) -> list[Command]:
        out: list[Command] = []
        row = self.chosen_row()
        if row and row.item[0] == "field":
            f = row.item[1]
            name = one_line(f["label"], 60)
            out += [Command("use", name, "Change", lambda: self.use(row.item), keys="Enter", off=f.get("off", ""))]
            out += (
                [Command("reset", name, "Back to what it was", lambda: self.reset(f), keys="Z", off=f.get("off", ""))]
                if self.way_back(f)
                else []
            )
            if f["kind"] == "picture" and len(f["value"] or []) > 1:
                out.append(
                    Command(
                        "turn",
                        name,
                        "Put another one first",
                        lambda: self.put(f, lambda now: stepped(now, 1)),
                        keys="→",
                        off=f.get("off", ""),
                    )
                )
            if f.get("empty"):
                out.append(Command("empty", name, "Empty it", lambda: self.put(f, lambda _: ""), off=f.get("off", "")))
        elif row and row.item[0] == "link":
            r = row.item[1]
            out += (
                [
                    Command(
                        "use",
                        one_line(r["label"], 60),
                        (r.get("does") or "open").capitalize(),
                        lambda: self.use(row.item),
                        keys="Enter",
                        off=r.get("off", ""),
                    )
                ]
                if r.get("run")
                else []
            )
            out += (
                [
                    Command(
                        "turn",
                        one_line(r["label"], 60),
                        "Turn off" if r["switch"] else "Turn on",
                        lambda: self.turn(r),
                        keys="Space",
                        off=r.get("off", ""),
                    )
                ]
                if r.get("turn")
                else []
            )
            out += r.get("menu") or []
        elif row:
            out.append(
                Command(
                    "use",
                    "Buttons" if row.item[0] == "action" else "",
                    one_line(row.item[1]["label"], 80) if row.item[0] == "action" else "Open",
                    lambda: self.use(row.item),
                    keys="Enter",
                )
            )
        given = {a["id"]: k.upper() for k, a in self.letters().items()}
        chosen = row.item[1]["id"] if row and row.item[0] == "action" else ""
        out += [
            Command(
                f"press {a['id']}",
                "Page",
                one_line(a["label"], 80),
                lambda a=a: self.press(a),
                hint=one_line(a.get("hint", ""), 80),
                keys=given.get(a["id"], ""),
                off=a.get("off", ""),
            )
            for a in self.parts()
            if a["kind"] == "button" and a["id"] != chosen
        ]
        return [*out, Command("find", "Page", "Find in this page", self.find, keys="/")]

    def menu(self, at: Any) -> None:
        self.app.page_menu(at)  # type: ignore[attr-defined]
