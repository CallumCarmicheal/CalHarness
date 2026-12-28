"""Pages in the place of the chat: the path to them, generated images and the Library, by keyboard alone and by mouse."""

from __future__ import annotations

import base64

import pytest
from textual.widgets import Input, TextArea

from tui.box import Box
from tui.pages import Folder, Gone, Made, ago, path_line
from tui.parts import Log
from tui.pictures import Picture
from tui.viewer import Viewer
from tui.windows import Choices, Menu

from . import fake_forge
from .conftest import Served, free_port
from .test_tui import Screen, home, play  # noqa: F401
from .test_tui_pictures import drawing


def test_the_path_fits():
    assert path_line(["A chat", "Library", "Notes"], 80) == ["A chat", "Library", "Notes"]
    for width in range(3, 60):
        names = path_line(["A chat with a very long name", "Library", "Recipes for bread", "sourdough.md"], width)
        assert len(names) == 4 and (len(" › ".join(names)) <= width or width < 24), (width, names)
    assert path_line(["A chat with a very long name", "Library"], 20)[1] == "Library"
    assert ago(0, 59) == "just now" and ago(0, 60) == "1 minute ago" and ago(0, 7300) == "2 hours ago"


@pytest.fixture
def forge(monkeypatch):
    """Draws a small sample at once. No picture of anybody and no graphics card."""
    monkeypatch.setattr(fake_forge, "png", lambda colour, size: drawing(120, 80))
    served = Served(fake_forge.create_forge(), free_port())
    yield served
    served.stop()


def generated(client, forge, count=3) -> tuple[str, str]:
    import time

    client.call("PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"url": f"http://127.0.0.1:{forge.port}/"}})
    chat = client.new_chat(title="Lighthouses")
    message = client.send(chat, "draw one")
    client.call("PATCH", f"/api/messages/{message}", {"texts": {"0": "```imagegen.positive\na lighthouse\n```"}})
    for _ in range(count):
        client.call("POST", f"/api/messages/{message}/plugin", {"plugin": "forge", "action": "generate", "label": "imagegen.positive", "text": "a lighthouse"})
    end = time.time() + 15
    while any(e["status"] == "running" for e in client.message(chat, message)["extras"]) and time.time() < end:
        time.sleep(0.05)
    return chat, message


def test_generated_images_by_keyboard(client, forge):
    chat, message = generated(client, forge)

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.press("ctrl+x", "v")
        await s.shows("Lighthouses › Generated images")
        await s.until(lambda: isinstance(s.app.page, Made) and len(s.app.page.query(Picture)) == 3 and all(p.last for p in s.app.page.query(Picture)), "three pictures")
        page = s.app.page
        assert page.at == 0
        await s.press("right", "right", "right")
        assert page.at == 2 and [p.chosen for p in page.query(Picture)] == [False, False, True]
        await s.press("n")
        assert s.app.query_one(Box).text.startswith("#forge:") and s.app.page is page
        await s.press("enter")
        await s.until(lambda: isinstance(s.app.screen, Viewer), "the large one")
        await s.shows("3 of 3")
        await s.press("escape", "x")
        await s.shows("Delete this picture?")
        await s.press("down", "enter")
        await s.until(lambda: len(page.query(Picture)) == 2, "one less")
        await s.press("g")  # To the reply, which is then chosen.
        await s.until(lambda: not s.app.pages and s.app.chosen == message, "the reply")
        assert s.app.main.query_one(Log).display and "Generated images" not in s.text().split("\n")[0]

    play(client, story, chat=chat)
    assert sum(len(e["images"]) for e in client.message(chat, message)["extras"]) == 2


def test_generated_images_of_the_workspace(client, forge):
    generated(client, forge, 1)
    other = client.new_chat(title="Another one")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.info, "the chat")
        await s.press("ctrl+x", "v")
        await s.shows("Nothing yet.")
        await s.press("w")
        await s.until(lambda: len(s.app.page.query(Picture)) == 1, "the picture of the other chat")
        assert "N name it" not in s.text()  # It has no name in this chat.
        await s.press("g")
        await s.until(lambda: s.app.chat.info.get("title") == "Lighthouses" and s.app.chosen, "its chat")

    play(client, story, chat=other)


