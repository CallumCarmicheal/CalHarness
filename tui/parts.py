"""What stands in the chat: messages and their parts. Each part changes in place while it is written."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

from pygments.token import Token
from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.content import Content
from textual.geometry import Offset
from textual.highlight import HighlightTheme, highlight
from textual.message import Message as Event
from textual.style import Style
from textual.widget import Widget
from textual.widgets import Markdown, Static
from textual.widgets.markdown import MarkdownFence

from . import openui
from .chat import Message, brief, clean, duration, input_of, one_line, tokens
from .fences import MARK, at_cards, with_cards
from .making import Making, running, titled
from .pictures import Gallery, Shown, of_extras, of_part

UNICODE = {
    "run": "●",
    "done": "✓",
    "bad": "✗",
    "ask": "?",
    "wait": "○",
    "think": "✻",
    "file": "▤",
    "picture": "▣",
    "folder": "▸",
    "open": "▾",
    "shut": "▸",
    "made": "✦",
    "block": "▦",
    "note": "↳",
    "next": "↪",
    "me": "›",
    "sep": "·",
    "robot": "◆",
    "dots": "┊",
    "left": "«",
    "right": "»",
    "list": "≡",
    "busy": "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏",
}
ASCII = {
    "run": "*",
    "done": "+",
    "bad": "x",
    "ask": "?",
    "wait": "o",
    "think": "~",
    "file": "=",
    "picture": "#",
    "folder": "+",
    "open": "-",
    "shut": "+",
    "made": "*",
    "block": "#",
    "note": ">",
    "next": ">",
    "me": ">",
    "sep": "-",
    "robot": "@",
    "dots": ":",
    "left": "<",
    "right": ">",
    "list": "=",
    "busy": "|/-\\",
}
MOST = 200  # Lines of one result. More is seen in the browser.


class CodeColours(HighlightTheme):
    STYLES = {
        Token.Comment: "$code-c italic",
        Token.Keyword: "$code-k",
        Token.Operator.Word: "$code-k",
        Token.Literal.String: "$code-s",
        Token.String: "$code-s",
        Token.Number: "$code-n",
        Token.Literal.Number: "$code-n",
        Token.Keyword.Constant: "$code-n",
        Token.Name.Function: "$code-f",
        Token.Name.Function.Magic: "$code-f",
        Token.Name.Decorator: "$code-f",
        Token.Name.Class: "$code-t",
        Token.Name.Builtin: "$code-t",
        Token.Keyword.Type: "$code-t",
        Token.Name.Tag: "$code-k",
        Token.Name.Attribute: "$code-t",
        Token.Generic.Deleted: "$danger",
        Token.Generic.Inserted: "$good",
        Token.Generic.Heading: "bold",
        Token.Generic.Subheading: "$muted",
        Token.Generic.Strong: "bold",
        Token.Generic.Emph: "italic",
    }


class Fence(MarkdownFence):
    """Code in the colours of the theme. A visual reply is one line, for whoever does not want it drawn (visual.py)."""

    @classmethod
    def highlight(cls, code: str, language: str, ansi: bool = False, dark: bool = False) -> Content:
        name = (language or "").split()[0] if (language or "").strip() else ""
        if name.startswith("openui"):
            return Content.assemble(
                ("▦ Visual reply", "$accent"),
                (f"  {len(code.splitlines())} lines. It can be seen in the browser.", "$muted"),
            )
        return highlight(code, language=name or "text", theme=CodeColours)


class Prose(Markdown):
    BLOCKS = {**Markdown.BLOCKS, "fence": Fence, "code_block": Fence}
    BULLETS = ["• ", "◦ ", "▪ ", "‣ ", "· "]

    def __init__(self, text: str):
        self.shown = clean(text)
        super().__init__(self.shown, open_links=False)
        self.stream: Any = None

    async def show(self, text: str) -> None:
        text = clean(text)
        if text == self.shown:
            return
        before, self.shown = self.shown, text
        if text.startswith(before) and before:
            self.stream = self.stream or Markdown.get_stream(self)
            await self.stream.write(text[len(before) :])
        else:
            await self.settle()
            await self.update(text)

    async def settle(self) -> None:
        if self.stream:
            stream, self.stream = self.stream, None
            await stream.stop()


def diff_of(text: str, most: int = MOST) -> Content:
    colours = {"+": "$good", "-": "$danger", "@": "$code-f"}
    lines = clean(text).split("\n")
    return cut([Content.styled(line, colours.get(line[:1], "$muted")) for line in lines], most)


def cut(lines: list[Content], most: int = MOST) -> Content:
    more = len(lines) - most
    return Content("\n").join(
        [
            *lines[:most],
            *([Content.styled(f"… {more} more lines, in the browser", "$muted italic")] if more > 0 else []),
        ]
    )


def pretty(text: str) -> str:
    try:
        value = json.loads(text)
        return json.dumps(value, indent=2, ensure_ascii=False) if isinstance(value, (dict, list)) else text
    except ValueError:
        return text


def arguments(input: dict[str, Any]) -> Content:
    lines: list[Content] = []
    for key, value in input.items():
        text = clean(value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False)).split("\n")
        lines += [Content.assemble((clean(key), "$code-f"), ("  ", ""), text[0])] + [
            Content("  " + t) for t in text[1:]
        ]
    return cut(lines or [Content.styled("No arguments", "$muted")])


def pieces_of(text: str, cards: dict[str, Any], visuals: bool) -> list[openui.Piece]:
    """The words, visual blocks and cards of a text, in their order."""
    out: list[openui.Piece] = []
    for piece in openui.split(text):
        if piece.kind == "visual" and not visuals:  # One line then, see Fence.
            out.append(replace(piece, kind="text", text=f"```openui\n{piece.text}\n```"))
        elif piece.kind == "text" and MARK in piece.text:
            out += [
                replace(piece, kind=kind, text=what)
                for kind, what in at_cards(piece.text)
                if kind == "text" or what in cards
            ]
        else:
            out.append(piece)
    return out


class Said(Vertical):
    """A text of the model that has visual blocks or cards of plugins: those, and the words around them."""

    def __init__(self, message: Message, part: int, text: str, live: bool):
        super().__init__(classes="said")
        self.message, self.part, self.text, self.live = message, part, text, live
        self.pieces: list[Any] = []

    async def on_mount(self) -> None:
        await self.show(self.message, self.text, self.live)

    async def show(self, message: Message, text: str, live: bool) -> None:
        from .incard import InCard
        from .live import Live
        from .visual import Visual

        app: Any = self.app
        lives = app.lives
        self.message, self.text, self.live = message, text, live
        if not self.is_attached:
            return
        cards = {c["id"]: c for c in app.cards_of(message)}
        wanted = pieces_of(text, cards, app.options["visuals"] == "drawn")
        for n, piece in enumerate(wanted):
            writing = live and n == len(wanted) - 1 and not piece.closed
            there = self.pieces[n] if n < len(self.pieces) else None
            if piece.kind == "card":
                if isinstance(there, InCard) and there.one["id"] == piece.text:
                    await there.sync(cards[piece.text])
                    continue
                new: Any = InCard(app.workspace_id, message, cards[piece.text])
            elif piece.kind == "visual":
                if isinstance(there, Visual):
                    await there.show(message, piece.text, writing)
                    continue
                new = Visual(message, f"{self.part}.{piece.at}", piece.text, writing)
            elif piece.kind == "live" and lives.on:
                if isinstance(there, Live):
                    await there.show(message, piece.text, writing)
                    continue
                block = f"{self.part}.{piece.at}"
                new = Live(message, block, piece.text, writing, lives.of(message["id"], block))
            elif isinstance(there, Prose):
                await there.show(piece.whole or piece.text)
                continue
            else:
                new = Prose(piece.whole or piece.text)
            if there:
                await self.mount(new, after=there)
                await there.remove()
                self.pieces[n] = new
            else:
                await self.mount(new)
                self.pieces.append(new)
        for old in self.pieces[len(wanted) :]:
            await old.remove()
        del self.pieces[len(wanted) :]

    async def settle(self) -> None:
        for piece in self.pieces:
            if isinstance(piece, Prose):
                await piece.settle()


def about_auto(auto: dict[str, Any], waiting: bool = False, thoughts: bool = False) -> list[Content]:
    """What auto-approve made of a call, as AutoCheck.tsx says it. `waiting`: the user is being asked."""
    who = "the model" if auto.get("by") == "model" else "the server for auto-approve"
    kept, advice = auto.get("by") == "rules", auto.get("judge") or {}
    judge = advice if kept else auto
    took = f" ({duration(judge['seconds'])})" if judge.get("seconds") else ""
    head = f"Approved by {who}: " if auto.get("ok") else "Yours to decide: " if kept else "Not approved automatically: "
    out = [Content.styled(f"{head}{one_line(auto.get('reason') or '', 400)}{'' if kept else took}", "$muted")]

    def piece(text: str | None) -> None:
        if text:
            out.append(Content.styled("\n".join(f"  {t}" for t in clean(text).split("\n")[:4]), "$code-f"))

    piece(auto.get("piece"))

    if waiting and auto.get("asking"):
        out.append(Content.styled("The model is writing a recommendation. You can also answer now.", "$muted"))

    if advice:
        said = "Recommendation: allow it." if advice.get("ok") else "Recommendation: do not allow it as it is."
        out.append(
            Content.assemble(
                (said, "bold $good" if advice.get("ok") else "bold $danger"),
                f" {one_line(advice.get('reason') or '', 600)}{took}",
            )
        )
        if advice.get("piece") != auto.get("piece"):
            piece(advice.get("piece"))

    if thoughts and (judge.get("thought") or judge.get("answer")):
        out.append(Content.styled(f"What {'the model' if kept else who} thought", "$muted bold"))
        said = [judge.get("thought") or "", f"Answer: {judge['answer']}" if judge.get("answer") else ""]
        out.append(cut([Content.styled(t, "$muted") for x in said if x for t in clean(x).strip().split("\n")]))

    return out


def pages_of(part: dict[str, Any]) -> list[dict[str, Any]]:
    """What a search of the web found, or the page that was read."""
    pages = (part.get("data") or {}).get("pages") if part.get("server") == "internet" else None
    return [p for p in pages or [] if str(p.get("url")).startswith(("http://", "https://"))]


def about_page(page: dict[str, Any]) -> str:
    """Where a page is and from when."""
    return "  ".join(one_line(x, 60) for x in (urlsplit(page["url"]).netloc, page.get("date")) if x)


class Step(Static):
    """A thought or a tool call: one line, that unfolds with a click or with the key for all of them."""

    def __init__(self, part: dict[str, Any], live: bool, open: bool):
        super().__init__(classes="step")
        self.part, self.live, self.open = part, live, open

    def on_mount(self) -> None:
        self.draw()

    def on_click(self, event: events.Click) -> None:
        if event.button != 1 or self.screen.get_selected_text():
            return None
        if (page := event.style.meta.get("page")) is not None:
            return self.app.ask_link(pages_of(self.part)[page]["url"])  # type: ignore[attr-defined]
        self.fold(not self.open)
        return None

    def fold(self, open: bool) -> None:
        self.open = open
        self.draw()

    def show(self, part: dict[str, Any], live: bool) -> None:
        if part != self.part or live != self.live:
            self.part, self.live = part, live
            self.draw()

    def draw(self) -> None:
        signs = self.app.signs  # type: ignore[attr-defined]
        self.set_class(self.open, "open")
        self.update(self._thought(signs) if self.part["type"] == "reasoning" else self._call(signs))

    def _thought(self, signs: dict[str, str]) -> Content:
        part = self.part
        took = duration(part.get("seconds"))
        head = "Thinking" if self.live and not took else f"Thought for {took}" if took else "Thought"
        text = clean(part.get("text", "")).strip()
        about = (
            one_line(part["summary"]) if part.get("summary") else one_line(text.split("\n")[-1]) if self.live else ""
        )
        line = Content.assemble(
            (f"{signs['think']} ", "$accent" if self.live else "$muted"),
            (head, "$muted"),
            (f"  {about}" if about and not self.open else "", "$muted italic"),
        )
        return (
            Content("\n").join([line, *(Content.styled("  " + t, "$muted") for t in text.split("\n"))])
            if self.open and text
            else line
        )

    def _call(self, signs: dict[str, str]) -> Content:
        part, status = self.part, self.part.get("status")
        sign, colour, state = {
            "waiting": ("wait", "$muted", "waiting"),
            "approval": ("ask", "$accent", "needs your answer"),
            "running": ("run", "$accent", "running"),
            "done": ("done", "$good", ""),
            "error": ("bad", "$danger", "failed"),
            "denied": ("bad", "$danger", "not allowed"),
            "cancelled": ("bad", "$muted", "stopped"),
        }.get(str(status), ("wait", "$muted", str(status)))
        input = input_of(part)
        took = duration(part.get("seconds")) if (part.get("seconds") or 0) >= 1 else ""
        asked = part.get("server") == "user" and part.get("tool") == "ask_user"
        name, about = (
            ("Question", one_line((part.get("ask") or {}).get("text") or input.get("question") or ""))
            if asked
            else (clean(part.get("tool") or part.get("name")), brief(input))
        )
        if asked and (part.get("answers") or {}).get("answer") not in (None, "") and status != "denied":
            given = part["answers"]["answer"]
            about += f"  {signs['me']} {one_line(', '.join(given) if isinstance(given, list) else given)}"
        tail = f" {signs['sep']} ".join(t for t in (state, took, "changed by you" if part.get("changed") else "") if t)
        line = Content.assemble(
            (f"{signs[sign]} ", colour),
            (name, "$ink"),
            (
                f"  {tail}" if tail else "",
                "$danger" if sign == "bad" and status != "cancelled" else "$accent" if sign == "ask" else "$muted",
            ),
            (f"  {about}", "$muted"),
        )
        if not self.open:
            return line
        out = [line]
        if pages := pages_of(part):
            out.append(
                Content("\n").join(
                    Content.styled(one_line(p.get("title") or p["url"], 100), "$accent underline").stylize(
                        Style.from_meta({"page": n})
                    )
                    + Content.styled(f"  {about_page(p)}", "$muted")
                    for n, p in enumerate(pages)
                )
            )
        if diff := (part.get("data") or {}).get("diff"):
            out.append(diff_of(diff))
        elif not asked:
            out.append(arguments(input) if isinstance(input, dict) else Content(clean(input)))
        if part.get("auto"):
            out += about_auto(part["auto"], thoughts=True)
        if part.get("result"):
            out += [
                Content.styled("Result", "$muted bold"),
                cut([Content.styled(t, "$muted") for t in clean(pretty(part["result"])).split("\n")]),
            ]
        if part.get("images") and not self.app.pictures.on:  # type: ignore[attr-defined]
            out.append(Content.styled(f"{signs['picture']} {len(part['images'])} pictures, in the browser", "$muted"))
        return Content("\n").join(
            [out[0], *(Content("\n").join([Content("  ") + row for row in block.split("\n")]) for block in out[1:])]
        )


class MessageView(Vertical):
    class Menu(Event):
        """The right button of the mouse."""

        def __init__(self, message: Message, at: Offset):
            super().__init__()
            self.message, self.at = message, at

    def on_click(self, event: events.Click) -> None:
        if event.button == 3:
            event.stop()
            self.post_message(self.Menu(self.message, event.screen_offset))

    def __init__(self, message: Message, versions: list[str], open: bool | None):
        super().__init__(classes="message " + message["role"])
        self.message, self.versions, self.open = message, versions, open
        self.pieces: list[tuple[str, Widget]] = []
        self.foot = Static(classes="foot")
        self.seen: dict[int, Gallery] = {}  # Pictures below a part, by its number. Those of no card have -1.
        self.cards: dict[str, Any] = {}  # Those below the call of a tool.

    def compose(self) -> ComposeResult:
        yield self.foot

    async def on_mount(self) -> None:
        await self.show(self.message, self.versions)

    def _wanted(self) -> list[tuple[str, dict[str, Any]]]:
        """What there is to show, in order. Neighbours of a kind stay apart, so that each has its place."""
        out: list[tuple[str, dict[str, Any]]] = []
        for part in self.message["parts"]:
            kind = part.get("type")
            if (
                kind in ("text", "reasoning")
                and not part.get("text", "").strip()
                or kind == "context"
                and (
                    part.get("quiet")
                    or not (part.get("title") or part.get("about") or part.get("goal") or part.get("said"))
                )
            ):
                out.append(("none", part))  # Keeps the numbers of the parts.
            elif kind == "image" and self.app.pictures.on and of_part(part, ""):  # type: ignore[attr-defined]
                out.append(("none", part))  # It is there itself.
            elif kind == "text":
                out.append(
                    (
                        "mine"
                        if self.message["role"] == "user"
                        else "said"
                        if self._drawn(self.prose(part))
                        else "prose",
                        part,
                    )
                )
            elif kind == "reasoning" and self.app.options["thoughts"] == "hidden":  # type: ignore[attr-defined]
                out.append(("none", part))
            else:
                out.append(("step" if kind in ("reasoning", "tool") else "line", part))
        return out

    def _drawn(self, text: str) -> bool:
        """Whether there are cards or visual blocks in it, and they are to be drawn here."""
        if MARK in text:
            return True
        low, app = text.lower(), self.app
        visual, live = (
            app.options["visuals"] == "drawn" and ("root" in text or "openui" in low),
            ("live" in low or "<svg" in low) and app.lives.on,
        )  # type: ignore[attr-defined]
        return (visual or live) and any(
            p.kind == "visual" and visual or p.kind == "live" and live for p in openui.split(text)
        )

    def prose(self, part: dict[str, Any]) -> str:
        text = self.app.named(part["text"])  # type: ignore[attr-defined]
        if not (cards := self.app.cards_of(self.message)):  # type: ignore[attr-defined]
            return text
        return with_cards(text, next(n for n, p in enumerate(self.message["parts"]) if p is part), cards)

    @property
    def loose(self) -> Message:
        """The message without the pictures of its cards, which stand on those."""
        from .partcard import PartCard

        scopes = tuple(c["scope"] for c in self.app.cards_of(self.message))  # type: ignore[attr-defined]
        titles = {card.title for card in self.query(PartCard) if not card.together}
        if not scopes and not titles:
            return self.message
        extras = self.message.get("extras") or []
        left = [e for e in extras if not (scopes and str(e.get("source") or "").startswith(scopes))]
        return {**self.message, "extras": [e for e in left if e.get("source") not in titles]}

    async def _show_cards(self) -> None:
        """Those that a tool made, below its call. The others stand in their texts."""
        from .incard import InCard

        parts, app = self.message["parts"], self.app
        wanted = {c["id"]: c for c in app.cards_of(self.message) if parts[c["part"]].get("type") == "tool"}  # type: ignore[attr-defined]
        for id in [id for id in self.cards if id not in wanted or not self.cards[id].is_attached]:
            await self.cards.pop(id).remove()
        after: dict[int, Widget] = {}
        for id, one in wanted.items():
            if id in self.cards:
                await self.cards[id].sync(one)
            else:
                self.cards[id] = InCard(app.workspace_id, self.message, one)  # type: ignore[attr-defined]
                await self.mount(self.cards[id], after=after.get(one["part"], self.pieces[one["part"]][1]))
            after[one["part"]] = self.cards[id]

    def _make(self, kind: str, part: dict[str, Any], live: bool) -> Widget:
        options = self.app.options  # type: ignore[attr-defined]
        if kind == "prose":
            return Prose(self.prose(part))
        if kind == "said":
            return Said(
                self.message, next(n for n, p in enumerate(self.message["parts"]) if p is part), self.prose(part), live
            )
        if kind == "step":
            usual = options["thoughts" if part["type"] == "reasoning" else "tools"] == "open"
            return Step(part, live, usual if self.open is None else self.open)
        widget = Static(classes=kind)
        widget.update(self._line(kind, part))
        if kind == "none":
            widget.display = False
        return widget

    def _line(self, kind: str, part: dict[str, Any]) -> Content:
        signs = self.app.signs  # type: ignore[attr-defined]
        if kind == "none":
            return Content("")
        if kind == "mine":
            return Content(clean(self.app.named(part["text"])).strip())  # type: ignore[attr-defined]
        of = part.get("type")
        name = one_line(part.get("name") or part.get("tag") or "")
        if part.get("said"):
            return Content.styled(f"{signs['me']} {clean(self.app.named(part['text'])).strip()}", "$accent")  # type: ignore[attr-defined]
        said = {
            "image": f"{signs['picture']} The model got {'#' + name if part.get('tag') else 'a picture'} here"
            if part.get("given")
            else f"{signs['picture']} {name or 'Picture'}",
            "made": f"{signs['made']} {name or 'A picture'}, still being made",
            "file": f"{signs['file']} {name}  {tokens((part.get('size') or len(part.get('text', ''))) / 3.7)} tokens",
            "context": f"{signs['note']} {one_line(part.get('title') or part.get('goal') or 'About something above', 120)}",
            "worked": f"{signs['done']} {one_line(part.get('text', ''))}",
        }.get(str(of), f"{signs['block']} {of}")
        return Content.styled(said, "$muted")

    async def show(self, message: Message, versions: list[str]) -> None:
        self.message, self.versions = message, versions
        if not self.is_attached:
            return
        streaming, wanted = message["status"] == "streaming", self._wanted()
        for at, (kind, part) in enumerate(wanted):
            live = streaming and at == len(wanted) - 1
            if at < len(self.pieces) and self.pieces[at][0] == kind:
                widget = self.pieces[at][1]
                if isinstance(widget, Prose):
                    await widget.show(self.prose(part))
                elif isinstance(widget, Said):
                    await widget.show(message, self.prose(part), live)
                elif isinstance(widget, Step):
                    widget.show(part, live)
                elif kind != "none":
                    widget.update(self._line(kind, part))  # type: ignore[attr-defined]
                continue
            new = self._make(kind, part, live)
            if at < len(self.pieces):
                old = self.pieces[at][1]
                await self.mount(new, after=old)
                await old.remove()
                self.pieces[at] = (kind, new)
            else:
                await self.mount(new, before=self.foot)
                self.pieces.append((kind, new))
        for _, widget in self.pieces[len(wanted) :]:
            await widget.remove()
        del self.pieces[len(wanted) :]
        seen = [(kind, widget) for kind, widget in self.pieces if kind != "none"]
        for (before, _), (_, widget) in zip(seen, seen[1:]):  # A line of room between the steps and what is said.
            widget.set_class(before not in ("prose", "said"), "after")
        if not streaming:
            for _, widget in self.pieces:
                if isinstance(widget, (Prose, Said)):
                    await widget.settle()
        await self._show_pictures()
        await self._show_cards()
        await self._show_making()
        self.draw_foot()

    async def _show_making(self) -> None:
        now = titled(running(self.loose.get("extras")), self.app.cards_of(self.message))  # type: ignore[attr-defined]
        there = next((w for w in self.children if isinstance(w, Making)), None)  # Not that of a card.
        if there and now:
            there.show(now)
        elif there:
            await there.remove()
        elif now:
            await self.mount(Making(self.message["id"], now), before=self.foot)

    async def _show_pictures(self) -> None:
        """Pictures that follow one another stand side by side, below the first of them."""
        wanted: dict[int, list[Shown]] = {}
        if self.app.pictures.on:  # type: ignore[attr-defined]
            first = -1
            for at, part in enumerate(self.message["parts"]):
                mine = of_part(part, self.message["id"])
                if part.get("type") != "image":
                    first = -1
                    if part.get("type") == "tool" and mine:
                        wanted[at] = mine
                elif mine:
                    first = at if first < 0 else first
                    wanted.setdefault(first, []).extend(mine)
            if cards := of_extras(self.loose):
                wanted[-1] = cards
        for at in [at for at in self.seen if at not in wanted or not self.seen[at].is_attached]:
            await self.seen.pop(at).remove()
        for at, shown in wanted.items():
            if at in self.seen:
                await self.seen[at].show(shown)
            else:
                self.seen[at] = Gallery(shown)
                await self.mount(
                    self.seen[at],
                    **(
                        {"before": next(iter(self.query(Making)), self.foot)}
                        if at < 0
                        else {"after": self.pieces[at][1]}
                    ),
                )  # type: ignore[arg-type]

    def draw_foot(self) -> None:
        signs, m, out = self.app.signs, self.message, []  # type: ignore[attr-defined]
        for extra in self.loose.get("extras") or []:
            if extra["status"] == "running":
                continue  # See making.py.
            if self.app.pictures.on and extra["images"] and extra["status"] != "running" and not extra.get("note"):  # type: ignore[attr-defined]
                continue  # They are there themselves, with their names.
            state = (
                "did not work"
                if extra["status"] == "error"
                else (f"{len(extra['images'])} pictures" if len(extra["images"]) != 1 else "1 picture")
            )
            note = one_line(extra.get("note") or "", 120)
            out.append(
                Content.assemble(
                    (f"{signs['made']} ", "$accent"),
                    one_line(extra["title"], 80),
                    (
                        f"  {state}"
                        + (f"  #{extra['tag']}" if extra.get("tag") else "")
                        + (f"  {note}" if note else ""),
                        "$muted",
                    ),
                )
            )
        if m.get("error"):
            out.append(Content.styled(f"{signs['bad']} {clean(m['error'])}", "$danger"))
        usage = m.get("usage") or {}
        if m["role"] == "assistant" and m["status"] == "done":
            nothing = not any(
                p.get("type") == "tool" or p.get("type") == "text" and p["text"].strip() for p in m["parts"]
            )
            said = (
                "This reply reached the token limit, or the context of the model is full."
                if usage.get("finish_reason") == "length"
                else "Stopped at the limit for tool steps in one reply. /continue gives it more."
                if usage.get("finish_reason") == "max_steps"
                else "The model returned an empty reply."
                if nothing
                else ""
            )
            if said:
                out.append(Content.styled(said, "$muted"))
        if usage.get("left_out"):
            out.append(
                Content.styled(
                    f"The {usage['left_out']} oldest messages no longer fit and were left out of this request.",
                    "$muted",
                )
            )
        for undone, words in ((False, "Changed"), (True, "Put back")):
            if paths := sorted({c["path"] for c in m.get("changes") or [] if c["undone"] is undone}):
                out.append(
                    Content.assemble(
                        (f"{signs['note']} {words} {len(paths)} file{'' if len(paths) == 1 else 's'}", "$ink"),
                        (f"  {one_line(', '.join(paths), 160)}", "$muted"),
                    )
                )
        facts = []
        if m["status"] in ("stopped", "interrupted"):
            facts.append("Stopped" if m["status"] == "stopped" else "Cut off")
        if len(self.versions) > 1:
            facts.append(f"version {self.versions.index(m['id']) + 1} of {len(self.versions)}")
        if m.get("pinned"):
            facts.append("pinned")
        if (
            m["role"] == "assistant"
            and self.app.options["show_model"]
            and m["status"] != "streaming"
            and m.get("model")
        ):  # type: ignore[attr-defined]
            facts.append(self.app.name_of(m["model"]))  # type: ignore[attr-defined]
            if speed := (m.get("usage") or {}).get("tokens_per_second"):
                facts.append(f"{speed:.0f} tokens/s")
        if facts:
            out.append(Content.styled(f" {signs['sep']} ".join(facts), "$muted"))
        if m.get("compact"):
            n = m["compact"]
            size = f"  {tokens(n['before'])} → {tokens(n['after'])} tokens" if n.get("before") else ""
            out.append(
                Content.styled(
                    f"{signs['note']} "
                    + ("Older notes" if m.get("old_notes") else "The model has notes on everything above")
                    + size,
                    "$muted italic",
                )
            )
        self.foot.display = bool(out)
        self.foot.update(Content("\n").join(out))

    def fold(self, open: bool | None) -> None:
        self.open = open
        for _, widget in self.pieces:
            if isinstance(widget, Step):
                widget.fold(bool(open))


class Log(VerticalScroll):
    """The messages. Only the newest are drawn, and older ones come when one scrolls up to them. It follows what is written until the reader goes up."""

    AT_ONCE = 24
    can_focus = False

    class Older(Event):
        pass

    def __init__(self) -> None:
        super().__init__(id="log")
        self.views: list[MessageView] = []
        self.hidden = 0
        self.more = Static(id="older")
        self.more.display = False
        self.open: bool | None = None
        self._reading: tuple[Widget, int] | None = None
        self._wide = self._moves = 0
        self._loading = False

    def compose(self) -> ComposeResult:
        yield self.more

    def on_mount(self) -> None:
        self.anchor()

    @property
    def scroll_offset(self) -> Offset:
        # Textual goes above the start when a chat that follows its end gets shorter than the screen, as with a picture that is smaller than was thought.
        return Offset(max(0, super().scroll_offset.x), max(0, super().scroll_offset.y))

    @property
    def follows(self) -> bool:
        return self.is_vertical_scroll_end or not self.max_scroll_y

    async def show(self, path: list[Message], versions: dict[str, list[str]], fresh: bool) -> None:
        if fresh:
            for view in self.views:
                await view.remove()
            self.views, self.open = [], None
            start = max(0, len(path) - self.AT_ONCE)
        else:
            first = self.views[0].message["id"] if self.views else None
            start = next((i for i, m in enumerate(path) if m["id"] == first), max(0, len(path) - self.AT_ONCE))
        shown = path[start:]
        same = 0
        while same < min(len(shown), len(self.views)) and shown[same]["id"] == self.views[same].message["id"]:
            same += 1
        for view in self.views[same:]:
            await view.remove()
        del self.views[same:]
        for view, message in zip(self.views, shown):
            if (
                view.message != message
                or view.versions != versions[message["id"]]
                or view.message["status"] == "streaming"
                or any(isinstance(w, Prose) and w.stream for _, w in view.pieces)
            ):
                await view.show(message, versions[message["id"]])
        new = [MessageView(m, versions[m["id"]], self.open) for m in shown[same:]]
        if new:
            await self.mount_all(new)
            self.views += new
        self._say_hidden(start)
        if fresh:
            self._reading = None
            self.anchor()

    def _say_hidden(self, count: int) -> None:
        self.hidden = count
        self.more.display = count > 0
        self.more.update(Content.styled(f"{count} older messages. Scroll up for more", "$muted"))

    async def older(self, path: list[Message], versions: dict[str, list[str]]) -> None:
        """Puts more in front, without what is being read moving."""
        if self._loading or not self.hidden:
            return
        self._loading = True
        try:
            start = max(0, self.hidden - self.AT_ONCE)
            new, first = (
                [MessageView(m, versions[m["id"]], self.open) for m in path[start : self.hidden]],
                self.views[0] if self.views else None,
            )
            away = (first.virtual_region.y - self.scroll_y) if first else 0
            await self.mount_all(new, after=self.more)
            self.views[:0] = new
            self._say_hidden(start)

            def back() -> None:
                if first and first.is_attached:
                    self.scroll_to(y=first.virtual_region.y - away, animate=False, immediate=True, force=True)
                self._loading = False

            self.call_after_refresh(lambda: self.call_after_refresh(back))
        except BaseException:
            self._loading = False
            raise

    def watch_scroll_y(self, old: float, new: float) -> None:
        super().watch_scroll_y(old, new)
        if self.size.width == self._wide and not self._loading and not self._moves:
            self._remember()
        if new <= 1 and new < old and self.hidden and not self._loading:
            self.post_message(self.Older())

    def _remember(self) -> None:
        self._reading = None
        if not self.follows:
            top = self.scroll_y
            for view in self.views:
                if view.virtual_region.bottom > top:
                    self._reading = (view, int(top - view.virtual_region.y))
                    return

    def on_resize(self, event: events.Resize) -> None:
        """Lines wrap anew in another width. Who was reading further up stays at the same message."""
        if event.size.width == self._wide:
            return
        self._wide = event.size.width
        if not self._reading:
            return
        self._moves += 1
        mine = self._moves

        def back() -> None:
            if mine != self._moves:
                return  # The size changed once more.
            if self._reading and self._reading[0].is_attached:
                view, line = self._reading
                self.scroll_to(
                    y=view.virtual_region.y + min(line, max(0, view.virtual_region.height - 1)),
                    animate=False,
                    immediate=True,
                    force=True,
                )
            self._moves = 0

        self.call_after_refresh(lambda: self.call_after_refresh(back))

    def page(self, way: int) -> None:
        self.lines(way * max(1, self.size.height - 2))

    def lines(self, by: int) -> None:
        self.release_anchor()
        self.scroll_relative(y=by, animate=False)

    def follow_end(self) -> None:
        self.scroll_end(animate=False)
        self.anchor()

    def fold_all(self) -> None:
        self.open = not self.open
        for view in self.views:
            view.fold(self.open)
