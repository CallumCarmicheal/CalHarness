"""Pages in the place of the chat: the path to them, generated images and the Library, by keyboard alone and by mouse."""

from __future__ import annotations

import base64
import re

import pytest
from textual.widgets import Input, TextArea

from tui.box import Box
from tui.pages import Cleaning, Folder, Hint, Made, Queue, ago, path_line, weight
from tui.parts import Log
from tui.pictures import Picture
from tui.viewer import Viewer
from tui.windows import Choices, Menu

from . import fake_forge
from .conftest import Served, free_port
from .test_plugins import start, until
from .test_tui import Screen, home, play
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

    client.call(
        "PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"url": f"http://127.0.0.1:{forge.port}/"}}
    )
    chat = client.new_chat(title="Lighthouses")
    message = client.send(chat, "draw one")
    client.call("PATCH", f"/api/messages/{message}", {"texts": {"0": "```imagegen.positive\na lighthouse\n```"}})
    for _ in range(count):
        client.call(
            "POST",
            f"/api/messages/{message}/plugin",
            {"plugin": "forge", "action": "generate", "label": "imagegen.positive", "text": "a lighthouse"},
        )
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
        await s.until(
            lambda: (
                isinstance(s.app.page, Made)
                and len(s.app.page.query(Picture)) == 3
                and all(p.last for p in s.app.page.query(Picture))
            ),
            "three pictures",
        )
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
    client.call(
        "POST", "/api/library", {"name": "bread.md", "folder": "Recipes", "text": "# Bread\n\nFlour, water, **salt**."}
    )
    client.call("POST", "/api/library", {"name": "todo.txt", "folder": "", "text": "buy flour"})
    client.call(
        "POST",
        "/api/library",
        {"name": "sample.png", "folder": "", "data": base64.b64encode(drawing(120, 80)).decode()},
    )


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
        await s.until(
            lambda: s.app.screen.query(TextArea) and s.app.screen.id != "_default", "the editor of the new text"
        )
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
        await s.press("x")  # For good, so it asks, and the first answer leaves it.
        await s.shows("This cannot be undone.")
        await s.press("enter")
        await s.pilot.pause(0.2)
        assert "todo.txt" in items(client)
        await s.press("x", "down", "enter")
        await s.until(
            lambda: "todo.txt" not in [w["path"] for k, w in s.app.page.shown if k == "item"], "it to be gone"
        )
        await s.press("escape")
        assert not s.app.pages and s.app.main.focused.id == "box"

    play(client, story, chat=chat)
    assert items(client) == ["Recipes/bread.md", "Recipes/plan.md", "sample.png", "todo (2).txt"]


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
        await s.pilot.click(offset=await where(s, "Delete…"))
        await s.shows("This cannot be undone.")
        x, y = await where(s, "Leave it")
        await s.pilot.click(offset=(x, y + 1))  # The answer below it.
        await s.until(lambda: len(s.app.page.shown) == 3, "it to be gone")
        await s.pilot.click(offset=await where(s, "Baking"))
        if s.app.pages:  # The name also stands in the list of chats.
            await s.pilot.click(offset=(s.app.main.query_one("#title").region.x + 3, 0))
        await s.until(lambda: not s.app.pages, "the chat")

    play(client, story, chat=chat)
    assert "todo.txt" not in items(client)


def test_the_library_by_date(client):
    shelf(client)
    client.call("POST", "/api/library/folders", {"path": "Empty"})
    client.call("POST", "/api/library", {"name": "last.txt", "folder": "", "text": "last"})

    def names(s: Screen) -> list[str]:
        return [w if k == "folder" else w["path"] for k, w in s.app.page.shown]

    async def story(s: Screen):
        s.app.open_library()
        await s.shows("last.txt")
        own = names(s)
        await s.press("o")
        await s.shows("Newest first")
        await s.press(*"newest", "enter")
        await s.until(lambda: names(s) != own or s.app.options["library_sort"] == "newest", "the new order")
        files = [i for i in s.app.page.all["items"] if "/" not in i["path"]]
        dates = {i["path"]: i["updated_at"] for i in files}
        shown = [n for n in names(s) if n in dates]
        assert shown[0] == "last.txt" and [dates[n] for n in shown] == sorted(dates.values(), reverse=True)
        folders = names(s)[: -len(shown)]
        assert folders.index("Recipes") < folders.index("Empty")
        await go_to(s, "last.txt")
        await s.press("alt+up")
        await s.until(lambda: any("your own order" in n.message for n in s.app._notifications), "the reason")
        # The same by mouse, and back.
        x, y = next((line.index("O sort") + 2, y) for y, line in enumerate(s.text().split("\n")) if "O sort" in line)
        await s.pilot.click(offset=(x, y))
        await s.shows("My order")
        await s.press(*"my order", "enter")
        await s.until(lambda: names(s) == own, "the own order")

    play(client, story)


