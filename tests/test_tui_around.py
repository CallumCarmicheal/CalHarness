"""What is around the chat in the terminal: folders, settings, models, tools, plugins, sub-agents, tasks, links, export and import. By keyboard, and the same by mouse."""

from __future__ import annotations

import json
import zipfile

import pytest
from textual.widgets import Input, OptionList, TextArea

from tui.client import Failed
from tui.parts import MessageView
from tui.places import tree
from tui.sharing import random_password, read_chat, when
from tui.tools import PluginPage, server_from
from tui.windows import Choices, Menu, Palette

from .test_picture_info import TEXT, png
from .test_tui import Screen, home, play


async def on(s: Screen, label: str) -> None:
    """Goes to a row by the arrow keys alone."""
    await s.until(lambda: s.app.page and s.app.page.rows(), "the page")
    page = s.app.page
    await s.press("home")
    for _ in range(90):
        if (row := page.chosen_row()) and label in (
            row.item[1].get("label"),
            row.item[1].get("text"),
            row.item[1].get("name"),
        ):
            return
        await s.press("down")
    raise AssertionError(f"{label} is not on it:\n{s.text()}")


async def command(s: Screen, text: str) -> None:
    await s.until(lambda: len(s.app.screen_stack) == 1, "no window")
    await s.until(lambda: not s.app.chat_id or s.app.chat.info, "the open chat")
    s.app.main.query_one("Box").focus()
    await s.write(text)
    await s.press("enter")


async def line(s: Screen, text: str) -> None:
    await s.until(
        lambda: len(s.app.screen_stack) > 1 and s.app.screen.query(Input) and not s.app.screen.query("#find"),
        "the line",
    )
    s.app.screen.query_one(Input).value = text
    await s.press("enter")


async def written(s: Screen, text: str) -> None:
    await s.until(lambda: len(s.app.screen_stack) > 1 and s.app.screen.query(TextArea), "the editor")
    s.app.screen.query_one(TextArea).text = text
    await s.press("ctrl+s")


async def pick(s: Screen, words: str) -> None:
    await s.until(lambda: s.app.screen.query("#find"), "the list")
    await s.press(*["space" if c == " " else c for c in words], "enter")


async def sure(s: Screen) -> None:
    await s.until(lambda: s.app.screen.query("#choices") or len(s.app.screen_stack) > 1, "the question")
    await s.press("down", "enter")


async def told(s: Screen, text: str) -> None:
    await s.until(lambda: any(text in str(n.message) for n in s.app._notifications), f"the word {text!r}")


async def free(s: Screen) -> None:
    await s.until(lambda: not s.app.page or not s.app.page.lock.locked(), "the end of the change")


def test_a_server_from_what_is_at_hand():
    assert server_from("uvx mcp-server-fetch") == ("fetch", {"command": "uvx", "args": ["mcp-server-fetch"]})
    assert server_from("https://mcp.example.com/mcp") == ("example", {"url": "https://mcp.example.com/mcp"})
    assert server_from('KEY=a\\b npx -y "@x/server-files@1.2" "C:\\My folder"') == (
        "files",
        {"command": "npx", "args": ["-y", "@x/server-files@1.2", "C:\\My folder"], "env": {"KEY": "a\\b"}},
    )
    assert server_from('{"mcpServers": {}}') is None and server_from("  ") is None


def test_times_and_passwords():
    assert when("2001-01-01 10:00")[1] and when("soon")[1] and when("2036-01-01")[1] == "" and when("9999-01-01")[1]
    assert len(random_password()) == 24 and random_password() != random_password()


