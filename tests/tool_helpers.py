"""Shared by the tests that use tests/fake_mcp.py."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

FAKE = str(Path(__file__).with_name("fake_mcp.py"))
SECRET = "s3cret-value-123"


def config(*args, **extra) -> dict:
    return {"command": sys.executable, "args": [FAKE, *args], "env": {"FAKE_SECRET": SECRET}, **extra}


def add(client, **servers) -> None:
    client.call("POST", "/api/servers", {"json": json.dumps({"mcpServers": servers})}, expect=201)


def allow(client, *tools, server="fake") -> None:
    for tool in tools:
        client.call("PUT", "/api/permissions", {"server": server, "tool": tool, "policy": "allow"})


def tool_parts(message: dict) -> list[dict]:
    return [p for p in message["parts"] if p["type"] == "tool"]


def wait_part(client, chat, message, status, index=0) -> dict:
    deadline = time.time() + 15
    while True:
        parts = tool_parts(client.message(chat, message))
        if len(parts) > index and parts[index]["status"] == status:
            return parts[index]
        assert time.time() < deadline, parts
        time.sleep(0.02)


@pytest.fixture
def fake_server(client):
    add(client, fake=config())
    client.wait_server("fake")
    return client
