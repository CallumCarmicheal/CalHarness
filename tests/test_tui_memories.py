"""Memories of every level in the terminal, by keyboard and with the mouse."""

from __future__ import annotations

import json

import pytest
from textual.geometry import Offset
from textual.widgets import Input

from tui.memories import Memories

from .test_tui import Screen, home, play
from .test_tui_around import command, free, line, on, pick, told, written

ALL = ["workspace", "mount", "folder", "chat"]


# As in test_memory_levels.py, which needs a browser to be there.
@pytest.fixture
def there(client, tmp_path):
    """A workspace with every level on, a mount, a folder in it, and a chat in that."""
    client.call("PATCH", "/api/servers/memory", {"enabled": True})
    ws = client.call("GET", "/api/workspaces")["workspaces"][0]["id"]
    client.call("PATCH", f"/api/workspaces/{ws}", {"memory_levels": ALL})
    (tmp_path / "project").mkdir()
    mount = client.call("POST", f"/api/workspaces/{ws}/mounts", {"path": str(tmp_path / "project")})["id"]
    folder = client.call("POST", f"/api/workspaces/{ws}/folders", {"name": "Lamps", "mount_id": mount})["id"]
    chat = client.call("POST", "/api/chats", {"workspace_id": ws, "folder_id": folder})["id"]
    return {"ws": ws, "mount": mount, "folder": folder, "chat": chat}


def put(client, there, kind, text, **more):
    place = there["ws" if kind == "workspace" else kind]
    body = {"kind": kind, "place": place, "text": text, "chat": there["chat"], **more}
    return client.call("POST", f"/api/workspaces/{there['ws']}/memories", body)["name"]


def seen(client, there, chat=True):
    """The names of what the editor shows, by level."""
    at = f"/api/workspaces/{there['ws']}/memories" + (f"?chat={there['chat']}" if chat else "")
    return {p["kind"]: [m["name"] for m in p["memories"]] for p in client.call("GET", at)["places"]}


async def opened(s: Screen) -> Memories:
    await command(s, "/memories")
    await s.until(lambda: isinstance(s.app.page, Memories) and s.app.page.known, "the memories")
    return s.app.page


def test_one_is_written_changed_moved_and_forgotten(client, there):
    put(client, there, "chat", "Likes tea")

    def now() -> dict[str, list[str]]:
        all_ = client.call("GET", f"/api/workspaces/{there['ws']}/memories?chat={there['chat']}")
        return {p["kind"]: [m["text"] for m in p["memories"]] for p in all_["places"]}

    async def story(s: Screen):
        page = await opened(s)
        await on(s, "Likes tea")
        await s.press("enter")
        await written(s, "Likes coffee")
        await s.until(lambda: now()["chat"] == ["Likes coffee"], "the change")
        await free(s)
        await s.press("a")
        await written(s, "Word " * 30)
        await line(s, "Many words")
        await s.until(lambda: len(now()["chat"]) == 2, "the long one")
        await s.shows("Many words")
        await free(s)
        await on(s, "Likes coffee")
        await s.press("v")
        await pick(s, "Workspace")
        await s.until(lambda: now()["workspace"] == ["Likes coffee"], "that it moved")
        await s.shows("From above (1)")
        await free(s)
        await s.press("u")
        await s.until(lambda: "Likes coffee" in now()["chat"] and not now()["workspace"], "that it is back")
        await free(s)
        await on(s, "Likes coffee")
        await s.press("f")
        await s.shows("always in full")
        await free(s)
        await s.press("x")
        await s.until(lambda: len(now()["chat"]) == 1, "that it is forgotten")
        await free(s)
        await s.press("u")
        await s.until(lambda: "Likes coffee" in now()["chat"], "that it came back")
        assert next(m for p in page.places for m in p["memories"] if m["text"] == "Likes coffee")["always"]

    play(client, story, chat=there["chat"])