def test_the_tree_of_a_workspace():
    def chat(id, **more):
        return {
            "id": id,
            "workspace_id": "w",
            "parent_id": None,
            "pinned": 0,
            "updated_at": 1,
            "mount_id": None,
            "folder_id": None,
            **more,
        }

    def folder(id, mount=None, parent=None):
        return {"id": id, "name": id, "mount_id": mount, "parent_id": parent}

    w = {
        "id": "w",
        "mounts": [{"id": "m", "name": "m", "path": "/m"}],
        "folders": [folder("a"), folder("b", None, "a"), folder("in", "m")],
    }
    chats = [
        chat("one", folder_id="b"),
        chat("two", mount_id="m"),
        chat("three", folder_id="gone"),
        chat("top", pinned=1),
        chat("agent", parent_id="one"),
    ]

    def rows(folded):
        return [(k, x if k == "head" else x["id"], d) for k, x, d in tree(w, chats, folded)]

    assert rows(set()) == [
        ("head", "Pinned", 0),
        ("chat", "top", 0),
        ("place", "m", 0),
        ("place", "in", 1),
        ("chat", "two", 1),
        ("place", "a", 0),
        ("place", "b", 1),
        ("chat", "one", 2),
        ("head", "Chats", 0),
        ("chat", "three", 0),
    ]
    assert (
        ("place", "a", 0) in rows({"a"})
        and ("chat", "one", 2) not in rows({"a"})
        and next(x["count"] for k, x, _ in tree(w, chats, {"a"}) if k == "place" and x["id"] == "a") == 1
    )


def test_what_is_in_a_file(tmp_path):
    for data in (b"nothing", b"[]", b'{"a": 1}', b"PK\x03\x04 broken", b"[" * 100_000):
        with pytest.raises(Failed):
            read_chat(data, "x.json")
    file = tmp_path / "x.zip"
    with zipfile.ZipFile(file, "w") as z:
        z.writestr("a/chat.json", json.dumps({"format": "calharness-chat", "messages": []}))
        z.writestr("a/media/p.png", b"abc")
        z.writestr("other/q.png", b"abc")
    assert read_chat(file.read_bytes(), "x.zip") == ({"format": "calharness-chat", "messages": []}, {"p.png": b"abc"})
    with pytest.raises(Failed):
        read_chat(b'{"format": "calharness-chat", "messages": [{"id": 1}]}', "x.json")


def places(client) -> dict:
    return client.call("GET", "/api/workspaces")["workspaces"][0]


def test_folders_by_keyboard(client):
    a = client.new_chat(title="Tomatoes")

    async def story(s: Screen):
        await command(s, "/folder Garden")
        await s.shows("▾ Garden")
        f = places(client)["folders"][0]
        await command(s, "/move")
        await pick(s, "garden")
        await s.until(lambda: client.call("GET", f"/api/chats/{a}")["chat"]["folder_id"] == f["id"], "the move")
        await told(s, "Moved")
        s.app.main.query_one("#list").focus()
        rows = s.app.main.query_one("#list", Choices)
        await s.press("home", "down")  # Below the heading, which folds too.
        await s.until(lambda: rows.get_option_at_index(rows.highlighted).id == f"place:{f['id']}", "the folder")
        await s.press("enter")
        await s.shows("▸ Garden")
        assert "Tomatoes" not in "\n".join(r[:30] for r in s.text().split("\n")[2:])
        await s.press("enter")
        await s.shows("▾ Garden")
        await s.press("shift+f10")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press("p")
        await s.shows("Holds")
        await on(s, "Name")
        await s.press("enter")
        await line(s, "Greenhouse")
        await s.shows("▾ Greenhouse")
        await free(s)
        await on(s, "System prompt")
        await s.press("enter")
        await written(s, "Talk of plants")
        await s.until(lambda: places(client)["folders"][0]["system_prompt"] == "Talk of plants", "the prompt")
        await s.shows("In place of the one of")
        await s.press("z")
        await s.until(lambda: places(client)["folders"][0]["system_prompt"] is None, "the way back")
        await free(s)
        await s.press("n")
        await s.shows("A new chat in Greenhouse")
        await s.say("hello")
        await s.done()
        assert client.call("GET", f"/api/chats/{s.app.chat_id}")["chat"]["folder_id"] == f["id"]
        await command(s, "/place")
        await s.shows("Default model")
        await s.press("escape")
        await s.until(lambda: not s.app.page, "the chat")

    play(client, story, chat=a)


