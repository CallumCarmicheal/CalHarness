"""A question on the side: a small chat that knows the open one as it was, and that is only in the memory of the server. The same as AsideView.tsx."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from textual import events, on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.css.query import NoMatches
from textual.widgets import Button, Input, Label, Static

from .asking import AskCard
from .chat import Chat, duration, versions_of
from .client import Client, Failed
from .fields import Field
from .parts import Log
from .windows import Window


class Aside(Window):
    """Closes with None and stays, or with "keep" or "drop"."""

    BINDINGS = [Binding("ctrl+s", "keep", "Keep", priority=True)]

    def __init__(self, client: Client, id: str, admin: bool):
        super().__init__()
        self.client, self.chat_id, self.admin = client, id, admin
        self.chat = Chat()
        self.changed = asyncio.Event()
        self.since = time.monotonic()

    def compose(self) -> ComposeResult:
        with Vertical(classes="window tall wide"):
            yield Label(
                Content.assemble("On the side", ("  Nothing here becomes part of the chat", "$muted")),
                classes="window-title",
            )
            yield Log()
            yield Static(id="aside-busy")
            yield Field(placeholder="Ask more", id="aside-box")
            with Horizontal(classes="buttons"):
                yield Button("Keep as a chat", id="aside-keep", compact=True)
                yield Button("Throw away", id="aside-drop", compact=True)
            yield Label(
                "Enter ask   Ctrl+S keep as a chat   Esc stop, then put away. /aside brings it back", classes="hint"
            )

    def on_mount(self) -> None:
        self.query_one("#aside-box").focus()
        self.set_interval(0.5, self.tick)
        self.follow()
        self.drawing()

    def tick(self) -> None:
        for line in self.query("#aside-busy").results(Static):  # None while it closes.
            line.update(
                Content.styled(
                    f"Working on it  {duration(time.monotonic() - self.since)}" if self.chat.running else "", "$muted"
                )
            )

    @work(exclusive=True, group="aside")
    async def follow(self) -> None:
        while True:
            try:
                async for event in self.client.events(f"/chats/{self.chat_id}/events"):
                    was = self.chat.running
                    if self.chat.take(event)[0] == "deleted":
                        return self.gone()
                    if self.chat.running and not was:
                        self.since = time.monotonic()
                    self.changed.set()
            except Failed as error:
                if error.code:
                    return self.gone()
            await asyncio.sleep(1)

    def gone(self) -> None:
        self.app.tell("This question on the side is gone.")  # type: ignore[attr-defined]
        self.dismiss("gone")

    @work(exclusive=True, group="aside-drawing")
    async def drawing(self) -> None:
        while True:
            await self.changed.wait()
            self.changed.clear()
            path, after = self.chat.path, self.chat.info.get("starts_after")
            start = next((i + 1 for i, m in enumerate(path) if m["id"] == after), 0)
            try:
                await self.query_one(Log).show(path[start:], versions_of(self.chat.messages), False)
                await self._ask()
                self.tick()
            except NoMatches:
                if self.query(Log):
                    raise
                return  # It was closed meanwhile.
            await asyncio.sleep(0.05)

    async def _ask(self) -> None:
        part, old = self.chat.waiting, next(iter(self.query(AskCard)), None)
        if old and part and old.part["call_id"] == part["call_id"]:
            return old.show(part)
        if old:
            await old.remove()
            self.query_one("#aside-box").focus()
        if part:
            card = AskCard(part, self.admin)
            card.fit(self.size.height * 2 // 3)
            await self.query_one(".window").mount(card, before=self.query_one("#aside-box"))
            card.focus_first()
        return None

    @on(Log.Older)
    def _older(self, event: Log.Older) -> None:
        event.stop()

    @on(AskCard.Edit)
    def _edit(self, event: AskCard.Edit) -> None:
        event.stop()
        self.app._edit_call(event)  # type: ignore[attr-defined]

    @on(AskCard.Answered)
    async def _answered(self, event: AskCard.Answered) -> None:
        event.stop()
        if (
            await self._send("approve", {"call_id": event.call, **event.body}) is None
            or event.body["decision"] == "hold"
        ):
            for card in self.query(AskCard):
                card.failed()

    async def _send(self, what: str, body: Any = None) -> Any:
        return await self.app.ask("POST", f"/chats/{self.chat_id}/{what}", body)  # type: ignore[attr-defined]

    @on(Input.Submitted, "#aside-box")
    async def _more(self, event: Input.Submitted) -> None:
        event.stop()
        text, box = event.value.strip(), self.query_one("#aside-box", Input)
        if not text:
            return None
        if self.chat.running:
            return self.app.tell("Wait for the answer, or stop it with Esc.")  # type: ignore[attr-defined]
        box.value = ""
        if await self._send("send", {"text": text}) is None and not box.value:
            box.value = text
        else:
            self.query_one(Log).anchor()
        return None

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss("drop") if event.button.id == "aside-drop" else self.action_keep()

    def action_keep(self) -> None:
        if self.chat.running:
            return self.app.tell("Wait for the answer first.")  # type: ignore[attr-defined]
        self.dismiss("keep")
        return None

    def action_leave(self) -> None:
        if self.chat.running:
            self.run_worker(self._send("stop"))
        else:
            self.dismiss(None)

    def on_key(self, event: events.Key) -> None:
        if event.key in ("pageup", "pagedown"):
            event.stop()
            self.query_one(Log).page(-1 if event.key == "pageup" else 1)
