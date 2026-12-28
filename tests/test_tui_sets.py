"""Forge's cards for edits and with sets, in the terminal. They are those of test_forge_panel.py, which needs the browser of the tests."""

from __future__ import annotations

import pytest

pytest.importorskip("playwright")

from tui.incard import InCard
from tui.windows import Menu

from .test_forge_panel import edits, many_sets
from .test_panels import cards, field
from .test_plugins import forged
from .test_tui import Screen, home, play
from .test_tui_cards import on
from .test_tui_pages import forge


def test_pictures_of_an_edit_and_their_order(edits):
    client, chat, message = edits
    n = next(n for n, c in enumerate(cards(client, message)) if c["panel"]["title"] == "Edit 0")

    def which():
        return field(cards(client, message)[n], "Edit 0: which")["value"]

    async def story(s: Screen):
        await s.until(lambda: len(s.app.main.query(InCard)) == len(cards(client, message)), "the cards")
        s.app.to_card(message, cards(client, message)[n]["id"])
        await s.until(lambda: s.app.inside, "the card")
        await on(s, "Pictures")
        await s.press("enter")
        await s.until(lambda: s.app.screen.query("#find"), "the pictures of the chat")
        await s.press(*"img:2", "enter")
        await s.until(lambda: which() == ["img:1", "img:2"], "both")
        await s.until(lambda: s.app.screen.query("#find"), "the list again")
        await s.shows("2. #img:2")
        await s.press("escape")
        await s.until(lambda: "another first" in s.text(), "the way to put another first")
        await s.press("right")
        await s.until(lambda: which() == ["img:2", "img:1"], "the other way round")

    play(client, story, chat=chat)


def test_sets_of_a_card(many_sets):
    client, chat, message = many_sets

    def card():
        return cards(client, message)[0]

    def tabs():
        return next(e for e in card()["panel"]["body"] if e["kind"] == "tabs")

    async def story(s: Screen):
        await s.until(lambda: len(s.app.main.query(InCard)) == len(cards(client, message)), "the cards")
        s.app.to_card(message, card()["id"])
        await s.shows("Bike")
        page = s.app.inside
        await on(s, tabs()["name"])
        await s.press("right")
        await s.until(lambda: tabs()["value"] == "Bike", "the next set")
        await s.shows("a red bike, morning")
        await s.press("shift+f10")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press(next(k for k, a in page.letters().items() if a["id"] == "take_out"))
        await s.shows("can be brought back")  # It asks, as that is one that takes away.
        await s.press("down", "enter")
        await s.until(lambda: "Bike" not in [o["value"] for o in tabs()["options"]], "it to be gone")
        await s.until(lambda: any(a["id"] == "back:Bike" for a in page.one["panel"]["actions"]), "the way back")
        await s.until(lambda: not page.pressing, "the end of it")
        page.press(next(a for a in page.one["panel"]["actions"] if a["id"] == "back:Bike"))
        await s.until(lambda: "Bike" in [o["value"] for o in tabs()["options"]], "it to be back")
        await s.until(lambda: not page.pressing, "the end of it")
        page.press(next(a for a in page.one["panel"]["actions"] if a.get("main")))
        await s.until(lambda: len(page.all) == 3, "a picture of each")
        await s.shows("(made)")

    play(client, story, chat=chat)
