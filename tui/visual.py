"""Visual replies in the terminal: the parts of a block as text, tables, charts, pictures and forms. What they mean is in openui.py.

What can be used is a `Control`: it is reached by Tab and the arrows or by a click, and has a menu of its own.
What is open, folded or filled in is kept here, and what was filled in on the server too, so that the browser shows it as well.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from rich.cells import cell_len
from textual import events
from textual.containers import Container, Horizontal, Vertical
from textual.content import Content
from textual.geometry import Offset, Size
from textual.message import Message as Event
from textual.style import Style
from textual.widget import Widget
from textual.widgets import Static

from . import charts, openui
from .charts import Ink, Table, cut, number, said
from .chat import Message, clean, one_line
from .commands import Command
from .openui import LATER, Node, Reply
from .pictures import Gallery, Shown

# Rows of a table at first, lines of a chart, and the least width of something that stands beside something else.
ROWS, TALL, PER = 10, 10, 24
TONES = {
    "info": "$accent",
    "success": "$good",
    "warning": "$warning",
    "error": "$danger",
    "danger": "$danger",
    "neutral": "$muted",
}
CHARTS = {
    "BarChart",
    "HorizontalBarChart",
    "LineChart",
    "AreaChart",
    "RadarChart",
    "PieChart",
    "RadialChart",
    "SingleStackedBarChart",
    "ScatterChart",
}
FIELDS = {
    "Input",
    "TextArea",
    "Select",
    "DatePicker",
    "Slider",
    "CheckBoxGroup",
    "RadioGroup",
    "SwitchGroup",
    "Chips",
    "OptionCards",
}
CARDS = {"SnippetCardBlock", "OverviewCardBlock", "ContextCardBlock", "CompositeCardBlock", "VisualCardBlock"}
# What is about a part and not said by it.
_SKIP = {
    "size",
    "variant",
    "type",
    "direction",
    "orientation",
    "src",
    "url",
    "name",
    "id",
    "language",
    "action",
    "rules",
    "placeholder",
    "bgColor",
    "bgImageSrc",
    "bgImageAlt",
    "layout",
    "imageSize",
    "iconVariant",
    "iconSize",
    "subtextVariant",
    "rightVariant",
    "key",
    "appearance",
    "shape",
    "mode",
    "gap",
    "options",
    "sources",
    "stackGroups",
    "defaultValue",
}
_VALUE_IS_NAME = {
    "TabItem",
    "AccordionItem",
    "SectionItem",
    "SelectItem",
    "RadioItem",
    "ChipItem",
    "OptionCard",
} | FIELDS


def nodes(value: Any) -> list[Node]:
    return (
        [v for v in value if isinstance(v, Node)]
        if isinstance(value, list)
        else [value]
        if isinstance(value, Node)
        else []
    )


def items(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [] if value is None or value is LATER else [value]


def string(value: Any) -> str:
    return (
        ""
        if value is None or value is LATER
        else "Yes"
        if value is True
        else "No"
        if value is False
        else said(float(value))
        if isinstance(value, (int, float))
        else str(value)
        if isinstance(value, str)
        else inline(value)
    )


def texts(value: Any) -> list[str]:
    """Everything a part says, one after the other."""
    if value is None or value is LATER or isinstance(value, bool):
        return []
    if isinstance(value, (str, int, float)):
        return [string(value)] if string(value).strip() else []
    if isinstance(value, Node):
        if value.name in ("Icon", "Separator"):
            return []
        if value.name == "Table":
            t = table_of(value)
            return [" | ".join(row) for row in [t.columns, *t.rows]]
        value = {
            k: v
            for k, v in value.props.items()
            if k not in _SKIP and not (k == "value" and value.name in _VALUE_IS_NAME)
        }
    return [
        t
        for v in (value.values() if isinstance(value, dict) else value if isinstance(value, list) else [])
        for t in texts(v)
    ]


def inline(value: Any) -> str:
    return " ".join(texts(value))


def table_of(node: Node) -> Table:
    columns = nodes(node.get("columns"))
    data = [items(c.get("data")) for c in columns]
    tall = max(map(len, data), default=0)
    cells = [[clean(string(d[n])) if n < len(d) else "" for n in range(tall)] for d in data]
    numeric = [
        c.get("type") == "number"
        or c.get("type") is None
        and any(col)
        and all(charts.NUMBER.fullmatch(x) for x in col if x)
        for c, col in zip(columns, cells)
    ]
    return Table(
        [one_line(c.get("label"), 200) for c in columns], [list(r) for r in zip(*cells)] if cells else [], numeric
    )


def series_of(node: Node) -> tuple[list[str], charts.Series]:
    labels = [one_line(string(x), 80) for x in items(node.get("labels"))]
    if node.name in ("PieChart", "RadialChart", "SingleStackedBarChart"):
        return labels, [("Value", [number(v) for v in items(node.get("values"))])]
    return labels, [
        (one_line(string(s.get("category")), 80), [number(v) for v in items(s.get("values"))])
        for s in nodes(node.get("series"))
    ]


def chart_table(node: Node) -> Table:
    """The numbers behind a chart."""
    if node.name == "ScatterChart":
        found = [
            [one_line(string(s.get("name")), 80), said(number(p.get("x"))), said(number(p.get("y")))]
            for s in nodes(node.get("datasets"))
            for p in nodes(s.get("points"))
        ]
        return Table(
            ["", one_line(node.get("xLabel") or "x", 60), one_line(node.get("yLabel") or "y", 60)],
            found,
            [False, True, True],
        )
    labels, series = series_of(node)
    return Table(
        [one_line(node.get("xLabel") or "", 60), *(n for n, _ in series)],
        [[label, *(said(v[n]) if n < len(v) else "" for _, v in series)] for n, label in enumerate(labels)],
        [False, *(True for _ in series)],
    )


def mark_of(value: Any) -> Any:
    """What a part is made of, to see whether it changed."""
    if isinstance(value, Node):
        return (value.name, *((k, mark_of(v)) for k, v in value.props.items()))
    if isinstance(value, dict):
        return tuple((k, mark_of(v)) for k, v in value.items())
    return tuple(mark_of(v) for v in value) if isinstance(value, list) else value


# --- widgets --------------------------------------------------------------------


class Drawn(Widget):
    """Lines that depend on how much room there is."""

    ALLOW_SELECT = False
    can_focus = False

    def __init__(self, draw: Callable[[int], list[Content]], classes: str = ""):
        super().__init__(classes=f"drawn {classes}")
        self.draw = draw

    def get_content_width(self, container: Size, viewport: Size) -> int:
        if self.has_class("tight"):
            return max((line.cell_length for line in self.draw(max(1, container.width))), default=0)
        return container.width

    def get_content_height(self, container: Size, viewport: Size, width: int) -> int:
        return len(self.draw(max(1, width))) if width else 1

    def render(self) -> Content:
        return Content("\n").join(self.draw(max(1, self.content_size.width or self.size.width)))


class Control(Drawn):
    """Something that can be used."""

    def __init__(
        self,
        key: str,
        draw: Callable[[int], list[Content]],
        press: Callable[[Any], None] | None = None,
        turn: Callable[[int], None] | None = None,
        does: str = "",
        turns: str = "",
        more: Callable[[], list[Command]] | None = None,
        field: str = "",
    ):
        super().__init__(draw, "control")
        self.key, self.press_, self.turn_, self.does, self.turns, self.more, self.field = (
            key,
            press,
            turn,
            does,
            turns,
            more,
            field,
        )

    def on_click(self, event: events.Click) -> None:
        event.stop()
        visual = next(a for a in self.ancestors if isinstance(a, Visual))
        if event.button == 3:
            visual.post_message(Visual.Menu(visual, self, event.screen_offset))
        elif event.button == 1:
            visual.post_message(Visual.Used(visual, self, event.style.meta.get("at")))


class Beside(Container):
    """Cells side by side as long as there is room for them, and below each other in a narrow window."""

    def __init__(self, *cells: Widget, shares: list[float]):
        super().__init__(*cells, classes="beside")
        self.shares = shares
        self.across = 0

    def on_mount(self) -> None:
        self.lay(self.size.width or self.app.size.width)

    def on_resize(self, event: events.Resize) -> None:
        self.lay(event.size.width)

    def lay(self, width: int) -> None:
        across, least = len(self.shares), min(self.shares) / sum(self.shares)
        if width * least < PER * (0.7 if across > 2 else 1):
            across = max(1, min(across, width // PER)) if len(set(self.shares)) == 1 else 1
        if across != self.across:
            self.across = across
            self.styles.grid_size_columns = across
            self.styles.grid_columns = (
                " ".join(f"{s:g}fr" for s in self.shares) if across == len(self.shares) else "1fr"
            )


class Visual(Vertical):
    """One block of a reply."""

    class Used(Event):
        def __init__(self, visual: Visual, control: Control, at: Any):
            super().__init__()
            self.visual, self.part, self.at = visual, control, at

    class Menu(Event):
        """The right button."""

        def __init__(self, visual: Visual, control: Control | None, at: Offset):
            super().__init__()
            self.visual, self.part, self.at = visual, control, at

    class Changed(Event):
        """Something was filled in."""

        def __init__(self, visual: Visual):
            super().__init__()
            self.visual = visual

    class Pressed(Event):
        """A button of the block: what it is called, the form it is in, and what it does."""

        def __init__(self, visual: Visual, label: str, form: str, action: Any):
            super().__init__()
            self.visual, self.label, self.form, self.action = visual, label, form, action

    def __init__(self, message: Message, id: str, code: str, live: bool):
        super().__init__(classes="visual")
        self.message, self.block, self.code, self.live = message, id, code, live
        self.reply = Reply()
        self.ui: dict[str, Any] = {}  # What is open or folded, by where it stands.
        self.state: dict[str, Any] = dict((message.get("form_state") or {}).get(id) or {})
        self.saved = self.state
        self.faults: dict[str, str] = {}
        self.drawing = asyncio.Lock()
        self.parts: list[tuple[Any, Vertical]] = []
        self.foot = Static(classes="visual-foot")
        self.at = ""  # The control that is chosen.
        self.read_: str | None = None
        self.plugged = False  # Whether the parts of a plugin can be used.

    def compose(self) -> Any:
        yield self.foot

    async def on_mount(self) -> None:
        await self.show(self.message, self.code, self.live)

    def on_click(self, event: events.Click) -> None:
        if event.button == 3:
            event.stop()
            self.post_message(self.Menu(self, None, event.screen_offset))

    @property
    def signs(self) -> dict[str, str]:
        return self.app.signs  # type: ignore[attr-defined,no-any-return]

    @property
    def ink(self) -> Ink:
        look = self.app.look  # type: ignore[attr-defined]
        return Ink(
            list(dict.fromkeys(look[k] for k in ("accent", "n", "t", "s", "f", "k"))),
            self.app.options["symbols"] != "ascii",
        )  # type: ignore[attr-defined]

    # --- what is there ---

    async def show(self, message: Message, code: str, live: bool) -> None:
        from .partcard import plugin_of

        there = (message.get("form_state") or {}).get(self.block) or {}
        if there != self.saved:  # Filled in elsewhere meanwhile.
            self.saved, self.state = there, dict(there)
            self.refresh_all()
        self.message = message
        for card in self.query(".in-chat"):
            await card.renewed(message)  # type: ignore[attr-defined]
        plugged, self.plugged = self.plugged, bool(plugin_of(self.app))
        if self.is_attached and code == self.read_ and live == self.live and plugged != self.plugged:
            await self.lay()
            return
        if (code, live) == (self.read_, self.live) or not self.is_attached:
            self.code, self.live = code, live
            return
        self.code, self.live, self.read_ = code, live, code
        self.reply = openui.read(code, done=not live)
        await self.lay()

    async def lay(self, again: bool = False) -> None:
        """Draws what changed. What stayed as it was keeps its place, so nothing jumps while the rest is written."""
        async with self.drawing:  # One after the other, or two would put the same part there twice.
            root = self.reply.root
            if root and root.name == "Card":
                wanted = nodes(root.get("children"))
            else:
                wanted = [root] if root else []
            with self.app.batch_update():
                for n, node in enumerate(wanted):
                    mark = (
                        self.live,
                        self.plugged,
                        mark_of(node),
                        tuple((k, repr(v)) for k, v in self.ui.items() if k.split(".")[0] == str(n)),
                    )
                    if n < len(self.parts):
                        if self.parts[n][0] == mark and not again:
                            continue
                        old = self.parts[n][1]
                        new = self.part(node, n)
                        await self.mount(new, after=old)
                        await old.remove()
                        self.parts[n] = (mark, new)
                    else:
                        new = self.part(node, n)
                        await self.mount(new, before=self.foot)
                        self.parts.append((mark, new))
                for _, old in self.parts[len(wanted) :]:
                    await old.remove()
                del self.parts[len(wanted) :]
                self.say_foot()
                for n, (_, part) in enumerate(self.parts):
                    part.set_class(n == len(self.parts) - 1 and not self.foot.display, "last")
                self.mark()

    def part(self, node: Node, n: int) -> Vertical:
        return Vertical(*self.make(node, str(n), ""), classes="visual-part")

    @property
    def failed(self) -> bool:
        """Whether nothing of it can be seen."""
        return not self.live and not (
            self.reply.root
            and (
                texts(self.reply.root)
                or any(
                    n.name in FIELDS | {"Separator", "Button", "IconButton", "Image", "ImageBlock"}
                    for n in openui.every(self.reply.root)
                )
            )
        )

    @property
    def problems(self) -> list[str]:
        if said := self.reply.said:
            return said
        return ["It was drawn without an error, but nothing came out of it."] if self.failed else []

    def say_foot(self) -> None:
        out: list[Content] = []
        if self.live:
            out.append(
                Content.styled(
                    f"{self.signs['block']} Being written, {len(self.code.splitlines())} lines so far", "$muted"
                )
            )
        elif said := self.problems:
            out.append(
                Content.styled(
                    f"{self.signs['bad']} "
                    + (
                        "This visual reply could not be shown."
                        if self.failed
                        else "Part of this visual reply could not be shown."
                    ),
                    "$danger",
                )
            )
            out += [Content.styled(f"  {one_line(p, 300)}", "$muted") for p in said[:4]]
            if len(said) > 4:
                out.append(Content.styled(f"  and {len(said) - 4} more", "$muted"))
            key = self.app.options.key("inside")  # type: ignore[attr-defined]
            out.append(
                Content("  ")
                + Content.styled("Ask the model to fix it", "$accent").stylize(
                    Style.from_meta({"@click": f"app.fix_visual('{self.message['id']}', '{self.block}')"})
                )
                + Content.styled(f"  {key}, then F" if key else "", "$muted")
            )
        for source in (
            items(self.reply.root.get("sources")) if self.reply.root and self.reply.root.name == "Card" else []
        ):
            out.append(
                Content.styled(
                    f"{self.signs['note']} "
                    + " · ".join(one_line(x, 120) for x in (source.get("title"), source.get("sourceName")) if x),
                    "$muted",
                )
            )
        self.foot.display = bool(out)
        self.foot.update(Content("\n").join(out))

    def text(self) -> str:
        return "\n".join(clean(t) for t in texts(self.reply.root))

    # --- being used ---

    @property
    def controls(self) -> list[Control]:
        return [] if self.live else list(self.query(Control))

    @property
    def chosen(self) -> Control | None:
        return next((c for c in self.controls if c.key == self.at), None)

    def choose(self, control: Control | None) -> None:
        self.at = control.key if control else ""
        self.mark()

    def mark(self) -> None:
        for c in self.query(Control):
            on = bool(self.at) and c.key == self.at
            if on != c.has_class("chosen"):
                c.set_class(on, "chosen")
                c.refresh()

    def refresh_all(self) -> None:
        for d in self.query(Drawn):
            d.refresh(layout=True)

    def set(self, path: str, value: Any) -> None:
        """Opens, folds or turns something."""
        self.ui[path] = value
        self.run_worker(self.lay(), exclusive=False)

    # --- forms ---

    def value(self, form: str, name: str) -> Any:
        """What was filled in. None while nobody did."""
        there = (self.state.get(form) or {}) if form else self.state
        kept = there.get(name) if isinstance(there, dict) else None
        return kept["value"] if isinstance(kept, dict) and "value" in kept else kept

    def put(self, form: str, kind: str, name: str, value: Any) -> None:
        kept = {"value": value, "componentType": kind}
        if form:
            old = self.state.get(form)
            self.state = {**self.state, form: {**(old if isinstance(old, dict) else {}), name: kept}}
        else:
            self.state = {**self.state, name: kept}
        self.faults.pop(f"{form}.{name}", None)
        self.refresh_all()
        self.post_message(self.Changed(self))

    def now(self, form: str, node: Node) -> Any:
        """What stands in a field, also when it stands there from the start."""
        name = str(node.get("name"))
        value = self.value(form, name)
        if node.name in ("CheckBoxGroup", "SwitchGroup"):
            given = (
                value if isinstance(value, dict) else node.get("value") if isinstance(node.get("value"), dict) else {}
            )
            return {
                str(i.get("name")): bool(given.get(str(i.get("name")), i.get("defaultChecked") is True))
                for i in nodes(node.get("items"))
            }
        if value is not None:
            return value
        usual = node.get("value") if node.get("value") not in (None, LATER) else node.get("defaultValue")
        usual = None if usual is LATER else usual
        if node.name in ("Chips", "OptionCards"):
            return (
                ([usual] if isinstance(usual, str) else items(usual))
                if node.get("type") == "multiple"
                else (items(usual) or [None])[0]
            )
        return usual

    def fields(self, form: str) -> list[Node]:
        return [
            n
            for f in openui.every(self.reply.root)
            if f.name == "Form" and f.get("name") == form
            for n in openui.every(f.get("fields"))
            if n.name in FIELDS
        ]

    def filled(self, form: str) -> dict[str, Any]:
        """All of a form as it is seen, so that what stands there from the start is told as well."""
        out = {str(n.get("name")): {"value": self.now(form, n), "componentType": n.name} for n in self.fields(form)}
        rest = self.state.get(form)
        return {**out, **{k: v for k, v in (rest if isinstance(rest, dict) else {}).items() if k not in out}}

    def kept(self) -> dict[str, Any]:
        """What the server may keep of it: no passwords."""
        secret = {
            (form.get("name"), n.get("name"))
            for form in openui.every(self.reply.root)
            if form.name == "Form"
            for n in openui.every(form)
            if n.name == "Input" and n.get("type") == "password"
        }
        lone = {
            n.get("name") for n in openui.every(self.reply.root) if n.name == "Input" and n.get("type") == "password"
        }
        return {
            k: {n: x for n, x in v.items() if (k, n) not in secret}
            if isinstance(v, dict) and "componentType" not in v
            else v
            for k, v in self.state.items()
            if k not in lone or not (isinstance(v, dict) and "componentType" in v)
        }

    def check(self, form: str) -> bool:
        """Whether a form can be sent. What is wrong stands below each field."""
        self.faults = {
            f"{form}.{n.get('name')}": fault
            for n in self.fields(form)
            if (fault := openui.wrong(self.now(form, n), n.get("rules")))
        }
        self.refresh_all()
        if self.faults:
            first = next((c for c in self.controls if c.field in self.faults), None)
            if first:
                self.choose(first)
        return not self.faults

    def press(self, label: str, form: str, action: Any, variant: Any) -> None:
        if (
            form
            and variant in (None, "primary")
            and (action is None or "steps" not in action or any(s["do"] == "say" for s in action["steps"]))
            and not self.check(form)
        ):
            return
        self.post_message(self.Pressed(self, label, form, action))

    # --- parts ----------------------------------------------------------------------

    def make(self, value: Any, path: str, form: str) -> list[Widget]:
        """The widgets for a part, or for several below each other."""
        if isinstance(value, list):
            return [w for n, one in enumerate(value) for w in self.make(one, f"{path}.{n}", form)]
        if not isinstance(value, Node):
            return [Static(Content(clean(string(value))))] if string(value).strip() else []
        name = value.name
        if name in CHARTS:
            return self.chart(value, path)
        if name in FIELDS:
            return self.field(value, path, form)
        if name in CARDS:
            return self.cards(value, path, form)
        found = getattr(self, f"_{name}", None)
        if found:
            return [w for w in found(value, path, form) if w is not None]
        # Nothing is hidden: what it says stands there, with what it is.
        lines = texts(value)
        return [Static(Content.styled(name, "$muted")), *(Static(Content(clean(t))) for t in lines)] if lines else []

    def prose(self, text: Any, style: str = "", classes: str = "") -> Widget | None:
        text = clean(string(text)).strip("\n")
        if not text.strip():
            return None
        if not style and re.search(r"[*_`#|~<>\[\]]|\n|^\s*(?:[-+]|\d+[.)])\s|https?:", text):
            from .parts import Prose

            return Prose(text)
        return Static(Content.styled(re.sub(r"\*\*|__|`", "", text), style), classes=classes)

    def lines(self, *said: tuple[Any, str]) -> Widget | None:
        out = [Content.styled(clean(string(text)).strip(), style) for text, style in said if string(text).strip()]
        return Static(Content("\n").join(out)) if out else None

    def _PromptSet(self, node: Node, path: str, form: str) -> list[Any]:
        from .partcard import PartCard

        mine = [p for p in nodes(node.get("prompts")) if p.name == "ImagePrompt"]
        if self.live or not self.plugged:
            return self.make(mine, path, form)
        many = len({p.get("title") for p in mine}) > 1
        return [*([PartCard(self, mine)] if many else []), *(PartCard(self, [p], many) for p in mine)]

    def _ImagePrompt(self, node: Node, path: str, form: str) -> list[Any]:
        from .partcard import PartCard

        if not self.live and self.plugged:
            return [PartCard(self, [node])]
        # Still being written, or without the plugin: what can be read of it.
        said = (("title", "bold"), ("positive", ""), ("template", ""), ("negative", "$muted"))
        return [self.lines(*((node.get(name), style) for name, style in said))]

    _PromptMixer = _ImagePrompt

    def _Card(self, node: Node, path: str, form: str) -> list[Any]:
        return self.make(node.get("children"), path, form)

    def _CardHeader(self, node: Node, path: str, form: str) -> list[Any]:
        return [self.lines((node.get("title"), "$ink bold"), (node.get("subtitle"), "$muted"))]

    def _InlineHeader(self, node: Node, path: str, form: str) -> list[Any]:
        return [self.lines((node.get("heading"), "$ink bold"), (node.get("description"), "$muted"))]

    def _TextContent(self, node: Node, path: str, form: str) -> list[Any]:
        size = node.get("size") or ""
        return [
            self.prose(
                node.get("text"),
                "$ink bold" if "heavy" in size or size == "large" else "$muted" if size == "small" else "",
            )
        ]

    def _MarkDownRenderer(self, node: Node, path: str, form: str) -> list[Any]:
        return [self.prose(node.get("textMarkdown"))]

    def _Label(self, node: Node, path: str, form: str) -> list[Any]:
        return [self.prose(node.get("text"), "$muted")]

    def _Text(self, node: Node, path: str, form: str) -> list[Any]:
        return [
            self.lines(
                (node.get("value"), "$ink bold" if node.name == "BoldText" else "$ink"), (node.get("subtext"), "$muted")
            )
        ]

    _BoldText = _Text

    def _IconText(self, node: Node, path: str, form: str) -> list[Any]:
        return [
            self.lines(
                (node.get("title"), "$ink bold" if node.get("bold") else "$ink"), (node.get("subtitle"), "$muted")
            )
        ]

    def _ImageText(self, node: Node, path: str, form: str) -> list[Any]:
        return [*self.pictures([(node.get("src"), node.get("alt"))], path), *self._IconText(node, path, form)]

    _ImageTextLarge = _ImageText

    def _MetricIndicatorInline(self, node: Node, path: str, form: str) -> list[Any]:
        trend = node.get("trend") if isinstance(node.get("trend"), dict) else {}
        up = trend.get("direction") == "up"
        arrow = ("▲" if up else "▼") if self.ink.fine else ("+" if up else "-")
        old = node.get("previousValue")
        out = Content.assemble(
            (one_line(node.get("value"), 80), "$ink bold"),
            ("  " if old else "", ""),
            (one_line(old, 80) if old else "", "$muted strike"),
            (f"  {arrow} {string(trend.get('value'))}%" if trend else "", "$good" if up else "$danger"),
        )
        return [
            Static(
                out
                + (
                    Content.styled("  " + one_line(node.get("subtext"), 200), "$muted")
                    if node.get("subtext")
                    else Content("")
                )
            )
        ]

    _MetricIndicatorWithStrikethrough = _MetricIndicatorInline

    def _Callout(self, node: Node, path: str, form: str) -> list[Any]:
        if node.get("visible") is False:
            return []
        tone = TONES.get(str(node.get("variant")), "$muted")
        inner = [w for w in (self.lines((node.get("title"), f"{tone} bold")), self.prose(node.get("description"))) if w]
        box = Vertical(*inner, classes="callout")
        box.styles.border_left = ("outer", self.app.theme_variables.get(tone[1:], self.app.look["muted"]))  # type: ignore[attr-defined]
        return [box] if inner else []

    _TextCallout = _Callout

    def _CodeBlock(self, node: Node, path: str, form: str) -> list[Any]:
        from .parts import Prose

        code = clean(string(node.get("codeString"))).strip("\n")
        fence = "`" * max(3, *(len(run) + 1 for run in re.findall("`{3,}", code)), 3)
        name = re.sub(r"\W+", "", one_line(node.get("language"), 20))
        copy = Command("copy-code", "", "Copy the code", lambda: self.app.copy(code, "The code is copied"), keys="C")  # type: ignore[attr-defined]
        head = Content.styled(f"{name or 'Code'}  {self.signs['sep']}  copy", "$muted")
        return [
            Vertical(
                Control(
                    path,
                    lambda w: [head.truncate(w, ellipsis=True)],
                    lambda _: copy.run and copy.run(),
                    does="copy the code",
                    more=lambda: [copy],
                ),
                Prose(f"{fence}{name}\n{code}\n{fence}"),
                classes="visual-code",
            )
        ]

    def _Separator(self, node: Node, path: str, form: str) -> list[Any]:
        return (
            []
            if node.get("orientation") == "vertical"
            else [Drawn(lambda w: [Content.styled(("─" if self.ink.fine else "-") * w, "$line")])]
        )

    def _Icon(self, node: Node, path: str, form: str) -> list[Any]:
        return []

    def _TagBlock(self, node: Node, path: str, form: str) -> list[Any]:
        return [Static(self.tags([one_line(t, 80) for t in items(node.get("tags"))]))]

    def _Tag(self, node: Node, path: str, form: str) -> list[Any]:
        return [
            Static(
                Content.styled(
                    f" {one_line(node.get('text'), 80)} ", f"{TONES.get(str(node.get('variant')), '$ink')} on $raised"
                )
            )
        ]

    def tags(self, names: list[str]) -> Content:
        return Content("  ").join([Content.styled(f" {n} ", "$ink on $raised") for n in names if n])

    def _EntityList(self, node: Node, path: str, form: str) -> list[Any]:
        rows = [r for r in items(node.get("rows")) if isinstance(r, dict)]
        head, foot = ([x] if isinstance(x := node.get(k), dict) else [] for k in ("header", "footer"))

        def draw(width: int) -> list[Content]:
            out = []
            for row, style in [
                *((r, "$muted bold") for r in head),
                *((r, "$ink") for r in rows),
                *((r, "$ink bold") for r in foot),
            ]:
                last = one_line(row.get("right"), 200)
                room = min(cell_len(last), max(4, width // 2))
                lines = charts.wrap(clean(string(row.get("left"))), max(4, width - room - 2))
                out.append(
                    Content.assemble((cut(lines[0], width - room - 2) + "  ", style), (charts.right(last, room), style))
                )
                out += [Content.styled(line, style) for line in lines[1:]]
            return out

        return [Drawn(draw)]

    # --- pictures ---

    def pictures(self, given: list[tuple[Any, Any]], path: str) -> list[Widget]:
        """Those of the server stand there. One from elsewhere is only named, and opens in the browser when that is wanted."""
        out: list[Widget] = []
        ours: list[Shown] = []
        for n, (src, alt) in enumerate(given):
            name = one_line(alt or "", 200)
            url = openui.picture(src)
            if url and self.app.pictures.on:  # type: ignore[attr-defined]
                ours.append(Shown(url, name or "Picture", message=self.message["id"]))
                continue
            where = clean(string(src))
            host = re.match(r"https?://([^/]+)", where)
            label = Content.assemble(
                (f"{self.signs['picture']} ", "$accent"),
                (name or "Picture", "$ink"),
                (f"  from {host[1]}, open it in the browser" if host else "", "$muted"),
            )
            if host:
                out.append(
                    Control(
                        f"{path}.{n}",
                        lambda w, label=label: [label.truncate(w, ellipsis=True)],
                        lambda _, where=where: self.app.ask_link(where),
                        does="open",
                    )
                )  # type: ignore[attr-defined]
            elif name:
                out.append(Static(label))
        if ours:
            said = Content.styled(f"{self.signs['picture']} " + ", ".join(s.name for s in ours), "$muted")
            large = Control(
                f"{path}.large",
                lambda w: [said.truncate(w, ellipsis=True)],
                lambda _: self.app.show_pictures(ours[0]),
                does="show it large",
            )  # type: ignore[attr-defined]
            out = [Vertical(Gallery(ours), large, classes="visual-pictures"), *out]
        return out

    def _Image(self, node: Node, path: str, form: str) -> list[Any]:
        return self.pictures([(node.get("src"), node.get("alt"))], path)

    _ImageBlock = _Image

    def _ImageGallery(self, node: Node, path: str, form: str) -> list[Any]:
        return self.pictures(
            [
                (i.get("src"), i.get("alt") or i.get("details"))
                for i in items(node.get("images"))
                if isinstance(i, dict)
            ],
            path,
        )

    # --- tables and charts ---

    def data_commands(self, get: Callable[[], Table]) -> list[Command]:
        app: Any = self.app

        def rows() -> list[list[str]]:
            t = get()
            return [t.columns, *t.rows]

        async def as_bytes() -> bytes:
            return ("\ufeff" + openui.as_csv(rows())).encode()

        return [
            Command(
                "copy-data",
                "",
                "Copy the data, for a spreadsheet",
                lambda: app.copy(
                    "\n".join("\t".join(" ".join(c.split()) for c in r) for r in rows()), "The data is copied"
                ),
                keys="C",
            ),
            Command("save-data", "", "Save the data as CSV…", lambda: app.save_as("data.csv", as_bytes), keys="S"),
        ]

    def _Table(self, node: Node, path: str, form: str) -> list[Any]:
        t = table_of(node)
        first, whole = self.ui.get(path, (0, False))
        columns = [items(c.get("data")) for c in nodes(node.get("columns"))]
        out: list[Any] = [self.grid(t, path)]
        # What a letter cannot show stands below, by the name of its row.
        for r, row in enumerate(t.rows if whole else t.rows[:ROWS]):
            cells = [(n, c[r]) for n, c in enumerate(columns) if r < len(c) and isinstance(c[r], Node)]
            if used := [
                w
                for n, cell in cells
                if cell.name in ("Button", "IconButton")
                for w in self.make(cell, f"{path}.{r}.{n}", form)
            ]:
                name = next((c for n, c in enumerate(row) if n not in [k for k, _ in cells]), "")
                out.append(
                    Horizontal(
                        Static(Content.styled(cut(name, min(20, cell_len(name)) or 1), "$muted")),
                        *used,
                        classes="buttons-row",
                    )
                )
            out += [
                w
                for n, cell in cells
                if cell.name in ("Image", "ImageBlock")
                for w in self.make(cell, f"{path}.{r}.{n}", form)
            ]
        return out

    def grid(self, t: Table, path: str, extra: list[Command] | None = None) -> Control:
        """A table. Enter shows all rows, and the arrows move over columns that have no room."""

        def draw(width: int) -> list[Content]:
            first, whole = self.ui.get(path, (0, False))
            shown, _ = t.fit(width, first)
            out = charts.table(t, width, self.ink, first, 0 if whole else ROWS)
            notes = ([f"{ROWS} of {len(t.rows)} rows, Enter for all"] if len(t.rows) > ROWS and not whole else []) + (
                [f"{len(shown)} of {len(t.columns)} columns, ← →"] if len(shown) < len(t.columns) else []
            )
            return out + ([Content.styled(cut("   ".join(notes), width), "$muted")] if notes else [])

        def press(_: Any) -> None:
            first, whole = self.ui.get(path, (0, False))
            if len(t.rows) > ROWS:
                self.set(path, (first, not whole))
            else:
                self.post_message(self.Menu(self, control, control.region.offset))

        def turn(way: int) -> None:
            first, whole = self.ui.get(path, (0, False))
            shown, _ = t.fit(control.content_size.width or 80, max(1, first))
            if way > 0 and shown[-1:] == [len(t.columns) - 1] or len(t.columns) < 3:
                return
            self.set(path, (max(1, min(len(t.columns) - 1, max(1, first) + way)), whole))

        control = Control(
            path,
            draw,
            press,
            turn if len(t.columns) > 2 else None,
            "all rows" if len(t.rows) > ROWS else "copy or save",
            "columns" if len(t.columns) > 2 else "",
            lambda: [*(extra or []), *self.data_commands(lambda: t)],
        )
        return control

    def chart(self, node: Node, path: str) -> list[Widget]:
        as_table = f"{path}.table"
        flip = Command(
            "as-table",
            "",
            "Show the chart" if self.ui.get(as_table) else "Show the numbers",
            lambda: self.set(as_table, not self.ui.get(as_table)),
            keys="T",
        )
        t = chart_table(node)
        if self.ui.get(as_table):
            return [self.grid(t, path, [flip])]
        labels, series = series_of(node) if node.name != "ScatterChart" else ([], [])
        about = (one_line(node.get("xLabel") or "", 60), one_line(node.get("yLabel") or "", 60))
        kind = node.get("variant")

        def draw(width: int) -> list[Content]:
            ink = self.ink
            if node.name == "ScatterChart":
                sets = [
                    (
                        one_line(string(s.get("name")), 80),
                        [
                            (x, y)
                            for p in nodes(s.get("points"))
                            if (x := number(p.get("x"))) is not None and (y := number(p.get("y"))) is not None
                        ],
                    )
                    for s in nodes(node.get("datasets"))
                ]
                out = charts.points(sets, width, TALL, ink, about)
            elif node.name in ("PieChart", "RadialChart", "SingleStackedBarChart"):
                out = charts.shares(labels, series[0][1], width, ink, node.name == "SingleStackedBarChart")
            elif node.name == "BarChart":
                out = charts.standing(labels, series, width, TALL, ink, kind == "stacked", about)
            elif node.name in ("HorizontalBarChart", "RadarChart"):
                out = charts.lying(labels, series, width, ink, kind == "stacked")
            else:
                out = charts.lines(labels, series, width, TALL, ink, node.name == "AreaChart", kind == "step", about)
            return out or [Content.styled("A chart without numbers", "$muted")]

        return [
            Control(
                path,
                draw,
                lambda _: flip.run and flip.run(),
                does="show the numbers",
                more=lambda: [flip, *self.data_commands(lambda: t)],
            )
        ]

    # --- what opens and folds ---

    def _Tabs(self, node: Node, path: str, form: str) -> list[Any]:
        tabs = nodes(node.get("items"))
        if not tabs:
            return []
        now = min(self.ui.get(path, 0), len(tabs) - 1)
        names = [one_line(t.get("trigger"), 60) for t in tabs]

        def draw(width: int) -> list[Content]:
            out, line = [], Content("")
            for n, name in enumerate(names):
                one = Content.styled(
                    f" {cut(name, min(cell_len(name), max(3, width - 2)))} ",
                    "$accent bold underline" if n == now else "$muted",
                ).stylize(Style.from_meta({"at": n}))
                if line.cell_length and line.cell_length + 1 + one.cell_length > width:
                    out.append(line)
                    line = Content("")
                line += (Content(" ") if line.cell_length else Content("")) + one
            return [*out, line]

        def go(n):
            return self.set(path, n % len(tabs))

        strip = Control(
            path,
            draw,
            lambda at: go(at if isinstance(at, int) else now + 1),
            lambda way: go(now + way),
            "next tab",
            "tabs",
        )
        return [strip, Vertical(*self.make(tabs[now].get("content"), f"{path}.{now}", form), classes="visual-in")]

    def folds(self, found: list[Node], path: str, form: str, usual: tuple[int, ...], many: bool) -> list[Any]:
        open_ = self.ui.get(path, usual)
        out: list[Any] = []
        for n, one in enumerate(found):
            there = n in open_

            def press(_: Any, n: int = n, there: bool = there) -> None:
                self.set(path, tuple(x for x in open_ if x != n) if there else (*(open_ if many else ()), n))

            head = Content.styled(
                f"{self.signs['open' if there else 'shut']} {one_line(one.get('trigger'), 200)}", "$ink bold"
            )
            out.append(
                Control(
                    f"{path}.{n}",
                    lambda w, head=head: [head.truncate(w, ellipsis=True)],
                    press,
                    does="fold" if there else "open",
                )
            )
            if there:
                out.append(Vertical(*self.make(one.get("content"), f"{path}.{n}", form), classes="visual-in indent"))
        return out

    def _Accordion(self, node: Node, path: str, form: str) -> list[Any]:
        return self.folds(nodes(node.get("items")), path, form, (), False)

    def _SectionBlock(self, node: Node, path: str, form: str) -> list[Any]:
        found = nodes(node.get("sections"))
        if node.get("isFoldable") is not False:
            return self.folds(found, path, form, (0,), True)
        return [
            w
            for n, s in enumerate(found)
            for w in (
                self.lines((s.get("trigger"), "$ink bold")),
                Vertical(*self.make(s.get("content"), f"{path}.{n}", form), classes="visual-in indent"),
            )
            if w
        ]

    def _Steps(self, node: Node, path: str, form: str) -> list[Any]:
        out: list[Any] = []
        for n, step in enumerate(nodes(node.get("items")), 1):
            out.append(
                Static(Content.assemble((f"{n}  ", "$accent bold"), (one_line(step.get("title"), 300), "$ink bold")))
            )
            if words := self.prose(step.get("details")):
                out.append(Vertical(words, classes="visual-in indent"))
        return out

    def _Carousel(self, node: Node, path: str, form: str) -> list[Any]:
        slides = [s for s in items(node.get("children")) if s]
        if not slides:
            return []
        now = self.ui.get(path, 0) % len(slides)
        left, right = ("‹", "›") if self.ink.fine else ("<", ">")

        def draw(width: int) -> list[Content]:
            return [
                (
                    Content.styled(f" {left} ", "$accent").stylize(Style.from_meta({"at": -1}))
                    + Content.styled(f"{now + 1} of {len(slides)}", "$muted")
                    + Content.styled(f" {right} ", "$accent").stylize(Style.from_meta({"at": 1}))
                ).truncate(width)
            ]

        def go(way):
            return self.set(path, (now + way) % len(slides))

        return [
            Vertical(*self.make(slides[now], f"{path}.{now}", form), classes="slide"),
            *(
                [Control(path, draw, lambda at: go(at if isinstance(at, int) else 1), go, "next", "others")]
                if len(slides) > 1
                else []
            ),
        ]

    # --- side by side ---

    def _Grid(self, node: Node, path: str, form: str) -> list[Any]:
        cells = [c if isinstance(c, list) else [c] for c in items(node.get("cells")) if c]
        if not cells:
            return []
        given = (
            [float(n) for n in items(node.get("columns")) if number(n) and n > 0][:6]
            if isinstance(node.get("columns"), list)
            else []
        )
        if not given:
            wanted = node.get("columns")
            count = (
                int(wanted)
                if isinstance(wanted, (int, float)) and wanted >= 1
                else 2
                if len(cells) == 4
                else min(len(cells), 3)
            )
            given = [1.0] * max(1, min(count, 6))

        def heading(v):
            return isinstance(v, Node) and v.name in ("TextContent", "CardHeader", "InlineHeader")

        if (
            len(given) > 1
            and len(cells) > 1
            and all(len(row) == len(given) for row in cells)
            and all(map(heading, cells[0]))
            and not any(heading(x) for row in cells[1:] for x in row)
        ):
            # A row of headings above a row of parts: each belongs to what is below it.
            cells = [[row[n] for row in cells] for n in range(len(given))]
        return [
            Beside(
                *(Vertical(*self.make(cell, f"{path}.{n}", form), classes="visual-in") for n, cell in enumerate(cells)),
                shares=given,
            )
        ]

    def cards(self, node: Node, path: str, form: str) -> list[Any]:
        """Small cards side by side. When a card does something, that is a line at its end."""
        found, out = nodes(node.get("items")), []
        for n, item in enumerate(found):
            inner: list[Any] = []
            for k, v in item.props.items():
                if k == "footer" and isinstance(v, dict):
                    inner += [w for one in v.values() for w in self.make(one, f"{path}.{n}.{k}", form)]
                elif k == "title" and isinstance(v, str):
                    inner.append(self.lines((v, "$ink bold")))
                elif k == "bgImageSrc":
                    inner = [*self.pictures([(v, item.get("bgImageAlt"))], f"{path}.{n}.{k}"), *inner]
                elif k not in ("id", "bgColor", "bgImageAlt"):
                    inner += self.make(v, f"{path}.{n}.{k}", form)
            if node.get("action") is not None:
                title = one_line((texts(item) or [item.get("id") or f"Card {n + 1}"])[0], 60)
                inner.append(
                    self.button(
                        title,
                        f"{path}.{n}",
                        form,
                        with_context(
                            node.get("action"), {"itemIndex": n, "itemId": item.get("id"), "itemTitle": title}
                        ),
                        "tertiary",
                    )
                )
            out.append(Vertical(*(w for w in inner if w), classes="visual-card"))
        across = 2 if node.name in ("SnippetCardBlock", "CompositeCardBlock") else min(3, len(out))
        return [Beside(*out, shares=[1.0] * max(1, min(across, len(out))))] if out else []

    # --- buttons and lists ---

    def button(self, label: str, path: str, form: str, action: Any, variant: Any, danger: bool = False) -> Control:
        style = "$danger" if danger else "$accent bold" if variant in (None, "primary") else "$ink"
        opens = (
            isinstance(action, dict)
            and any(s.get("do") == "open" for s in action.get("steps", ()))
            or isinstance(action, dict)
            and action.get("type") == "open_url"
        )

        def draw(width: int) -> list[Content]:
            return [
                Content.assemble(
                    ("[ ", "$muted"), (cut(label, min(cell_len(label), max(1, width - 4))), style), (" ]", "$muted")
                ).truncate(width)
            ]

        out = Control(
            path, draw, lambda _: self.press(label, form, action, variant), does="open the link" if opens else "press"
        )
        out.add_class("tight")
        return out

    def _Button(self, node: Node, path: str, form: str) -> list[Any]:
        return [
            self.button(
                one_line(node.get("label"), 120),
                path,
                form,
                node.get("action"),
                node.get("variant"),
                node.get("type") == "destructive",
            )
        ]

    def _IconButton(self, node: Node, path: str, form: str) -> list[Any]:
        return [
            self.button(
                one_line(node.get("name"), 120), path, form, node.get("action"), node.get("variant") or "secondary"
            )
        ]

    def _Buttons(self, node: Node, path: str, form: str) -> list[Any]:
        found = self.make(node.get("buttons"), path, form)
        long = (
            sum(cell_len(one_line(b.get("label") or b.get("name"), 120)) + 6 for b in nodes(node.get("buttons"))) > 60
        )
        return (
            [
                Vertical(*found, classes="buttons-down")
                if node.get("direction") == "column" or long
                else Horizontal(*found, classes="buttons-row")
            ]
            if found
            else []
        )

    def _FollowUpBlock(self, node: Node, path: str, form: str) -> list[Any]:
        return [
            self.line(
                one_line(i.get("text"), 400),
                f"{path}.{n}",
                "$accent",
                lambda i=i: self.press(clean(string(i.get("text"))), "", None, "tertiary"),
                "ask",
            )
            for n, i in enumerate(nodes(node.get("items")))
        ]

    def line(self, text: str, path: str, style: str, press: Callable[[], None], does: str) -> Control:
        """A sentence that does something. It is told in full, on several lines when it is long."""

        def draw(width: int) -> list[Content]:
            return [
                Content.assemble((f"{self.signs['next']} " if n == 0 else "  ", "$accent"), (line, style))
                for n, line in enumerate(charts.wrap(text, max(4, width - 2)))
            ]

        return Control(path, draw, lambda _: press(), does=does)

    def _ListBlock(self, node: Node, path: str, form: str) -> list[Any]:
        out: list[Any] = []
        for n, item in enumerate(nodes(node.get("items"))):
            title, under, action = (
                one_line(item.get("title"), 300),
                clean(string(item.get("subtitle"))),
                item.get("action"),
            )
            image = item.get("image")
            if node.get("variant") == "image" and isinstance(image, dict):
                out += self.pictures([(image.get("src"), image.get("alt"))], f"{path}.{n}.image")
            if action is None:
                out.append(
                    Drawn(
                        lambda w, n=n, title=title, under=under: [
                            *(
                                Content.assemble((f"{n + 1}  " if k == 0 else "   ", "$muted"), (line, "$ink"))
                                for k, line in enumerate(charts.wrap(title, max(4, w - 3)))
                            ),
                            *(
                                Content.styled("   " + line, "$muted")
                                for line in (charts.wrap(under, max(4, w - 3)) if under else [])
                            ),
                        ]
                    )
                )
                continue

            label = item.get("actionLabel")

            def draw(
                width: int, n: int = n, title: str = title, under: str = under, does: Any = label
            ) -> list[Content]:
                head = [
                    Content.assemble((f"{n + 1}  " if k == 0 else "   ", "$accent"), (line, "$ink"))
                    for k, line in enumerate(charts.wrap(title, max(4, width - 3)))
                ]
                return [
                    *head,
                    *(
                        Content.styled("   " + line, "$muted")
                        for line in (charts.wrap(under, max(4, width - 3)) if under else [])
                    ),
                    *(
                        [
                            Content.styled(
                                "   " + cut(f"{self.signs['next']} {one_line(does, 80)}", width - 3), "$accent"
                            )
                        ]
                        if does
                        else []
                    ),
                ]

            out.append(
                Control(
                    f"{path}.{n}",
                    draw,
                    lambda _, title=title, action=action: self.press(title, "", action, "tertiary"),
                    does=one_line(item.get("actionLabel") or "choose", 30).lower(),
                )
            )
        return out

    # --- forms ---

    def _Form(self, node: Node, path: str, form: str) -> list[Any]:
        name = str(node.get("name"))
        return [
            Vertical(
                *self.make(node.get("fields"), f"{path}.f", name),
                *self.make(node.get("buttons"), f"{path}.b", name),
                classes="form",
            )
        ]

    def _FormControl(self, node: Node, path: str, form: str) -> list[Any]:
        inner = node.get("input")
        needed = (
            isinstance(inner, Node)
            and isinstance(inner.get("rules"), dict)
            and inner.props["rules"].get("required") is True
        )
        label = Static(
            Content.assemble((one_line(node.get("label"), 300), "$ink"), (" *" if needed else "", "$accent")),
            classes="label",
        )
        name = f"{form}.{inner.get('name')}" if isinstance(inner, Node) else ""
        hint = Drawn(
            lambda w: (
                [
                    Content.styled(line, "$danger" if name in self.faults else "$muted")
                    for line in charts.wrap(self.faults.get(name) or clean(string(node.get("hint"))), w)
                ]
                if self.faults.get(name) or node.get("hint")
                else []
            )
        )
        return [Vertical(label, *self.make(inner, path, form), hint, classes="asked")]

    def field(self, node: Node, path: str, form: str) -> list[Widget]:
        name, kind, place = str(node.get("name")), node.name, f"{form}.{node.get('name')}"
        app: Any = self.app
        fine = self.ink.fine

        def put(value):
            return self.put(form, kind, name, value)

        if kind in ("CheckBoxGroup", "SwitchGroup", "RadioGroup", "Chips", "OptionCards"):
            many = kind in ("CheckBoxGroup", "SwitchGroup") or node.get("type") == "multiple"
            out: list[Widget] = []
            for n, item in enumerate(nodes(node.get("items"))):
                id = str(item.get("name") if kind in ("CheckBoxGroup", "SwitchGroup") else item.get("value"))
                title = one_line(item.get("label") or item.get("title") or id, 200)
                about = one_line(item.get("description") or item.get("subtitle") or "", 300)

                def on(id: str = id) -> bool:
                    now = self.now(form, node)
                    return (
                        bool(now.get(id))
                        if isinstance(now, dict)
                        else id in now
                        if isinstance(now, list)
                        else now == id
                    )

                disabled = item.get("disabled")

                def draw(
                    width: int,
                    on: Callable[[], bool] = on,
                    title: str = title,
                    about: str = about,
                    off: Any = disabled,
                ) -> list[Content]:
                    yes = on()
                    box = ("[x]" if yes else "[ ]") if many else ("(•)" if fine else "(o)") if yes else "( )"
                    return [
                        Content.assemble(
                            (f"{box} ", "$accent" if yes else "$muted"),
                            (title, "$muted" if off is True else "$ink"),
                            (f"  {about}" if about else "", "$muted"),
                        ).truncate(width, ellipsis=True)
                    ]

                def press(_: Any, id: str = id, off: Any = disabled) -> None:
                    now = self.now(form, node)
                    if off is True:
                        app.tell("This one cannot be chosen.")
                    elif isinstance(now, dict):
                        put({**now, id: not now.get(id)})
                    elif many:
                        put([x for x in now or [] if x != id] if id in (now or []) else [*(now or []), id])
                    else:
                        put(None if kind in ("Chips", "OptionCards") and now == id else id)

                out.append(Control(f"{path}.{n}", draw, press, does="choose", field=place))
            return out
        if kind == "Slider":
            return [self.slider(node, path, form, place, put)]
        choices = [
            (str(i.get("value")), one_line(i.get("label") or i.get("value"), 200))
            for i in nodes(node.get("items"))
            if i.get("value")
        ]
        secret, days = node.get("type") == "password", kind == "DatePicker"

        def shown(width: int) -> list[Content]:
            now = self.now(form, node)
            text = (
                dict(choices).get(str(now), str(now))
                if kind == "Select" and now
                else spoken(now, node.get("mode") == "range")
                if days
                else ""
                if now is None
                else clean(string(now))
            )
            if secret:
                text = ("•" if fine else "*") * min(20, len(text))
            empty = clean(string(node.get("placeholder"))) or (
                "Choose" if kind == "Select" else "A day, such as " + date.today().isoformat() if days else ""
            )
            rows = charts.wrap(text or empty, max(4, width - 4))[:12]
            rows += [""] * ((3 if kind == "TextArea" else 1) - len(rows))
            end = ("▾" if fine else "v") if kind == "Select" else " "
            return [
                Content.styled(
                    f" {cut(row, max(1, width - 4))} {end if n == 0 else ' '} ",
                    f"{'$ink' if text else '$muted'} on {'$line' if self.at == path else '$raised'}",
                ).truncate(width)
                for n, row in enumerate(rows)
            ]

        def edit(_: Any) -> None:
            now = self.now(form, node)
            title = next(
                (
                    one_line(c.get("label"), 200)
                    for c in openui.every(self.reply.root)
                    if c.name == "FormControl" and c.get("input") is node
                ),
                name,
            )
            app.edit_field(title, kind, node, now, choices, put)

        def turn(way: int) -> None:
            now = self.now(form, node)
            if kind == "Select" and choices:
                ids = [c[0] for c in choices]
                put(ids[(ids.index(now) + way) % len(ids) if now in ids else 0 if way > 0 else -1])
            elif days and node.get("mode") != "range":
                there = openui.day(now)
                put(openui.moment((there + timedelta(days=way)) if there else date.today()))

        turns = kind == "Select" or days and node.get("mode") != "range"
        return [
            Control(
                path,
                shown,
                edit,
                turn if turns else None,
                "choose" if kind == "Select" else "write",
                "others" if kind == "Select" else "days",
                field=place,
            )
        ]

    def slider(self, node: Node, path: str, form: str, place: str, put: Callable[[Any], None]) -> Control:
        low, high = number(node.get("min")) or 0.0, number(node.get("max")) or 0.0
        high = high if high > low else low + 1
        step = number(node.get("step")) or (
            (high - low) / 20 if high - low < 20 else max(1.0, round((high - low) / 50))
        )

        def now() -> list[float]:
            return [min(high, max(low, v)) for x in items(self.now(form, node)) if (v := number(x)) is not None] or [
                low
            ]

        def whole(v: float) -> float | int:
            v = min(high, max(low, low + round((v - low) / step) * step))
            v = round(v, 6)
            return int(v) if v == int(v) else v

        def draw(width: int) -> list[Content]:
            values, text = now(), " – ".join(said(v) for v in now())
            room = max(3, width - max(len(said(low)), len(said(high))) * (2 if len(values) == 2 else 1) - 6)
            marks = {round((v - low) / (high - low) * (room - 1)) for v in values}
            start = min(marks) if len(values) == 2 else 0
            line = [
                Content.styled(
                    ("●" if self.ink.fine else "O")
                    if n in marks
                    else ("━" if self.ink.fine else "=")
                    if start <= n < max(marks)
                    else ("─" if self.ink.fine else "-"),
                    "$accent" if n in marks or start <= n < max(marks) else "$muted",
                ).stylize(Style.from_meta({"at": n / (room - 1)}))
                for n in range(room)
            ]
            return [(Content("").join(line) + Content.styled(f"  {text}", "$ink")).truncate(width)]

        def press(at: Any) -> None:
            values = now()
            if isinstance(at, float):
                v = low + at * (high - low)
                put(
                    [whole(v)]
                    if len(values) == 1
                    else sorted([whole(v), values[1] if abs(v - values[0]) < abs(v - values[1]) else values[0]])
                )
                return
            self.app.edit_slider(
                one_line(node.get("label") or node.get("name"), 200),
                values,
                (low, high),
                lambda found: put([whole(v) for v in found]),
            )  # type: ignore[attr-defined]

        def turn(way: int) -> None:
            values = now()
            put([*values[:-1], max(whole(values[-1] + way * step), values[0] if len(values) > 1 else low)])

        return Control(path, draw, press, turn, "write the number", "change", field=place)

    def _EditableTable(self, node: Node, path: str, form: str) -> list[Any]:
        """Each row can be chosen, the arrows go over its cells, and Enter changes one. Nothing is told before it is saved."""
        name = str(node.get("name"))
        columns = [c for c in items(node.get("columns")) if isinstance(c, dict)]
        if not columns:
            return []
        given = [r for r in items(self.value(name, name) or node.get("data")) if isinstance(r, dict)]
        edits: dict[tuple[str, int], Any] = self.ui.setdefault(f"{path}.edits", {})
        cell_at = self.ui.get(f"{path}.cell", 0)

        def value(r: int, n: int) -> Any:
            row = given[r]
            old = items(row.get("values"))
            return edits.get((str(row.get("id")), n), old[n] if n < len(old) else "")

        def word(r: int, n: int) -> str:
            v = value(r, n)
            names = {
                str(o.get("value")): one_line(o.get("label"), 80)
                for o in items(columns[n].get("options"))
                if isinstance(o, dict)
            }
            return spoken(v, False) if columns[n].get("type") == "date-single" else names.get(str(v), clean(string(v)))

        def all_() -> Table:
            return Table(
                [one_line(c.get("header"), 80) for c in columns],
                [[word(r, n) for n in range(len(columns))] for r in range(len(given))],
                [c.get("type") == "number" for c in columns],
            )

        def drawn(width: int) -> list[list[Content]]:
            t = all_()
            _, wide = t.fit(width)
            shown, _ = t.fit(width)
            if cell_at not in shown:  # The cell that is chosen can always be seen.
                shown, wide = t.fit(width, cell_at)
            head = Content.assemble(
                *((cut(t.columns[n], w) + "  ", "$muted bold") for n, w in zip(shown, wide))
            ).truncate(width)
            out = [
                [
                    head,
                    Content.styled(
                        ("─" if self.ink.fine else "-") * min(width, sum(wide) + 2 * len(wide) - 2), "$line"
                    ),
                ]
            ]
            for r, row in enumerate(t.rows):
                cells: list[Any] = []
                for n, w in zip(shown, wide):
                    mine = self.at == f"{path}.{r}" and n == cell_at
                    changed = (str(given[r].get("id")), n) in edits
                    cells += [
                        Content.styled(
                            charts.right(row[n], w) if t.numeric[n] else cut(row[n], w),
                            f"{'$accent' if changed else '$ink'}{' on $line' if mine else ''}",
                        ).stylize(Style.from_meta({"at": n})),
                        Content("  "),
                    ]
                out.append([Content("").join(cells).truncate(width)])
            return out

        def edit(r: int, at: Any) -> None:
            n = at if isinstance(at, int) else cell_at
            self.ui[f"{path}.cell"] = n
            column = columns[n]

            def keep(new: Any) -> None:
                old = items(given[r].get("values"))
                key = (str(given[r].get("id")), n)
                if new == (old[n] if n < len(old) else ""):
                    edits.pop(key, None)
                else:
                    edits[key] = new
                self.set(f"{path}.cell", n)
                self.run_worker(self.lay(again=True))

            self.app.edit_cell(f"{one_line(column.get('header'), 60)}: {word(r, 0)}", column, value(r, n), keep)  # type: ignore[attr-defined]

        def save() -> None:
            rows = [
                {"id": given[r].get("id"), "values": [value(r, n) for n in range(len(columns))]}
                for r in range(len(given))
            ]
            edits.clear()
            self.put(name, "EditableTable", name, rows)
            self.run_worker(self.lay(again=True))
            self.post_message(self.Pressed(self, "Save Changes", name, None))

        def undo() -> None:
            edits.clear()
            self.run_worker(self.lay(again=True))

        def turn(way: int) -> None:
            self.set(f"{path}.cell", max(0, min(len(columns) - 1, cell_at + way)))

        out: list[Any] = [Drawn(lambda w: drawn(w)[0])]
        for r in range(len(given)):
            out.append(
                Control(
                    f"{path}.{r}",
                    lambda w, r=r: drawn(w)[r + 1],
                    lambda at, r=r: edit(r, at),
                    turn,
                    "change the cell",
                    "cells",
                    lambda: self.data_commands(all_),
                )
            )
        if edits:
            changed = f"{len(edits)} cell{'' if len(edits) == 1 else 's'}"
            both = [
                Control(
                    f"{path}.{k}",
                    lambda w, t=t, s=s: [Content.assemble(("[ ", "$muted"), (t, s), (" ]", "$muted"))],
                    lambda _, go=go: go(),
                    does="press",
                )
                for k, t, s, go in (
                    ("save", f"Save the changes to {changed}", "$accent bold", save),
                    ("undo", "Undo them", "$ink", undo),
                )
            ]
            for one in both:
                one.add_class("tight")
            out.append(Horizontal(*both, classes="buttons-row"))
        return out


def spoken(value: Any, both: bool) -> str:
    """A day as it is written in a field, or two of them."""
    if both and isinstance(value, dict):
        return " to ".join(d.isoformat() for k in ("from", "to") if (d := openui.day(value.get(k))))
    there = openui.day(value)
    return there.isoformat() if there else ""


def with_context(action: Any, about: dict[str, Any]) -> Any:
    """What a card does, told which card it was."""
    about = {k: v for k, v in about.items() if v is not None}
    if isinstance(action, dict) and "steps" in action:
        import json

        word = json.dumps(about, ensure_ascii=False)
        return {
            "steps": [
                {
                    **s,
                    "context": word
                    if s.get("context") is None
                    else f"{s['context'] if isinstance(s['context'], str) else json.dumps(s['context'], ensure_ascii=False)}\n{word}",
                }
                if s["do"] == "say"
                else s
                for s in action["steps"]
            ]
        }
    action = action if isinstance(action, dict) else {}
    return {**action, "params": {**(action.get("params") or {}), **about}}
