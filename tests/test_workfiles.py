"""The tools for files and commands in the mounted folders of a workspace."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from server import files
from server.tools import ToolError

from .conftest import path_of
from .test_asking import answer, asked, call, waiting
from .test_workspaces import make

WINDOWS = sys.platform == "win32"


@pytest.fixture
def project(client, tmp_path):
    root = tmp_path / "Project"
    (root / "src").mkdir(parents=True)
    (root / "src" / "main.py").write_bytes(b"def hello():\r\n    return 'hi'\r\n")
    (root / "notes.txt").write_bytes(b"a treasure\n")
    (root / ".env").write_bytes(b"KEY=treasure\n")
    (tmp_path / "outside.txt").write_text("not yours")
    client.call("PATCH", "/api/servers/files", {"enabled": True})
    client.call("PATCH", "/api/settings", {"ui_mode": "off"})
    client.mount = make(client, "workspaces/default/mounts", {"path": str(root), "access": "rw"})
    client.chat = client.new_chat(mount_id=client.mount)
    return root


def result(client, name, /, **args):
    client.send(client.chat, call(f"files__{name}", **args))
    return path_of(client.state(client.chat))[-1]["parts"][0]["result"]


def mounts(root, access="rwx"):
    return [{"id": "m", "name": "Project", "path": os.path.realpath(root), "access": access}]


def allow(client, letters, chat=None):
    client.call("PATCH", f"/api/chats/{chat or client.chat}", {"access": {client.mount: letters}})


def ask_first(client, *tools):
    """As someone who wants to be asked although the mount is open."""
    for tool in tools:
        client.call("PUT", "/api/permissions", {"server": "files", "tool": tool, "policy": "ask"})


def ask_of(client, name, /, chat=None, **args):
    client.send(chat or client.chat, call(f"files__{name}", **args), wait=False)
    return waiting(client, chat or client.chat)


def end(client, part, decision="once", chat=None, **answers):
    answer(client, chat or client.chat, part, decision, **({"answers": answers} if answers else {}))
    client.wait(chat or client.chat)
    return path_of(client.state(chat or client.chat))[-1]["parts"][0]


def access(client, chat=None):
    return client.state(chat or client.chat)["chat"]["access"]


def test_the_tools_stay_the_same(client, project, requests):
    """A yes in the middle of a chat must not change its start, or the model reads all of it again."""
    client.call("PATCH", "/api/servers/files", {"loading": "always"})

    def start():
        client.send(client.chat, "x")
        return requests[-1].get("tools", []), requests[-1]["messages"][0]

    tools, system = start()
    assert [t["function"]["name"] for t in tools] == [
        f"files__{n}" for n in ("commands", "edit", "list", "patch", "read", "run", "search", "write")
    ] and "- Project (this chat belongs to it): " in system["content"]
    for letters in ("", "x", "rwx"):
        allow(client, letters)
        assert start() == (tools, system)
    client.call("DELETE", f"/api/mounts/{client.mount}")
    assert start()[0] == [] and "Project" not in str(requests[-1]["messages"][0])


def test_a_mount_gives_its_chats_their_flags(client, project):
    client.call("PATCH", f"/api/mounts/{client.mount}", {"access": "r"})
    assert access(client) == {client.mount: "rw"}  # It goes on with what it had.
    other = client.new_chat(mount_id=client.mount)
    assert access(client, other) == {client.mount: "r"}
    client.call("PATCH", f"/api/mounts/{client.mount}", {"access": "rwx"})
    assert access(client, other) == {client.mount: "r"}
    # Elsewhere a chat starts with nothing, and what was chosen before the first message counts.
    assert access(client, client.new_chat()) == {}
    assert client.call("POST", "/api/chats", {"access": {client.mount: "r"}}, expect=201)["access"] == {
        client.mount: "r"
    }
    assert client.call("POST", "/api/chats", {"mount_id": client.mount, "access": {client.mount: ""}}, expect=201)[
        "access"
    ] == {client.mount: ""}
    for wrong, status in (
        ({"nope": "r"}, 404),
        ({client.mount: "all"}, 400),
        ({client.mount: None}, 400),
        ("r", 400),
        ({"//server/x": "r"}, 400),
        ({str(project / "nope"): "r"}, 400),
    ):
        client.call("PATCH", f"/api/chats/{other}", {"access": wrong}, expect=status)
        client.call("POST", "/api/chats", {"access": wrong}, expect=status)


def test_moving_changes_what_a_chat_may(client, project):
    work = make(client, "workspaces", {"name": "Work"})
    there = make(client, f"workspaces/{work}/mounts", {"path": str(project / "src"), "access": "rx"})
    client.call("PATCH", f"/api/chats/{client.chat}", {"mount_id": there})
    assert access(client) == {there: "rx"}
    client.call("PATCH", f"/api/chats/{client.chat}", {"access": {client.mount: "rwx"}}, expect=404)
    # Taken out of the mount it has nothing. Within a mount nothing changes.
    client.call("PATCH", f"/api/chats/{client.chat}", {"mount_id": client.mount})
    allow(client, "x")
    folder = make(client, "workspaces/default/folders", {"name": "Sub", "mount_id": client.mount})
    client.call("PATCH", f"/api/chats/{client.chat}", {"folder_id": folder})
    assert access(client) == {client.mount: "x"}
    client.call("PATCH", f"/api/folders/{folder}", {"parent_id": None, "mount_id": None})
    assert access(client) == {}
    client.call("PATCH", f"/api/folders/{folder}", {"parent_id": None, "mount_id": client.mount})
    assert access(client) == {client.mount: "rw"}
    client.call("PATCH", f"/api/chats/{client.chat}", {"workspace_id": "default", "mount_id": None, "folder_id": None})
    assert access(client) == {} and client.state(client.chat)["chat"]["mount_id"] is None


def test_a_chat_outside_asks(client, project):
    client.chat = client.new_chat()
    part = ask_of(client, "read", path="Project/notes.txt")
    assert (
        part["ask"]["text"] == "This chat may not read in Project yet."
        and [o["value"] for o in part["ask"]["controls"][0]["options"]] == ["once", "chat"]
        and not part["ask"]["always"]
    )
    assert "treasure" in end(client, part)["result"] and access(client) == {}  # Only this time.
    assert end(client, ask_of(client, "read", path="Project/notes.txt"), "deny")["status"] == "denied"
    end(client, ask_of(client, "read", path="Project/notes.txt"), access="chat")
    assert access(client) == {client.mount: "r"} and "treasure" in result(client, "read", path="Project/notes.txt")
    # Each flag is asked for by itself, together with what would change.
    part = ask_of(client, "write", path="Project/new.txt", text="made")
    assert (
        part["ask"]["text"] == "This chat may not write in Project yet. Create Project/new.txt?"
        and part["ask"]["kind"] == "change"
    )
    end(client, part, access="chat")
    assert (project / "new.txt").read_text() == "made" and access(client) == {client.mount: "rw"}
    # A tool that may always run asks for a folder all the same, and a judge is not asked.
    client.call("PUT", "/api/permissions", {"server": "files", "tool": "run", "policy": "allow"})
    client.call("PATCH", f"/api/chats/{client.chat}", {"overrides": {"approval": "auto"}})
    part = ask_of(client, "run", command="echo hi", path="Project")
    assert part["auto"]["by"] == "rules" and part["ask"]["code"] == "echo hi"
    assert "hi" in end(client, part)["result"] and access(client) == {client.mount: "rw"}
    # A secret in a folder that is not open: one question that says both.
    client.chat = client.new_chat()
    part = ask_of(client, "read", path="Project/.env")
    assert "may not read" in part["ask"]["text"] and "passwords" in part["ask"]["text"]
    end(client, part, access="chat")
    assert "passwords" in ask_of(client, "read", path="Project/.env")["ask"]["text"]
    client.call("POST", f"/api/chats/{client.chat}/stop")
    client.wait(client.chat)


def test_a_folder_that_is_no_mount(client, project):
    other = project.parent / "Other"
    (other / "deep").mkdir(parents=True)
    (other / "a.txt").write_text("elsewhere")
    here = os.path.realpath(other)
    part = ask_of(client, "read", path=str(other / "a.txt"))
    assert part["ask"]["keep"]["opens"] == here and "elsewhere" in end(client, part, access="chat")["result"]
    assert access(client) == {client.mount: "rw", here: "r"}
    # Now it is one of the folders that can be named, but only in this chat.
    assert "elsewhere" in result(client, "read", path="Other/a.txt") and "Other/a.txt" in result(
        client, "search", text="elsewhere"
    )
    listed = result(client, "list")
    assert "Project/" in listed and "Other/" in listed
    part = ask_of(client, "write", path="Other/deep/new/b.txt", text="x")
    assert part["ask"]["keep"] | {"seen": ""} == {"opens": here, "flags": "w", "seen": ""}
    end(client, part)
    assert (other / "deep/new/b.txt").read_text() == "x"
    # The user takes it back.
    client.call("PATCH", f"/api/chats/{client.chat}", {"access": {here: ""}})
    assert access(client) == {client.mount: "rw"}
    end(client, ask_of(client, "read", path=str(other / "a.txt")), "deny")
    # Nobody is asked for what is not there, or on another computer.
    for path in (str(other / "none.txt"), str(project.parent / "nowhere" / "x.txt"), "//server/share/x.txt"):
        client.send(client.chat, call("files__read", path=path))
        part = path_of(client.state(client.chat))[-1]["parts"][0]
        assert part["status"] == "error" and "ask" not in part, path


def test_an_agent_cannot_open_more(client, project):
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    client.call("PUT", "/api/permissions", {"server": "chats", "tool": "run_agent", "policy": "allow"})
    allow(client, "")
    client.send(client.chat, call("chats__run_agent", task=call("files__read", path="Project/notes.txt")), wait=False)
    from .test_compaction import wait_for

    child = wait_for(
        lambda: next((c["id"] for c in client.call("GET", "/api/chats") if c["parent_id"] == client.chat), None),
        "the agent",
    )
    part = waiting(client, child)
    assert part["ask"]["controls"] == []
    answer(client, child, part, "once")
    client.wait(client.chat)
    assert access(client, child) == {client.mount: ""}


def test_looking(client, project):
    assert result(client, "list") == "Project/\nsrc/\n.env  13 bytes\nnotes.txt  11 bytes"
    assert "src/main.py" in result(client, "list", name="*.py")
    text = result(client, "read", path="Project/src/main.py", from_line=2)
    assert "lines 2 to 3 of 3" in text and "2\t    return 'hi'" in text and "\r" not in text
    found = result(client, "search", text="TREASURE")
    assert "Project/notes.txt\n1: a treasure" in found and ".env" not in found


def test_nothing_outside(tmp_path, project):
    here = mounts(project)
    links = [project / "way"]
    if WINDOWS:
        subprocess.run(["cmd", "/c", "mklink", "/J", str(links[0]), str(tmp_path)], check=True, capture_output=True)
    else:
        links[0].symlink_to(tmp_path)
    for path in (
        "Project/../outside.txt",
        "../outside.txt",
        str(tmp_path / "outside.txt"),
        "Project/way/outside.txt",
        str(project / "way" / "outside.txt"),
        "//server/x",
        "\\\\server\\x",
        "a\0b",
        "/etc/passwd/../x",
    ):
        with pytest.raises(ToolError):
            files.read_file(here, {"path": path}, 9000)
        with pytest.raises(ToolError):
            files.write_file(here, "write", {"path": path, "text": "x"}, None)
    assert (tmp_path / "outside.txt").read_text() == "not yours"
    assert "not yours" not in files.search_files(
        here, {"text": "yours"}, 9000
    ).text and "outside" not in files.list_files(here, {"levels": 5})
    if WINDOWS:
        for path in ("notes.txt:hidden", "nul", "CON.txt", "notes.txt.", "src /x"):
            with pytest.raises(ToolError):
                files.write_file(here, "write", {"path": path, "text": "x"}, None)


def test_a_change_is_shown_first(client, project):
    ask_first(client, "edit")
    result(client, "read", path="Project/src/main.py")
    result(client, "search", text="nothing like it")
    end(client, ask_of(client, "read", path="Project/.env"))
    client.send(client.chat, call("files__edit", path="Project/src/main.py", find="'hi'", replace="'ho'"), wait=False)
    part = waiting(client, client.chat)
    assert (
        part["ask"]["kind"] == "change"
        and "-    return 'hi'\n+    return 'ho'" in part["ask"]["diff"]
        and b"'hi'" in (project / "src/main.py").read_bytes()
    )
    answer(client, client.chat, part, "always")
    client.wait(client.chat)
    assert (project / "src/main.py").read_bytes() == b"def hello():\r\n    return 'ho'\r\n"
    # Allowed from now on, but not for what other programs run or trust.
    assert "Changed" in result(client, "edit", path="Project/src/main.py", find="'ho'", replace="'hey'")
    client.send(client.chat, call("files__edit", path="Project/.env", find="KEY", replace="K"), wait=False)
    part = waiting(client, client.chat)
    assert part["ask"]["always"] is False
    answer(client, client.chat, part, "deny")
    client.wait(client.chat)
    assert (project / ".env").read_text() == "KEY=treasure\n"
    for args, why in (
        ({"find": "nope", "replace": ""}, "not in"),
        ({"find": "e", "replace": ""}, "times"),
        ({"find": "", "replace": "x"}, "empty"),
    ):
        assert why in result(client, "edit", path="Project/src/main.py", **args)


def test_a_file_that_changed_meanwhile(client, project):
    ask_first(client, "write")
    result(client, "read", path="notes.txt")
    client.send(client.chat, call("files__write", path="notes.txt", text="mine"), wait=False)
    part = waiting(client, client.chat)
    (project / "notes.txt").write_text("someone else")
    answer(client, client.chat, part, "once")
    client.wait(client.chat)
    assert (
        "something else changed it" in path_of(client.state(client.chat))[-1]["parts"][0]["result"]
        and (project / "notes.txt").read_text() == "someone else"
    )


def test_a_secret_is_asked_about(client, project):
    client.send(client.chat, call("files__read", path="Project/.env"), wait=False)
    part = waiting(client, client.chat)
    assert "passwords" in part["ask"]["text"]
    answer(client, client.chat, part, "deny")
    client.wait(client.chat)
    assert "treasure" not in str(path_of(client.state(client.chat))[-1]["parts"][0].get("result"))


def test_encodings_stay(project):
    here = mounts(project)
    for data, after in (
        (b"\xef\xbb\xbfa\r\nb", b"\xef\xbb\xbfa\r\nc"),
        ("ä\nb".encode("utf-16"), "ä\nc".encode("utf-16")),
        (b"\xe4\nb", b"\xe4\nc"),
    ):
        (project / "x.txt").write_bytes(data)
        files.write_file(
            here,
            "edit",
            {"path": "x.txt", "find": "b", "replace": "c"},
            None,
            [files.read_file(here, {"path": "x.txt"}, 9000).data],
        )
        assert (project / "x.txt").read_bytes() == after
    assert not list(project.glob("*.tmp"))


def test_a_command(client, project):
    allow(client, "rwx")
    ask_first(client, "run")
    client.send(client.chat, call("files__run", command="echo hello; exit 3", path="Project/src"), wait=False)
    part = waiting(client, client.chat)
    assert (
        part["ask"]["kind"] == "command"
        and part["ask"]["code"] == "echo hello; exit 3"
        and part["ask"]["always"] is True
    )
    answer(client, client.chat, part, "once")
    client.wait(client.chat)
    part = path_of(client.state(client.chat))[-1]["parts"][0]
    assert "Exit code 3" in part["result"] and "hello" in part["result"] and part["status"] == "error"


def test_the_flags_of_a_mount_are_a_yes(client, project):
    """Reading, writing and commands go by the flags alone, except what cannot be taken back or gives something away."""
    allow(client, "rwx")
    assert "Created" in result(client, "write", path="new.txt", text="one")
    assert "Changed" in result(client, "edit", path="new.txt", find="one", replace="two")
    assert "Changed" in result(
        client, "patch", patch="*** Begin Patch\n*** Update File: Project/new.txt\n-two\n+three\n*** End Patch"
    )
    assert "hello" in result(client, "run", command="echo hello")
    for name, args, said in (
        ("run", {"command": "Remove-Item new.txt"}, "deletes something"),
        ("run", {"command": "git push"}, "publishes"),
        ("write", {"path": "Project/.git/config", "text": "x"}, "run or trust"),
        (
            "patch",
            {"patch": "*** Begin Patch\n*** Delete File: Project/new.txt\n*** End Patch"},
            "Delete Project/new.txt?",
        ),
    ):
        part = ask_of(client, name, **args)
        assert said in part["ask"]["text"] and part["ask"]["always"] is False, name
        end(client, part, "deny")
    assert (project / "new.txt").read_text() == "three"
    # Without the flag it is asked for, as before.
    allow(client, "r")
    assert "may not write" in ask_of(client, "write", path="other.txt", text="x")["ask"]["text"]
    client.call("POST", f"/api/chats/{client.chat}/stop")
    client.wait(client.chat)
    allow(client, "rw")
    assert "may not execute" in ask_of(client, "run", command="echo hi")["ask"]["text"]
    client.call("POST", f"/api/chats/{client.chat}/stop")
    client.wait(client.chat)


def test_a_command_ends(project):
    place = files.resolve(mounts(project), "Project")
    long = "ping -n 60 127.0.0.1" if WINDOWS else "sleep 60"
    started = time.monotonic()
    out = asyncio.run(files.run_command(place, f"echo ä; {long}", 5))
    assert "Stopped after 5 seconds" in out.text and "ä" in out.text and time.monotonic() - started < 15
    # What it leaves behind does not hold the reply up.
    leave = "Start-Process -NoNewWindow ping '-n 8 127.0.0.1'" if WINDOWS else "sleep 8 &"
    started = time.monotonic()
    out = asyncio.run(files.run_command(place, f"{leave}\necho done", 60))
    assert "Exit code 0" in out.text and "done" in out.text and time.monotonic() - started < 7
    out = asyncio.run(
        files.run_command(
            place, "1..60000 | % { 'x' * 20 }" if WINDOWS else "yes xxxxxxxxxxxxxxxxxxxx | head -60000", 60
        )
    )
    assert "bytes left out" in out.text and len(out.text) < files.KEPT + 500


def test_stopping_the_reply_stops_the_command(project):
    place = files.resolve(mounts(project), "Project")
    text = "Start-Sleep 5; 'x' > late.txt" if WINDOWS else "sleep 5; echo x > late.txt"

    async def stop():
        task = asyncio.create_task(files.run_command(place, text, 60))
        await asyncio.sleep(2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(stop())
    time.sleep(5)
    assert not Path(project / "late.txt").exists()


def test_nobody_is_asked_for_nothing(client, project):
    client.send(client.chat, call("files__edit", path="Project/none.txt", find="a", replace="b"))
    part = path_of(client.state(client.chat))[-1]["parts"][0]
    assert part["status"] == "error" and "no file" in part["result"] and "ask" not in part


def test_two_edits_of_one_file_at_once(client, project):
    ask_first(client, "edit")
    result(client, "read", path="notes.txt")
    client.send(
        client.chat,
        call("files__edit", path="notes.txt", find="a ", replace="the ")
        + " ;; "
        + call("files__edit", path="notes.txt", find="treasure", replace="map").removeprefix("call "),
        wait=False,
    )
    waiting(client, client.chat)
    for part in [p for p in path_of(client.state(client.chat))[-1]["parts"] if p["type"] == "tool"]:
        answer(client, client.chat, part, "once")
    client.wait(client.chat)
    assert (project / "notes.txt").read_bytes() == b"the map\n"
