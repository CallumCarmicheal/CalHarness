"""Plan first, in the terminal."""

from __future__ import annotations

from .test_tui import home, play
from .test_tui_work import pick


def test_in_the_terminal(client):
    chat = client.new_chat()

    async def go(s):
        s.app.go_to_chat(chat)
        await s.until(lambda: s.app.chat.info, "the chat")
        s.app.run_command("plan-first")
        await s.shows("nothing is changed until you accept")
        assert not s.app.plan_waits()
        client.send(chat, "tidy the notes")
        await s.until(lambda: s.app.plan_waits(), "the plan")
        await s.shows("/accept to start the work")
        s.app.run_command("accept-plan")
        await pick(s, "Accept, and ask me as usual")
        await s.until(lambda: s.app.approval() == "ask" and len(s.app.chat.path) == 4, "the work")
        await s.shows("The plan is accepted")

    play(client, go)
