"""Starting without a window, stopping, and ending by itself. The servers here are programs of their own, with a temporary data folder and a free port."""

import asyncio
import json
import os
import subprocess
import sys
import time

import pytest

from server import running, starter, tray
from server.config import Config

from .conftest import free_port
from .test_compaction import wait_for


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """The data folder of a CalHarness that is not running yet. What a test leaves running is stopped."""
    data = tmp_path / "data"
    (tmp_path / "none.env").write_text("")
    monkeypatch.setenv("CALHARNESS_ENV", str(tmp_path / "none.env"))
    monkeypatch.setenv("CALHARNESS_PORT", str(free_port()))
    monkeypatch.setenv("CALHARNESS_DATA", str(data))
    monkeypatch.delenv(running.ENDS, raising=False)
    yield data
    if running.about(data):
        assert command("--stop", "--force").returncode == 0


def command(*flags):
    return subprocess.run(
        [sys.executable, "-m", "server", *flags],
        cwd=starter.ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_start_and_stop(folder, monkeypatch):
    monkeypatch.setattr(tray, "begin", lambda data_dir: None)  # No icon on the screen of whoever runs the tests.
    assert command("--stop").stdout.strip() == "CalHarness is not running."
    begun = command("--background", "--ends")
    assert begun.returncode == 0, begun.stderr
    said = running.about(folder)
    assert said["ends"] and said["url"] in begun.stdout
    assert said["code"] and said["code"] in begun.stdout  # Nobody has an account, and there is no window that shows it.
    assert "until" not in begun.stdout

    # A second terminal uses the same one. "calharness serve" makes it stay.
    assert command("--background", "--ends").returncode == 0
    assert running.about(folder)["pid"] == said["pid"]
    assert running.start(Config(), ends=False, page=False) == 0
    wait_for(lambda: not running.about(folder)["ends"], "that it stays")

    ended = command("--stop")
    assert ended.returncode == 0 and "has stopped" in ended.stdout
    assert not running.about(folder) and not running.answers(said["url"])
    assert not (folder / running.ABOUT).exists()


def test_two_at_the_same_moment_are_one_server(folder):
    both = [
        subprocess.Popen(
            [sys.executable, "-m", "server", "--background", "--ends"],
            cwd=starter.ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]
    said = [p.communicate(timeout=60) for p in both]
    assert [p.returncode for p in both] == [0, 0], said
    pid = running.about(folder)["pid"]
    time.sleep(1.5)
    assert running.about(folder)["pid"] == pid


def test_why_it_did_not_start_is_said(folder, monkeypatch):
    monkeypatch.setenv("CALHARNESS_PORT", "not a number")
    begun = command("--background", "--ends")
    assert begun.returncode == 1 and "CALHARNESS_PORT" in begun.stderr


# --- when it ends, without waiting for it ---


async def app(scope, receive, send):
    pass


@pytest.fixture
def life(tmp_path, monkeypatch):
    monkeypatch.setenv(running.ENDS, "1")
    work = []
    out = running.Life(app, tmp_path, "http://127.0.0.1:1", lambda: list(work), lambda: "")
    out.work = work
    return out


def seconds(life, most=1000):
    """How long it goes on."""
    return next((n for n in range(1, most) if life.second()), None)


def ask(life, agent):
    asyncio.run(life({"type": "http", "headers": [(b"user-agent", agent)]}, None, None))


def test_it_ends_soon_after_the_last_terminal(life):
    assert seconds(life) == running.PAGE_STAYS  # Nobody came.
    ask(life, b"CalHarness-Terminal (Linux)")
    assert seconds(life) == running.TERMINAL_STAYS
    ask(life, b"Mozilla/5.0")
    ask(life, b"CalHarness-Terminal (Linux)")  # The page counts longer, and this one does not cut it short.
    assert seconds(life) == running.PAGE_STAYS


def test_it_does_not_end_while_it_is_needed(life):
    life.work.append("1 reply under way")
    assert seconds(life) is None
    life.work.clear()
    life.open = 1
    assert seconds(life) is None
    life.open = 0
    assert life.second()


def test_one_that_stays_ends_only_when_it_is_told(life, tmp_path):
    (tmp_path / running.WORD).write_text("stay")
    assert seconds(life) is None
    assert json.loads((tmp_path / running.ABOUT).read_text())["ends"] is False
    # Also after a restart, for which the starter has the environment from before.
    life.over(again=True)
    after = running.Life(app, tmp_path, "http://127.0.0.1:1", list, lambda: "")
    assert after.ends is False
    (tmp_path / running.WORD).write_text("stop")
    assert after.second()


def test_the_icon_can_restart_it(life, tmp_path):
    (tmp_path / running.WORD).write_text("restart")
    assert life.second() and life.again


def test_a_word_from_before_the_start_does_not_count(tmp_path):
    (tmp_path / running.WORD).write_text("stop")
    assert not running.Life(app, tmp_path, "http://127.0.0.1:1", list, lambda: "").second()


def test_work_is_not_cut_off_without_asking(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", None)
    life = running.Life(app, tmp_path, "http://127.0.0.1:1", lambda: ["2 replies under way"], lambda: "")
    life.say()
    assert running.stop(Config(data_dir=tmp_path), force=False) == 1
    assert "2 replies under way" in capsys.readouterr().out and not (tmp_path / running.WORD).exists()


def test_the_file_of_a_server_that_is_gone_says_nothing(tmp_path):
    said = {"pid": os.getpid(), "born": 1.0, "url": "", "ends": True, "busy": [], "code": ""}
    (tmp_path / running.ABOUT).write_text(json.dumps(said))
    assert running.about(tmp_path) is None
    held = running.lock(tmp_path)
    assert held and running.lock(tmp_path) is None
    held.close()
    again = running.lock(tmp_path)
    assert again
    again.close()


def test_the_server_in_a_window(folder, monkeypatch, capsys):
    config = Config()
    monkeypatch.setattr(starter, "main", lambda: 7)
    assert running.window(config) == 7
    monkeypatch.setattr(running, "answers", lambda url: True)
    assert running.window(config) == 1 and "runs already" in capsys.readouterr().out


def test_what_the_keys_open(tmp_path, monkeypatch, capsys):
    config, opened, built = Config(data_dir=tmp_path), [], []
    monkeypatch.setattr(tray.Tray, "open_page", lambda self: opened.append("page"))
    monkeypatch.setattr(tray.Tray, "open_terminal", lambda self: opened.append("terminal") or len(opened) < 3)
    monkeypatch.setattr(running.subprocess, "call", lambda command, **_: built.append(command) or 0)
    assert running.show(config, "page") == 1 and "still starting" in capsys.readouterr().out
    running.Life(app, tmp_path, "http://127.0.0.1:1", list, lambda: "").say()

    # The page is only built when its source is newer.
    web = tmp_path / "web"
    monkeypatch.setattr(running, "ROOT", tmp_path)
    assert not running._page_is_old()  # A release has no source.
    (web / "src").mkdir(parents=True)
    (web / "src" / "main.tsx").write_text("")
    assert running._page_is_old()
    assert running.show(config, "page") == 0 and len(built) == 1
    (web / "dist").mkdir()
    (web / "dist" / "index.html").write_text("")
    os.utime(web / "src" / "main.tsx", (1, 1))
    assert running.show(config, "terminal") == 0 and len(built) == 1
    assert opened == ["page", "terminal"]
    assert running.show(config, "terminal") == 1 and "calharness tui" in capsys.readouterr().out


def test_starting_and_stopping_need_nothing_of_the_terminal():
    """requirements-tui.txt is only installed when the terminal is opened."""
    code = """
import sys
for name in ("textual", "rich", "pygments", "markdown_it"):
    sys.modules[name] = None  # As if it was not installed.
import tui.__main__, tui.ask, server.app, server.running, server.tray
"""
    done = subprocess.run([sys.executable, "-c", code], cwd=starter.ROOT, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
