"""The list of what can follow Ctrl+X."""

from __future__ import annotations

import pytest

from tui.app import Box
from tui.chords import Chords, columns, grouped
from tui.options import KEYS

from .test_tui import Screen, home, play
from .test_tui_sidebar import click

USUAL = {name: given for name, (given, _) in KEYS.items()}


def test_every_pair_is_in_it_once():
    groups = grouped(USUAL, "ctrl+x")
    pairs = sorted(p.key for _, some in groups for p in some)
    assert pairs == sorted(k.split()[1] for given in USUAL.values() for k in given if " " in k)
    assert len(set(pairs)) == len(pairs) > 25
    for count in (1, 2, 3, 5):
        side = columns(groups, count)
        assert len(side) <= count and [g for c in side for g in c] == groups


def test_a_letter_an_arrow_and_escape(client):
    chat = client.new_chat(title="Tomatoes")

    async def story(s: Screen):
        shown, box = s.app.main.query_one(Chords), s.app.main.query_one(Box)
        await s.shows("Ctrl+X more keys")
        await s.press("ctrl+x")
        await s.shows("Generated images")
        for words in (
            "K   Library",
            "[   Show or hide the list of chats",
            "Tab Into the visual reply",
            "Pictures and plugins",
        ):
            assert words in s.text()
        await s.press("escape")
        assert not shown.display and not s.app.chord and box.has_focus
        await s.press("ctrl+x", "1")  # Nothing has this key, and it does not end up in the text.
        assert not shown.display and box.text == ""
        await s.press("ctrl+x", "down", "down", "up")
        assert shown.display and shown.at == list(shown.places)[0]
        column = shown.places[shown.at][0]
        await s.press("right")
        assert shown.places[shown.at][0] == column + 1
        while shown.at != "k":
            await s.press("down")
        await s.press("enter")
        await s.until(lambda: s.app.page and s.app.page.title == "Library", "the Library")
        assert not shown.display
        await s.press("ctrl+x", "v")
        await s.until(lambda: s.app.page.title == "Generated images", "the pictures")

    play(client, story, chat=chat)


def test_by_mouse(client):
    chat = client.new_chat(title="Tomatoes")

    async def story(s: Screen):
        shown = s.app.main.query_one(Chords)
        await s.shows("more keys")
        await click(s, "more keys", inside="#status")
        await s.shows("Your message")
        await s.pilot.click("#title", offset=(1, 0))  # Beside it.
        await s.until(lambda: not shown.display, "no list")
        await click(s, "more keys", inside="#status")
        await s.shows("Your message")
        await click(s, "Library", inside="#chords")
        await s.until(lambda: s.app.page and s.app.page.title == "Library", "the Library")
        assert not shown.display

    play(client, story, chat=chat)


@pytest.mark.parametrize("size", [(40, 14), (80, 24), (112, 40), (200, 50)])
def test_in_every_size(client, size):
    async def story(s: Screen):
        shown = s.app.main.query_one(Chords)
        await s.press("ctrl+x")
        await s.until(lambda: shown.places, "the list")
        assert 0 < shown.region.width <= size[0] and shown.region.bottom <= size[1] and shown.region.y >= 0
        for key in list(shown.places):  # The chosen one can always be seen.
            await s.press("down")
            assert shown.at == key
            assert shown.scroll_y <= shown.places[key][1] < shown.scroll_y + shown.content_size.height
        await s.pilot.resize_terminal(60, 20)
        await s.shows("Ctrl+X, then")
        assert shown.region.right <= 60

    play(client, story, size=size)


def test_keys_of_the_user_are_in_it(client, home):
    home.mkdir(parents=True)
    (home / "tui.toml").write_text('[keys]\nlibrary = ["ctrl+x k", "ctrl+t l"]\nmade = ["ctrl+t v"]\n', "utf-8")

    async def story(s: Screen):
        await s.press("ctrl+t")
        await s.shows("V   Generated images")
        assert list(s.app.main.query_one(Chords).places) == ["l", "v"]

    play(client, story)
