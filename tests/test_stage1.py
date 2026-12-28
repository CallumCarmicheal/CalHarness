from __future__ import annotations

import sqlite3
import time

import httpx2
import pytest

from server.db import load_migrations, migrate
from server.llm import ThinkSplitter, classify_error

from .conftest import text_of
from .fake_lmstudio import STORY


def test_chat_streams_and_is_saved(client, requests):
    chat = client.new_chat(system_prompt="Be brief", sampling={"temperature": 0.2, "bogus": 1})
    message = client.message(chat, client.send(chat, "tell me a story"))
    assert text_of(message) == STORY
    assert message["status"] == "done"
    assert message["usage"]["completion_tokens"] > 10 and not message["usage"]["estimated"]
    sent = requests[-1]
    assert sent["messages"] == [
        {"role": "system", "content": "Be brief"},
        {"role": "user", "content": "tell me a story"},
    ]
    assert sent["temperature"] == 0.2 and "bogus" not in sent
    assert client.state(chat)["chat"]["title"] == "tell me a story"


@pytest.mark.parametrize(
    "prompt, thought",
    [
        ("think field", "First I consider the question."),
        ("think tag", "Tagged thoughts here."),
        ("think bare", "Bare thoughts here."),
    ],
)
def test_reasoning_formats(client, requests, prompt, thought):
    chat = client.new_chat()
    parts = client.message(chat, client.send(chat, prompt))["parts"]
    assert [p["type"] for p in parts] == ["reasoning", "text"]
    assert parts[0]["text"].strip() == thought
    assert parts[1]["text"] == f"You said: {prompt}"
    for mode in ("all", "reply", "none"):
        client.call("PATCH", "/api/settings", {"send_thoughts": mode})
        client.send(chat, "next")
        first = next(m for m in requests[-1]["messages"] if m["role"] == "assistant")
        assert first == {
            "role": "assistant",
            "content": f"You said: {prompt}",
            **({"reasoning_content": thought} if mode == "all" else {}),
        }


def test_think_tag_inside_a_reply_is_text():
    for size in (1, 3, 50):
        splitter, text = ThinkSplitter(), "Use <think> and </think> tags."
        out = [x for i in range(0, len(text), size) for x in splitter.feed(text[i : i + size])] + splitter.finish()
        assert "".join(t for k, t in out if k == "text") == text
        assert all(k == "text" for k, _ in out)


def test_events_start_with_a_snapshot_then_follow(client):
    chat = client.new_chat()
    reply = client.send(chat, "slow story", wait=False)
    client.wait_text(chat, reply, 40)
    text, first = "", None
    for event in client.events(chat, lambda e: e["type"] == "state" and not e["running"]):
        if event["type"] == "state":
            message = next(m for m in event["messages"] if m["id"] == reply)
            assert text_of(message).startswith(text)
            text = text_of(message)
            first = first or text
        elif event["type"] == "delta":
            text += event["text"]
    assert len(first) >= 40 and text == STORY


def test_reply_goes_on_without_a_browser(client):
    chat = client.new_chat()
    reply = client.send(chat, "slow story", wait=False)
    next(iter(client.events(chat, lambda e: True)))  # Connect, then leave.
    client.wait(chat)
    assert text_of(client.message(chat, reply)) == STORY


def test_restart_marks_reply_interrupted_and_keeps_text(start_app):
    client = start_app()
    chat = client.new_chat()
    reply = client.send(chat, "slow story", wait=False)
    seen = client.wait_text(chat, reply, 30)
    client.served.stop()
    message = start_app().message(chat, reply)
    assert message["status"] == "interrupted" and text_of(message).startswith(seen)


def test_crash_marks_reply_interrupted(start_app, tmp_path):
    client = start_app()
    chat = client.new_chat()
    reply = client.send(chat, "tell me a story")
    client.served.stop()
    with sqlite3.connect(tmp_path / "chat.db") as c:  # What a hard kill leaves behind.
        c.execute("UPDATE messages SET status = 'streaming' WHERE id = ?", (reply,))
    c.close()
    message = start_app().message(chat, reply)
    assert message["status"] == "interrupted" and text_of(message) == STORY