def shelf(client) -> None:
    client.call("POST", "/api/library/folders", {"path": "Recipes/Old"})
    client.call("POST", "/api/library", {"name": "bread.md", "folder": "Recipes", "text": "# Bread\n\nFlour, water, **salt**."})
    client.call("POST", "/api/library", {"name": "todo.txt", "folder": "", "text": "buy flour"})
    client.call("POST", "/api/library", {"name": "sample.png", "folder": "", "data": base64.b64encode(drawing(120, 80)).decode()})


def items(client) -> list[str]:
    return sorted(i["path"] for i in client.call("GET", "/api/library")["items"])


async def go_to(s: Screen, name: str) -> None:
    page = s.app.page
    names = [w if k == "folder" else w["path"] for k, w in page.shown]
    page.query_one(Choices).highlighted = names.index(name)
    await s.pilot.pause()


def test_the_library_by_keyboard(client, tmp_path):
    shelf(client)
    chat = client.new_chat(title="Baking")
    (tmp_path / "more.txt").write_text("from the disk", "utf-8")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.info, "the chat")
        await s.press("ctrl+x", "k")
        await s.shows("Baking › Library")
        await s.shows("todo.txt")
        await go_to(s, "Recipes")
        await s.press("enter")
        await s.shows("Baking › Library › Recipes")
        await s.until(lambda: getattr(s.app.page, "shown", None), "what is in it")
        await go_to(s, "Recipes/bread.md")
        await s.press("enter")
        await s.shows("Library › Recipes › bread.md")
        await s.shows("Flour, water, salt.")
        await s.press("e")
        await s.until(lambda: s.app.screen.query(TextArea) and s.app.screen.id != "_default", "the editor")
        s.app.screen.query_one(TextArea).text = "Only water"
        await s.press("ctrl+s")
        await s.shows("Only water")
        await s.shows("2 versions")
        await s.press("h")
        await s.shows("Version 1")
        await s.press("down", "enter")
        await s.shows("Version 1 of 2")
        await s.press("u")
        await s.shows("3 versions")
        await s.press("w")
        assert "bread.md" in s.app.query_one(Box).text and any(m.get("whole") for m in s.app.marks.values())
        await s.press("tab")  # Into the message, and back.
        assert s.app.main.focused.id == "box"
        await s.press("tab")
        assert s.app.main.focused.id != "box"
        await s.press("escape")
        await s.until(lambda: isinstance(s.app.page, Folder) and s.app.page.folder == "Recipes", "the folder")
        await s.press("t")
        await s.shows("Name, such as notes.md")
        await s.press(*"plan", "enter")
        await s.until(lambda: s.app.screen.query(TextArea) and s.app.screen.id != "_default", "the editor of the new text")
        await s.press("escape")
        await s.shows("Recipes › plan.md")
        await s.press("backspace", "a")
        await s.shows("Files to add")
        s.app.screen.query_one(Input).value = str(tmp_path / "more.txt")
        await s.press("enter")
        await s.shows("more.txt")
        await go_to(s, "Recipes/more.txt")
        await s.press("r")
        s.app.screen.query_one(Input).value = "todo.txt"  # That is taken.
        await s.press("enter")
        await s.shows("There is already a file todo.txt")
        await s.press("down", "enter")
        await s.until(lambda: len([k for k, _ in s.app.page.shown if k == "item"]) == 2, "it to be gone from here")
        await s.press("escape", "slash", *"water")
        await s.until(lambda: s.app.page.found is not None and len(s.app.page.shown) == 1, "what was found")
        await s.press("enter")
        await s.pilot.pause(0.2)
        await s.press("escape")
        assert s.app.page and s.app.page.found is None
        await go_to(s, "todo.txt")
        await s.press("x", "d")
        await s.until(lambda: isinstance(s.app.page, Gone) and s.app.page.all["deleted"], "what was deleted")
        await s.press("r")
        await s.shows("Nothing is deleted.")
        await s.press("escape", "escape")
        assert not s.app.pages and s.app.main.focused.id == "box"

    play(client, story, chat=chat)
    assert items(client) == ["Recipes/bread.md", "Recipes/plan.md", "sample.png", "todo (2).txt", "todo.txt"]


