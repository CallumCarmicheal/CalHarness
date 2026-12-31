"""Commands that go on while the chat does. All of them only print or wait."""

from __future__ import annotations

import time

from server import background_commands
from tui.windows import Palette, Reader

from .conftest import path_of, text_of
from .test_asking import call
from .test_background_agents import last_question, until
from .test_browser import SHOTS, browser, expect, page
from .test_chat_tools import said
from .test_tui import home, play
from .test_tui_work import pick
from .test_workfiles import WINDOWS, allow, ask_of, end, project

LONG = "echo ä; Start-Sleep 60" if WINDOWS else "echo ä; sleep 60"
FEW = "echo first; Start-Sleep 4; echo last" if WINDOWS else "echo first; sleep 4; echo last"


def run(client, command, chat=None, **args):
    chat = chat or client.chat
    client.send(chat, call("files__run", command=command, background=True, **args))
    return path_of(client.state(chat))[-1]["parts"][0]


def look(client, **args):
    client.send(client.chat, call("files__commands", **args))
    return path_of(client.state(client.chat))[-1]["parts"][0]["result"]


def of(client, part, chat=None):
    return client.call("GET", f"/api/chats/{chat or client.chat}/commands/{part['data']['command']['id']}")


def results(message):
    return [p for p in message["parts"] if p["type"] == "context" and p.get("command")]


def test_it_goes_on_and_starts_a_turn_when_it_ends(client, project, requests):
    allow(client, "rwx")
    part = run(client, FEW)
    assert part["status"] == "done" and "runs on in the background" in part["result"] and "first" in part["result"]
    state = client.state(client.chat)
    assert not state["running"] and [c["title"] for c in state["commands"]] == [FEW]
    assert of(client, part)["state"] == "running" and "last" not in of(client, part)["output"]
    until(lambda: len(path_of(client.state(client.chat))) == 4 and not client.state(client.chat)["running"])
    [given] = results(last_question(client, client.chat))
    assert given["command"]["worked"] and "last" in given["text"] and "Exit code 0" in given["text"]
    assert "This turn began by itself" in said(requests[-1])
    assert client.state(client.chat)["commands"] == [] and of(client, part)["output"].endswith("last")
    time.sleep(2.5)  # It is given once.
    assert len(path_of(client.state(client.chat))) == 4


def test_what_ends_at_once_is_told_at_once(client, project):
    allow(client, "rwx")
    part = run(client, "echo hello; exit 3")
    assert part["status"] == "error" and "Exit code 3" in part["result"] and "hello" in part["result"]
    time.sleep(2.5)
    assert len(path_of(client.state(client.chat))) == 2


def test_the_model_looks_at_it_and_stops_it(client, project):
    allow(client, "rwx")
    assert "had no commands" in look(client)
    id = run(client, LONG)["data"]["command"]["id"]
    assert id[:8] in look(client) and "running" in look(client)
    assert "ä" in look(client, id=id[:8])
    started = time.monotonic()
    assert "running" in look(client, id=id[:8], wait=1) and time.monotonic() - started < 10
    assert "was stopped" in look(client, id=id[:8], stop=True)
    assert "no command with the id" in look(client, id="ffffffff") and client.state(client.chat)["commands"] == []
    before = len(path_of(client.state(client.chat)))
    client.send(client.chat, "hello")
    assert results(last_question(client, client.chat)) == []  # The model knows already.
    assert len(path_of(client.state(client.chat))) == before + 2


def test_the_user_stops_it(client, project):
    allow(client, "rwx")
    part = run(client, LONG)
    [task] = [t for t in client.call("GET", "/api/tasks")["items"] if t["kind"] == "command"]
    assert task["what"] == LONG and task["can"] == ["stop"] and task["chat"]["id"] == client.chat
    client.call("POST", "/api/tasks", {"id": task["id"], "do": "stop"})
    assert of(client, part)["state"] == "stopped" and "ä" in of(client, part)["output"]
    time.sleep(2.5)  # The user knows it, so no turn begins. The model hears of it with the next message.
    assert len(path_of(client.state(client.chat))) == 2
    client.send(client.chat, "hello there")
    question = last_question(client, client.chat)
    assert text_of(question).endswith("hello there") and "was stopped" in results(question)[0]["title"]


def test_stopping_the_reply_leaves_it_alone_and_deleting_the_chat_does_not(client, project):
    allow(client, "rwx")
    part = run(client, LONG)
    client.call("POST", f"/api/chats/{client.chat}/stop")
    assert of(client, part)["state"] == "running"
    other = client.new_chat()
    client.call("GET", f"/api/chats/{other}/commands/{part['data']['command']['id']}", expect=404)
    client.call("DELETE", f"/api/chats/{client.chat}")
    until(lambda: not [t for t in client.call("GET", "/api/tasks")["items"] if t["kind"] == "command"])


