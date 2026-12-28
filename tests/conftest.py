from __future__ import annotations

import json
import socket
import threading
import time

import httpx2
import pytest
import uvicorn

from server import users
from server.app import create_app
from server.config import Config

from . import guard
from .fake_lmstudio import create_fake

guard.install()  # Before anything else: what no test may do to this computer.

MAIL, PASSWORD = "me@example.com", "open sesame"
users.ROUNDS = 4  # Hundreds of accounts are made here.


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Served:
    """A real uvicorn server on a thread."""

    def __init__(self, app, port: int):
        self.app, self.port = app, port
        self.server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical", timeout_graceful_shutdown=1)
        )
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.time() + 15
        while not self.server.started:
            assert self.thread.is_alive() and time.time() < deadline, "server did not start"
            time.sleep(0.01)

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(15)
        assert not self.thread.is_alive(), "server did not stop"


class Client:
    def __init__(self, port: int):
        self.base = f"http://127.0.0.1:{port}"
        self.http = httpx2.Client(base_url=self.base, headers={"Origin": self.base}, timeout=20, trust_env=False)

    def call(self, method: str, path: str, body: dict | None = None, expect: int | None = None):
        r = self.http.request(method, path, json=body or {}) if method != "GET" else self.http.get(path)
        assert r.status_code == expect if expect else r.status_code < 300, f"{method} {path}: {r.status_code} {r.text}"
        return r.json()

    def enter(self, code: str) -> None:
        """Signs in as the first user, who gets an account at the first start."""
        if self.call("GET", "/api/me")["setup"]:
            self.call("POST", "/api/setup", {"code": code, "name": "Me", "email": MAIL, "password": PASSWORD})
        else:
            self.call("POST", "/api/session", {"login": MAIL, "password": PASSWORD})

    def state(self, chat_id: str) -> dict:
        return self.call("GET", f"/api/chats/{chat_id}")

    def message(self, chat_id: str, message_id: str) -> dict:
        return next(m for m in self.state(chat_id)["messages"] if m["id"] == message_id)

    def wait(self, chat_id: str) -> dict:
        deadline = time.time() + 20
        while (state := self.state(chat_id))["running"]:
            assert time.time() < deadline, "the reply did not finish"
            time.sleep(0.02)
        return state

    def wait_text(self, chat_id: str, message_id: str, length: int) -> str:
        deadline = time.time() + 10
        while len(text := text_of(self.message(chat_id, message_id))) < length:
            assert time.time() < deadline, "no text arrived"
            time.sleep(0.02)
        return text

    def new_chat(self, model: str = "fake-good", **fields) -> str:
        return self.call("POST", "/api/chats", {"model": model, **fields})["id"]

    def send(self, chat_id: str, text: str, wait: bool = True, **extra) -> str:
        message_id = self.call("POST", f"/api/chats/{chat_id}/send", {"text": text, **extra})["message_id"]
        if wait:
            self.wait(chat_id)
        return message_id

    def servers(self) -> dict[str, dict]:
        return {s["id"]: s for s in self.call("GET", "/api/servers")["servers"]}

    def wait_server(self, name: str, status: str = "ready") -> dict:
        deadline = time.time() + 25
        while (server := self.servers()[name])["status"] != status:
            assert time.time() < deadline, f"{name} is {server['status']}: {server['error']}\n{server['output']}"
            time.sleep(0.05)
        return server

    def events(self, chat_id: str, stop):
        with self.http.stream("GET", f"/api/chats/{chat_id}/events") as r:
            for line in r.iter_lines():
                if line.startswith("data:"):
                    event = json.loads(line[5:])
                    yield event
                    if stop(event):
                        return


def text_of(message: dict) -> str:
    return "".join(p["text"] for p in message["parts"] if p["type"] == "text")


def path_of(state: dict) -> list[dict]:
    by_id = {m["id"]: m for m in state["messages"]}
    out, current = [], state["chat"]["active_leaf_id"]
    while current:
        out.append(by_id[current])
        current = by_id[current]["parent_id"]
    return out[::-1]


@pytest.fixture(scope="session")
def fake():
    served = Served(create_fake(), free_port())
    yield served
    served.stop()


@pytest.fixture
def requests(fake):
    fake.app.state.requests.clear()
    return fake.app.state.requests


@pytest.fixture
def start_app(tmp_path, fake):
    running = []

    def start() -> Client:
        port = free_port()
        served = Served(create_app(Config(data_dir=tmp_path, port=port, lm_home=tmp_path / "lm-studio")), port)
        running.append(served)
        client = Client(port)
        client.served = served
        client.enter(served.app.state.api.users.code)
        client.fake_url = f"http://127.0.0.1:{fake.port}/v1"
        if not running[:-1]:
            client.call("PATCH", "/api/servers/images", {"enabled": False})
            client.call("PATCH", "/api/servers/user", {"enabled": False})
            for own in ("guides", "plan", "memory", "library", "knowledge", "chats", "files"):
                client.call("PATCH", f"/api/servers/{own}", {"enabled": False})
        client.call(
            "PATCH",
            "/api/admin/settings",
            {  # For every user, not only the first.
                "smart_titles": False,
                "suggestions": False,
                "recaps": False,
                "summaries": False,
                "compact": False,
                "lmstudio_url": client.fake_url,
                # Most tests check the bare chat. Tests about OpenUI or context turn these on.
                **({"ui_mode": "off", "turn_context": False} if not running[:-1] else {}),
            },
        )
        return client

    yield start
    for served in running:
        if served.thread.is_alive():
            served.stop()


@pytest.fixture
def client(start_app):
    return start_app()
