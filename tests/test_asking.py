"""Tools that ask the user before they run: folders outside the list, questions of the model, and the time to answer."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from server.asking import BadAnswer, checked
from server.config import RENAMED, Config, about_start, read_env

from .conftest import path_of, text_of
from .test_context import on


@pytest.fixture
def folders(client, tmp_path):
    on(client, ui_mode="off")
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    for name in ("in", "out/deep"):
        (tmp_path / name).mkdir(parents=True)
    for path in ("in/a.png", "out/b.png", "out/deep/c.png"):
        Image.new("RGB", (8, 8), "red").save(tmp_path / path)
    client.call("PATCH", "/api/settings", {"image_folders": [str(tmp_path / "in")]})
    return tmp_path


def call(name: str, /, **args) -> str:
    return f"call {name} {json.dumps(args)}"


def asked(client, chat, text):
    """Sends this and gives back the call that waits."""
    client.send(chat, text, wait=False)
    return waiting(client, chat)


def waiting(client, chat):
    from .test_compaction import wait_for

    def look():
        return next(
            (
                p
                for m in client.state(chat)["messages"]
                for p in m["parts"]
                if p["type"] == "tool" and p["status"] == "approval" and client.state(chat)["running"]
            ),
            None,
        )

    return wait_for(look, "a question")


def answer(client, chat, part, decision="once", expect=200, **more):
    return client.call(
        "POST", f"/api/chats/{chat}/approve", {"call_id": part["call_id"], "decision": decision, **more}, expect=expect
    )


def end(client, chat) -> str:
    client.wait(chat)
    return text_of(path_of(client.state(chat))[-1])


def allow(client, tool):
    client.call("PUT", "/api/permissions", {"server": "images", "tool": tool, "policy": "allow"})


def test_a_folder_outside_the_list_is_asked_about_even_when_the_tool_is_allowed(client, folders, requests):
    allow(client, "list_images")
    chat, out = client.new_chat(), str(folders / "out")
    assert (
        "a.png" in (client.send(chat, call("images__list_images")), end(client, chat))[1]
    )  # Inside the list nothing is asked.
    part = asked(client, chat, call("images__list_images", folder=out))
    assert part["allowed"] and part["ask"]["details"] == [(folders / "out").as_posix()]
    answer(client, chat, part, answers={"access": ["somewhere"]}, expect=400)
    answer(client, chat, part, answers={"access": ["once"]})
    assert "b.png" in end(client, chat)
    assert "access" not in json.dumps(requests[-1])  # The model is not told what was offered.
    # Only this once, so it asks again. Then for the chat, and not for another one.
    part = asked(client, chat, call("images__list_images", folder=out))
    answer(client, chat, part, answers={"access": ["chat"]})
    assert "b.png" in end(client, chat)
    client.send(chat, call("images__list_images", folder=out + "/deep"))
    assert "c.png" in end(client, chat)
    assert client.http.get("/api/local-image", params={"path": out + "/b.png"}).status_code == 200
    other = client.new_chat()
    part = asked(client, other, call("images__list_images", folder=out))
    answer(client, other, part, "deny")
    assert "did not allow" in end(client, other)
    client.call("DELETE", f"/api/chats/{chat}")
    assert client.http.get("/api/local-image", params={"path": out + "/b.png"}).status_code == 404
    part = asked(client, other, call("images__list_images", folder=out))
    answer(client, other, part, answers={"access": ["always"]})
    assert "b.png" in end(client, other)
    assert client.call("GET", "/api/settings")["image_folders"] == [str(folders / "in"), os.path.realpath(out)]


def test_only_what_was_asked_about_is_opened(client, folders):
    allow(client, "list_images")
    chat = client.new_chat()
    part = asked(client, chat, call("images__list_images", folder=str(folders / "out" / "deep")))
    # The user changes the folder to another one that is not allowed either, so that one has to be asked about.
    answer(client, chat, part, args={"folder": str(folders / "out")}, answers={"access": ["once"]})
    from .test_compaction import wait_for

    again = wait_for(lambda: (now := waiting(client, chat))["ask"]["details"] != part["ask"]["details"] and now)
    assert again["ask"]["details"] == [(folders / "out").as_posix()]
    answer(client, chat, again, "deny")
    assert "did not allow" in end(client, chat)


@pytest.mark.parametrize(
    "folder", ["\\\\server\\share", "//server/share", "\\\\?\\C:\\Windows", "relative", "C:/not/there", ""]
)
def test_some_folders_are_refused_without_a_question(folders, folder):
    from server.builtin import outside

    assert outside([str(folders / "in")], "list_images", {"folder": folder}) == {}
    assert outside([str(folders / "in")], "view_images", {"paths": [folder, "/api/media/x.png", 5]}) == {}


def test_always_allow_does_not_answer_for_other_folders(client, folders):
    client.call("PUT", "/api/permissions", {"server": "images", "tool": "list_images", "policy": "ask"})
    chat = client.new_chat()
    part = asked(
        client,
        chat,
        call("images__list_images")
        + " >> "
        + call("images__list_images", folder=str(folders / "out")).removeprefix("call "),
    )
    assert "ask" not in part
    answer(client, chat, part, "always")
    from .test_compaction import wait_for

    other = wait_for(lambda: (now := waiting(client, chat))["call_id"] != part["call_id"] and now)
    assert other["ask"]["kind"] == "access"
    answer(client, chat, other, "deny")
    end(client, chat)


def test_the_time_to_answer(client, folders):
    chat = client.new_chat()
    out = call("images__list_images", folder=str(folders / "out"))
    assert "until" not in asked(client, chat, out)  # It waits by default.
    client.call("POST", f"/api/chats/{chat}/stop")
    client.wait(chat)
    rows = client.call("PUT", "/api/permissions", {"server": "images", "tool": "list_images", "limit": 1})["servers"]
    limits = {t["name"]: t["limit"] for s in rows if s["id"] in ("images", "user") for t in s["tools"]}
    assert limits == {"list_images": 1, "view_images": 30, "view_image_with_prompt": None, "ask_user": None}
    client.send(chat, out)
    assert "The user did not respond within 1 seconds, so this was not allowed." in end(client, chat)
    last = path_of(client.state(chat))[-1]
    assert next(p for p in last["parts"] if p["type"] == "tool")["late"] and last["status"] == "done"
    # The user takes the time they need.
    part = asked(client, chat, out)
    answer(client, chat, part, "hold")
    import time

    time.sleep(1.3)
    assert "until" not in (part := waiting(client, chat))
    answer(client, chat, part, answers={"access": ["once"]})
    assert "b.png" in end(client, chat)
    client.call("PUT", "/api/permissions", {"server": "images", "tool": "list_images", "limit": None})
    client.call("PATCH", "/api/settings", {"answer_limit": 1})
    client.send(chat, out)
    assert "did not respond" in end(client, chat)
    client.call("PATCH", "/api/settings", {"answer_limits": {"x/y": -1}}, expect=400)


def test_the_model_asks_the_user(client):
    client.call("PATCH", "/api/servers/user", {"enabled": True})
    on(client, ui_mode="off")
    client.call("PUT", "/api/permissions", {"server": "user", "tool": "ask_user", "policy": "allow"})
    chat = client.new_chat()
    part = asked(client, chat, call("user__ask_user", question="Which colour?", choices=["Red", "Blue"]))
    assert client.call("GET", "/api/chats")[0]["waits_for"] == part["call_id"]
    answer(client, chat, part, answers={}, expect=400)
    answer(client, chat, part, answers={"answer": ["Red", "Blue"]}, expect=400)
    answer(client, chat, part, answers={"answer": "Dark green"})
    assert "The user answered: Dark green" in end(client, chat)
    part = asked(client, chat, call("user__ask_user", question="Which ones?", choices=["Red", "Blue"], several=True))
    answer(client, chat, part, answers={"answer": ["Red", "Blue"]})
    assert "The user answered: Red; Blue" in end(client, chat)
    part = asked(client, chat, call("user__ask_user", question="Why?"))
    assert part["ask"]["controls"][0]["kind"] == "text"
    answer(client, chat, part, "deny")
    assert "did not want to answer" in end(client, chat)


def test_answers_fit_their_controls():
    ask = {
        "controls": [
            {
                "id": "s",
                "kind": "switch",
                "label": "Deep",
                "options": [],
                "other": False,
                "default": True,
                "required": True,
            },
            {
                "id": "c",
                "kind": "choice",
                "label": "Which",
                "options": [{"value": "a", "label": "A"}],
                "other": False,
                "default": "a",
                "required": True,
            },
        ]
    }
    assert checked(ask, None) == {"s": True, "c": ["a"]}
    for bad in ({"s": "yes"}, {"c": ["b"]}, {"c": []}, {"c": {"a": 1}}):
        with pytest.raises(BadAnswer):
            checked(ask, bad)


def test_the_env_file(tmp_path, monkeypatch):
    file = tmp_path / ".env"
    file.write_text(
        '\ufeff# CALHARNESS_PORT=1\nexport CALHARNESS_PORT = "9001"\nCALHARNESS_DATA=elsewhere\nnonsense\n', "utf-8"
    )
    assert (
        read_env(file) == {"CALHARNESS_PORT": "9001", "CALHARNESS_DATA": "elsewhere"}
        and read_env(tmp_path / "none") == {}
    )
    monkeypatch.setattr("server.config.ROOT", tmp_path)
    monkeypatch.delenv("CALHARNESS_PORT", raising=False)
    monkeypatch.delenv("CALHARNESS_DATA", raising=False)
    assert (Config().port, Config().data_dir) == (9001, tmp_path / "elsewhere")
    monkeypatch.setenv("CALHARNESS_PORT", "9002")
    assert Config().port == 9002
    other = tmp_path / "second one" / ".env"
    monkeypatch.setenv("CALHARNESS_ENV", str(other))
    with pytest.raises(SystemExit, match="CALHARNESS_ENV"):
        Config()
    other.parent.mkdir()
    other.write_text("CALHARNESS_PORT=9003\n")
    assert (Config().port, Config().data_dir) == (9002, other.parent / "data")
    monkeypatch.delenv("CALHARNESS_PORT")
    assert Config().port == 9003
    monkeypatch.delenv("CALHARNESS_ENV")
    monkeypatch.setenv("CALHARNESS_PORT", "99999")
    with pytest.raises(SystemExit, match="1 to 65535"):
        Config()


def test_the_example_has_every_setting_once():
    root = Path(__file__).parent.parent
    lines = [
        line.partition("=")[0].lstrip("#")
        for line in (root / ".env.example").read_text("utf-8").splitlines()
        if re.match("#?CALHARNESS_", line)
    ]
    read = set(re.findall(r'"(CALHARNESS_[A-Z_]+)"', (root / "server" / "config.py").read_text("utf-8")))
    assert len(lines) == len(set(lines)) and set(lines) == read - {"CALHARNESS_ENV", *RENAMED} | {
        "CALHARNESS_PAGE_TOOL"
    }


def test_the_start_says_where_everything_comes_from(tmp_path, monkeypatch):
    for key in [k for k in os.environ if k.startswith("CALHARNESS_")]:
        monkeypatch.delenv(key)
    file = tmp_path / ".env"
    file.write_text(
        "CALHARNESS_PORT=9001\nCALHARNESS_DATA=data\nCALHARNESS_HOST=127.0.0.1\nCALHARNESS_AUTO_LOGIN_USER=someone@example.com\n"
    )
    monkeypatch.setenv("CALHARNESS_ENV", str(file))
    monkeypatch.setenv("CALHARNESS_PORT", "9002")
    (tmp_path / "data.old").mkdir()
    (tmp_path / "data.old" / "chat.db").write_bytes(b"x" * 2_000_000)
    told = "\n".join(about_start(Config()))
    assert f"{file} (CALHARNESS_ENV)" in told and f"{tmp_path / 'data'} (from the .env file)" in told
    assert "9002 (set before the start, which counts more than 9001 in the .env file)" in told
    assert "new and empty" in told and f"There is one in {tmp_path / 'data.old'}" in told
    assert "CALHARNESS_HOST" in told and "now CALHARNESS_HTTP_HOST and CALHARNESS_HTTPS_HOST" in told
    assert "someone@example.com" not in told and not (tmp_path / "data").exists()
    (tmp_path / "data.old").rename(tmp_path / "data")
    told = "\n".join(about_start(Config()))
    assert "chat.db, 2.0 MB, last changed" in told and "There is one in" not in told


def test_a_release_has_no_data_and_notices_personal_things():
    from scripts import publish

    names = publish.files()
    assert (
        "server/asking.py" in names
        and "web/dist/index.html" in names
        and "start-web.bat" in names
        and "THIRD-PARTY-NOTICES.md" in names
    )
    assert publish.notices.current(), "The packages changed: run scripts/notices.py"
    assert not [
        n
        for n in names
        if n.split("/")[0] in ("data", "tests", "test-output", ".venv")
        or n.endswith((".env", ".db"))
        or "__pycache__" in n
    ]
    home = os.path.expanduser("~")
    assert (
        publish.personal(
            {
                "a.txt": f"at {home}\\x".encode(),
                "b.json": json.dumps(home).encode(),
                "c.txt": b"fine",
                "CalHarness/data/chat.db": b"",
            }
        ).__len__()
        >= 3
    )
    assert subprocess.run([sys.executable, "-c", "import scripts.publish"], cwd=publish.ROOT).returncode == 0


def test_the_version_that_runs(client, tmp_path, monkeypatch):
    from server import version

    here = client.call("GET", "/api/about")
    assert here["version"] == version.number() and here["python"] and not here["release"] and here["data"]
    # A release says it itself, also when it lies inside somebody's repository.
    file = tmp_path / "release.json"
    file.write_text('{"version": "9.9", "commit": "abc1234", "changed": false, "date": "2026-12-26T10:00:00+00:00"}')
    monkeypatch.setattr(version, "RELEASE", file)
    version.about.cache_clear()
    assert (version.about()["commit"], version.about()["release"]) == ("abc1234", True)
    monkeypatch.setattr(version, "RELEASE", tmp_path / "none")
    monkeypatch.setattr(version, "ROOT", tmp_path)
    version.about.cache_clear()
    assert version.about()["commit"] == ""
    version.about.cache_clear()