def test_folders_by_mouse(client, tmp_path):
    client.call("POST", "/api/workspaces/default/folders", {"name": "Garden"})
    (tmp_path / "code").mkdir()
    client.new_chat(title="Loose")

    async def story(s: Screen):
        await s.shows("▾ Garden")
        y = next(i for i, r in enumerate(s.text().split("\n")) if "▾ Garden" in r)
        await s.pilot.click(offset=(6, y))
        await s.shows("▸ Garden")
        await s.pilot.click(offset=(6, y), button=3)
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.shows("Remove the folder")
        y = next(i for i, r in enumerate(s.text().split("\n")) if "Remove the folder" in r)
        x = s.text().split("\n")[y].index("Remove the folder")
        await s.pilot.click(offset=(x + 2, y))
        await s.shows("It is empty")
        await s.press("down", "enter")
        await s.until(lambda: not places(client)["folders"], "that it is gone")
        await command(s, "/mount")
        await s.shows("This computer")
        await on(s, "Folder")
        await s.press("enter")
        await line(s, str(tmp_path / "code"))
        await s.shows("Mount code")
        await s.press("a")
        await s.until(lambda: [m["path"] for m in places(client)["mounts"]] == [str(tmp_path / "code")], "the mount")
        await s.shows("▾ code")

    play(client, story)


def test_a_workspace_is_made_locked_and_deleted(client):
    async def story(s: Screen):
        await s.press("ctrl+p")
        await pick(s, "new workspace")
        await line(s, "Side work")
        await s.until(lambda: s.app.workspace and s.app.workspace["name"] == "Side work", "the workspace")
        await command(s, "/place")
        await on(s, "Set a password…")
        await s.press("enter")
        await line(s, "secret")
        await s.until(lambda: s.app.screen.query_one(Input).value == "", "the second line")
        await line(s, "secret")
        await s.until(lambda: client.call("GET", "/api/workspaces")["workspaces"][1]["has_password"], "the password")
        await s.shows("Hours until it is asked again")
        await s.press("x")
        await s.shows("for good?")
        await s.press("down", "enter")
        await s.until(lambda: len(client.call("GET", "/api/workspaces")["workspaces"]) == 1, "the end of it")
        await s.until(lambda: s.app.workspace_id == "default" and not s.app.page, "the first workspace")

    play(client, story)


def test_settings_for_all_chats_and_for_one(client):
    a = client.new_chat(title="One")

    def settings():
        return client.call("GET", "/api/settings")

    def chat():
        return client.call("GET", f"/api/chats/{a}")["chat"]

    async def story(s: Screen):
        await s.press("ctrl+x", "s")
        await s.shows("For all your chats")
        await s.press("slash")
        await pick(s, "tool steps per reply")
        await s.until(
            lambda: s.app.page.chosen_row() and s.app.page.chosen_row().item[1].get("name") == "max_steps",
            "the setting",
        )
        before = settings()["max_steps"]
        await s.press("right")
        await s.until(lambda: settings()["max_steps"] > before, "the change")
        await free(s)
        await s.press("escape")
        await s.shows("For all your chats")
        await on(s, "scope")
        await s.press("right")
        await s.until(lambda: s.app.page.chat == a, "this chat only")
        await free(s)
        await on(s, "Sampling")
        await s.press("enter")
        await on(s, "Temperature")
        await s.press("enter")
        await line(s, "0.4")
        await s.until(lambda: chat()["sampling"] == {"temperature": 0.4}, "the temperature")
        assert "temperature" not in settings()["sampling"]
        await free(s)
        await s.press("z")
        await s.until(lambda: chat()["sampling"] == {}, "the way back")
        await free(s)
        await s.press("escape")
        await on(s, "Model and prompt")
        await s.press("enter")
        await on(s, "System prompt")
        await s.press("enter")
        await written(s, "Be brief")
        await s.until(lambda: chat()["system_prompt"] == "Be brief", "the prompt")
        await s.shows("Only in this chat")

    play(client, story, chat=a)


def test_the_log_of_lm_studio_is_only_offered_where_there_is_one(client):
    log = "Read timings from LM Studio's log"

    async def story(s: Screen):
        s.app._take_status = lambda status: None  # What the fake says about itself.
        for server, offered in (
            ({}, True),  # Nobody knows yet which program it is.
            ({"id": "strata", "features": ["load", "timings"]}, False),
            ({"id": "lmstudio", "features": ["load", "log"]}, True),
        ):
            s.app.back_to(0)
            await s.until(lambda: "Seconds between" not in s.text(), "the chat")
            s.app.model_server = server
            s.app.show_section("Monitor")
            await s.shows("Seconds between measurements")
            assert (log in s.text()) == offered

    play(client, story)