def test_its_time_is_up(client, project):
    allow(client, "rwx")
    part = run(client, LONG, seconds=4)
    until(lambda: of(client, part)["state"] == "late")
    until(lambda: len(path_of(client.state(client.chat))) == 4)
    assert "stopped at its limit" in results(last_question(client, client.chat))[0]["title"]


def test_the_question_says_that_it_runs_on(client, project):
    allow(client, "rw")
    part = ask_of(client, "run", command="echo hello", background=True)
    assert "runs on in the background" in part["ask"]["text"] and part["ask"]["code"] == "echo hello"
    assert "hello" in end(client, part)["result"]


def test_a_temporary_chat_is_kept_while_it_runs(client, project):
    chat = client.call("POST", "/api/chats", {"temporary": True, "mount_id": client.mount})["id"]
    allow(client, "rwx", chat)
    part = run(client, FEW, chat)
    client.call("POST", f"/api/chats/{chat}/keep")
    until(lambda: of(client, part, chat)["state"] == "ended")
    assert of(client, part, chat)["output"].endswith("last")
    until(lambda: len(path_of(client.state(chat))) == 4)


def test_what_a_command_may_start_by_itself():
    row = {"state": "ended", "hops": background_commands.TURNS}
    assert background_commands.starts_a_turn(row)
    assert not background_commands.starts_a_turn({**row, "hops": row["hops"] + 1})
    assert not background_commands.starts_a_turn({**row, "state": "stopped"})
    assert background_commands.tail("abcdef", 2) == "[4 characters before this are left out]\nef"


def test_an_agent_takes_its_commands_with_it(client, project):
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    client.call("PUT", "/api/permissions", {"server": "chats", "tool": "run_agent", "policy": "allow"})
    allow(client, "rwx")
    task = call("files__run", command=LONG, background=True)
    client.send(client.chat, call("chats__run_agent", task=task))
    agent = path_of(client.state(client.chat))[-1]["parts"][0]["data"]["chat"]["id"]
    part = path_of(client.state(agent))[-1]["parts"][0]
    assert "stopped when you end your reply" in part["result"]
    until(lambda: of(client, part, agent)["state"] == "stopped")
    assert client.state(agent)["commands"] == []


def test_on_the_page(page, client, project):
    client.call("PATCH", "/api/settings", {"default_model": "fake-good", "suggestions": False})
    allow(client, "rwx")
    part = run(client, LONG)
    page.goto(page.url.partition("#")[0] + f"#/chat/{client.chat}")
    bar = page.get_by_role("region", name="Commands in the background")
    expect(bar).to_contain_text("runs in the background")
    for name, width in (("wide", 1600), ("phone", 390)):
        for scheme in ("light", "dark"):
            page.set_viewport_size({"width": width, "height": 900 if width > 1000 else 800})
            page.emulate_media(color_scheme=scheme)
            page.wait_for_timeout(250)
            page.screenshot(path=SHOTS / f"commands-bar-{name}-{scheme}.png")
            bar.locator(".from-chat").click()
            window = page.get_by_role("dialog", name="Command in the background")
            expect(window.get_by_label("Output")).to_have_text("ä")
            expect(window.get_by_role("status")).to_contain_text("Running for")
            page.screenshot(path=SHOTS / f"commands-window-{name}-{scheme}.png")
            page.keyboard.press("Escape")
            expect(window).to_have_count(0)
    page.set_viewport_size({"width": 1600, "height": 900})
    # Stopped in the window, which stays and says so.
    page.locator(".started-commands .from-chat").click()
    window.get_by_role("button", name="Stop it").click()
    expect(window.get_by_role("status")).to_contain_text("Stopped, after")
    page.keyboard.press("Escape")
    expect(bar).to_have_count(0)
    assert of(client, part)["state"] == "stopped"
    # How one ended stands where the chat was told.
    run(client, FEW)
    bar.get_by_role("button", name="Stop echo").is_visible()
    result = page.locator(".message.user .from-chat, .message .from-chat").filter(has_text="has ended")
    expect(result).to_be_visible(timeout=15_000)
    page.screenshot(path=SHOTS / "commands-result.png")
    result.click()
    expect(window.get_by_label("Output")).to_contain_text("last")


def test_in_the_terminal(client, project):
    allow(client, "rwx")
    part = run(client, LONG)

    async def go(s):
        s.app.go_to_chat(client.chat)
        await s.until(lambda: s.app.chat.commands, "the chat")
        await s.shows("runs in the background")
        s.app.run_command("commands")
        await s.until(lambda: isinstance(s.app.screen, Palette) and s.app.screen.rows, "the list")
        await s.press("enter")
        await s.until(lambda: isinstance(s.app.screen, Reader) and "ä" in str(s.app.screen.said), "the output")
        await s.press("escape")
        await s.until(lambda: not isinstance(s.app.screen, Reader), "the chat again")
        s.app.run_command("commands")
        await pick(s, "Stop")
        await s.until(lambda: not s.app.chat.commands, "it to stop")

    play(client, go)
    assert of(client, part)["state"] == "stopped"
