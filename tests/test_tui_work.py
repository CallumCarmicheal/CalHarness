"""Working with messages, files, the plan and the rest of step 2 in the terminal app, against a real server and the fake model."""

from __future__ import annotations

import asyncio
import json
import sys
import time

import pytest
from textual import events
from textual.widgets import Checkbox, Input, TextArea

from tui import files, named
from tui.aside import Aside
from tui.box import Box
from tui.chat import goal_state, plan_of, plan_text, read_plan
from tui.options import Options
from tui.parts import Log
from tui.windows import Choose, Palette, Reader, UndoFiles, Write

from .conftest import path_of as server_path
from .conftest import text_of
from .test_asking import call
from .test_tui import Screen, home, play
from .test_undo import undo_on
from .test_workfiles import project

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360f8cfc0f01f0005000201a5f645400000000049454e44ae426082"
)


@pytest.fixture
def planning(client):
    client.call("PATCH", "/api/servers/plan", {"enabled": True})


async def pick(s: Screen, *words: str) -> None:
    """The row of the open list with these words."""
    await s.until(lambda: isinstance(s.app.screen, Palette) and s.app.screen.rows, "a list")
    await s.press(*("space" if c == " " else c for c in " ".join(words)))
    await s.pilot.pause()
    await s.press("enter")


async def window(s: Screen, kind: type) -> None:
    await s.until(lambda: isinstance(s.app.screen, kind) and s.app.screen.is_mounted, kind.__name__)
    await s.pilot.pause()


async def paste(s: Screen, text: str) -> None:
    s.app.query_one(Box).post_message(events.Paste(text))
    await s.pilot.pause()


# --- without a screen ---


def test_names_go_there_and_back():
    items = named.with_names(
        [
            {"id": "a1", "path": "notes/plan.md", "kind": "text", "base": False, "size": 9, "updated_at": 2},
            {"id": "b2", "path": "plan", "kind": "folder", "base": True, "size": 0, "updated_at": 1},
            {"id": "c3", "path": "x/same.txt", "kind": "text", "base": False, "size": 1, "updated_at": 3},
            {"id": "d4", "path": "y/same.txt", "kind": "text", "base": False, "size": 1, "updated_at": 4},
        ]
    )
    text = "see #lib:plan.md, #kb:plan and #lib:x/same.txt, not #lib:planet"
    kept = named.hide(text, items)
    assert kept == "see #lib:a1, #kb:b2 and #lib:c3, not #lib:planet" and named.show(kept, items) == text
    assert [f[0] for f in named.fitting("same", [], items)] == ["lib:y/same.txt", "lib:x/same.txt"] and named.fitting(
        "12", [], items
    ) == []
    made = [{"tag": "forge:fox.1", "label": "Fox"}, {"tag": "img:2", "label": "Photo"}]
    assert [f[0] for f in named.fitting("", made, [])] == ["img:", "forge:"] and [
        f[0] for f in named.fitting("forge:", made, items)
    ] == ["forge:fox.1"]
    assert [f[0] for f in named.fitting("", [], items)] == ["lib:", "kb:"] and named.fitting("", [], []) == []


def test_a_plan_as_text():
    steps = [
        {"id": 1, "text": "Look", "state": "done"},
        {"id": 2, "text": "Write", "state": "now"},
        {"id": 3, "text": "Check", "state": "todo"},
    ]
    assert plan_text(steps) == "[x] Look\n[>] Write\n[ ] Check" and read_plan(plan_text(steps), steps) == steps
    assert [(s["id"], s["text"], s["state"]) for s in read_plan("[x] Look\n[x] Write it\n\n- [ ] Check", steps)] == [
        (1, "Look", "done"),
        (2, "Write it", "done"),
        (3, "Check", "todo"),
    ]
    assert [(s["id"], s["text"]) for s in read_plan("Check\n2. New\nLook", steps)] == [
        (3, "Check"),
        (2, "New"),
        (1, "Look"),
    ]
    assert (
        plan_of([]) is None
        and goal_state({"state": "limit", "said": "5 turns"}, False) == "Stopped at the limit of 5 turns"
    )


