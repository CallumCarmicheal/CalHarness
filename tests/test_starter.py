"""The program around the server: starting again, and what happens when the new code cannot start."""

import json
import os
import subprocess
import sys

import httpx2
import pytest

from server import starter

from .conftest import Client, free_port
from .test_compaction import wait_for

SERVER = """
import json, pathlib, sys
plan, log = map(pathlib.Path, sys.argv[1:3])
log.open("a").write(json.dumps(sys.argv[3:]) + "\\n")
steps = json.loads(plan.read_text())
step = steps.pop(0)
plan.write_text(json.dumps(steps))
if step == "wait":
    sys.stdin.read()  # Until the starter closes it.
    step = 0
sys.exit(step)
"""


@pytest.fixture
def start(tmp_path, monkeypatch):
    monkeypatch.setattr(starter.signal, "signal", lambda *_: None)
    (tmp_path / "server.py").write_text(SERVER)
    plan, log = tmp_path / "plan", tmp_path / "log"

    def go(steps, key=None):
        plan.write_text(json.dumps(steps))
        code = starter.run([sys.executable, str(tmp_path / "server.py"), str(plan), str(log)], ["--open"], key)
        return code, [json.loads(line) for line in log.read_text().splitlines()]

    return go


def test_the_server_asks_for_another_start(start):
    assert start([starter.AGAIN, starter.AGAIN, 0]) == (0, [["--open"], [], []])  # The browser opens only once.


def test_a_first_start_that_fails_ends(start):
    assert start([3], lambda: "") == (3, [["--open"]])


def test_ctrl_r_starts_again(start, tmp_path):
    held = [starter.CTRL_R] * 3

    def key():
        return held.pop() if held and (tmp_path / "log").exists() else ""

    assert start(["wait", 0], key) == (0, [["--open"], []])


def test_keys_that_open_something(start, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(starter, "opened", opened.append)
    pressed = ["x", "B", "t"]

    def key():
        if not (tmp_path / "log").exists():
            return ""
        return pressed.pop() if pressed else starter.CTRL_R if len(opened) == 2 and not opened.append("over") else ""

    assert start(["wait", 0], key) == (0, [["--open"], []])
    assert opened[:2] == ["t", "B"]


def test_code_that_cannot_start_waits_for_another_try(start, capsys):
    pressed = []

    def key():  # Nothing until the message is there. The first key is another one and does nothing.
        if "could not start again" in capsys.readouterr().out or len(pressed) == 1:
            pressed.append("x" if not pressed else starter.CTRL_R)
            return pressed[-1]
        return ""

    assert start([starter.AGAIN, 1, 0], key) == (0, [["--open"], [], []])
    assert pressed == ["x", starter.CTRL_R]


def claimed(program, client):
    """Makes the first account, with the code that only the window shows."""
    code = next(line.decode().split(": ")[1].strip() for line in program.stdout if line.startswith(b"If the page asks"))
    client.enter(code)
    # This program has the settings of a new one, and would ask the model server of whoever runs the tests.
    client.call("PATCH", "/api/settings", {"lmstudio_url": "http://127.0.0.1:9/v1"})
    return client


def test_a_real_restart(tmp_path):
    """`python -m server` as start-web.bat runs it: the page asks, the same address answers with a new start, and closing the starter's server works."""
    port = free_port()
    env = {**os.environ, "CALHARNESS_PORT": str(port), "CALHARNESS_DATA": str(tmp_path / "data")}
    program = subprocess.Popen(
        [sys.executable, "-m", "server"],
        cwd=starter.ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    client = Client(port)

    claimed(program, client)

    def about():
        try:
            return client.call("GET", "/api/about")
        except httpx2.HTTPError:
            return None

    try:
        first = wait_for(about, "the server")
        assert first["can_restart"]
        client.call("POST", "/api/chats", {"temporary": True}, expect=None)
        client.call("POST", "/api/restart", {"force": True}, expect=202)
        second = wait_for(lambda: (now := about()) and now["started"] != first["started"] and now, "the new start")
        assert second["can_restart"] and program.poll() is None
    finally:
        program.kill()  # The server notices that its starter is gone.
    wait_for(lambda: about() is None, "the end")


def test_only_where_a_starter_runs(client):
    assert client.call("GET", "/api/about")["can_restart"] is False
    client.call("POST", "/api/restart", {}, expect=400)