def test_the_list_of_the_library_stays_where_it_is(client):
    """A click that came while the list moved up hit nothing."""
    shelf(client)

    async def story(s: Screen):
        s.app.open_library()
        await s.until(lambda: s.app.page.query(Choices), "the page")
        rows, tops = s.app.page.query_one(Choices), set()
        while not s.app.page.known or len(tops) < 1:
            await s.pilot.pause()
            tops |= {rows.region.y} if rows.region.height else set()
        await s.pilot.pause(0.2)
        assert tops == {rows.region.y}

    play(client, story)


def test_several_files_at_once(client):
    shelf(client)
    client.call("POST", "/api/library", {"name": "old.txt", "folder": "", "text": "old"})
    chat = client.new_chat(title="Baking")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.info, "the chat")
        s.app.open_library()
        await s.shows("old.txt")
        await go_to(s, "old.txt")
        s.app.page.query_one(Choices).highlighted = 0
        s.app.page.query_one(Choices).highlighted = [
            w["path"] if k == "item" else w for k, w in s.app.page.shown
        ].index("old.txt")
        s.app.page.fill()  # News from the server right after a key.
        assert s.app.page.chosen[1]["path"] == "old.txt"
        await s.press("space")
        await go_to(s, "todo.txt")
        await s.press("space")
        await s.shows("delete 2")
        await s.press("p")
        await s.until(lambda: len(s.app.files) == 2 and not s.app.page.marked, "both to go along")
        y = next(y for y, line in enumerate(s.text().split("\n")) if "old.txt" in line)
        await s.pilot.click(offset=(40, y), control=True)  # The same by mouse.
        await s.until(lambda: len(s.app.page.marked) == 1, "the mark")
        await s.press("v")
        await s.shows("Library, in no folder")
        await s.press(*"recipes", "enter")
        await s.until(lambda: "Recipes/old.txt" in items(client), "the move")

    play(client, story, chat=chat)


def test_cleaning_up(client):
    shelf(client)
    chat = client.new_chat(title="Baking")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.info, "the chat")
        s.app.open_library()
        await s.shows("todo.txt")
        await s.press("u")
        await s.shows("In no chat, but yours")
        await s.shows("Recipes/bread.md")
        page = s.app.page
        assert isinstance(page, Cleaning) and len(page.files) == 3 and not page.ticked  # All were added by the user.
        await s.press("space")
        assert len(page.ticked) == 1
        await s.press("a")
        await s.shows("delete 3 files")
        await s.press("x")
        await s.shows("Delete 3 files for good?")
        await s.press("down", "enter")
        await s.shows("Nothing is left over.")
        await s.press("escape")
        s.app.go(Cleaning(s.app.workspace_id, disk=True))
        await s.shows("Nothing is left over.")

    play(client, story, chat=chat)
    assert items(client) == [] and weight(1500) == "2 KB" and weight(3 * 1024**2) == "3.0 MB"


@pytest.mark.parametrize(("answer", "left"), [("files", 0), ("yes", 1)])
def test_a_chat_goes_with_its_pictures_or_without(client, forge, answer, left):
    chat, _ = generated(client, forge, 1)
    assert len(items(client)) == 1

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.info, "the chat")
        s.app.delete()
        await s.shows("Delete it, and 1 file")
        await s.press(*["down"] * (1 if answer == "files" else 2), "enter")  # The first answer keeps it.
        await s.until(lambda: not s.app.chat_id, "it to be closed")

    play(client, story, chat=chat)
    assert len(items(client)) == left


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


def test_a_long_queue_leaves_room_for_the_pictures(client):
    chat = client.new_chat(title="Pictures")

    async def story(s: Screen):
        await s.press("ctrl+x", "v")
        await s.until(lambda: isinstance(s.app.page, Made) and s.app.page.known, "the page")
        page = s.app.page
        came = [{"id": "c", "turn": 1}, {"id": "b", "turn": 2}, {"id": "a", "turn": 0}]
        assert [e["id"] for e in Made.in_turn(came)] == ["a", "c", "b"]  # As the user put them.
        assert [e["id"] for e in Made.in_turn([{"id": "b"}, {"id": "a"}])] == ["a", "b"]  # Oldest first.
        page.busy = [
            ({"id": f"e{n}", "message": "m", "title": f"Car {n}"}, {"share": 0.4} if n == 0 else {}) for n in range(9)
        ]
        page.say()
        said = str(page.query_one("#made-now").render()).split("\n")
        assert len(said) == 5 and "Car 0" in said[0] and "40%" in said[0] and "Car 3" in said[3]
        assert said[4].strip() == "and 5 more"

    play(client, story, chat=chat)


def waiting(client, forge, count: int) -> tuple[str, str, list[str]]:
    """One that is never done, and others that wait for it."""
    chat, message = generated(client, forge)
    ids = [start(client, message, f"endless {n}", "generate")["extra"] for n in range(count + 1)]
    until(lambda: forge.app.state.now)
    return chat, message, ids