def test_every_part_of_the_settings_opens(client):
    a = client.new_chat(title="One")

    async def story(s: Screen):
        for own in (False, True):
            s.app.back_to(0)
            s.app.open_settings(own)
            await s.until(lambda: s.app.page and s.app.page.rows(), "the settings")
            for _, name, _ in s.app.page.sections():
                await on(s, name)
                await s.press("enter")
                await s.until(
                    lambda name=name: len(s.app.pages) == 2 and s.app.page.title == name and s.app.page.rows(), name
                )
                assert not s.app.page.trouble, s.app.page.trouble
                await s.press("escape")
                await s.until(lambda: len(s.app.pages) == 1, "the settings")

    play(client, story, chat=a)


def test_the_prompt_of_an_attached_picture_is_a_switch(client, requests, tmp_path):
    fox = png(tmp_path / "fox.png", parameters=TEXT)
    chat = client.new_chat()

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.info, "the chat")
        s.app.attach([fox])
        await s.until(lambda: s.app.files, "the picture")
        for told in (True, False, True):
            s.app.change_files()
            await pick(s, "fox")
            await pick(s, "give the model")
            await s.until(lambda told=told: bool(s.app.files[0].get("told")) == told, "the switch")
        await command(s, "look")
        await s.until(lambda: any("a fox in the snow" in str(r["messages"]) for r in requests), "the prompt")
        await s.done()

        # The same for one that was sent, by its keys and then by mouse.
        def told() -> bool:
            part = next(p for m in client.state(chat)["messages"] for p in m["parts"] if p["type"] == "image")
            return bool(part.get("told"))

        assert told()
        await s.press("ctrl+x", "g", "up")
        await s.until(lambda: s.app.chosen == s.app.chat.path[0]["id"], "the message")
        await s.press("a")
        await pick(s, "fox")
        await pick(s, "not give the model")
        await s.until(lambda: not told(), "it without its prompt")
        await s.until(lambda: len(s.app.screen_stack) == 1, "no window")
        sent = next(v for v in s.app.query(MessageView) if v.message["role"] == "user")
        await s.pilot.click(sent, offset=(6, 0), button=3)
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press("a")
        await pick(s, "fox")
        await s.shows("Read how it was made")
        await s.press("enter")
        await s.until(told, "it with its prompt")

    play(client, story, chat=chat)


def test_the_preferred_language(client):
    now = lambda: {k: v for k, v in client.call("GET", "/api/settings").items() if k.startswith("language")}  # noqa: E731

    async def story(s: Screen):
        await s.press("ctrl+x", "s")
        await on(s, "Model and prompt")
        await s.press("enter")
        for label, said, key in (
            ("Preferred language", "Welsh", "language"),
            ("Second language", "English", "language_2"),
        ):
            await on(s, label)
            await s.press("enter")
            await line(s, said)
            await s.until(lambda key=key, said=said: now()[key] == said, label)
            await free(s)
        await on(s, "Models that always take the second language")
        await s.press("enter")
        await pick(s, "Good")
        await s.until(lambda: now()["language_2_models"] == ["fake-good"], "the model")

    play(client, story)