@pytest.mark.parametrize(
    "prompt, code", [("no model", "no_model"), ("too long", "context_exceeded"), ("drop story", "dropped")]
)
def test_failures_are_explained(client, prompt, code):
    chat = client.new_chat()
    message = client.message(chat, client.send(chat, prompt))
    assert message["status"] == "error" and message["error"].startswith(code + ": ")
    if code == "dropped":
        assert STORY.startswith(text_of(message)) and len(text_of(message)) == 60


def test_lm_studio_not_running(client):
    client.call("PATCH", "/api/settings", {"lmstudio_url": "http://127.0.0.1:9/v1"})
    assert client.call("GET", "/api/status")["connected"] is False
    chat = client.new_chat()
    assert client.message(chat, client.send(chat, "hi"))["error"].startswith("unreachable: ")


def test_status_lists_models(client):
    status = client.call("GET", "/api/status")
    assert status["connected"] and status["models"][0]["context_length"] == 8192
    assert "embed" not in [m["id"] for m in status["models"]]


def test_no_model_chosen_uses_the_loaded_one(client):
    chat = client.call("POST", "/api/chats")["id"]
    assert client.message(chat, client.send(chat, "hi"))["model"] == "fake-good"


def test_only_one_reply_at_a_time(client):
    chat = client.new_chat()
    client.send(chat, "slow story", wait=False)
    client.call("POST", f"/api/chats/{chat}/send", {"text": "again"}, expect=409)
    assert client.call("POST", f"/api/chats/{chat}/stop")["stopped"]


@pytest.mark.parametrize(
    "headers, status",
    [
        ({"Host": "evil.example"}, 403),
        ({"Host": "127.0.0.1:1"}, 403),
        ({"Origin": "http://evil.example"}, 403),
        ({"Origin": "null"}, 403),
        ({"Origin": ""}, 403),
        ({"Content-Type": "text/plain"}, 415),
    ],
)
def test_requests_from_other_sites_are_refused(client, headers, status):
    r = client.http.post("/api/chats", content="{}", headers={"Content-Type": "application/json", **headers})
    assert r.status_code == status
    assert client.call("GET", "/api/chats") == []


def test_dns_rebinding_cannot_read(client):
    # A browser sends no cookie to a name that it got none for, wherever that name leads.
    assert httpx2.get(f"{client.base}/api/chats", headers={"Host": "evil.example"}, trust_env=False).status_code == 401
    assert client.http.get("/api/chats", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403


def test_no_files_outside_the_web_folder(client):
    for path in ("/..%2f..%2frequirements.txt", "/%2e%2e/%2e%2e/requirements.txt", "/C:%5CWindows%5Cwin.ini"):
        assert client.http.get(path).status_code == 404


def test_csp_follows_the_remote_image_setting(client):
    policy = client.http.get("/").headers["content-security-policy"]
    assert "connect-src 'self'" in policy and "https:" in policy
    client.call("PATCH", "/api/settings", {"load_remote_images": False})
    assert "https:" not in client.http.get("/").headers["content-security-policy"]


def test_migration_keeps_data_and_makes_a_backup(tmp_path):
    path = tmp_path / "chat.db"
    conn = sqlite3.connect(path, isolation_level=None)
    first = load_migrations()[:1]
    migrate(conn, path, first)
    conn.execute("INSERT INTO chats(id, title, created_at, updated_at) VALUES ('a', 'Keep me', 1, 1)")
    migrate(conn, path, first + [(2, "ALTER TABLE chats ADD COLUMN extra TEXT;")])
    assert conn.execute("SELECT title, extra FROM chats").fetchall() == [("Keep me", None)]
    backup = sqlite3.connect(tmp_path / "chat.before-v2.backup.db")
    assert backup.execute("SELECT title FROM chats").fetchone() == ("Keep me",)
    backup.close()

    broken = first + [(2, "SELECT 1;"), (3, "ALTER TABLE chats ADD COLUMN more TEXT; SELECT nonsense;")]
    with pytest.raises(sqlite3.Error):
        migrate(conn, path, broken)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    assert "more" not in [r[1] for r in conn.execute("PRAGMA table_info(chats)")]
    with pytest.raises(RuntimeError, match="newer version"):
        migrate(conn, path, first)
    conn.close()


@pytest.mark.parametrize(
    "text",
    [  # Real LM Studio wording.
        "Model is unloaded.",
        "Model unloaded by user or API request.",
        "No models loaded. Please load a model.",
    ],
)
def test_unloaded_model_is_recognised(text):
    assert classify_error(text).code == "no_model"