def test_places_what_the_model_gets_and_the_switches(client, there):
    put(client, there, "workspace", "On the workspace.")
    put(client, there, "folder", "On the folder.")

    async def story(s: Screen):
        page = await opened(s)
        assert page.here["kind"] == "chat"
        await on(s, "From above (2)")
        await s.press("enter")
        await s.shows("On the workspace.")
        await on(s, "What the model gets")
        await s.press("enter")
        await s.until(
            lambda: page.given in s.app.page.items()[-1][1].get("text", "") or "On the folder." in s.text(), "it"
        )
        await on(s, "Where")
        await s.press("left")
        await s.until(lambda: page.here["kind"] == "folder", "the folder")
        await free(s)
        await s.press("s")
        await pick(s, "On the workspace")
        await s.until(lambda: page.here["kind"] == "workspace" and page.at == ("link", "W1\0"), "where it stands")
        # What is off hides, and keeps.
        await free(s)
        await on(s, "What is remembered")
        await s.press("enter")
        await on(s, "Workspace")
        await s.press("space")
        await s.shows("This level is switched off. 1 kept")
        assert seen(client, there)["workspace"] == []
        await free(s)
        await on(s, "Workspace")
        await s.press("space")
        await s.until(lambda: seen(client, there)["workspace"] == ["W1"], "that it is on again")
        await free(s)
        await on(s, "Memories")
        await s.press("space")
        await s.until(lambda: not page.known["on"], "that all are off")
        await s.until(lambda: "Folders" not in [i[1].get("label") for i in page.items()], "no levels")

    play(client, story, chat=there["chat"], size=(120, 50))


def test_a_folder_that_keeps_to_itself(client, there):
    put(client, there, "workspace", "Above.")

    async def story(s: Screen):
        await s.until(lambda: s.app.chats, "the chats")
        s.app.open_memories(there["ws"], there["folder"])
        await s.until(lambda: isinstance(s.app.page, Memories) and s.app.page.known, "the memories")
        page = s.app.page
        assert page.here["kind"] == "folder"
        await on(s, "Inherit memories")
        await s.press("space")
        await s.until(lambda: not page.here["inherit"], "that it inherits nothing")
        await s.shows("Lamps inherits nothing")
        assert "From above" not in s.text()

    play(client, story, chat=there["chat"], size=(120, 50))


def test_the_box(client, there):
    def says(*do: dict, say: str = "") -> str:
        return json.dumps({"do": list(do), "say": say})  # The stand-in for a model gives back what it is told.

    async def story(s: Screen):
        page = await opened(s)
        await s.press("t")
        await written(s, says({"do": "save", "place": "P1", "text": "The user likes computers."}, say="Noted."))
        await s.shows("Noted.")
        await s.shows("Saved")
        await free(s)
        await on(s, "The user likes computers.")
        await s.press("v")
        await pick(s, "This chat")
        await s.until(lambda: seen(client, there)["chat"] and not seen(client, there)["workspace"], "the other place")
        await free(s)
        await on(s, "done C1")
        await s.press("b")
        await s.until(lambda: not seen(client, there)["chat"], "that it is taken back")
        # What no model can sort is not lost.
        await free(s)
        await s.press("t")
        await written(s, "no JSON at all")
        await s.until(lambda: page.unsorted, "the trouble")
        await s.press("k")
        await s.until(lambda: seen(client, there)["chat"], "that it is saved as it is")
        await s.until(lambda: not page.unsorted, "that it is done")

    play(client, story, chat=there["chat"], size=(120, 50))


def test_by_mouse_and_in_a_small_window(client, there):
    put(client, there, "chat", "Likes tea")

    async def story(s: Screen):
        page = await opened(s)
        await s.shows("Likes tea")

        async def click(words: str, button: int = 1) -> None:
            rows = s.text().split("\n")
            y = next(n for n, row in enumerate(rows) if words in row)
            await s.pilot.click(offset=Offset(rows[y].index(words) + 1, y), button=button)

        await click("Likes tea", button=3)
        await s.shows("Forget it")
        await click("Forget it")
        await s.until(lambda: not seen(client, there)["chat"], "that it is forgotten")
        await s.shows("Forgotten. Undo")
        await free(s)
        await click("Forgotten. Undo")
        await s.until(lambda: seen(client, there)["chat"], "that it is back")
        assert page.is_attached

    play(client, story, chat=there["chat"], size=(48, 30))