def test_presets_are_turned_off_in_a_chat(client):
    presets = [{"id": "d", "name": "Day"}, {"id": "n", "name": "Night"}]
    client.call("PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"presets": presets}})
    a = client.new_chat(title="One")
    own = lambda: client.call("GET", f"/api/chats/{a}")["chat"]["overrides"].get("plugins", {})  # noqa: E731

    async def story(s: Screen):
        plugin = next(p for p in s.app.plugins if p["id"] == "forge")
        for chat in (None, a):
            s.app.back_to(0)
            s.app.go(PluginPage(s.app.workspace_id, plugin, chat))
            await s.until(lambda: s.app.page and s.app.page.rows(), "the plugin")
            assert any(f.get("name") == "presets_off" for f in s.app.page.parts()) == bool(chat)
        await on(s, "Presets the model may suggest")
        await s.press("enter")
        await pick(s, "Night")
        await s.until(lambda: own() == {"forge": {"settings": {"presets_off": ["n"]}}}, "Night is off")
        await pick(s, "All")
        await s.until(lambda: own() == {}, "all are on")
        await pick(s, "None")
        await s.until(lambda: own() == {"forge": {"settings": {"presets_off": ["d", "n"]}}}, "none is on")

    play(client, story, chat=a)


def test_tools_in_general_and_in_a_chat(client):
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    a = client.new_chat(title="One")

    def server(id):
        return next(x for x in client.call("GET", "/api/servers")["servers"] if x["id"] == id)

    def chat():
        return client.call("GET", f"/api/chats/{a}")["chat"]

    async def story(s: Screen):
        await s.press("ctrl+x", "w")
        await on(s, "Plan")
        was = server("plan")["enabled"]
        await s.press("space")
        await s.until(lambda: server("plan")["enabled"] is not was, "the switch")
        await free(s)
        await on(s, "Images on this computer")
        await s.press("enter")
        await s.shows("In every chat")
        await on(s, "list_images")
        await s.press("w")
        await pick(s, "5 minutes")
        await s.until(lambda: server("images")["tools"][0]["limit"] == 300, "how long it waits")
        await free(s)
        await s.press("f")
        await s.until(lambda: all(t["policy"] == "deny" for t in server("images")["tools"]), "all off")
        await free(s)
        await s.press("escape", "escape")
        await command(s, "/chat-settings")
        await on(s, "Tools")
        await s.press("enter")
        await s.shows("Which tools this chat has")
        await on(s, "Images on this computer")
        await s.press("space")
        await s.until(lambda: chat()["servers"] is not None and "images" not in chat()["servers"], "without images")
        await free(s)
        await s.press("enter")
        await on(s, "view_images")
        await s.press("enter")
        await pick(s, "always allow")
        await s.until(
            lambda: (chat()["overrides"].get("tool_policy") or {}).get("images") == {"view_images": "allow"},
            "its own permission",
        )
        await free(s)
        await s.press("escape")
        await free(s)
        await s.press("g")
        await s.until(
            lambda: chat()["servers"] is None and not chat()["overrides"].get("tool_policy"), "the general choice"
        )

    play(client, story, chat=a)


def test_a_server_is_added_and_removed(client):
    def servers():
        return [x["id"] for x in client.call("GET", "/api/servers")["servers"]]

    async def story(s: Screen):
        await command(s, "/tools")
        await s.shows("Add a server")
        await free(s)
        await s.press("a")
        await written(s, "{ broken")
        await s.shows("no JSON")
        await written(s, "no-such-program-here --flag")
        await s.until(lambda: "no-such-program-here" in servers(), "the server")
        await free(s)
        await on(s, "no-such-program-here")
        await s.press("enter")
        await s.shows("Change its configuration")
        await s.press("x")
        await s.shows("cannot be undone")
        await s.press("down", "enter")
        await s.until(lambda: "no-such-program-here" not in servers(), "that it is gone")
        await s.until(lambda: len(s.app.pages) == 1, "the list")

    play(client, story)


def test_plugins_and_their_lists(client):
    def forge():
        return next(p for p in client.call("GET", "/api/plugins")["plugins"] if p["id"] == "forge")

    async def story(s: Screen):
        await command(s, "/settings")
        await on(s, "Forge image generator")
        await s.press("space")
        await s.until(lambda: forge()["enabled"], "that it is on")
        await free(s)
        await s.press("enter")
        await s.until(lambda: len(s.app.pages) == 2 and s.app.page.rows(), "its settings")
        await on(s, "Forge address")
        await s.press("enter")
        await line(s, "http://127.0.0.1:9")
        await s.until(lambda: forge()["values"]["url"] == "http://127.0.0.1:9", "the address")
        await free(s)
        held = next(x for x in forge()["settings"] if x["type"] == "list" and not x.get("by"))
        s.app.page.unfolded |= {x.get("group") or "" for x in forge()["settings"]}
        await s.app.page.draw()
        await on(s, f"{held['key']} add")
        await s.press("enter")
        await line(s, "Mine")
        await s.until(lambda: any(e["name"] == "Mine" for e in forge()["values"][held["key"]] or []), "the entry")
        await s.until(lambda: len(s.app.pages) == 3 and s.app.page.rows(), "its fields")
        await on(s, "Name")
        await s.press("enter")
        await line(s, "Ours")
        await s.until(lambda: any(e["name"] == "Ours" for e in forge()["values"][held["key"]] or []), "the new name")

    play(client, story, size=(130, 60))


def test_models_are_loaded_and_unloaded(client):
    def loaded():
        return {m["id"] for m in client.call("GET", "/api/status")["models"] if m["loaded"]}

    async def story(s: Screen):
        await command(s, "/models")
        await s.shows("Loaded")
        gone = sorted(loaded())[0]
        await on(s, f"on {gone}")
        await s.press("enter")
        await sure(s)
        await s.until(lambda: gone not in loaded(), "that it is gone")
        await s.until(lambda: not s.app.page.at_work, "the end")
        await on(s, f"off {gone}")
        await s.press("enter")
        await s.shows("Context length")
        await on(s, "Context length")
        await s.press("enter")
        await line(s, "4096")
        await on(s, "alone")
        await s.press("space")
        await free(s)
        await s.press("l")
        await s.until(lambda: gone in loaded(), "that it is back")
        assert client.call("GET", "/api/settings")["load_options"][gone]["context_length"] == 4096

    play(client, story)


def test_sub_agents(client):
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    client.wait_server("chats")
    a = client.new_chat(title="Mother")
    client.send(a, 'call chats__run_agent {"task": "Look it up"}')

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.info.get("id") == a, "the chat")
        await s.press("ctrl+x", "h")
        await s.shows("Look it up")
        await s.shows("Done")
        await on(s, "Look it up")
        await s.press("shift+f10")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press("g")
        await s.until(lambda: not s.app.page and s.app.chosen, "the reply that started it")
        await s.press("escape")
        await s.press("ctrl+x", "h")
        await on(s, "Look it up")
        await s.press("enter")
        await s.until(lambda: s.app.chat.info.get("parent_id") == a, "its chat")
        await s.press("ctrl+x", "h")
        await on(s, "Mother")
        await s.press("enter")
        await s.until(lambda: s.app.chat_id == a and not s.app.page, "the first chat")

    play(client, story, chat=a)


