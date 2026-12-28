"""What the terminal has of the web search, the name of the server and the prompt of a picture. Nothing reaches the internet."""

from __future__ import annotations

from PIL import Image, PngImagePlugin

from tui.parts import Step
from tui.windows import Choose, Line, Palette

from .test_tui import Screen, home, play
from .test_tui_around import command, free, line, on, pick, told
from .test_web import searx


def web(client) -> dict:
    return next(s for s in client.call("GET", "/api/servers")["servers"] if s["id"] == "internet")


def test_the_web_is_turned_on_and_searched(client, searx):
    address, asked = searx
    chat = client.new_chat(title="Mills")

    def servers():
        return client.call("GET", f"/api/chats/{chat}")["chat"]["servers"]

    async def story(s: Screen):
        # Off everywhere, so the command leads to where it is turned on.
        await command(s, "/web")
        await s.until(lambda: s.app.page and s.app.page.title == "Web search" and s.app.page.rows(), "the settings")
        assert "Your own SearXNG" not in s.text()
        await on(s, "Web search")
        await s.press("space")
        await s.until(lambda: web(client)["enabled"], "that it is on")
        await free(s)
        await on(s, "Your own SearXNG")
        await s.press("enter")
        await line(s, address)
        await s.until(lambda: client.call("GET", "/api/settings")["web_searxng"] == address, "the address")
        await free(s)
        await on(s, "Search engines")
        await s.shows("DuckDuckGo")
        await s.press("escape", "escape")
        await s.until(lambda: not s.app.pages, "the chat")
        await s.until(lambda: s.app.on_the_web, "the web")
        await s.shows("·  Web")

        # For this chat only.
        await command(s, "/web")
        await s.until(lambda: servers() is not None and "internet" not in servers(), "a chat without it")
        await s.until(lambda: not s.app.on_the_web and "·  Web" not in s.text(), "that it says so")
        await command(s, "/web")
        await s.until(lambda: "internet" in servers(), "a chat with it")

        await s.app.client.call("PUT", "/permissions", {"server": "internet", "tool": "search", "policy": "allow"})
        await s.press(*'call internet__search {"query": "old mill"}', "enter")
        await s.until(lambda: asked == ["old mill"] and not s.app.chat.running, "the search")
        step = next(x for x in s.app.main.query(Step) if x.part.get("server") == "internet")
        step.fold(True)
        await s.shows("mill.example")

        # A click asks before it opens anything, and the menu of the message has the same by keyboard.
        await s.pilot.pause(0.3)
        y = str(step.render()).split("\n").index("  The old mill  mill.example")
        await s.pilot.click(step, offset=(4, y))
        await s.until(lambda: isinstance(s.app.screen, Choose), "the question")
        await s.shows("https://mill.example/old")
        assert step.open
        await s.press("escape", "ctrl+x", "g", "w")
        await s.until(lambda: isinstance(s.app.screen, Palette), "the pages of the reply")
        await pick(s, "The old mill")
        await s.until(lambda: isinstance(s.app.screen, Choose), "the question again")
        await s.press("escape")

    play(client, story, chat=chat, size=(120, 40))


def test_a_new_chat_begins_without_the_web(client):
    client.call("PATCH", "/api/servers/internet", {"enabled": True})

    async def story(s: Screen):
        await s.until(lambda: s.app.on_the_web, "the web")
        await command(s, "/web")
        await s.until(lambda: not s.app.on_the_web, "a new chat without it")
        await s.press(*"hello", "enter")
        await s.until(lambda: s.app.chat_id and s.app.chat.info, "the chat")
        assert "internet" not in client.call("GET", f"/api/chats/{s.app.chat_id}")["chat"]["servers"]

    play(client, story)


def test_the_name_of_the_server(client):
    async def story(s: Screen):
        await s.shows("CalHarness")
        s.app.show_section("Name of this server")
        await on(s, "Title")
        assert "Public title" not in s.text()
        await s.press("enter")
        await line(s, "The mill")
        await s.until(lambda: client.call("GET", "/api/settings")["title"] == "The mill", "the title")
        await free(s)
        await on(s, "Linked")
        await s.press("space")
        await s.shows("Public title")
        await s.press("escape", "escape")
        await s.shows("The mill")

    play(client, story)


def test_the_prompt_of_a_picture_is_only_offered(client, tmp_path):
    facts = PngImagePlugin.PngInfo()
    facts.add_text(
        "parameters",
        "a red car, at night\nNegative prompt: blurry\nSteps: 20, Sampler: Euler, CFG scale: 7, Seed: 1, Size: 512x512",
    )
    file = tmp_path / "car.png"
    Image.new("RGB", (8, 8), "red").save(file, pnginfo=facts)
    client.call("PATCH", "/api/plugins/forge", {"enabled": True})

    def presets():
        p = next(p for p in client.call("GET", "/api/plugins")["plugins"] if p["id"] == "forge")
        return p["values"]["presets"] or []

    async def story(s: Screen):
        await command(s, "/settings")
        await on(s, "Forge image generator")
        await s.press("enter")
        await s.until(lambda: len(s.app.pages) == 2 and s.app.page.rows(), "its settings")
        s.app.page.unfolded |= {x.get("group") or "" for x in s.app.page.p["settings"]}
        await s.app.page.draw()
        await on(s, "presets read")
        await s.press("enter")
        await s.until(lambda: isinstance(s.app.screen, Line), "the path")
        await line(s, str(file))
        await s.until(presets, "the preset")
        [entry] = presets()
        assert entry["name"] == "car" and not {"offers", "positive"} & set(entry)
        await s.until(lambda: len(s.app.pages) == 3 and s.app.page.rows(), "its fields")
        s.app.page.unfolded |= {f.get("group") or "" for f in s.app.page.where()[0]["fields"]}
        await s.app.page.draw()
        await on(s, "Load the prompt of the picture")
        await s.press("enter")
        await s.until(lambda: presets()[0].get("positive") == "a red car, at night", "the prompt")
        await s.until(lambda: "Load the prompt" not in s.text(), "no button any more")

    play(client, story, size=(130, 60))
