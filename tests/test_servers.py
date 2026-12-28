"""MCP servers: starting, failing, ending, and keeping their secrets."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from server import mcp_config

from .conftest import free_port, path_of, text_of
from .tool_helpers import FAKE, SECRET, add, allow, config, fake_server, tool_parts  # noqa: F401

MASK = mcp_config.MASK


# --- servers --------------------------------------------------------------


def test_one_bad_server_does_not_affect_the_others(start_app, tmp_path):
    (tmp_path / "mcp.json").write_text(
        json.dumps(
            {
                "mcpServers": {
                    "missing": {"command": "no-such-program-here"},
                    "broken": config("broken"),
                    "odd": {"command": 5},
                    "fake": config(),
                }
            }
        )
    )
    started = time.time()
    client = start_app()
    assert time.time() - started < 5
    client.wait_server("fake")
    client.wait_server("broken", "retrying")
    servers = client.servers()
    assert "bad configuration" in servers["broken"]["output"] and servers["odd"]["status"] == "invalid"
    assert "not found" in client.wait_server("missing", "retrying")["error"]


def test_a_crashed_server_comes_back(fake_server):
    client = fake_server
    allow(client, "crash", "echo")
    chat = client.new_chat()
    part = tool_parts(client.message(chat, client.send(chat, "call fake__crash {}")))[0]
    assert part["status"] == "error"
    # The next call waits for the restart instead of failing.
    message = client.message(chat, client.send(chat, 'call fake__echo {"text": "back"}'))
    assert text_of(message) == "Tool said: echo: back"


def test_tools_stay_in_the_prompt_while_a_server_is_away(start_app, requests, tmp_path):
    client = start_app()
    add(client, fake=config())
    client.wait_server("fake")
    client.send(client.new_chat(), "hello")
    client.served.stop()
    data = json.loads((tmp_path / "mcp.json").read_text())
    data["mcpServers"]["fake"]["args"][1:] = ["broken"]
    (tmp_path / "mcp.json").write_text(json.dumps(data))
    client = start_app()
    client.send(client.new_chat(), "hello")
    assert requests[-1]["tools"] == requests[-2]["tools"] and requests[-1]["messages"][0] == requests[-2]["messages"][0]


def pid_of(client) -> int:
    allow(client, "getSecret")
    chat = client.new_chat()
    secret, pid = tool_parts(client.message(chat, client.send(chat, "call fake__get_secret {}")))[0]["result"].split()
    assert secret == SECRET
    return int(pid)


def alive(pid: int) -> bool:
    if os.name == "nt":
        return (
            str(pid)
            in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        )
    return os.path.exists(f"/proc/{pid}")


def test_children_end_with_the_app_and_when_turned_off(start_app):
    client = start_app()
    add(client, fake=config())
    client.wait_server("fake")
    first = pid_of(client)
    client.call("PATCH", "/api/servers/fake", {"enabled": False})
    assert client.servers()["fake"]["status"] == "off" and not alive(first)
    client.call("PATCH", "/api/servers/fake", {"enabled": True})
    client.wait_server("fake")
    second = pid_of(client)
    assert alive(second)
    client.served.stop()
    assert not alive(second)


def test_http_server(client):
    port = free_port()
    process = subprocess.Popen(
        [sys.executable, FAKE, "http", str(port)], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL
    )
    try:
        add(client, web={"url": f"http://127.0.0.1:{port}/mcp", "headers": {"Authorization": f"Bearer {SECRET}"}})
        client.wait_server("web")
        allow(client, "echo", server="web")
        chat = client.new_chat()
        client.send(chat, 'call web__echo {"text": "hi"}')
        assert text_of(path_of(client.state(chat))[-1]) == "Tool said: echo: hi"
        process.kill()
        process.wait()
        part = tool_parts(client.message(chat, client.send(chat, 'call web__echo {"text": "hi"}')))[0]
        assert part["status"] == "error"
        client.wait_server("web", "retrying")
    finally:
        process.kill()


@pytest.mark.skipif(os.name != "nt", reason="Windows launchers")
def test_cmd_launchers_work_and_leave_nothing_behind(client, tmp_path):
    folder = tmp_path / "with space"
    folder.mkdir()
    (folder / "launch.cmd").write_text(f'@"{sys.executable}" "{FAKE}" %*\n')
    add(client, fake={"command": str(folder / "launch"), "env": {"FAKE_SECRET": SECRET}, "cwd": str(folder)})
    client.wait_server("fake")
    pid = pid_of(client)
    client.call("DELETE", "/api/servers/fake")
    assert not alive(pid) and "fake" not in client.servers()


def test_removing_a_server_forgets_its_permissions(fake_server):
    client = fake_server
    allow(client, "echo")
    client.call("DELETE", "/api/servers/fake")
    add(client, fake=config())
    assert {t["policy"] for t in client.wait_server("fake")["tools"]} == {"ask"}


# --- secrets and configuration --------------------------------------------


def test_secrets_never_reach_the_browser(fake_server, tmp_path):
    client = fake_server
    text = client.http.get("/api/servers").text
    assert SECRET not in text and "fake server starting with" in text
    shown = client.servers()["fake"]["config"]
    assert shown["env"] == {"FAKE_SECRET": MASK}
    # Saving the masked form keeps the secret.
    shown["args"].append("extra")
    client.call("PUT", "/api/servers/fake", {"json": json.dumps(shown)})
    saved = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["fake"]
    assert saved["env"] == {"FAKE_SECRET": SECRET} and saved["args"][-1] == "extra"
    shown["env"]["NEW"] = MASK
    client.call("PUT", "/api/servers/fake", {"json": json.dumps(shown)}, expect=400)


def test_masking_args_and_urls():
    original = {
        "command": "x",
        "args": [
            "--api-key",
            "abc12345",
            "--port",
            "80",
            "--token=zzz99999",
            "https://me:hunter22@host/?key=k1k2k3k4&q=1",
            "--header",
            "Authorization: Bearer tok12345",
            "--verbose",
        ],
        "url": "https://h/sse?api_key=topsecret1",
    }
    masked = mcp_config.mask(original)
    text = json.dumps(masked, ensure_ascii=False)
    for secret in ("abc12345", "zzz99999", "hunter22", "k1k2k3k4", "tok12345", "topsecret1"):
        assert secret not in text and secret in mcp_config.secrets(original)
    assert masked["args"][2:4] == ["--port", "80"] and "q=1" in masked["args"][5]
    assert mcp_config.unmask(masked, original) == original
    assert mcp_config.unmask({**masked, "args": masked["args"][2:]}, original)["args"] == original["args"][2:]


def test_adding_and_bad_configs(client, tmp_path):
    for bad in (
        "{",
        "[]",
        "{}",
        '{"a": {}}',
        '{"a": {"command": "x", "url": "http://y"}}',
        '{"a": {"url": "file:///x"}}',
        '{"images": {"command": "x"}}',
        '{"a/b": {"command": "x"}}',
        '{"a": {"command": "x", "args": "y"}}',
    ):
        client.call("POST", "/api/servers", {"json": bad}, expect=400)
    assert not (tmp_path / "mcp.json").exists()
    add(client, off={**config(), "disabled": True})
    assert client.servers()["off"]["status"] == "off"
    client.call("POST", "/api/servers", {"json": json.dumps({"off": config()})}, expect=400)
    # A half-finished edit by hand is reported and changes nothing.
    (tmp_path / "mcp.json").write_text("{ oops")
    os.utime(tmp_path / "mcp.json", (1, 1))
    seen = client.call("GET", "/api/servers")
    assert "not valid JSON" in seen["problem"] and "off" in {s["id"] for s in seen["servers"]}
    client.call("PATCH", "/api/servers/off", {"by_default": False})
    assert (tmp_path / "mcp.json").read_text() == "{ oops"


def test_import_from_lm_studio(client, tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".lmstudio").mkdir(parents=True)
    (home / ".lmstudio" / "mcp.json").write_text(
        json.dumps({"mcpServers": {"fake": config(), "other": {"url": "http://127.0.0.1:9/mcp"}}})
    )
    monkeypatch.setattr(Path, "home", lambda: home)
    preview = client.http.get("/api/servers/import")
    assert SECRET not in preview.text and [p["name"] for p in preview.json()] == ["fake", "other"]
    assert "fake" not in client.servers()  # Looking changes nothing.
    client.call("POST", "/api/servers/import", {"names": ["fake"]}, expect=201)
    client.wait_server("fake")
    assert pid_of(client) and "other" not in client.servers()


def test_lm_studio_token_is_write_only(client, tmp_path):
    client.call("PATCH", "/api/settings", {"lmstudio_token": SECRET})
    assert client.call("GET", "/api/settings")["lmstudio_token"] == MASK
    client.call("PATCH", "/api/settings", {"lmstudio_token": MASK, "max_steps": 5})
    chat = client.new_chat()
    client.send(chat, "hello")
    from .fake_lmstudio import AUTH

    assert AUTH[-1] == f"Bearer {SECRET}"
    client.call("PATCH", "/api/settings", {"lmstudio_token": ""})
    client.send(chat, "hello")
    assert AUTH[-1] is None