def test_a_file_of_the_library_is_shared(client):
    client.call("POST", "/api/library", {"name": "notes.md", "folder": "", "text": "# Notes"})

    async def story(s: Screen):
        await s.press("ctrl+x", "k")
        await s.shows("notes.md")
        s.app.page.query_one(Choices).focus()
        await s.press("end", "shift+f10")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        rows = s.app.screen.query_one(OptionList)
        at = next(i for i in range(rows.option_count) if "Share it" in str(rows.get_option_at_index(i).prompt))
        await s.until(lambda: rows.highlighted is not None, "the menu")
        for _ in range(40):
            if rows.highlighted == at:
                break
            await s.press("down")
        await s.press("enter")
        await s.shows("There is no link to this file")
        await s.press("a")
        await s.shows("Who can open it")
        assert "What it shows" not in s.text()
        await s.press("a")
        await s.until(lambda: [x["kind"] for x in client.call("GET", "/api/links")["links"]] == ["file"], "the link")

    play(client, story)


def test_tasks(client):
    a = client.new_chat(title="Busy one")

    async def story(s: Screen):
        await s.press("ctrl+x", "j")
        await s.shows("Nothing to do right now")
        await s.press("escape")
        await s.say("slow story")
        await s.until(lambda: s.app.chat.running, "a reply")
        await s.press("ctrl+x", "j")
        await s.shows("Writing a reply")
        await on(s, "Writing a reply")
        await s.press("shift+f10")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press("t")
        await s.until(lambda: not s.app.chat.running, "that it stops")

    play(client, story, chat=a)


def test_links(client):
    a = client.new_chat(title="For all")
    client.send(a, "hello")

    def links():
        return client.call("GET", f"/api/links?kind=chat&target={a}")["links"]

    async def story(s: Screen):
        await command(s, "/share")
        await s.shows("There is no link")
        await s.press("a")
        await s.shows("Who can open it")
        await on(s, "locked")
        await s.press("space")
        await s.shows("Password of the link")
        await free(s)
        password = s.app.page.password
        await on(s, "Thinking")
        await s.press("right", "right")
        await s.until(lambda: s.app.shared_options["thinking"] == "none", "the choice")
        await free(s)
        await s.press("a")
        await s.until(links, "the link")
        await s.until(lambda: len(s.app.pages) == 1, "the list of links")
        link = links()[0]
        assert link["locked"] and link["options"]["thinking"] == "none"
        await on(s, link["token"])
        await s.press("enter")
        await s.shows(password)
        await s.shows("Take the link back")
        await free(s)
        client.send(a, "more")
        await s.press("u")
        await s.until(lambda: links()[0]["messages"] == 4, "the update")
        await free(s)
        await on(s, "tell")
        await s.press("space")
        await s.until(lambda: not links()[0]["tell"], "the switch")
        await free(s)
        await s.press("o")  # Says what it means first, and nothing is opened.
        await s.shows("Cloudflare")
        await s.press("enter")
        assert links()[0]["public"] is None
        await s.press("x")
        await s.shows("It stops working at once")
        await s.press("down", "enter")
        await s.until(lambda: not links(), "that it is gone")

    play(client, story, chat=a, size=(120, 50))


