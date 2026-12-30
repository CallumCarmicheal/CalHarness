"""What can be chosen for a chat in the terminal before its first message, by keyboard and by mouse. As test_browser_new_chat.py."""

from __future__ import annotations

from tui.box import Box
from tui.settings import Settings
from tui.tools import NEXT, Server, Tools, with_policy

from .test_tui import Screen, home, play
from .test_tui_around import on


def test_what_is_allowed_is_put_together():
    one = with_policy({}, {"images": {"view_images": "deny"}})
    assert one == {"images": {"view_images": "deny"}}
    assert with_policy(one, {"web": {"search": "ask"}}) == {**one, "web": {"search": "ask"}}
    assert with_policy(one, {"images": {"view_images": None}}) == {} == with_policy(one, None)


def test_tools_before_the_first_message(client):
    client.call("PATCH", "/api/servers/images", {"enabled": True, "by_default": False})

    async def story(s: Screen):
        await s.press(*"/chat-tools", "enter")
        await s.until(lambda: isinstance(s.app.page, Tools) and s.app.page.rows(), "the tools")
        page = s.app.page
        assert page.chat == NEXT
        await s.shows("Which tools the new chat has")
        await on(s, "images")
        assert not page.chosen_row().item[1]["switch"]
        await s.press("space")
        await s.until(lambda: page.chosen_row().item[1]["switch"], "the images")
        await s.press("enter")
        await s.until(lambda: isinstance(s.app.page, Server) and s.app.page.rows(), "its tools")
        await on(s, "view_images")
        await s.press("right")
        await s.until(lambda: s.app.new.get("tool_policy"), "the choice")
        how = s.app.new["tool_policy"]["images"]["view_images"]
        assert client.call("GET", "/api/chats") == []  # Nothing is made until something is said.
        await s.press("escape", "escape")
        await s.say("hello")
        await s.done()
        chat = client.state(s.app.chat_id)["chat"]
        assert "images" in chat["servers"] and chat["overrides"]["tool_policy"] == {"images": {"view_images": how}}
        s.app.open_new()  # The next one starts as always.
        assert s.app.new == {}

    play(client, story)


def test_all_settings_before_the_first_message(client):
    async def story(s: Screen):
        await s.write("what I had typed")
        s.app.open_settings()
        await s.until(lambda: isinstance(s.app.page, Settings) and s.app.page.rows(), "the settings")
        row = next(r for r in s.app.page.rows() if r.item[1].get("id") == "set-up")
        await s.until(lambda: row.region.width, "its place")
        await s.pilot.click(row, offset=(4, 0))
        await s.until(lambda: isinstance(s.app.page, Settings) and s.app.page.chat, "the settings of the chat")
        id = s.app.chat_id
        assert [c["id"] for c in client.call("GET", "/api/chats")] == [id]
        await on(s, "Sampling")
        await s.press("escape")
        assert s.app.main.query_one(Box).text == "what I had typed"
        await s.press("enter")
        await s.done()
        assert s.app.chat_id == id and len(client.call("GET", "/api/chats")) == 1
        await s.shows("You said: what I had typed")
        s.app.open_new()
        await s.pilot.pause(0.5)
        assert s.app.main.query_one(Box).text == ""  # It went along, also on the server.
        drafts = client.call("GET", f"/api/workspaces/{s.app.workspace_id}/drafts")["drafts"]
        assert not any(d["text"] for d in drafts)

    play(client, story)


def test_a_new_chat_is_set_up_by_its_command(client):
    async def story(s: Screen):
        await s.press(*"/chat-settings", "enter")
        await s.until(lambda: isinstance(s.app.page, Settings) and s.app.page.chat, "the settings of the chat")
        await s.press("escape")
        assert s.app.chat_id and s.app.main.query_one(Box).text == ""

    play(client, story)