def test_everything_by_mouse(client):
    shelf(client)
    chat = client.new_chat(title="Baking")

    async def where(s: Screen, text: str) -> tuple[int, int]:
        await s.shows(text)
        for y, line in enumerate(s.text().split("\n")):
            if text in line:
                return line.index(text) + 1, y
        raise AssertionError(text)

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.info, "the chat")
        await s.pilot.click(offset=await where(s, "Library"))
        await s.shows("Baking › Library")
        await s.pilot.click(offset=await where(s, "Recipes/"))
        await s.shows("Library › Recipes")
        await s.pilot.click(offset=await where(s, "bread.md"))
        await s.shows("Recipes › bread.md")
        await s.pilot.click(offset=await where(s, "name it"))
        assert "bread.md" in s.app.query_one(Box).text
        x, y = await where(s, "Library › Recipes")
        await s.pilot.click(offset=(x, y))  # Two steps back at once.
        await s.until(lambda: len(s.app.pages) == 1 and s.app.page.folder == "", "the Library")
        await s.pilot.click(offset=await where(s, "todo.txt"), button=3)
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.pilot.click(offset=await where(s, "Delete"))
        await s.until(lambda: len(s.app.page.shown) == 3, "it to be gone")
        await s.pilot.click(offset=await where(s, "Baking"))
        if s.app.pages:  # The name also stands in the list of chats.
            await s.pilot.click(offset=(s.app.main.query_one("#title").region.x + 3, 0))
        await s.until(lambda: not s.app.pages, "the chat")

    play(client, story, chat=chat)
    assert "todo.txt" not in items(client)


def test_the_menus_work_without_a_mouse_too(client):
    chat = client.new_chat(title="Here")
    client.send(chat, "hello")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.press("shift+f10")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu of the message")
        await s.press("p")
        await s.until(lambda: s.app.chat.path[-1].get("pinned"), "the pin")
        await s.press("escape")
        row = s.app.main.query_one("#list")
        row.focus()
        row.highlighted = next(n for n in range(row.option_count) if row.get_option_at_index(n).id == chat)
        await s.press("shift+f10", "r")
        await s.shows("Rename this chat")
        s.app.screen.query_one(Input).value = "There"
        await s.press("enter")
        await s.until(lambda: s.app.chat.info["title"] == "There", "the new name")
        view = s.app.main.query_one(Log).views[0]
        await s.pilot.click(view, button=3)
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu at the mouse")
        menu = s.app.screen.query_one("#menu").region
        assert menu.right <= 120 and menu.bottom <= 36

    play(client, story, chat=chat)


def test_pages_in_every_size(client):
    shelf(client)
    chat = client.new_chat(title="A chat with a long name, so that the path has to be cut")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.info, "the chat")
        s.app.open_library()
        await s.shows("todo.txt")
        s.app.go(Folder(s.app.workspace_id, "Recipes"))
        await s.pilot.pause(0.3)
        for width, height in ((200, 50), (60, 20), (30, 12), (16, 6), (120, 36)):
            await s.pilot.resize_terminal(width, height)
            await s.pilot.pause(0.2)
            page = s.app.page
            assert page.region.right <= width and page.region.bottom <= height
            s.app.page_menu()
            await s.pilot.pause(0.1)
            menu = s.app.screen.query_one("#menu").region
            assert menu.x >= 0 and menu.y >= 0 and menu.right <= width and menu.bottom <= height, (width, height, menu)
            await s.press("escape")
        s.app.open(None)  # Another chat closes them.
        assert not s.app.pages

    play(client, story, chat=chat)


def test_a_message_brings_the_chat_back(client):
    chat = client.new_chat(title="Here")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.info, "the chat")
        s.app.open_library()
        await s.pilot.pause(0.2)
        await s.press("tab")
        await s.say("hello from the Library")
        await s.until(lambda: not s.app.pages and s.app.chat.path, "the chat with the message")
        await s.done()
        await s.shows("You said: hello from the Library")

    play(client, story, chat=chat)
