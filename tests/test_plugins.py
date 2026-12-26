"""Plugins, the Forge plugin against a stand-in, and the context breakdown."""

from __future__ import annotations

import json
import time

import pytest

from server.plugins import blocks_in

from .conftest import Served, free_port, path_of
from .fake_forge import create_forge

PROMPT = "```imagegen.positive\na lighthouse at dusk\n```\n\n```imagegen.negative\nfog\n```"


@pytest.fixture(scope="session")
def forge():
    served = Served(create_forge(), free_port())
    yield served
    served.stop()


@pytest.fixture
def forged(client, forge):
    forge.app.state.requests.clear()
    client.call("PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"url": f"http://127.0.0.1:{forge.port}/", "negative": "text", "prefix": "best quality,"}})
    return client


def press(client, chat, message, action="insert", text="a lighthouse at dusk", label="imagegen.positive", ok=True):
    r = client.http.post(f"/api/messages/{message}/plugin", json={"plugin": "forge", "action": action, "label": label, "text": text}, headers={"Origin": client.base})
    if not ok:
        return r
    assert r.status_code == 202, r.text
    deadline = time.time() + 8
    while (extra := client.message(chat, message)["extras"][-1])["status"] == "running" and time.time() < deadline:
        time.sleep(0.02)
    return extra


def reply_with(client, text):
    chat = client.new_chat()
    message = client.send(chat, "hello")
    client.call("PATCH", f"/api/messages/{message}", {"texts": {"0": text}})
    return chat, message


def test_blocks_are_found():
    text = "a\n```python\nx\n```\n~~~imagegen.positive title\n1\n```\n2\n~~~\n   ````b\n```\nc\n````\n```open\nnot closed"
    assert [(b.label, b.text) for b in blocks_in(text)] == [("python", "x"), ("imagegen.positive", "1\n```\n2"), ("b", "```\nc")]


def test_off_until_turned_on(client, requests):
    listed = client.call("GET", "/api/plugins")["plugins"]
    assert [(p["id"], p["enabled"], p["bundled"]) for p in listed] == [("forge", False, True)]
    chat, message = reply_with(client, PROMPT)
    assert press(client, chat, message, ok=False).status_code == 400
    assert "imagegen" not in str(requests[-1]["messages"])


def test_image_comes_back_and_the_model_sees_it(forged, forge, requests):
    chat, message = reply_with(forged, f"{PROMPT}\n\n```imagegen.positive\nanother one\n```\n\n```imagegen.negative\nrain\n```")
    extra = press(forged, chat, message)
    assert extra["status"] == "done" and len(extra["images"]) == 1
    sent = forge.app.state.requests[-1]
    assert (sent["prompt"], sent["negative_prompt"]) == ("best quality, a lighthouse at dusk", "fog, text")
    assert sent["send_images"] and sent["save_images"] and "sampler_name" not in sent
    press(forged, chat, message, text="another one")
    assert forge.app.state.requests[-1]["negative_prompt"] == "rain, text"

    size = forged.call("GET", f"/api/chats/{chat}/size")
    groups = {g["name"]: g["tokens"] for g in size["groups"]}
    assert groups["Images"] and groups["Plugins"] and abs(sum(groups.values()) - size["tokens"]) <= len(groups)
    forged.send(chat, "what is it")
    system, user = requests[-1]["messages"][0]["content"], requests[-1]["messages"][-1]["content"]
    assert "imagegen.positive" in system and [p["type"] for p in user] == ["text", "image_url"] * 2 + ["text"]
    assert "made from the imagegen.positive block above" in user[0]["text"]
    # It survives Continue, branching and export.
    branch = forged.call("POST", f"/api/messages/{message}/branch")["id"]
    assert path_of(forged.state(branch))[-1]["extras"][0]["images"] == extra["images"]
    data = json.loads(forged.http.get(f"/api/chats/{chat}/export.json").text)
    copy = forged.call("POST", "/api/chats/import", data)["id"]
    assert path_of(forged.state(copy))[1]["extras"][0]["images"] == extra["images"]


def test_queue_only(forged, forge):
    chat, message = reply_with(forged, PROMPT)
    extra = press(forged, chat, message, "queue")
    assert extra["status"] == "done" and not extra["images"] and "output folder" in extra["note"]
    assert not forge.app.state.requests[-1]["send_images"]


def test_problems_are_explained(forged):
    chat, message = reply_with(forged, "```imagegen\nrefuse\n```\n```imagegen\nrefuse missing\n```\n```imagegen\nok\n```")
    assert "Sampler not found" in press(forged, chat, message, text="refuse", label="imagegen")["note"]
    assert "--api" in press(forged, chat, message, text="refuse missing", label="imagegen")["note"]
    assert "no longer in the message" in press(forged, chat, message, text="something else", label="imagegen", ok=False).text
    assert press(forged, chat, message, action="erase", text="ok", label="imagegen", ok=False).status_code == 400
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"url": "http://127.0.0.1:9"}})
    assert "Is it running?" in press(forged, chat, message, text="ok", label="imagegen")["note"]
    r = forged.http.patch("/api/plugins/forge", json={"settings": {"width": "wide"}}, headers={"Origin": forged.base})
    assert r.status_code == 400


def test_closing_the_app_ends_a_job(forged, start_app):
    chat, message = reply_with(forged, "```imagegen\nslow\n```")
    forged.http.post(f"/api/messages/{message}/plugin", json={"plugin": "forge", "action": "insert", "label": "imagegen", "text": "slow"}, headers={"Origin": forged.base})
    assert forged.message(chat, message)["extras"][0]["status"] == "running"
    forged.served.stop()
    extra = start_app().message(chat, message)["extras"][0]
    assert extra["status"] == "error" and "closed" in extra["note"]


def test_own_plugins(client, tmp_path):
    def write(name, manifest, code="async def run(job): pass"):
        folder = tmp_path / "plugins" / name
        folder.mkdir(parents=True)
        (folder / "plugin.json").write_text(manifest if isinstance(manifest, str) else json.dumps(manifest))
        (folder / "plugin.py").write_text(code)

    block = {"labels": ["shout"], "actions": [{"id": "go", "label": "Go"}]}
    write("shout", {"name": "Shout", "blocks": [block]},
          "from pathlib import Path\nfrom server.plugins import Result\nPath(__file__).with_name('ran').touch()\nasync def run(job): return Result(job.block.text.upper())")
    write("broken", "{")
    write("crash", {"name": "Crash"}, "1/0")
    write("bad", {"name": "Bad", "settings": [{"key": "a", "label": "A", "type": "number", "default": "x"}]})
    found = {p["id"]: p for p in client.call("POST", "/api/plugins/reload")["plugins"]}
    assert set(found) == {"forge", "shout", "broken", "crash", "bad"}
    assert "not valid" in found["broken"]["error"] and "wrong type" in found["bad"]["error"]
    assert not (tmp_path / "plugins" / "shout" / "ran").exists()  # Nothing runs before it is turned on.
    on = {p["id"]: p for id in ("shout", "crash", "broken") for p in client.call("PATCH", f"/api/plugins/{id}", {"enabled": True})["plugins"]}
    assert on["shout"]["ready"] and not on["crash"]["ready"] and "division" in on["crash"]["error"]
    chat, message = reply_with(client, "```shout\nhey\n```")
    client.http.post(f"/api/messages/{message}/plugin", json={"plugin": "shout", "action": "go", "label": "shout", "text": "hey"}, headers={"Origin": client.base})
    time.sleep(0.3)
    assert client.message(chat, message)["extras"][0]["note"] == "HEY"
