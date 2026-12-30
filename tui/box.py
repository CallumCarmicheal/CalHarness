"""The message box, with the commands that show while a slash is typed."""

from __future__ import annotations

from textual import events
from textual.content import Content
from textual.message import Message as Event
from textual.widgets import Static

from .chat import one_line
from .commands import Command, matching, plain, read_slash
from .fields import Area


class Box(Area):
    class Sent(Event):
        def __init__(self, text: str):
            super().__init__()
            self.text = text

    class Picked(Event):
        """A command, with what was written after it."""

        def __init__(self, command: Command, text: str | None):
            super().__init__()
            self.command, self.text = command, text

    class Unknown(Event):
        def __init__(self, name: str):
            super().__init__()
            self.name = name

    def __init__(self) -> None:
        super().__init__(
            id="box", soft_wrap=True, show_line_numbers=False, highlight_cursor_line=False, tab_behavior="focus"
        )
        self.items: list[Command] = []
        self.at = 0
        self.closed = ""  # The text whose list was put away.
        self.past: list[str] = []
        self.back = 0  # How far back in it.
        self.draft = ""
        self.begins = 0  # Where the # or @ stands that the items are for.

    # --- the list of commands ---

    def refresh_items(self) -> None:
        found = read_slash(self.text) if self.text != self.closed else None
        items: list[Command] = []
        if found:
            name, rest = found
            known = self.app.commands()  # type: ignore[attr-defined]
            if rest is None:
                items = matching(known, name)
            elif (command := self._called(known, name)) and command.list:
                words = plain(rest).split()
                items = [c for c in command.list() if all(w in plain(f"{c.title} {c.words}") for w in words)]
            elif command:
                items = [command]
        if not items and self.text != self.closed and not (found and found[1] is None):
            row, column = self.cursor_location
            line = self.document.get_line(row)
            self.begins, items = self.app.completions(line[:column], line[column:])  # type: ignore[attr-defined]
        elif items and items[0].ask and items[0].files and found and found[1]:
            row, column = self.cursor_location
            line = self.document.get_line(row)
            self.begins, named = self.app.completions(line[:column], line[column:])  # type: ignore[attr-defined]
            items = named or items
        if [c.id for c in items] != [c.id for c in self.items]:
            self.at = 0
        self.items = items
        self.screen.query_one(Offers).show(items, self.at)

    @staticmethod
    def _called(known: list[Command], name: str) -> Command | None:
        return next((c for c in known if plain(name) in c.slash), None)

    def _choose(self, command: Command, only_name: bool = False) -> None:
        if command.insert:
            row, column = self.cursor_location
            self.replace(self.app.completed(command), (row, self.begins), (row, column))  # type: ignore[attr-defined]
            return
        name, rest = read_slash(self.text) or ("", None)
        if rest is None and command.slash and (only_name or command.list or command.ask and not command.empty):
            self.put(f"/{command.slash[0]} ")
            return
        if command.ask and not (rest or "").strip() and not command.empty:
            return
        self.put("")
        self.post_message(
            self.Picked(command, "" if rest is None and command.empty and command.group != "Plugins" else rest)
        )

    def put(self, text: str) -> None:
        self.load_text(text)
        self.move_cursor(self.document.end)
        self.refresh_items()

    # --- keys ---

    async def _on_key(self, event: events.Key) -> None:
        key = event.key
        took = True
        if self.items and key in ("up", "down"):
            self.at = (self.at + (1 if key == "down" else -1)) % len(self.items)
            self.screen.query_one(Offers).show(self.items, self.at)
        elif self.items and key == "tab":
            self._choose(self.items[self.at], only_name=True)
        elif key == "tab" and not self.text and self.app.take_suggestion(0):  # type: ignore[attr-defined]
            pass
        elif key == "enter" and self.items:
            if not self.items[self.at].off:
                self._choose(self.items[self.at])
        elif key in ("enter", "ctrl+enter", "alt+enter", "shift+enter", "ctrl+j"):
            by_ctrl = self.app.send_key == "ctrl"  # type: ignore[attr-defined]
            # Many terminals give Ctrl+Enter as Ctrl+J.
            if key in ("ctrl+enter", "alt+enter", "ctrl+j") if by_ctrl else key == "enter":
                # For terminals that cannot tell Shift+Enter.
                if not by_ctrl and self.document.get_line(self.cursor_location[0])[: self.cursor_location[1]].endswith(
                    "\\"
                ):
                    self.action_delete_left()
                    self.insert("\n")
                else:
                    self.send()
            else:
                self.insert("\n")
        elif (
            key == "up" and self.cursor_location[0] == 0 and (not self.text or self.back) and self.back < len(self.past)
        ):
            if not self.back:
                self.draft = self.text
            self.back += 1
            self.put(self.past[-self.back])
        elif key == "down" and self.back and self.cursor_location == self.document.end:
            self.back -= 1
            self.put(self.past[-self.back] if self.back else self.draft)
        else:
            took = False
            if event.is_printable or key in ("backspace", "delete"):
                self.back = 0
        if took:
            event.stop()
            event.prevent_default()
        else:
            await super()._on_key(event)

    async def _on_paste(self, event: events.Paste) -> None:
        event.stop()
        event.prevent_default()
        if text := self.app.pasted(event.text):  # type: ignore[attr-defined]
            self.replace(text, *self.selection)

    def send(self) -> None:
        text = self.text
        if not text.strip() and not self.app.files:  # type: ignore[attr-defined]
            return None
        if found := read_slash(text):
            return void(self.post_message(self.Unknown(found[0])))
        self.back = 0
        self.post_message(self.Sent(text.strip("\n")))
        return None

    def close_items(self) -> bool:
        if not self.items:
            return False
        self.closed = self.text
        self.refresh_items()
        return True

    def on_text_area_changed(self) -> None:
        if self.text != self.closed:
            self.closed = ""
        self.refresh_items()
        self.app.box_changed()  # type: ignore[attr-defined]

    def on_focus(self) -> None:
        self.app.back_in_box()  # type: ignore[attr-defined]

    def on_text_area_selection_changed(self) -> None:
        self.refresh_items()


def void(_: object) -> None:
    return None


class Offers(Static):
    """What fits to the slash, above the box."""

    def __init__(self) -> None:
        super().__init__(id="offers")
        self.display = False

    def show(self, items: list[Command], at: int) -> None:
        self.display = bool(items)
        if not items:
            return
        most = max(3, min(8, self.app.size.height // 3))
        start = max(0, min(at - most // 2, len(items) - most))
        room = max(20, self.screen.query_one("#box").size.width)
        rows = []
        for i, c in enumerate(items[start : start + most], start):
            if c.insert:
                line = Content.assemble(
                    (c.title, "$accent bold" if i == at else "$ink"), (f"  {one_line(c.hint, 200)}", "$muted")
                )
                rows.append(line.truncate(room, ellipsis=True, pad=True).stylize("on $hover" if i == at else ""))
                continue
            name = f"/{c.slash[0]}" if c.slash else c.title
            about = c.off or (c.title if c.slash else c.hint)
            line = Content.assemble(
                (name.ljust(16), "$accent bold" if i == at else "$ink"),
                (f" {one_line(about, 200)}", "$muted"),
                (f"  {c.placeholder}" if c.placeholder and i == at else "", "$muted italic"),
            )
            rows.append(line.truncate(room, ellipsis=True, pad=True).stylize("on $hover" if i == at else ""))
        if len(items) > most:
            rows.append(Content.styled(f"{at + 1} of {len(items)}", "$muted"))
        self.update(Content("\n").join(rows))