def order(client, chat: str) -> list[str]:
    items = client.call("GET", f"/api/chats/{chat}/made")["items"]
    return [e["id"] for e in sorted(items, key=lambda e: e.get("turn", 99)) if e.get("turn")]


def queue_of(page: Made) -> list[str]:
    return str(page.query_one(Queue).render()).split("\n")


def test_what_waits_is_moved_by_keyboard(client, forge):
    chat, message, ids = waiting(client, forge, 6)
    now, a, b, c, d, e, f = ids

    async def story(s: Screen):
        await s.press("ctrl+x", "v")
        await s.until(lambda: isinstance(s.app.page, Made) and len(s.app.page.busy) == 7, "the page")
        page = s.app.page
        said = queue_of(page)
        assert (
            said[0].startswith("Waiting 6")
            and re.search(r"All done in .+ \(\d\d:\d\d\)", said[0])
            and "Hold back" in said[0]
        )
        assert "Done about" in said[1] and re.search(r"^1 .*\d\d:\d\d", said[2]) and said[-1].strip() == "and 3 more"
        await s.shows("Q what waits")

        assert page.chosen and not page.on
        await s.press("q")
        assert page.on == now and page.chosen is None and "Usually" in page.query_one(Hint).first
        assert "next" not in {x.id for x in page.commands()}  # It is being made already.
        await s.press("down", "down", "down", "down")
        assert page.on == d and queue_of(page)[4].startswith("4 ")  # The lines went along.
        await s.press("f")
        await s.until(lambda: page.waiting[0]["id"] == d, "the first place")
        assert order(client, chat) == [d, a, b, c, e, f] and page.on == d
        await s.press("shift+down")
        await s.until(lambda: page.waiting[1]["id"] == d, "the second place")
        await s.press("shift+down")
        await s.until(lambda: page.waiting[2]["id"] == d, "the third place")
        await s.press("shift+up")
        await s.until(lambda: page.waiting[1]["id"] == d, "the second place again")
        assert order(client, chat) == [a, d, b, c, e, f]
        await s.press("e")
        await s.until(lambda: page.waiting[-1]["id"] == d, "the last place")
        await s.press("p")
        await s.until(lambda: page.paused, "the pause")
        assert "Paused" in queue_of(page)[0] and "Go on" in queue_of(page)[0]
        assert client.call("GET", f"/api/chats/{chat}/made")["paused"]
        await s.press("p")
        await s.until(lambda: not page.paused, "the end of the pause")
        await s.press("x")  # Taken out, and what is left at its place is chosen.
        await s.until(lambda: len(page.waiting) == 5, "one less")
        assert order(client, chat) == [a, b, c, e, f] and page.on == f
        await s.press("down")  # Below the last one are the pictures, and up leads back.
        assert page.chosen and not page.on
        await s.press("up")
        assert page.on == f
        await s.press("g")
        await s.until(lambda: not s.app.pages, "the reply")

    play(client, story, chat=chat)


def test_what_waits_is_moved_by_mouse(client, forge):
    chat, message, ids = waiting(client, forge, 6)
    now, a, b, c, d, e, f = ids

    async def story(s: Screen):
        await s.press("ctrl+x", "v")
        await s.until(lambda: isinstance(s.app.page, Made) and len(s.app.page.busy) == 7, "the page")
        page = s.app.page
        await s.until(lambda: page.query_one(Queue).region.height == 6, "its lines")

        async def on(row: int, button: int = 1) -> None:
            await s.pilot.click(Queue, offset=(8, row), button=button)

        async def drag(start: int, end: int) -> None:
            await s.pilot.mouse_down(Queue, offset=(8, start))
            await s.pilot.hover(Queue, offset=(8, end))
            await s.pilot.mouse_up(Queue, offset=(8, end))
            await s.pilot.pause()

        await on(2)
        assert page.on == a
        await drag(2, 4)  # Down: behind it. The lines are now, a, b, c.
        await s.until(lambda: [e["id"] for e in page.waiting][:3] == [b, c, a], "it behind the third")
        await drag(4, 2)  # Up: in front of it.
        await s.until(lambda: [e["id"] for e in page.waiting][:3] == [a, b, c], "it at the front again")
        await on(3, button=3)
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        assert page.on == b
        await s.press("f")
        await s.until(lambda: page.waiting[0]["id"] == b, "the first place")
        await on(5)  # "and 3 more"
        assert page.on == ids[4]
        head = queue_of(page)[0]
        await s.pilot.click(Queue, offset=(head.index("Hold back") + 2, 0))
        await s.until(lambda: page.paused, "the pause")
        await s.pilot.click(Queue, offset=(queue_of(page)[0].index("Go on") + 2, 0))
        await s.until(lambda: not page.paused, "the end of the pause")
        page.pick(page.all[0])  # A picture is chosen, so none of the lines is.
        assert not page.on
        assert order(client, chat) == [b, a, c, d, e, f]

    play(client, story, chat=chat)
