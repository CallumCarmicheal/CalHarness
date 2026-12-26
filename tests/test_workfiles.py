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
    client.mount = make(client, "workspaces/default/mounts", {"path": str(root), "access": "write"})
    client.chat = client.new_chat()
    return root


def result(client, name, /, **args):
    client.send(client.chat, call(f"files__{name}", **args))
    return path_of(client.state(client.chat))[-1]["parts"][0]["result"]


def mounts(root, access="run"):
    return [{"id": "m", "name": "Project", "path": os.path.realpath(root), "access": access}]


def test_only_what_the_folders_allow(client, project, requests):
    def offered():
        client.send(client.chat, "x")
        return [t["function"]["name"].removeprefix("files__") for t in requests[-1].get("tools", [])]
    client.call("PATCH", f"/api/mounts/{client.mount}", {"access": "read"})
    assert offered() == ["list", "read", "search"] and "- Project (read only)" in requests[-1]["messages"][0]["content"]
    client.call("PATCH", f"/api/mounts/{client.mount}", {"access": "run"})
    assert offered() == ["edit", "list", "read", "run", "search", "write"]
    client.call("DELETE", f"/api/mounts/{client.mount}")
    assert offered() == []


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
    for path in ("Project/../outside.txt", "../outside.txt", str(tmp_path / "outside.txt"), "Project/way/outside.txt", str(project / "way" / "outside.txt"), "//server/x", "\\\\server\\x", "a\0b", "/etc/passwd/../x"):
        with pytest.raises(ToolError):
            files.read_file(here, {"path": path}, 9000)
        with pytest.raises(ToolError):
            files.write_file(here, "write", {"path": path, "text": "x"}, None)
    assert (tmp_path / "outside.txt").read_text() == "not yours"
    assert "not yours" not in files.search_files(here, {"text": "yours"}, 9000) and "outside" not in files.list_files(here, {"levels": 5})
    if WINDOWS:
        for path in ("notes.txt:hidden", "nul", "CON.txt", "notes.txt.", "src /x"):
            with pytest.raises(ToolError):
                files.write_file(here, "write", {"path": path, "text": "x"}, None)


def test_a_change_is_shown_first(client, project):
    client.send(client.chat, call("files__edit", path="Project/src/main.py", find="'hi'", replace="'ho'"), wait=False)
    part = waiting(client, client.chat)
    assert part["ask"]["kind"] == "change" and "-    return 'hi'\n+    return 'ho'" in part["ask"]["diff"] and b"'hi'" in (project / "src/main.py").read_bytes()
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
    for args, why in (({"find": "nope", "replace": ""}, "not in"), ({"find": "e", "replace": ""}, "times"), ({"find": "", "replace": "x"}, "empty")):
        assert why in result(client, "edit", path="Project/src/main.py", **args)


def test_a_file_that_changed_meanwhile(client, project):
    client.send(client.chat, call("files__write", path="notes.txt", text="mine"), wait=False)
    part = waiting(client, client.chat)
    (project / "notes.txt").write_text("someone else")
    answer(client, client.chat, part, "once")
    client.wait(client.chat)
    assert "changed by something else" in path_of(client.state(client.chat))[-1]["parts"][0]["result"] and (project / "notes.txt").read_text() == "someone else"


def test_a_secret_is_asked_about(client, project):
    client.send(client.chat, call("files__read", path="Project/.env"), wait=False)
    part = waiting(client, client.chat)
    assert "passwords" in part["ask"]["text"]
    answer(client, client.chat, part, "deny")
    client.wait(client.chat)
    assert "treasure" not in str(path_of(client.state(client.chat))[-1]["parts"][0].get("result"))


def test_encodings_stay(project):
    here = mounts(project)
    for data, after in ((b"\xef\xbb\xbfa\r\nb", b"\xef\xbb\xbfa\r\nc"), ("ä\nb".encode("utf-16"), "ä\nc".encode("utf-16")), (b"\xe4\nb", b"\xe4\nc")):
        (project / "x.txt").write_bytes(data)
        files.write_file(here, "edit", {"path": "x.txt", "find": "b", "replace": "c"}, None)
        assert (project / "x.txt").read_bytes() == after
    assert not list(project.glob("*.tmp"))


def test_a_command(client, project):
    client.call("PATCH", f"/api/mounts/{client.mount}", {"access": "run"})
    client.call("PUT", "/api/permissions", {"server": "files", "tool": "run", "policy": "allow"})
    client.send(client.chat, call("files__run", command="echo hello; exit 3", path="Project/src"), wait=False)
    part = waiting(client, client.chat)  # Asked even so.
    assert part["ask"]["kind"] == "command" and part["ask"]["code"] == "echo hello; exit 3" and part["ask"]["always"] is False
    answer(client, client.chat, part, "once")
    client.wait(client.chat)
    part = path_of(client.state(client.chat))[-1]["parts"][0]
    assert "Exit code 3" in part["result"] and "hello" in part["result"] and part["status"] == "error"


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
    out = asyncio.run(files.run_command(place, "1..60000 | % { 'x' * 20 }" if WINDOWS else "yes xxxxxxxxxxxxxxxxxxxx | head -60000", 60))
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
    client.send(client.chat, call("files__edit", path="notes.txt", find="a ", replace="the ") + " ;; " + call("files__edit", path="notes.txt", find="treasure", replace="map").removeprefix("call "), wait=False)
    waiting(client, client.chat)
    for part in [p for p in path_of(client.state(client.chat))[-1]["parts"] if p["type"] == "tool"]:
        answer(client, client.chat, part, "once")
    client.wait(client.chat)
    assert (project / "notes.txt").read_bytes() == b"the map\n"