def test_files_that_were_dropped_on_the_terminal(tmp_path):
    one, two = tmp_path / "one file.txt", tmp_path / "two.png"
    one.write_text("a")
    two.write_bytes(PNG)
    assert files.dropped(f'"{one}"') == [one] == files.dropped(str(one)) and files.dropped(f'"{one}" "{two}"') == [
        one,
        two,
    ]
    if sys.platform != "win32":
        assert files.dropped(str(one).replace(" ", "\\ ")) == [one]
    assert (
        files.dropped("one file.txt")
        == files.dropped("//server/share/x.txt")
        == files.dropped("\\\\server\\share")
        == files.dropped(f"look at {one}")
        == files.dropped("")
        == []
    )


def test_pictures_are_made_fit(tmp_path):
    from PIL import Image

    large = tmp_path / "large.jpg"
    Image.effect_noise((3000, 1500), 20).convert("RGB").save(large)
    gif = tmp_path / "x.gif"
    Image.new("P", (4, 4)).save(gif)
    import base64
    import io

    assert Image.open(io.BytesIO(base64.b64decode(files.body_of(large)["data"]))).size == (2048, 1024)
    assert Image.open(io.BytesIO(base64.b64decode(files.body_of(gif)["data"]))).format == "PNG"
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"no picture")
    for bad in (broken, tmp_path, tmp_path / "none"):
        with pytest.raises(files.Unusable):
            files.body_of(bad)


