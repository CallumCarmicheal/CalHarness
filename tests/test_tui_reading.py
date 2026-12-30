"""Esc between the text box and the chat, and what the keys do in the chat."""

from __future__ import annotations

from textual import events

from tui.asking import AskCard
from tui.box import Box
from tui.parts import Log

from .test_tui import ASK, Screen, home, play


def a_chat(client, many: int = 9) -> str:
    chat = client.new_chat(title="Long")
    for n in range(many):
        client.send(chat, f"markdown number {n}")
    return chat


async def at_end(s: Screen) -> tuple[Box, Log]:
    await s.done()
    box, log = s.app.main.query_one(Box), s.app.main.query_one(Log)
    await s.until(lambda: log.max_scroll_y > 40 and log.follows and box.has_focus, "the end of the chat")
    return box, log


def test_esc_goes_back_and_forth_and_the_arrows_scroll(client):
    chat = a_chat(client)

    async def story(s: Screen):
        box, log = await at_end(s)
        await s.shows("Esc scroll")
        await s.press(*"half", "escape")
        assert s.app.in_chat and not box.has_focus and log.has_class("reading")
        await s.shows("Esc write")
        end = log.scroll_y
        await s.press("up", "up", "up")
        await s.until(lambda: log.scroll_y == end - 6, "three times up")
        await s.press("down")
        await s.until(lambda: log.scroll_y == end - 4, "once down")
        # The end is the end: the keys stay in the chat, which follows a reply again.
        await s.press(*["down"] * 5)
        await s.until(lambda: log.follows, "the end")
        assert s.app.in_chat and box.text == "half"
        await s.press("home")
        await s.until(lambda: log.scroll_y < 5, "the start")
        await s.press("pagedown")
        await s.until(lambda: log.scroll_y > 5, "a page")
        await s.press("end")
        await s.until(lambda: log.follows, "the end once more")
        await s.press("escape")
        assert not s.app.in_chat and box.has_focus and not log.has_class("reading")
        await s.shows("Esc scroll")
        # Up in the box is still the box's.
        at = log.scroll_y
        await s.press("up")
        assert log.scroll_y == at and box.text == "half"
        await s.press("ctrl+up")
        assert s.app.in_chat
        await s.press("tab")
        assert box.has_focus

    play(client, story, chat=chat)


def test_what_is_typed_goes_into_the_box(client):
    chat = a_chat(client)

    async def story(s: Screen):
        box, log = await at_end(s)
        await s.press("escape", "up", "up", "up")
        at = log.scroll_y
        await s.press(*"Hey")
        assert box.text == "Hey" and box.has_focus and log.scroll_y == at
        await s.press("escape", "backspace")
        assert box.text == "He"
        await s.press("escape")
        s.app.post_message(events.Paste("llo"))
        await s.until(lambda: box.text == "Hello", "the paste")
        box.put("")
        await s.press("escape", "slash")
        await s.until(lambda: box.items, "the commands")
        await s.press("escape")  # Puts the commands away first.
        assert not box.items and not s.app.in_chat
        await s.press("escape")
        assert s.app.in_chat
        await s.press("ctrl+x")
        assert s.app.chord
        await s.press("escape")
        assert s.app.in_chat  # What was open closes first.

    play(client, story, chat=chat)


def test_a_message_from_the_place_one_reads(client):
    chat = a_chat(client)

    async def story(s: Screen):
        _, log = await at_end(s)
        await s.press("escape", "enter")
        assert s.app.chosen == s.app.chat.path[-1]["id"]
        await s.press("escape")
        assert not s.app.chosen and s.app.in_chat  # One step back, not two.
        await s.press("pageup", "pageup")
        at = log.scroll_y
        await s.press("enter")
        await s.pilot.pause(0.1)
        view = next(v for v in log.views if v.message["id"] == s.app.chosen)
        assert log.scroll_y == at
        assert view.virtual_region.bottom > at and view.virtual_region.y < at + log.size.height
        await s.press("up")
        await s.until(lambda: s.app.chosen not in (None, view.message["id"]), "the one before")
        await s.press("escape", "escape")
        assert s.app.main.query_one(Box).has_focus

    play(client, story, chat=chat)


def test_esc_stops_a_reply_only_from_the_box(client):
    chat = a_chat(client, 3)

    async def story(s: Screen):
        box = s.app.main.query_one(Box)
        await s.done()
        await s.say("slow story")
        await s.until(lambda: s.app.chat.running, "the reply")
        await s.shows("Ctrl+Up scroll")
        await s.press("ctrl+up")
        assert s.app.in_chat
        await s.press("escape")
        await s.pilot.pause(0.2)
        assert box.has_focus and s.app.chat.running  # Only back to the box.
        await s.press("escape")
        await s.until(lambda: not s.app.chat.running, "the end of the reply")
        assert not s.app.in_chat
        await s.press("escape")
        assert s.app.in_chat

    play(client, story, chat=chat)


def test_by_mouse(client):
    chat = a_chat(client)

    async def story(s: Screen):
        box, _ = await at_end(s)

        async def click(words: str) -> None:
            lines = s.text().split("\n")
            y = next(n for n, line in enumerate(lines) if words in line)
            await s.pilot.click(offset=(lines[y].index(words) + 1, y))
            await s.pilot.pause()

        await click("Esc scroll")
        assert s.app.in_chat
        await click("Home start")
        await s.until(lambda: s.app.main.query_one(Log).scroll_y < 5, "the start")
        assert s.app.in_chat
        await click("Esc write")
        assert box.has_focus
        await s.press("escape")
        await s.pilot.click(box)
        assert box.has_focus and not s.app.in_chat
        await s.shows("Esc scroll")

    play(client, story, chat=chat)


def test_a_question_waits_for_the_reader(client):
    client.call("PATCH", "/api/servers/user", {"enabled": True})
    client.wait_server("user")

    async def story(s: Screen):
        await s.say(ASK)
        await s.press("ctrl+up")
        assert s.app.in_chat
        await s.until(lambda: s.app.main.query(AskCard), "the question")
        await s.pilot.pause(0.2)
        assert s.app.in_chat  # Enter chooses a message, and does not answer.
        await s.press("escape")
        await s.until(lambda: s.app.main.query_one(AskCard).has_focus_within, "the question has the keys")

    play(client, story)


def test_an_empty_chat_has_nothing_to_read(client):

    async def empty(s: Screen):
        await s.press("escape")
        assert s.app.main.query_one(Box).has_focus and not s.app.in_chat

    play(client, empty)