def test_out_and_in_again(client, tmp_path):
    a = client.new_chat(title="Travels")
    client.send(a, "hello")
    client.send(a, "markdown long thoughts")
    file = tmp_path / "out.zip"

    async def story(s: Screen):
        await command(s, "/export")
        await s.shows("What goes along")
        await on(s, "thought")
        await s.press("space")
        await free(s)
        await s.press("s")
        await line(s, str(file))
        await s.until(file.exists, "the file")
        await told(s, "Saved as")
        chat, _ = read_chat(file.read_bytes(), "out.zip")
        assert (
            not any(p["type"] == "reasoning" for m in chat["messages"] for p in m["parts"])
            and len(chat["messages"]) == 4
        )
        await s.press("s")
        await line(s, str(file))
        await s.shows("Take another name.")
        await s.press("escape", "escape")
        for kind, begins in (("md", b"#"), ("html", b"<!")):
            await command(s, "/export")
            await s.until(lambda: s.app.page and s.app.page.file, "the page")
            s.app.page.kind = kind
            await s.app.page.draw()
            await s.press("s")
            await line(s, str(tmp_path / f"out.{kind}"))
            await s.until(
                lambda kind=kind: (tmp_path / f"out.{kind}").exists() and (tmp_path / f"out.{kind}").stat().st_size,
                kind,
            )
            assert (tmp_path / f"out.{kind}").read_bytes().lstrip().startswith(begins)
            await s.press("escape")
            await s.until(lambda: not s.app.page, "the chat")
        await command(s, f'/import "{file}"')
        await s.shows("Import a chat")
        await on(s, "Title")
        await s.press("enter")
        await line(s, "Travels again")
        await free(s)
        await on(s, "messages")
        await s.press("enter")
        await s.until(lambda: isinstance(s.app.screen, Palette), "the messages")
        await s.press("escape")
        await s.press("a")
        await s.until(lambda: s.app.chat_id not in (None, a) and s.app.chat.path, "the chat")
        assert s.app.chat.info["title"] == "Travels again" and len(s.app.chat.path) == 4
        await command(s, f"/import {tmp_path / 'nothing.json'}")
        await told(s, "could not be read")

    play(client, story, chat=a)


def test_the_account_and_about(client):
    async def story(s: Screen):
        for name, shows in (
            ("Your account", "(here)"),
            ("Shared links", "You have shared nothing"),
            ("About CalHarness", "Your data"),
            ("This workspace", "Default model"),
            ("Models", "Model server"),
        ):
            await command(s, "/settings")
            await on(s, name)
            await s.press("enter")
            await s.shows(shows)
            s.app.back_to(0)
            await s.pilot.pause()
        await command(s, "/settings")
        await on(s, "Your account")
        await s.press("enter")
        await on(s, "Your name")
        await s.press("enter")
        await line(s, "Somebody")
        await s.until(lambda: client.call("GET", "/api/me")["user"]["name"] == "Somebody", "the name")

    play(client, story)


@pytest.mark.parametrize("size", [(44, 14), (80, 24), (200, 60)])
def test_the_pages_fit_every_window(client, size):
    a = client.new_chat(title="A chat with a very long name that does not fit anywhere at all, really")
    client.send(a, "hello")

    async def story(s: Screen):
        for text in ("/settings", "/tools", "/models", "/tasks", "/agents", "/share", "/export", "/place", "/links"):
            await command(s, text)
            await s.until(lambda: s.app.page and s.app.page.parts(), text)
            await s.pilot.pause(0.1)
            assert not s.app.page.trouble, s.app.page.trouble
            for key in ("down", "pagedown", "end", "home"):
                await s.press(key)
            wide = max(len(r) for r in s.text().split("\n"))
            assert wide <= size[0]
            s.app.back_to(0)
            await s.pilot.pause()

    play(client, story, chat=a, size=size)