def test_finding_files(tmp_path):
    for name in ("src/main.py", "src/tui/main_window.py", "readme.md", "node_modules/x/main.js", ".hidden/main"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x")
    finder = files.Finder(tmp_path)
    asyncio.run(finder.load(""))
    assert (
        finder.find("main") == ["src/main.py", "src/tui/main_window.py"]
        and finder.find("src/")[0] == "src/"
        and finder.find("rdm") == ["readme.md"]
    )
    asyncio.run(finder.load("./s"))
    assert finder.find("./s") == ["./src/"]


# --- a message ---


def test_a_message_is_chosen_and_changed(client):
    chat = client.new_chat(title="Here")
    client.send(chat, "markdown first")
    client.send(chat, "markdown second")

    async def story(s: Screen):
        await s.until(lambda: len(s.app.chat.path) == 4, "the chat")
        await s.press("ctrl+x", "g", "up")
        await s.until(lambda: s.app.chosen == s.app.chat.path[2]["id"], "my last message")
        await s.shows("Esc back")
        await s.press("down", "down", "down")  # After the last one it stays there.
        await s.until(lambda: s.app.chosen == s.app.chat.path[3]["id"], "the last message")
        await s.press("up", "up", "up")
        await s.until(lambda: s.app.chosen == s.app.chat.path[0]["id"], "the first message")
        await s.press("p")
        await s.until(lambda: s.app.chat.path[0]["pinned"], "the pin")
        await s.press("e")
        await window(s, Write)
        assert s.app.screen.query_one(TextArea).text == "markdown first"
        await s.press(*" more", "escape")
        await s.shows("throws your changes away")
        await s.press("ctrl+s")  # Save and regenerate
        await s.until(lambda: len(s.app.chat.path) == 2 and not s.app.chat.running, "the new version")
        assert text_of(s.app.chat.path[0]) == "markdown first more"
        await s.press("ctrl+x", "g")
        await s.press("up")
        await s.until(lambda: s.app.chosen == s.app.chat.path[0]["id"], "my message")
        await s.press("left")
        await s.until(lambda: len(s.app.chat.path) == 4, "the older version")
        await s.press("enter")
        await pick(s, "raw data")
        await window(s, Reader)
        await s.shows('"role"')
        await s.press("escape")
        await s.press("x")
        await window(s, Choose)
        await s.press("escape")
        assert s.app.chosen
        await s.press("j", "x")
        await window(s, Choose)
        await s.press("down", "enter")  # Only this
        await s.until(lambda: len(s.app.chat.path) == 3, "the deleting")
        await s.press("ctrl+x", "g", "up", "x")
        await window(s, Choose)

    play(client, story, chat=chat)


def test_everything_below_goes_only_after_a_second_question(client):
    chat = client.new_chat(title="Here")
    client.send(chat, "markdown first")
    client.send(chat, "markdown second")

    async def story(s: Screen):
        await s.until(lambda: len(s.app.chat.path) == 4, "the chat")
        s.app.choose(s.app.chat.path[1]["id"])
        await s.press("x")
        await window(s, Choose)
        await s.press("down", "down", "enter")
        await s.shows("Really delete 3 messages?")
        await s.press("enter")  # The careful answer is the first.
        await s.pilot.pause(0.2)
        assert len(s.app.chat.path) == 4
        await s.press("x")
        await window(s, Choose)
        await s.press("down", "down", "enter")
        await s.shows("Really delete")
        await s.press("down", "enter")
        await s.until(lambda: len(s.app.chat.messages) == 1, "the deleting")

    play(client, story, chat=chat)


def test_parts_of_a_reply_are_edited(client):
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    client.wait_server("images")
    client.call("PUT", "/api/permissions", {"server": "images", "tool": "list_images", "policy": "allow"})
    chat = client.new_chat(title="Here")
    client.send(chat, "call images__list_images {}")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        s.app.choose()
        await s.press("e")
        await pick(s, "called with")
        await window(s, Write)
        s.app.screen.query_one(TextArea).text = "[1]"
        await s.press("ctrl+s")
        await s.shows("must be a JSON object")
        s.app.screen.query_one(TextArea).text = '{"folder": "x"}'
        await s.press("ctrl+s")
        await s.until(
            lambda: any(
                (p.get("input") or p.get("args")) == {"folder": "x"}
                for p in s.app.chat.path[-1]["parts"]
                if p["type"] == "tool"
            ),
            "the change",
        )

    play(client, story, chat=chat)


# --- files ---


def test_files_go_along(client, tmp_path, monkeypatch):
    (tmp_path / "work" / "sub").mkdir(parents=True)
    (tmp_path / "work" / "notes.txt").write_text("the treasure is here")
    (tmp_path / "work" / "sub" / "deep one.txt").write_text("deep words")
    picture = tmp_path / "a picture.png"
    picture.write_bytes(PNG)
    monkeypatch.chdir(tmp_path / "work")

    async def story(s: Screen):
        box = s.app.query_one(Box)
        await s.press(*"look", "space", "at", *"note")
        await s.until(lambda: box.items and box.items[0].title == "notes.txt", "the file")
        await s.shows("notes.txt")
        await s.press("tab")
        assert box.text == "look at @notes.txt " or box.text.endswith("@notes.txt ")
        await s.press("at", *"deep")
        await s.until(lambda: box.items and "deep one" in box.items[0].title, "the other file")
        await s.press("enter")
        assert box.text.endswith('@"sub/deep one.txt" ') and not s.app.chat_id
        await paste(s, f'"{picture}"')
        await s.until(lambda: s.app.files, "the picture")
        await s.shows("a picture.png")
        await paste(s, "long " * 2000)
        await s.until(lambda: len(s.app.files) == 2, "the long text")
        await s.shows("Pasted text.txt")
        await s.press("ctrl+x", "a")
        await pick(s, "take out a pic")
        await s.until(lambda: len(s.app.files) == 1, "the picture going")
        await s.press("enter")
        await s.done()
        assert not s.app.files and not box.text
        await s.shows("notes.txt")

    play(client, story)
    first = server_path(client.state(client.call("GET", "/api/chats")[0]["id"]))[0]
    assert [p["name"] for p in first["parts"] if p["type"] == "file"] == [
        "Pasted text.txt",
        "notes.txt",
        "deep one.txt",
    ] and "treasure" in json.dumps(first)


def test_a_file_that_cannot_go_along_loses_nothing(client, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "gone.txt").write_text("x")

    async def story(s: Screen):
        box = s.app.query_one(Box)
        await s.press("at", *"gone")
        await s.until(lambda: box.items, "the file")
        await s.press("enter")
        (tmp_path / "gone.txt").unlink()
        await s.press("enter")
        await s.until(lambda: any("no file" in str(n.message) for n in s.app._notifications), "the word about it")
        assert box.text == "@gone.txt " and not s.app.chat_id
        await s.write("mail me @gone.md or #12")  # Only words.
        assert not s.app.mentioned(box.text)
        await s.press("escape", "enter")
        await s.done()

    play(client, story)


def test_things_of_the_library_are_named(client):
    made = client.call("POST", "/api/library", {"name": "garden.md", "folder": "plans", "text": "roses"})
    id = made.get("id") or made["item"]["id"]

    async def story(s: Screen):
        box = s.app.query_one(Box)
        await s.press(*"see", "space", "number_sign", *"gard")
        await s.until(lambda: box.items, "the file")
        await s.press("enter")
        assert box.text == "see #lib:garden.md "
        await s.shows("garden.md (")
        await s.press("enter")
        await s.done()
        await s.shows("see #lib:garden.md")

    play(client, story)
    assert f"#lib:{id}" in text_of(server_path(client.state(client.call("GET", "/api/chats")[0]["id"]))[0])


# --- drafts ---


def test_a_draft_is_there_again(client):
    chat = client.new_chat(title="Here")

    async def write(s: Screen):
        await s.until(lambda: s.app.chat.info, "the chat")
        await s.press(*"half")
        await paste(s, "x" * 5000)
        await s.until(lambda: s.app.files, "the file")

    async def read(s: Screen):
        await s.until(lambda: s.app.query_one(Box).text == "half" and s.app.files, "the draft")
        await s.press("enter")
        await s.done()

    async def none(s: Screen):
        await s.until(lambda: s.app.chat.info and s.app.kept_drafts, "the chat")
        assert not s.app.query_one(Box).text and not s.app.files

    play(client, write, chat=chat)
    kept = client.call("GET", "/api/workspaces/default/drafts")["drafts"]
    assert [(d["chat"], d["text"], len(d["files"])) for d in kept] == [(chat, "half", 1)]
    play(client, read, chat=chat)
    play(client, none, chat=chat)
    assert not client.call("GET", "/api/workspaces/default/drafts")["drafts"]


def test_a_draft_of_the_page_comes_but_never_over_what_is_typed(client):
    one, two = client.new_chat(title="One"), client.new_chat(title="Two")
    client.call("PUT", "/api/workspaces/default/drafts", {"chat": one, "text": "from the page", "files": []})

    async def story(s: Screen):
        box = s.app.query_one(Box)
        await s.until(lambda: box.text == "from the page", "the draft")
        s.app.open(two)
        await s.press(*"mine")
        client.call("PUT", "/api/workspaces/default/drafts", {"chat": two, "text": "other", "files": []})
        await s.pilot.pause(0.3)
        assert box.text == "mine"

    play(client, story, chat=one)


# --- the plan, the goal and suggestions ---


def test_the_plan_is_shown_and_changed(client, planning):
    chat = client.new_chat(title="Here")
    client.send(chat, call("plan__set_plan", steps=["Look", "Write"]))

    async def story(s: Screen):
        await s.shows("Plan: 0 of 2 done")
        await s.press("ctrl+x", "p")
        await s.pilot.pause()
        assert s.app.query_one("#plan").size.height == 1
        await s.press("ctrl+x", "p")
        await s.say("/plan")
        await window(s, Write)
        s.app.screen.query_one(TextArea).text = "[x] Look\n[ ] Write\n[ ] Check it"
        await s.press("ctrl+s")
        await s.shows("Plan: 1 of 3 done")
        await s.shows("Check it")
        await s.say("/plan")
        await window(s, Write)
        s.app.screen.finish("gone")
        await s.until(lambda: not s.app.query_one("#plan").display, "the plan going")
        await s.say("/plan")
        await window(s, Write)
        s.app.screen.query_one(TextArea).text = "Anew"
        await s.press("ctrl+s")
        await s.shows("0 of 1 done")

    play(client, story, chat=chat)


def test_suggestions(client):
    chat = client.new_chat(title="Here")
    client.send(chat, "hello")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        s.app.chat.path[-1]["suggestions"] = ["Tell me more", "Why?"]
        s.app.say()
        await s.shows("↪ Alt+2 Why?")
        rows = [r for r in s.app.query("#suggest Static") if r.display]
        assert [r.region.height for r in rows] == [1, 1]
        await s.pilot.hover(rows[1])
        assert [r.mouse_hover for r in rows] == [False, True]  # Only the line below the mouse.
        await s.pilot.click(rows[1])
        assert s.app.query_one(Box).text == "Why?"
        await s.press("ctrl+c")
        await s.shows("↪ Alt+2 Why?")
        await s.press("alt+2")
        assert s.app.query_one(Box).text == "Why?"
        await s.shows("Why?")
        assert not s.app.query_one("#suggest").display
        await s.press("ctrl+c")
        await s.press("tab")
        assert s.app.query_one(Box).text == "Tell me more"

    play(client, story, chat=chat)


# --- changed files ---


def test_changes_of_files_are_seen_and_taken_back(client, project):
    undo_on(client)
    client.send(client.chat, call("files__write", path="new.txt", text="one\ntwo\n"))
    client.send(client.chat, "hello")

    async def story(s: Screen):
        await s.shows("Changed 1 file")
        await s.press("ctrl+x", "d")
        await pick(s, "all changes")
        await s.shows("+two")
        await s.press("escape")
        await s.say("/undo")
        await window(s, UndoFiles)
        await s.shows("is deleted")
        assert s.app.screen.query(Checkbox)
        assert (project / "new.txt").exists()
        await s.press("tab", "enter")
        await s.until(lambda: not (project / "new.txt").exists(), "the undoing")
        await s.shows("Put back 1 file")
        s.app.choose(s.app.chat.path[1]["id"])
        await s.press("y")
        await window(s, UndoFiles)
        await s.shows("is made again")
        await s.press("tab", "enter")
        await s.until(lambda: (project / "new.txt").exists(), "the file again")

    play(client, story, chat=client.chat)


# --- what the model sees, notes and the side ---


def test_what_the_model_sees(client):
    chat = client.new_chat(title="Here")
    client.send(chat, "a rare word: xylophone")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.press("ctrl+x", "c")
        await s.shows("What the model sees")
        await s.shows("tokens")
        await pick(s, "xylophone")
        await window(s, Reader)
        await s.shows("xylophone")
        await s.press("escape")
        await window(s, Palette)
        await s.press("escape")
        await s.until(lambda: len(s.app.screen_stack) == 1, "the chat")

    play(client, story, chat=chat)


def test_notes_are_read_and_taken_away(client):
    chat = client.new_chat(title="Here")
    for n in range(4):
        client.send(chat, f"markdown number {n}")
    client.call("POST", f"/api/chats/{chat}/compact")

    async def story(s: Screen):
        await s.until(lambda: any(m.get("compact") for m in s.app.chat.path), "the notes")
        await s.shows("The model has notes on everything above")
        await s.say("/notes")
        await window(s, Reader)
        await s.shows("in place of the messages above")
        await s.press("escape")
        m = next(m for m in s.app.chat.path if m.get("compact"))
        s.app.edit_notes(m)
        await window(s, Write)
        s.app.screen.query_one(TextArea).text = "My own notes"
        await s.press("ctrl+s")
        await s.until(
            lambda: any((m.get("compact") or {}).get("text") == "My own notes" for m in s.app.chat.path), "the change"
        )
        s.app.choose(m["id"])
        await s.press("enter")
        await pick(s, "send the messages again")
        await s.until(lambda: not any(m.get("compact") for m in s.app.chat.path), "the notes going")

    play(client, story, chat=chat)


def test_a_question_on_the_side(client):
    chat = client.new_chat(title="Here")
    client.send(chat, "hello")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.say("/aside markdown what is this")
        await window(s, Aside)
        aside = s.app.screen
        await s.until(
            lambda: aside.chat.info and not aside.chat.running and len(aside.query_one(Log).views) == 2, "the answer"
        )
        await s.press(*"more", "enter")
        await s.until(lambda: not aside.chat.running and len(aside.query_one(Log).views) == 4, "the next answer")
        await s.press("escape")
        assert len(s.app.chat.path) == 2 and chat in s.app.asides
        await s.say("/aside")
        await window(s, Aside)
        await s.until(lambda: len(s.app.screen.query_one(Log).views) == 4, "the same again")
        assert s.app.screen.query_one("#aside-box", Input).has_focus
        await s.press("ctrl+s")
        await s.until(lambda: s.app.chat_id != chat and s.app.chat.info, "a chat of its own")

    play(client, story, chat=chat)
    assert len(client.call("GET", "/api/chats")) == 2


def test_an_aside_that_closes_while_it_is_drawn(client):
    chat = client.new_chat(title="Here")
    client.send(chat, "hello")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.say("/aside markdown what is this")
        await window(s, Aside)
        aside = s.app.screen
        await s.until(lambda: not aside.chat.running and len(aside.query_one(Log).views) == 2, "the answer")
        await aside.query_one(Log).remove()  # What closing does first.
        aside.changed.set()
        await s.pilot.pause(0.3)
        await s.press("escape")
        assert s.app.is_running

    play(client, story, chat=chat)


# --- sizes and keys ---


def test_everything_around_the_box_fits_every_size(client, planning):
    chat = client.new_chat(title="Here")
    client.send(chat, call("plan__set_plan", steps=[f"Step {n}" for n in range(12)]))

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        s.app.chat.info["goal"] = {
            "id": "g",
            "text": "All of it works",
            "state": "on",
            "why": "",
            "said": "One test",
            "turns": 2,
            "seconds": 70,
            "tokens": 5,
            "last": False,
        }
        s.app.files = [{"type": "file", "name": "a.txt", "text": "x"}]
        for size in ((20, 6), (40, 10), (60, 15), (80, 24), (160, 45), (80, 24), (30, 8)):
            await s.pilot.resize_terminal(*size)
            await s.pilot.pause(0.1)
            box = s.app.query_one(Box)
            assert box.region.height >= 1 and s.app.screen.region.contains_region(box.region), (size, box.region)
            for opened in (
                Write("A title", "text", [("save", "Save")], hint="A hint"),
                Reader("A title", lambda: "text"),
                UndoFiles(s.app.client, s.app.chat.path[-1]["id"], True, False),
            ):
                s.app.push_screen(opened)
                await s.pilot.pause()
                field = opened.query("TextArea, #reading, #yes").first()
                assert field.region.height >= 1 and opened.region.contains_region(field.region), (
                    size,
                    type(opened).__name__,
                    field.region,
                )
                opened.dismiss(None)
                await s.pilot.pause()

    play(client, story, chat=chat)


def test_keys_of_the_user_win(home):
    home.mkdir()
    (home / "tui.toml").write_text('[keys]\npalette = ["ctrl+x p"]\n', "utf-8")
    o = Options()
    assert o.keys["palette"] == ["ctrl+x p"] and o.keys["plan"] == [] and o.keys["files"] == ["ctrl+x a"]


def test_files_are_looked_up_once_however_fast_one_types(client, monkeypatch, tmp_path):
    """A second letter while the first was looked up once began the search again without end."""
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "notes.txt").write_text("x")
    monkeypatch.chdir(tmp_path / "work")
    asked = []

    async def story(s: Screen):
        look = s.app.finder._below
        s.app.finder._below = lambda place: (asked.append(place), time.sleep(0.4), look(place))[-1]
        await s.press("@", "n", "o", "t")
        await s.shows("notes.txt")
        assert asked == [""]

    play(client, story)
