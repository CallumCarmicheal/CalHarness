"""Pages of plugins in the terminal: with a small plugin that has rows, steps and buttons, and with the saved sets of Forge."""

from __future__ import annotations

from tui.box import Box
from tui.cards import Card
from tui.steps import Step
from tui.windows import Choose, Line, Menu, Palette

from .test_pages import pantry  # noqa: F401
from .test_plugins import forge, forged, reply_with  # noqa: F401
from .test_tui import Screen, home, play  # noqa: F401
from .test_tui_cards import on

FOX = "<id>Fox snow</id>\n<title>Fox</title>\n<positive>\na red fox, snow\n</positive>"
SETS = [
    {
        "id": "s1",
        "name": "Weathers",
        "for": "Prompts",
        "sets": '{"title": "Night", "replace": {"morning": "night"}}\n{"title": "Snow", "add": "snow"}',
    },
    {"id": "s2", "name": "Colours", "for": "Edits", "sets": '{"title": "Blue", "instruction": "Make it blue."}'},
]


def titles(s: Screen) -> list[str]:
    return [p.title for p in s.app.pages]


async def arrived(s: Screen, *names: str) -> None:
    await s.until(lambda: titles(s) == list(names) and s.app.page.panel and s.app.page.chosen_row(), " > ".join(names))
    await s.pilot.pause()


async def told(s: Screen, text: str) -> None:
    await s.until(lambda: any(text in str(n.message) for n in s.app._notifications), text)


def values(client, plugin: str, key: str):
    return next(p for p in client.call("GET", "/api/plugins")["plugins"] if p["id"] == plugin)["values"][key]


def test_steps_fields_and_buttons_by_keyboard(pantry):  # noqa: F811
    chat, message = reply_with(pantry, "Hello")
    page = lambda: pantry.call("GET", f"/api/chats/{chat}/pages/pantry/jars")["page"]  # noqa: E731

    async def story(s: Screen):
        await s.shows("Hello")
        await s.press("ctrl+x", "z")  # There are two, of the chat and of the workspace.
        await s.until(lambda: isinstance(s.app.screen, Palette), "the list of pages")
        await s.press(*"jars", "enter")
        await arrived(s, "Pantry")
        await s.shows("Seen 0")
        # A field, and a button that changes what the rows say.
        await on(s, "Only full ones")
        await s.press("space")
        await s.until(lambda: page()["body"][0]["value"] is True, "the switch")
        await on(s, "Look")
        await s.press("enter")
        await s.shows("Seen 1")
        # A step further, and one more by a button, which the plugin chooses.
        await on(s, "Salt")
        await s.press("enter")
        await arrived(s, "Pantry", "Salt")
        await on(s, "Its lid")
        await s.press("enter")
        await arrived(s, "Pantry", "Salt", "lid")
        await s.press("escape")
        await arrived(s, "Pantry", "Salt")
        # What is thrown away is left by itself.
        await on(s, "Throw away")
        await s.press("enter")
        await arrived(s, "Pantry")
        await s.until(lambda: values(pantry, "pantry", "jars") == ["Jam"], "Salt is gone")
        await s.until(
            lambda: "Salt" not in s.app.main.query_one("#pages").query("Row").last().item[1].get("label", ""),
            "the row is gone",
        )
        # The key of a row asks first, and Enter there leaves it.
        await on(s, "Jam")
        await s.shows("throw away")
        await s.press("x")
        await s.until(lambda: isinstance(s.app.screen, Choose), "the question")
        await s.press("enter")
        await s.until(lambda: len(s.app.screen_stack) == 1, "no window")
        assert values(pantry, "pantry", "jars") == ["Jam"]
        await s.press("x")
        await s.until(lambda: isinstance(s.app.screen, Choose), "the question again")
        await s.press("down", "enter")
        await s.shows("No jars")
        # What it starts goes below the last reply.
        await on(s, "Cook")
        await s.press("enter")
        await s.until(lambda: pantry.message(chat, message)["extras"], "the soup")
        await s.press("ctrl+x", "z")
        await s.until(lambda: not s.app.pages, "the chat")

    play(pantry, story, chat=chat)


def test_by_mouse_and_with_the_menu(pantry):  # noqa: F811
    chat, _ = reply_with(pantry, "Hello")

    async def story(s: Screen):
        await s.shows("Hello")
        await s.say("/pantry:jars")
        await arrived(s, "Pantry")
        row = lambda name: next(r for r in s.app.page.rows() if r.item[1].get("label") == name)  # noqa: E731
        await s.pilot.click(row("Salt"), button=3)
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        assert [c.title for c in s.app.screen.commands][:3] == ["Open", "Throw away", "Ask"]
        await s.press("escape")
        await s.until(lambda: len(s.app.screen_stack) == 1, "no menu")
        await s.pilot.click(row("Salt"))
        await arrived(s, "Pantry", "Salt")
        s.app.action_back_to(1)  # A click on its name in the path.
        await arrived(s, "Pantry")
        # It went away in another window meanwhile.
        gone = row("Jam").item  # The page can be asked anew at any time, so not by a click.
        pantry.call("PATCH", "/api/plugins/pantry", {"settings": {"jars": ["Salt"]}})
        s.app.page.use(gone)
        await told(s, "not there any more")
        await arrived(s, "Pantry")

    play(pantry, story, chat=chat)


