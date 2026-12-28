"""One picture as large as the terminal."""

from __future__ import annotations

from textual import events
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.content import Content
from textual.widgets import Label

from .pictures import Look, Picture, Shown
from .windows import Window

ZOOMS = (1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0)


class Viewer(Window):
    """One picture as large as the terminal, and the others of the chat beside it."""

    def __init__(self, all: list[Shown], at: int):
        super().__init__()
        self.all, self.at = all, at
        self.picture = Picture(all[at], whole=True)

    def compose(self) -> ComposeResult:
        with Vertical(id="viewer"):
            yield Label(id="viewer-title")
            yield self.picture
            yield Label(id="viewer-hint")

    def on_mount(self) -> None:
        self.say()
        self.set_interval(0.5, self.say)  # Its size is known once it is there.

    def say(self) -> None:
        self.follow()
        one, view, sep = self.all[self.at], self.picture.view, f" {self.app.signs['sep']} "  # type: ignore[attr-defined]
        size = self.app.pictures.sizes.get(one.url)  # type: ignore[attr-defined]
        facts = [
            f"{self.at + 1} of {len(self.all)}" if len(self.all) > 1 else "",
            f"#{one.tag}" if one.tag else "",
            f"{size[0]} × {size[1]}" if size else "",
            f"{view.zoom:g}×" if view.zoom > 1 else "",
            one.about,
        ]
        self.query_one("#viewer-title", Label).update(
            Content.assemble((one.name, "bold"), (f"  {sep.join(f for f in facts if f)}", "$muted"))
        )
        films = self.app.pictures.films  # type: ignore[attr-defined]
        move = "Arrows move" if view.zoom > 1 else "← → others" if len(self.all) > 1 else ""
        self.query_one("#viewer-hint", Label).update(
            Content(
                "   ".join(
                    t
                    for t in (
                        "Esc close",
                        move,
                        "+ − 0 zoom",
                        ("P stop" if films.plays(one.url) else "P play") if films.moving.get(one.url) else "",
                        "" if one.live else "S save",
                        "N name it in your message" if one.tag and not one.chat else "",
                        "O browser",
                    )
                    if t
                )
            )
        )

    def follow(self) -> None:
        """A preview goes on here, and in the end the picture itself takes its place."""
        one = self.all[self.at]
        if one.live and (new := self.app.newer(one)) and new != [one]:  # type: ignore[attr-defined]
            self.all[self.at : self.at + 1] = new
            self.picture.turn_to(new[0])

    def go(self, way: int) -> None:
        self.at = (self.at + way) % len(self.all)
        self.picture.shown, self.picture.last, self.picture.view = self.all[self.at], None, Look(1, 1, 3.0)
        self.picture.shot, self.picture.at, self.picture.round = None, 0, 0
        self.again()

    def again(self) -> None:
        self.picture.refresh()
        self.say()

    def zoom(self, way: int, x: float | None = None, y: float | None = None) -> None:
        v = self.picture.view
        level = ZOOMS[max(0, min(len(ZOOMS) - 1, ZOOMS.index(v.zoom) + way))] if way else 1.0
        self.picture.view = (
            Look(1, 1, 3.0, level, v.x if x is None else x, v.y if y is None else y) if level > 1 else Look(1, 1, 3.0)
        )
        self.again()

    def pan(self, x: int, y: int) -> None:
        v = self.picture.view
        size = self.app.pictures.sizes.get(self.all[self.at].url)  # type: ignore[attr-defined]
        if not size:
            return
        cell, room = self.app.pictures.cell, self.picture.size  # type: ignore[attr-defined]
        dots = room.width * cell[0], room.height * cell[1]
        size = size[0] * self.app.pictures.wider, size[1]  # type: ignore[attr-defined]
        scale = min(dots[0] / size[0], dots[1] / size[1], v.grow) * v.zoom
        half = [min(0.5, d / scale / s / 2) for d, s in zip(dots, size)]
        self.picture.view = Look(
            1,
            1,
            v.grow,
            v.zoom,
            *(min(1 - h, max(h, was + way * h / 2)) for was, way, h in zip((v.x, v.y), (x, y), half)),
        )
        self.again()

    def on_key(self, event: events.Key) -> None:
        big, key = self.picture.view.zoom > 1, event.key
        moves: dict[str, tuple[int, int]] = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}
        if big and key in moves:
            self.pan(*moves[key])
        elif key in ("right", "down", "space", "pagedown", "l", "j") and not big or key == "pagedown":
            self.go(1)
        elif key in ("left", "up", "pageup", "backspace", "h", "k") and not big or key == "pageup":
            self.go(-1)
        elif key in ("plus", "equals_sign"):
            self.zoom(1)
        elif key in ("minus", "0"):
            self.zoom(-1 if key == "minus" else 0)
        elif key in ("home", "end"):
            self.go(-self.at if key == "home" else len(self.all) - 1 - self.at)
        elif key == "p" and self.app.pictures.films.moving.get(self.all[self.at].url):  # type: ignore[attr-defined]
            self.picture.turn()
            self.say()
        elif key == "q":
            self.dismiss(None)
        elif key in ("s", "o") or key == "n" and self.all[self.at].tag and not self.all[self.at].chat:
            self.dismiss((key, self.all[self.at])) if key == "n" else self.app.with_picture(key, self.all[self.at])  # type: ignore[attr-defined]
        else:
            return
        event.stop()

    def on_mouse_scroll_up(self) -> None:
        self.zoom(1)

    def on_mouse_scroll_down(self) -> None:
        self.zoom(-1) if self.picture.view.zoom > 1 else None

    def on_click(self, event: events.Click) -> None:
        if event.widget is self or event.widget is self.picture and event.chain == 2:
            self.dismiss(None)
