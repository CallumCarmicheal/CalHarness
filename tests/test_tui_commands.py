"""Commands in the background, in the terminal."""

from __future__ import annotations

from tui.windows import Palette, Reader

from .test_background_commands import LONG, of, run
from .test_tui import home, play
from .test_tui_work import pick
from .test_workfiles import allow, project


def test_in_the_terminal(client, project):
    allow(client, "rwx")
    part = run(client, LONG)

    async def go(s):
        s.app.go_to_chat(client.chat)
        await s.until(lambda: s.app.chat.commands, "the chat")
        await s.shows("runs in the background")
        s.app.run_command("commands")
        await s.until(lambda: isinstance(s.app.screen, Palette) and s.app.screen.rows, "the list")
        await s.press("enter")
        await s.until(lambda: isinstance(s.app.screen, Reader) and "ä" in str(s.app.screen.said), "the output")
        await s.press("escape")
        await s.until(lambda: not isinstance(s.app.screen, Reader), "the chat again")
        s.app.run_command("commands")
        await pick(s, "Stop")
        await s.until(lambda: not s.app.chat.commands, "it to stop")

    play(client, go)
    assert of(client, part)["state"] == "stopped"
