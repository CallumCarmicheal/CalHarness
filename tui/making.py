"""Pictures in the making, below the reply they belong to: how far each is, how it looks so far, and a way to stop it."""

from __future__ import annotations

from typing import Any

from textual import work
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.content import Content
from textual.style import Style
from textual.widgets import Static

from .chat import one_line
from .client import Failed
from .pictures import Gallery, Shown, can_be_seen

EACH = 1.0  # Seconds between two questions, as on the page.


def running(extras: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return [e for e in extras or [] if e.get("status") == "running"]


def name_of(e: dict[str, Any]) -> str:
    return one_line(e.get("label") or e.get("title") or "A picture", 60)


def titled(extras: list[dict[str, Any]], cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """With the names of their cards, which say more than the name of a block."""
    names = {c["scope"]: c["panel"]["title"] for c in cards if c.get("scope") and c.get("panel")}
    return [
        {**e, "label": name}
        if (name := next((t for scope, t in names.items() if str(e.get("source") or "").startswith(scope)), ""))
        else e
        for e in extras
    ]


def share_of(how: dict[str, Any]) -> float | None:
    share = how.get("share")
    return (
        min(1.0, max(0.0, share))
        if isinstance(share, (int, float)) and not isinstance(share, bool) and share == share
        else None
    )


class Making(Vertical):
    """All that is being made from one message. It asks only while it can be seen."""

    def __init__(self, message: str, extras: list[dict[str, Any]]):
        super().__init__(classes="making")
        self.message, self.extras = message, extras
        self.how: dict[str, dict[str, Any]] = {}
        self.stopping: set[str] = set()
        self.asking = False

    def compose(self) -> ComposeResult:
        yield Static()
        yield Gallery([])

    def on_mount(self) -> None:
        self.set_interval(EACH, self.ask)
        self.draw()
        self.ask()

    def on_resize(self) -> None:
        self.draw()

    def show(self, extras: list[dict[str, Any]]) -> None:
        if gone := [e["id"] for e in self.extras if e["id"] not in {x["id"] for x in extras}]:
            self.app.end_previews(gone)  # type: ignore[attr-defined]
            self.extras = extras
            self.call_later(self.follow)
        self.extras = extras
        self.draw()

    def on_unmount(self) -> None:
        self.app.end_previews([e["id"] for e in self.extras])  # type: ignore[attr-defined]

    def ask(self) -> None:
        if self.extras and not self.asking and can_be_seen(self):
            self.asking = True
            self._ask()

    @work
    async def _ask(self) -> None:
        app: Any = self.app
        try:
            got = await app.client.call("GET", f"/messages/{self.message}/progress")
            for e in self.extras:
                if isinstance(how := got.get(e["id"]), dict):
                    self.how[e["id"]] = how
                    if app.pictures.on and isinstance(how.get("picture"), str):
                        await app.pictures.live(e["id"], how["picture"])
            await self.follow()
        except Failed:
            return  # The chat says it when nobody answers.
        finally:
            self.asking = False

    async def follow(self) -> None:
        """The previews, each at its own place."""
        if self.is_attached and (galleries := self.query(Gallery)):
            store: Any = self.app.pictures  # type: ignore[attr-defined]
            await galleries.first(Gallery).show(
                [
                    Shown(
                        store.lives[e["id"]][1],
                        name_of(e),
                        one_line(e.get("tag") or "", 90),
                        "Not finished",
                        self.message,
                        e["id"],
                    )
                    for e in self.extras
                    if store.on and e["id"] in store.lives
                ]
            )
            self.draw()

    def draw(self) -> None:
        if not (found := self.query(Static)):
            return
        signs, wide, lines = self.app.signs, max(20, self.size.width or 80), []  # type: ignore[attr-defined]
        full, rest = ("#", "-") if self.app.options["symbols"] == "ascii" else ("━", "─")  # type: ignore[attr-defined]
        for e in self.extras:
            how = self.how.get(e["id"]) or {}
            share, note = share_of(how), one_line(how.get("note") or ("" if how else "Being made"), 80)
            stop = (
                Content.styled("Stopping…", "$muted")
                if e["id"] in self.stopping
                else Content.styled("Stop", "$accent underline").stylize(
                    Style.from_meta({"@click": f"app.stop_making('{self.message}', '{e['id']}')"})
                )
            )
            far = f"{share:.0%}  " if share is not None else ""
            said = Content.assemble((far, "$accent"), (f"{note}  " if note else "", "$muted"), stop)
            if wide - said.cell_length < 16:  # No room for all of it.
                said = Content.assemble((far, "$accent"), stop)
            room = wide - said.cell_length - 4
            bar = min(24, room - 14) if share is not None else 0
            name = Content(name_of(e)).truncate(max(3, room - (bar + 2 if bar >= 8 else 0)), ellipsis=True)
            done = round(bar * (share or 0))
            lines.append(
                Content.assemble(
                    (f"{signs['run']} ", "$accent"),
                    name,
                    "  ",
                    *([(full * done, "$accent"), (rest * (bar - done), "$line"), "  "] if bar >= 8 else []),
                    said,
                )
            )
        found.first(Static).update(Content("\n").join(lines))
        self.display = bool(lines)
