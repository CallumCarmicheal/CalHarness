"""The reasoning effort in the terminal."""

from .test_efforts import HERETIC
from .test_providers import strata, use
from .test_tui import Screen, play
from .test_tui_around import command


def test_choosing_it_in_the_terminal(client, strata):
    server = strata()
    server.app.state.strata.update(HERETIC)
    use(client, server)
    chat = client.new_chat(model="qwen4-small")
    client.send(chat, "hello")

    async def story(s: Screen):
        await s.until(lambda: s.app.effort == (HERETIC["reasoning_options"][0]["values"], "high"), "the levels")
        await command(s, "/effort")
        await s.shows("Extra high")
        await s.press(*"extra", "enter")
        await s.until(lambda: s.app.effort[1] == "xhigh", "the level")

    play(client, story, chat=chat)
    assert client.state(chat)["chat"]["overrides"]["reasoning_effort"] == "xhigh"
