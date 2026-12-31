"""That guard.py holds. Nothing dangerous is tried here: only its questions are asked, and events are told to it without the deed."""

import os
import sys
from pathlib import Path

import psutil
import pytest

from . import guard


@pytest.mark.parametrize(
    "event, args",
    [
        ("os.remove", (str(guard.ROOT / "README.md"), -1)),
        ("os.rmdir", (str(Path(guard.ROOT.anchor) / "somewhere"), -1)),
        ("shutil.rmtree", (str(guard.ROOT / "data"), None)),
        ("os.rename", (str(guard.TEMP / "x"), str(guard.ROOT / "x"), -1, -1)),
        ("open", (str(guard.ROOT / "data" / "chat.db"), "w", 0)),
        ("open", (str(guard.ROOT / "x"), None, os.O_RDWR)),
        ("sqlite3.connect", (str(guard.ROOT / "data" / "chat.db"),)),
        ("subprocess.Popen", ("C:\\Tools\\cloudflared.exe", ["cloudflared"], None, None)),
        ("subprocess.Popen", (None, "taskkill /F /PID 4", None, None)),
        ("os.startfile", ("x", "explore")),
        ("webbrowser.open", ("http://x",)),
        ("winreg.SetValue", (1, "x", 1, "y")),
    ],
)
def test_what_is_refused(event, args, capsys):
    with pytest.raises(guard.Refused):
        sys.audit(event, *args)  # Only the message that it is about to happen.
    assert "REFUSED" in capsys.readouterr().err


def test_a_link_does_not_lead_out(tmp_path):
    assert guard.may_write(tmp_path / "a" / "b.txt") and guard.may_write(guard.ROOT / "test-output" / "a.png")
    assert not guard.may_write(tmp_path / ".." / ".." / ".." / ".." / "x")
    assert not guard.may_write(guard.TEMP) and not guard.may_write(guard.ROOT)


def test_commands_and_programs():
    for fine in ("echo hello", "echo hello; exit 3", "echo a\necho b"):
        assert guard.harmless(fine), fine
    for other in (
        "git push",
        "del x",
        "echo a | del",
        "echo $(del x)",
        "echo a > x",
        "echo `x`",
        "echo a & del x",
        "",
        "dir",
    ):
        assert not guard.harmless(other), other
    assert not guard.ours(psutil.Process(os.getppid()))


def test_other_computers_and_the_users_programs():
    assert guard.may_reach(("127.0.0.1", 50123))
    for address in (("93.184.215.14", 443), ("example.com", 80), *(("127.0.0.1", port) for port in guard.THEIRS)):
        assert not guard.may_reach(address), address


def test_the_guard_is_there():
    from server import files

    assert files.start_command.__module__ == guard.__name__
    assert files.run_command.__module__ == guard.__name__ and str(Path.home()).startswith(str(guard.TEMP)[:3])
    assert "calharness-tests-home-" in str(Path.home())
