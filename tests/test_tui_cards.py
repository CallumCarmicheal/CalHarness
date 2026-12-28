"""Cards of plugins in the terminal: with a small plugin that has one of everything, and with Forge's image card and a Forge that draws samples."""

from __future__ import annotations

from textual.widgets import Input, TextArea

from tui.box import Box
from tui.cards import Card
from tui.forms import KEEP, Row, number_in, stepped
from tui.fences import with_cards
from tui.windows import Menu

from .test_panels import DISH, block_id, cards, field, kitchen  # noqa: F401
from .test_plugins import reply_with, until
from .test_tui import Screen, home, play  # noqa: F401
from .test_tui_pages import forge  # noqa: F401


def test_a_card_stands_where_its_code_was():
    card = {
        "id": "dish:a b",
        "part": 0,
        "block": 1,
        "panel": {"title": "Soup *hot* [x](http://evil)", "about": "for 2"},
    }
    text = "One\n```python\nx\n```\nand\n```dish\nboil\n```\nend"
    shown = with_cards(text, 0, [card], "#")
    assert (
        "```python\nx\n```" in shown
        and "boil" not in shown
        and "](card:dish%3Aa%20b)" in shown
        and "](http" not in shown
        and shown.endswith("end")
    )
    assert with_cards(text, 1, [card], "#") == text and "Broke" in with_cards(
        text, 0, [{**card, "panel": None, "error": "Broke"}], "#"
    )


def test_steps_and_numbers():
    share = {"kind": "number", "value": None, "usual": 0.5, "min": 0, "max": 1}
    assert (
        stepped(share, 1) == 0.55
        and stepped({**share, "value": 1}, 1) is KEEP
        and stepped({**share, "value": 3, "max": 9, "whole": True}, -1) == 2
    )
    options = [
        {"value": "a", "label": "A"},
        {"value": "b", "label": "B", "off": "Sold out"},
        {"value": "c", "label": "C"},
    ]
    assert (
        stepped({"kind": "choice", "value": "a", "options": options}, 1) == "c"
        and stepped({"kind": "choice", "value": "c", "options": options}, 1) is KEEP
    )
    assert (
        number_in("0,4", share) == (0.4, "")
        and number_in("", share) == (None, "")
        and number_in("", {**share, "empty": True}) == ("", "")
    )
    assert (
        number_in("2", share) == (KEEP, "From 0 to 1.")
        and number_in("x", share)[0] is KEEP
        and number_in("1.5", {"whole": True})[0] is KEEP
        and number_in("nan", {})[0] is KEEP
    )


async def on(s: Screen, label: str) -> None:
    """Goes to a row by the arrow keys alone."""
    page = s.app.page
    await s.press("home")
    for _ in range(40):
        if (row := page.chosen_row()) and label in (
            row.item[1].get("label"),
            row.item[1].get("text"),
            row.item[1].get("name"),
        ):
            return
        await s.press("down")
    raise AssertionError(label)


def test_every_field_by_keyboard(kitchen):  # noqa: F811
    chat, message = reply_with(kitchen, f"Here it is.\n\n{DISH}")
    now = lambda name, part=None: field(cards(kitchen, message)[0], name, part)["value"]  # noqa: E731

    async def is_now(s, name, value, part=None):
        await s.until(lambda: now(name, part) == value, f"{name} = {value}, it is {now(name, part)}")
        await s.until(lambda: not s.app.page.lock.locked(), "the end of the change")

    async def story(s: Screen):
        await s.shows("Soup")
        assert "boil it" not in s.text()
        await s.press("ctrl+x", "f")
        await s.shows("› Soup")
        await s.shows("What is in it")
        assert isinstance(s.app.page, Card) and "Heat" not in s.text()  # Folded.
        await on(s, "course")
        await s.press("right")
        await is_now(s, "course", "c")  # B is sold out.
        await on(s, "More")
        await s.press("enter")
        await s.shows("Heat")
        await on(s, "Name")
        await s.press("enter")
        await s.until(lambda: s.app.screen.query(Input), "the line")
        s.app.screen.query_one(Input).value = "far too long"
        await s.press("enter")
        await s.shows("At most 8")
        s.app.screen.query_one(Input).value = "Stew"
        await s.press("enter")
        await is_now(s, "name", "Stew")
        await s.press("z")
        await is_now(s, "name", "Soup")
        await on(s, "Steps")
        await s.press("enter")
        await s.until(lambda: s.app.screen.query(TextArea) and not s.app.screen.query(Box), "the editor")
        s.app.screen.query_one(TextArea).text = "one\ntwo"
        await s.press("ctrl+s")
        await is_now(s, "steps", "one\ntwo")
        await on(s, "People")
        await s.press("right", "right", "right")  # Quickly, and none is lost.
        await is_now(s, "people", 5)
        await on(s, "Hot")
        await s.press("enter")
        await is_now(s, "hot", False)
        await on(s, "Bowl")
        await s.press("enter")
        await s.shows("Something else")
        await s.press(*"else", "enter")
        await s.until(lambda: len(s.app.screen.query(Input)) == 1 and not s.app.screen.query("#find"), "the line")
        s.app.screen.query_one(Input).value = "my own"
        await s.press("enter")
        await is_now(s, "bowl", "my own")
        await on(s, "Herbs")
        await s.press("enter")
        await s.until(lambda: s.app.screen.query("#find"), "the list")
        await s.press("a", "enter")
        await is_now(s, "herbs", ["a"])
        await s.until(lambda: s.app.screen.query("#find"), "the list again")
        await s.press("escape")
        await on(s, "Fixed")
        await s.press("enter")
        assert s.app.page and now("fixed") == "x"
        await on(s, "Pepper")
        await s.press("enter")
        await s.until(lambda: s.app.screen.query(Input), "the line")
        s.app.screen.query_one(Input).value = "2"
        await s.press("enter")
        await is_now(s, "fine", 2, "pepper")
        await s.press("escape")
        await s.until(lambda: not s.app.pages, "the chat")
        await s.shows("for 5")  # The line in the chat follows.

    play(kitchen, story, chat=chat)


