"""Newer versions in the terminal. GitHub is a stand-in, see test_updates.py."""

from .test_compaction import wait_for
from .test_tui import Screen, play
from .test_tui_around import command, on
from .test_updates import github, look, program, restarts, told


def test_looking_ignoring_and_updating(client, told):
    asked = restarts(client)
    look(client)

    async def story(s: Screen):
        await s.until(lambda: any("1.1.0 is out" in str(n.message) for n in s.app._notifications), "the notice")
        await command(s, "/settings")
        await on(s, "About CalHarness")
        await s.press("enter")
        await s.shows("You have 1.0.0")
        await s.press("i")
        await s.shows("Tell me of this version again")
        assert client.call("GET", "/api/updates")["ignored"]
        await s.press("l")
        await s.press("u")
        await s.shows("Update to CalHarness 1.1.0?")
        await s.press("down", "enter")
        await s.until(lambda: asked, "the restart")

    play(client, story)