def test_of_a_workspace(pantry):  # noqa: F811
    async def story(s: Screen):
        await s.until(lambda: s.app.plugins and s.app.workspace_id, "the workspace")
        await s.press("ctrl+x", "z")  # Without a chat there is only this one.
        await arrived(s, "Pantry")
        assert s.app.page.path_ == f"/workspaces/{s.app.workspace_id}/pages/pantry/shelf"
        await on(s, "Cook")
        await s.press("enter")
        await told(s, "Only a page of a chat")
        await s.press("escape")
        await s.say("/place")
        await s.until(lambda: titles(s) and s.app.page.chosen_row(), "the page of the workspace")
        await on(s, "Shelf")
        await s.press("enter")
        await s.until(lambda: isinstance(s.app.page, Step), "the shelf")

    play(pantry, story)


def test_many_rows_and_a_small_window(pantry):  # noqa: F811
    chat, _ = reply_with(pantry, "Hello")
    pantry.call("PATCH", "/api/plugins/pantry", {"settings": {"jars": [f"Jar {n}" for n in range(150)]}})

    async def story(s: Screen):
        await s.shows("Hello")
        await s.say("/pantry:jars")
        await arrived(s, "Pantry")
        await s.press("slash", *"jar 149", "enter")
        await s.until(lambda: s.app.page.chosen_row().item[1].get("label") == "Jar 149", "the last jar")
        await s.shows("Jar 149")

    play(pantry, story, chat=chat, size=(50, 16))


def test_the_saved_sets_of_forge(forged):  # noqa: F811
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"saved_sets": SETS}})
    chat, _ = reply_with(forged, "Hello")
    saved = lambda: values(forged, "forge", "saved_sets")  # noqa: E731

    async def story(s: Screen):
        await s.shows("Hello")
        await s.press("ctrl+x", "z")
        await arrived(s, "Saved sets")
        await s.shows("Night, Snow")
        # A new name.
        await on(s, "Colours")
        key = next(c.keys for c in s.app.page.commands() if c.id == "row rename").lower()
        await s.press(key)
        await s.until(lambda: isinstance(s.app.screen, Line), "the line for the name")
        await s.press(*"Hues", "enter")
        await s.until(lambda: saved()[1]["name"] == "Hues", "the new name")
        await s.shows("Hues")
        # What is in one, and one of them out.
        await on(s, "Weathers")
        await s.press("enter")
        await arrived(s, "Saved sets", "Weathers")
        await on(s, "Snow")
        await s.press("x")
        await s.until(lambda: isinstance(s.app.screen, Choose), "the question")
        await s.press("down", "enter")
        await s.until(lambda: "Snow" not in saved()[0]["sets"], "it is out")
        # Used in a message, below what stood there.
        box = s.app.main.query_one(Box)
        box.put("First this")
        s.app.page.target().focus()
        await s.until(lambda: "Snow" not in s.text(), "the row is gone")
        use = next(c for c in s.app.page.commands() if c.id == "press use")
        s.app.start(use)
        await s.until(lambda: "Weathers" in box.text, "it in the message")
        assert (
            box.text.startswith("First this\n\nGenerate with these sets")
            and '"title": "Night"' in box.text
            and s.app.main.focused is box
        )
        # All of it away.
        s.app.page.target().focus()
        s.app.start(next(c for c in s.app.page.commands() if c.id == "press delete"))
        await s.until(lambda: isinstance(s.app.screen, Choose), "the question before deleting")
        assert "Weathers\nThey are gone for good" in s.app.screen.text
        await s.press("down", "enter")
        await s.until(lambda: len(saved()) == 1, "it is deleted")
        await arrived(s, "Saved sets")

    play(forged, story, chat=chat)


def test_from_a_card_and_from_the_list(forged):  # noqa: F811
    chat, _ = reply_with(forged, f"```forgeui\n{FOX}\n```")

    async def story(s: Screen):
        await s.shows("Fox")
        await s.press("ctrl+x", "f")
        await s.until(lambda: isinstance(s.app.page, Card) and s.app.page.chosen_row(), "the card")
        s.app.start(next(c for c in s.app.page.commands() if c.id == "page forge sets"))
        await s.shows("Nothing is saved yet")
        s.app.back_to(0)
        s.app.main.query_one("#list").focus()
        await s.until(lambda: s.app.chosen_in_list() == chat, "the chat in the list")
        await s.press("shift+f10")
        await s.until(
            lambda: isinstance(s.app.screen, Menu) and "Saved sets" in [c.title for c in s.app.screen.commands],
            "it in the menu",
        )

    play(forged, story, chat=chat)