def test_buttons_and_what_comes_of_them(kitchen):  # noqa: F811
    chat, message = reply_with(kitchen, DISH)

    async def story(s: Screen):
        await s.shows("Soup")
        await s.press("ctrl+x", "f")
        await s.shows("[ Cook ]")
        page = s.app.page
        assert "Name it" not in s.text()  # Only in the menu.
        letter = {a["id"]: k for k, a in page.letters().items()}
        await s.press(letter["cook"])
        await s.until(lambda: any(e["status"] == "done" for e in page.extras), "what was cooked")
        await s.press(letter["serve"])
        await s.until(lambda: s.app.files, "it to go along")
        await s.press(letter["burn"])  # That is off.
        await s.press("shift+f10")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press(letter["name"])
        await s.shows("A name")
        s.app.screen.query_one(Input).value = "Broth"
        await s.press("enter")
        await s.until(lambda: field(cards(kitchen, message)[0], "name")["value"] == "Broth", "the name")
        s.app.files = []
        await s.until(lambda: not page.pressing, "the end of it")
        await s.press(letter["tell"])
        await s.until(lambda: not s.app.pages and len(s.app.chat.path) == 4, "the message it sends")
        await s.done()

    play(kitchen, story, chat=chat)
    sent = kitchen.call("GET", f"/api/chats/{chat}")["messages"]
    assert any(p.get("text") == "Eat" for m in sent for p in m["parts"]) and any(
        p.get("type") == "context" and "It is hot" in p.get("text", "") for m in sent for p in m["parts"]
    )


def test_a_card_by_mouse(kitchen):  # noqa: F811
    chat, message = reply_with(kitchen, DISH)

    async def where(s: Screen, text: str, after: str = "") -> tuple[int, int]:
        await s.shows(text)
        y, line = next((y, line) for y, line in enumerate(s.text().split("\n")) if text in line and after in line)
        return line.index(text, line.index(after)) + 1, y

    async def story(s: Screen):
        await s.pilot.click(offset=await where(s, "Soup"))
        await s.shows("› Soup")
        await s.pilot.click(offset=await where(s, "More"))
        await s.shows("Heat")
        x, y = await where(s, "What is in it")
        tabs = next(r for r in s.app.page.query(Row) if r.item[1]["kind"] == "tabs")
        await s.pilot.click(offset=(tabs.region.x + 9, tabs.region.y))  # The third.
        await s.until(
            lambda: next(e for e in cards(kitchen, message)[0]["panel"]["body"] if e["kind"] == "tabs")["value"] == "c",
            "the tab",
        )
        hot = next(r for r in s.app.page.query(Row) if r.item[1].get("label") == "Hot")
        s.app.page.target().scroll_to_widget(hot, animate=False)
        await s.pilot.pause(0.2)
        await s.pilot.click(hot)
        await s.until(lambda: field(cards(kitchen, message)[0], "hot")["value"] is False, "the switch")
        await s.pilot.click(hot, button=3)
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.pilot.click(offset=await where(s, "Back to what it was"))
        await s.until(lambda: field(cards(kitchen, message)[0], "hot")["value"] is True, "it to be as it was")

    play(kitchen, story, chat=chat)


def test_cards_that_fail_or_are_none(kitchen):  # noqa: F811
    chat, message = reply_with(kitchen, f"```broken\nb\n```\n\n{DISH}\n\n```shy\nkept as code\n```")

    async def story(s: Screen):
        await s.shows("could not show this")
        await s.shows("kept as code")
        await s.press("ctrl+x", "f")
        await s.shows("Cards of this chat")
        await s.press(*"soup", "enter")
        await s.shows("› Soup")
        for size in ((200, 50), (40, 16), (24, 10), (120, 36)):
            await s.pilot.resize_terminal(*size)
            await s.pilot.pause(0.2)
            assert s.app.page.region.right <= size[0] and s.app.page.region.bottom <= size[1]
        s.app.back_to(0)
        s.app.open_card(message, block_id("broken", "b"))
        await s.shows("ValueError")

    play(kitchen, story, chat=chat)


def test_an_image_card_of_forge(client, forge):  # noqa: F811
    client.call(
        "PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"url": f"http://127.0.0.1:{forge.port}/"}}
    )
    chat, message = reply_with(
        client, "```forgeui\n<title>Lighthouse</title>\n<positive>\na lighthouse at dusk\n</positive>\n```"
    )

    async def story(s: Screen):
        await s.shows("Lighthouse")
        await s.press("ctrl+x", "f")
        await s.shows("a lighthouse at dusk")
        page = s.app.page
        await on(s, "Seed")
        await s.press("enter")
        await s.until(lambda: s.app.screen.query(Input), "the line")
        s.app.screen.query_one(Input).value = "42"
        await s.press("enter")
        await s.until(lambda: field(page.one, "Lighthouse: seed")["value"] == 42, "the seed")
        await s.press("g")
        await s.until(lambda: page.all and page.all[0].url, "the picture")
        await s.press("end")
        assert page.chosen_picture() == page.all[-1]
        await s.press("n")
        assert s.app.query_one(Box).text.startswith("#forge:")

    play(client, story, chat=chat)
    until(lambda: all(e["status"] == "done" for e in client.message(chat, message)["extras"]))
    [made] = client.message(chat, message)["extras"]
    assert made["data"]["Seed"] == 42 and len(made["images"]) == 1
