"""Plugins, the Forge plugin against a stand-in, and the context breakdown."""

from __future__ import annotations

import base64
import io
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from server.plugins import blocks_in
from server.prompt import build_messages

from .conftest import Served, free_port, path_of
from .fake_forge import create_forge
from .fake_mcp import png
from .tool_helpers import fake_server, tool_parts, wait_part

PROMPT = "```imagegen.positive\na lighthouse at dusk\n```\n\n```imagegen.negative\nfog\n```"


@pytest.fixture(scope="session")
def forge():
    served = Served(create_forge(), free_port())
    yield served
    served.stop()


@pytest.fixture(autouse=True)
def chance(monkeypatch):
    """Random seeds are always this one."""
    monkeypatch.setattr("random.randrange", lambda most: 4242)


@pytest.fixture
def forged(client, forge):
    forge.app.state.requests.clear()
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {
            "enabled": True,
            "settings": {"url": f"http://127.0.0.1:{forge.port}/", "negative": "text", "prefix": "best quality,"},
        },
    )
    return client


def press(client, chat, message, action="generate", text="a lighthouse at dusk", label="imagegen.positive", ok=True):
    r = client.http.post(
        f"/api/messages/{message}/plugin",
        json={"plugin": "forge", "action": action, "label": label, "text": text},
        headers={"Origin": client.base},
    )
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
    text = (
        "a\n```python\nx\n```\n~~~imagegen.positive title\n1\n```\n2\n~~~\n   ````b\n```\nc\n````\n```open\nnot closed"
    )
    assert [(b.label, b.text) for b in blocks_in(text)] == [
        ("python", "x"),
        ("imagegen.positive", "1\n```\n2"),
        ("b", "```\nc"),
    ]


def test_off_until_turned_on(client, requests):
    listed = client.call("GET", "/api/plugins")["plugins"]
    assert [(p["id"], p["enabled"], p["bundled"]) for p in listed] == [("forge", False, True)]
    chat, message = reply_with(client, PROMPT)
    assert press(client, chat, message, ok=False).status_code == 400
    assert "imagegen" not in str(requests[-1]["messages"])


def test_image_comes_back_and_the_model_sees_it_when_shared(forged, forge, requests):
    chat, message = reply_with(
        forged, f"{PROMPT}\n\n```imagegen.positive\nanother one\n```\n\n```imagegen.negative\nrain\n```"
    )
    extra = press(forged, chat, message)
    assert extra["status"] == "done" and len(extra["images"]) == 1
    sent = forge.app.state.requests[-1]
    assert (sent["prompt"], sent["negative_prompt"]) == ("best quality, a lighthouse at dusk", "fog, text")
    assert sent["send_images"] and sent["save_images"] and "sampler_name" not in sent
    press(forged, chat, message, text="another one")
    assert forge.app.state.requests[-1]["negative_prompt"] == "rain, text"

    assert extra["data"] == {
        "Model": "fake-xl",
        "Seed": 4242,
        "Steps": 25,
        "CFG scale": 6,
        "Sampler": "Euler a",
        "Size": "1024 × 1024",
    }
    assert (
        extra["seconds"] >= 0
        and extra["shared"] is False
        and "Images" not in str(forged.call("GET", f"/api/chats/{chat}/size")["groups"])
    )
    forged.call("PATCH", f"/api/messages/{message}/extras/{extra['id']}", {"shared": True})
    assert (
        forged.http.patch(
            f"/api/messages/{message}/extras/nope", json={"shared": True}, headers={"Origin": forged.base}
        ).status_code
        == 404
    )

    size = forged.call("GET", f"/api/chats/{chat}/size")
    groups = {g["name"]: g["tokens"] for g in size["groups"]}
    assert groups["Images"] and groups["Plugins"] and abs(sum(groups.values()) - size["tokens"]) <= len(groups)
    forged.send(chat, "what is it")
    system, user = requests[-1]["messages"][0]["content"], requests[-1]["messages"][-1]["content"]
    assert "```forgeui" in system and [p["type"] for p in user] == ["text", "text", "image_url", "text"]
    assert "Seed: 4242" in user[0]["text"] and "Time taken" in user[0]["text"]
    assert "made from the imagegen.positive block above" in user[0]["text"]
    # It survives Continue, branching and export.
    branch = forged.call("POST", f"/api/messages/{message}/branch")["id"]
    assert path_of(forged.state(branch))[-1]["extras"][0]["images"] == extra["images"]
    data = json.loads(forged.http.get(f"/api/chats/{chat}/export.json").text)
    copy = forged.call("POST", "/api/chats/import", data)["id"]
    assert path_of(forged.state(copy))[1]["extras"][0]["images"] == extra["images"]


def finished(client, chat, count=4):
    deadline = time.time() + 8
    while time.time() < deadline:
        path = path_of(client.state(chat))
        if path[-1]["role"] == "assistant" and path[-1]["status"] == "done" and len(path) >= count:
            return path
        time.sleep(0.02)
    raise AssertionError("No review came")


def test_the_model_reviews_the_image(forged, requests):
    chat, message = reply_with(forged, "```forgeui.positive\na lighthouse at dusk\n```\n```forgeui.negative\nfog\n```")
    extra = press(forged, chat, message, "review", label="forgeui.positive")
    assert extra["shared"] and len(finished(forged, chat)) == 4
    asked = requests[-1]["messages"][-1]["content"]
    assert [p["type"] for p in asked] == [
        "text",
        "text",
        "image_url",
        "text",
    ]  # Once, although it hangs below the reply too.
    shown = path_of(forged.state(chat))[2]["parts"]
    assert (
        shown[0]["url"] == extra["images"][0]
        and shown[0]["made"] == {"message": message, "extra": extra["id"]}
        and shown[1]["title"] == "Generate and review"
    )
    assert "Seed: 4242" in asked[0]["text"] and "Look at it closely" in asked[-1]["text"]
    # A failed image is not worth a reply, and one further up in the chat waits for the next message.
    chat, message = reply_with(forged, "```forgeui\nrefuse\n```\n```forgeui\nslow\n```")
    assert press(forged, chat, message, "review", text="refuse", label="forgeui")["status"] == "error"
    assert len(path_of(forged.state(chat))) == 2
    forged.http.post(
        f"/api/messages/{message}/plugin",
        json={"plugin": "forge", "action": "review", "label": "forgeui", "text": "slow"},
        headers={"Origin": forged.base},
    )
    forged.send(chat, "something else")
    time.sleep(2)
    assert forged.message(chat, message)["extras"][-1]["status"] == "done" and len(path_of(forged.state(chat))) == 4


def test_a_plugin_differs_in_one_chat(forged, forge, requests):
    chat, message = reply_with(forged, PROMPT)
    here = f"/api/plugins/forge?chat={chat}"
    general = "/api/plugins"
    shown = forged.call("PATCH", here, {"settings": {"width": 640, "steps": 9}})["plugins"][0]
    assert shown["values"]["width"] == 640 and shown["own"] == {"settings": {"width": 640, "steps": 9}}
    assert forged.call("GET", "/api/plugins")["plugins"][0]["values"]["width"] == 1024
    press(forged, chat, message)
    assert (forge.app.state.requests[-1]["width"], forge.app.state.requests[-1]["height"]) == (640, 1024)
    assert forged.call("PATCH", here, {"settings": {"width": None}})["plugins"][0]["own"] == {"settings": {"steps": 9}}
    assert (
        forged.http.patch(here, json={"settings": {"width": "wide"}}, headers={"Origin": forged.base}).status_code
        == 400
    )
    # Off here, and the other way round: off in general, on here, also after a restart.
    forged.call("PATCH", here, {"enabled": False})
    assert press(forged, chat, message, ok=False).status_code == 400
    forged.send(chat, "hi")
    assert "forgeui" not in str(requests[-1]["messages"][0])
    forged.call("PATCH", "/api/plugins/forge", {"enabled": False})
    assert forged.call("PATCH", here, {"enabled": True})["plugins"][0]["ready"]
    forged.call("POST", "/api/plugins/reload")
    assert (
        forged.call("GET", f"{general}?chat={chat}")["plugins"][0]["ready"]
        and not forged.call("GET", general)["plugins"][0]["ready"]
    )


def test_problems_are_explained(forged):
    chat, message = reply_with(
        forged, "```imagegen\nrefuse\n```\n```imagegen\nrefuse missing\n```\n```imagegen\nok\n```"
    )
    assert "Sampler not found" in press(forged, chat, message, text="refuse", label="imagegen")["note"]
    assert "--api" in press(forged, chat, message, text="refuse missing", label="imagegen")["note"]
    assert (
        "no longer in the message"
        in press(forged, chat, message, text="something else", label="imagegen", ok=False).text
    )
    assert press(forged, chat, message, action="erase", text="ok", label="imagegen", ok=False).status_code == 400
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"url": "http://127.0.0.1:9"}})
    assert "Is it running?" in press(forged, chat, message, text="ok", label="imagegen")["note"]
    r = forged.http.patch("/api/plugins/forge", json={"settings": {"width": "wide"}}, headers={"Origin": forged.base})
    assert r.status_code == 400


def test_closing_the_app_ends_a_job(forged, start_app):
    chat, message = reply_with(forged, "```imagegen\nslow\n```")
    forged.http.post(
        f"/api/messages/{message}/plugin",
        json={"plugin": "forge", "action": "generate", "label": "imagegen", "text": "slow"},
        headers={"Origin": forged.base},
    )
    assert forged.message(chat, message)["extras"][0]["status"] == "running"
    forged.served.stop()
    extra = start_app().message(chat, message)["extras"][0]
    assert extra["status"] == "error" and "closed" in extra["note"]


def test_pictures_go_to_forge_one_at_a_time(forged, forge):
    state = forge.app.state
    while state.now:
        time.sleep(0.02)
    chat, message = reply_with(forged, "Here")
    made = lambda: forged.call("GET", f"/api/chats/{chat}/made")  # noqa: E731
    line = lambda: [e["id"] for e in sorted(made()["items"], key=lambda e: e.get("turn", 99)) if "turn" in e]  # noqa: E731
    start(forged, message, "a quick one")  # So that there is something to go by.
    settled(forged, chat, message)
    first = start(forged, message, "endless a")["extra"]
    b, c, d = (start(forged, message, f"tower {n}")["extra"] for n in "bcd")
    while not state.now:
        time.sleep(0.02)
    assert line() == [first, b, c, d] and state.waiting == []  # Forge has only the first.
    e = next(e for e in made()["items"] if e["id"] == b)
    assert e["takes"]["of"] == 1 and "rough" not in e["takes"] and e["ends"]
    assert forged.call("GET", f"/api/messages/{message}/progress")[c]["note"] == "Waiting, 2 before it"
    forged.call("POST", "/api/made/move", {"id": d, "before": ""})
    forged.call("POST", "/api/made/move", {"id": b, "before": None})
    assert line() == [first, d, c, b]
    forged.call("POST", "/api/made/move", {"id": b, "before": c})
    assert line() == [first, d, b, c]
    forged.call("POST", "/api/made/move", {"id": first, "before": None}, expect=409)
    forged.call("POST", f"/api/messages/{message}/extras/{b}/stop")  # Gone at once.
    deadline = time.time() + 5
    while line() != [first, d, c]:
        assert time.time() < deadline
        time.sleep(0.02)
    # Held back, the one at work goes on, and nothing follows it.
    forged.call("POST", "/api/made/pause", {"paused": True})
    assert made()["paused"] and all(not x["ends"] for x in made()["items"] if x["id"] in (c, d))
    sent = len(state.requests)
    forged.call("POST", f"/api/messages/{message}/extras/{first}/stop")
    while first in line():
        time.sleep(0.02)
    time.sleep(0.2)
    assert len(state.requests) == sent and line() == [d, c]
    forged.call("POST", "/api/made/pause", {"paused": False})
    while line():
        time.sleep(0.02)
    assert [r["prompt"].split()[-1] for r in state.requests[sent:]] == ["d", "c"]


def test_time_behind_somebody_else_does_not_count(forged, forge):
    state = forge.app.state
    while state.now:
        time.sleep(0.02)
    chat, message = reply_with(forged, "Here")
    state.busy = True
    try:
        start(forged, message, "tower")
        time.sleep(2.3)
    finally:
        state.busy = False
    assert settled(forged, chat, message)["seconds"] < 1.6


def test_how_long_a_picture_is_waited_for(forged):
    given = json.loads((Path(__file__).parents[1] / "plugins" / "forge" / "plugin.json").read_text("utf-8"))["settings"]
    assert next(s for s in given if s["key"] == "give_up")["default"] == 0  # As long as it takes.
    chat, message = reply_with(forged, "Here")
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"give_up": 0.01}})
    begun = start(forged, message, "slow tower")
    deadline = time.time() + 8
    while (extra := forged.message(chat, message)["extras"][0])["status"] == "running":
        assert time.time() < deadline
        time.sleep(0.03)
    assert extra["id"] == begun["extra"] and "more than 0.01 minutes" in extra["note"]
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"give_up": 0}})
    start(forged, message, "slow tower")
    while (extra := forged.message(chat, message)["extras"][-1])["status"] == "running":
        assert time.time() < deadline
        time.sleep(0.03)
    assert extra["status"] == "done"


def test_own_plugins(client, tmp_path):
    def write(name, manifest, code="async def run(job): pass"):
        folder = tmp_path / "plugins" / name
        folder.mkdir(parents=True)
        (folder / "plugin.json").write_text(manifest if isinstance(manifest, str) else json.dumps(manifest))
        (folder / "plugin.py").write_text(code)

    block = {"labels": ["shout"], "actions": [{"id": "go", "label": "Go"}]}
    write(
        "shout",
        {"name": "Shout", "blocks": [block]},
        "from pathlib import Path\nfrom server.plugins import Result\nPath(__file__).with_name('ran').touch()\nasync def run(job): return Result(job.block.text.upper())",
    )
    write("broken", "{")
    write("crash", {"name": "Crash"}, "1/0")
    write("bad", {"name": "Bad", "settings": [{"key": "a", "label": "A", "type": "number", "default": "x"}]})
    found = {p["id"]: p for p in client.call("POST", "/api/plugins/reload")["plugins"]}
    assert set(found) == {"forge", "shout", "broken", "crash", "bad"}
    assert "not valid" in found["broken"]["error"] and "wrong type" in found["bad"]["error"]
    assert not (tmp_path / "plugins" / "shout" / "ran").exists()  # Nothing runs before it is turned on.
    on = {
        p["id"]: p
        for id in ("shout", "crash", "broken")
        for p in client.call("PATCH", f"/api/plugins/{id}", {"enabled": True})["plugins"]
    }
    assert on["shout"]["ready"] and not on["crash"]["ready"] and "division" in on["crash"]["error"]
    chat, message = reply_with(client, "```shout\nhey\n```")
    client.http.post(
        f"/api/messages/{message}/plugin",
        json={"plugin": "shout", "action": "go", "label": "shout", "text": "hey"},
        headers={"Origin": client.base},
    )
    time.sleep(0.3)
    assert client.message(chat, message)["extras"][0]["note"] == "HEY"


def test_a_command_puts_its_result_below_the_last_reply(forged, forge):
    chat, message = reply_with(forged, "hello")

    def run(**b):
        return forged.http.post(
            f"/api/chats/{chat}/command",
            json={"plugin": "forge", "command": "generate", "text": "a red boat", **b},
            headers={"Origin": forged.base},
        )

    assert forged.call("GET", "/api/plugins")["plugins"][0]["commands"][0]["input"] is True
    assert run(text=" ").status_code == run(command="nope").status_code == 400
    assert run().status_code == 202
    deadline = time.time() + 8
    while (extra := (forged.message(chat, message)["extras"] or [{"status": "running"}])[-1])[
        "status"
    ] == "running" and time.time() < deadline:
        time.sleep(0.02)
    assert extra["status"] == "done" and len(extra["images"]) == 1
    assert "a red boat" in forge.app.state.requests[-1]["prompt"]
    empty = forged.new_chat()
    assert (
        forged.http.post(
            f"/api/chats/{empty}/command",
            json={"plugin": "forge", "command": "generate", "text": "x"},
            headers={"Origin": forged.base},
        ).status_code
        == 400
    )


def test_a_preset_goes_to_forge(forged, forge):
    lists = forged.call("GET", "/api/plugins/forge/choices")
    assert (
        lists["note"] == ""
        and lists["lists"]["modules"][0].startswith("Built into")
        and lists["lists"]["upscalers"] == ["Latent", "ESRGAN"]
        and "face_yolov8n.pt" in lists["lists"]["detectors"]
    )
    preset = {
        "id": "a",
        "name": "Anima",
        "checkpoint": "anima-x",
        "modules": ["qwen_te"],
        "shift": 3,
        "adetailer": True,
        "detectors": [
            {"id": "1", "model": "face_yolov8n", "denoising": 0.3, "width": 768, "checkpoint": "xl"},
            {"id": "2", "model": "eyes.pt", "off": True},
            {"id": "3", "model": "hand_yolov8n.pt", "steps": 30, "confidence": 0.5, "top": 2},
        ],
    }
    use = lambda **more: forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [{**preset, **more}]}})  # noqa: E731
    use()
    text = '<positive>\na slow fox\n</positive>\n<negative type="set">fog</negative>'
    chat, message = reply_with(forged, f"```forgeui\n{text}\n```")
    r = forged.http.post(
        f"/api/messages/{message}/plugin",
        json={
            "plugin": "forge",
            "action": "generate",
            "text": "a slow fox",
            "title": "Fox",
            "source": "x/Fox",
            "data": {"negative": "fog", "type": "set", "preset": "a"},
        },
        headers={"Origin": forged.base},
    )
    assert r.status_code == 202
    time.sleep(1.4)
    told = list(forged.call("GET", f"/api/messages/{message}/progress").values())
    assert (
        told
        and told[0]["share"] == 0.4
        and told[0]["note"] == "about 12 s left"
        and told[0]["picture"].startswith("data:image/png")
    )
    while (extra := forged.message(chat, message)["extras"][-1])["status"] == "running":
        time.sleep(0.05)
    sent = forge.app.state.requests[-1]
    assert (extra["source"], extra["data"]["Preset"], extra["data"]["Shift"], extra["data"]["ADetailer"]) == (
        "x/Fox",
        "Anima",
        3,
        "face_yolov8n, hand_yolov8n",
    )
    assert sent["override_settings"] == {
        "sd_model_checkpoint": "Anima\\anima-x.safetensors [0123456789]",
        "forge_additional_modules": ["qwen_te.safetensors"],
        "klein_do_reference": False,
        "anima_do_reference": False,
    }
    first, second = sent["alwayson_scripts"]["ADetailer"]["args"][2:]
    assert (first["ad_model"], first["ad_denoising_strength"], first["ad_inpaint_width"], second["ad_model"]) == (
        "face_yolov8n.pt",
        0.3,
        768,
        "hand_yolov8n.pt",
    ) and "ad_denoising_strength" not in second
    assert (
        first["ad_inpaint_height"],
        first["ad_checkpoint"],
        second["ad_use_steps"],
        second["ad_steps"],
        second["ad_confidence"],
        second["ad_mask_k"],
    ) == (768, "xl.safetensors", True, 30, 0.5, 2)
    assert sent["negative_prompt"] == "fog" and forge.app.state.asked[-1]["id_task"] == sent["force_task_id"]
    assert forged.call("GET", f"/api/messages/{message}/progress") == {}
    use(detectors=[{"id": str(n), "model": "face_yolov8n"} for n in range(5)])
    done = press(forged, chat, message, text=text, label="forgeui")
    assert (
        "only 3 of the 5" in done["note"]
        and len(forge.app.state.requests[-1]["alwayson_scripts"]["ADetailer"]["args"]) == 5
    )
    use(shown="My Anima")  # Only what is shown changes, not what Forge is asked for.
    # Without the extension its step is left out. A model that is not there is no reason to use another one.
    forge.app.state.adetailer = False
    try:
        done = press(forged, chat, message, text=text, label="forgeui")
    finally:
        forge.app.state.adetailer = True
    assert (
        done["status"] == "done"
        and "no ADetailer" in done["note"]
        and "alwayson_scripts" not in forge.app.state.requests[-1]
    )
    assert done["data"]["Model"] == "My Anima"
    assert "anima-x" in forge.app.state.requests[-1]["override_settings"]["sd_model_checkpoint"]
    count = len(forge.app.state.requests)
    for wrong in ({"checkpoint": "other"}, {"modules": ["nope"]}, {"detectors": [{"id": "1", "model": "tail.pt"}]}):
        use(**wrong)
        assert "Change it in the preset" in press(forged, chat, message, text=text, label="forgeui")["note"]
    assert len(forge.app.state.requests) == count


def test_older_presets_keep_their_detectors():
    old = {
        "id": "a",
        "name": "A",
        "adetailer": True,
        "ad_model": "face_yolov8n.pt",
        "ad_model2": "hand.pt",
        "ad_denoising2": 0.2,
        "ad_confidence": 0.4,
        "ad_size": 640,
    }
    from plugins.forge.plugin import positive_in, settings_in, upgrade

    new = upgrade({"presets": [old], "width": 5})
    assert new == {
        "width": 5,
        "presets": [
            {
                "id": "a",
                "name": "A",
                "adetailer": True,
                "detectors": [
                    {"id": "1", "model": "face_yolov8n.pt", "confidence": 0.4, "width": 640, "height": 640},
                    {"id": "2", "model": "hand.pt", "denoising": 0.2, "confidence": 0.4, "width": 640, "height": 640},
                ],
            }
        ],
    }
    assert upgrade(new) == new
    read = settings_in(
        "x\nSteps: 20, Size: 64x64, ADetailer model: a.pt, ADetailer confidence: 0.3, ADetailer model 2nd: b.pt, ADetailer steps 2nd: 30, ADetailer model 3rd: c.pt, ADetailer Version: 26.1"
    )
    assert positive_in("a cat,\n\nin snow\nNegative prompt: lowres,\nblurry\nSteps: 20") == "a cat,\n\nin snow"
    assert positive_in("a cat,\nin snow\nSteps: 20") == "a cat,\nin snow" and not positive_in("Steps: 20")
    assert read["adetailer"] and read["detectors"] == [
        {"id": "1", "model": "a.pt", "confidence": 0.3},
        {"id": "2", "model": "b.pt", "steps": 30},
        {"id": "3", "model": "c.pt"},
    ]


def test_an_overview_of_what_was_made(forged, forge):
    chat, message = reply_with(forged, "```imagegen.positive\na lighthouse at dusk\n```")
    done = press(forged, chat, message)
    mine = forged.call("GET", f"/api/chats/{chat}/made")
    assert [(e["id"], e["message"], e["chat_id"]) for e in mine["items"]] == [(done["id"], message, chat)] and not mine[
        "more"
    ]
    place = forged.call("GET", "/api/workspaces")["workspaces"][0]["id"]
    other, second = reply_with(forged, "```imagegen.positive\na lighthouse at dusk\n```")
    later = press(forged, other, second)
    every = forged.call("GET", f"/api/workspaces/{place}/made?limit=1")
    assert [e["id"] for e in every["items"]] == [later["id"]] and every["more"]
    assert len(forged.call("GET", f"/api/chats/{chat}/made")["items"]) == 1
    assert forged.call("GET", "/api/workspaces/none/made")["items"] == []


def settled(client, chat, message):
    end = time.monotonic() + 8
    while (extra := client.message(chat, message)["extras"][-1])["status"] == "running":
        assert time.monotonic() < end
        time.sleep(0.03)
    return extra


def begin(client, message, action="generate", text="slow", **more):
    r = client.http.post(
        f"/api/messages/{message}/plugin",
        json={"plugin": "forge", "action": action, "label": "forgeui", "text": text, **more},
        headers={"Origin": client.base},
    )
    assert r.status_code == 202


def test_stopping_hits_only_ones_own_picture(forged, forge):
    state = forge.app.state
    while state.now:  # A picture of the test before this one, whose app was closed.
        time.sleep(0.02)
    state.interrupts.clear()
    chat, message = reply_with(forged, "```forgeui\nslow\n```")

    def stop():
        return forged.call(
            "POST", f"/api/messages/{message}/extras/{forged.message(chat, message)['extras'][-1]['id']}/stop"
        )

    begin(forged, message, "review")
    while not state.now:
        time.sleep(0.02)
    mine = state.now
    stop()
    done = settled(forged, chat, message)
    assert (done["status"], done["note"], done["stopped"], done["images"], state.interrupts) == (
        "error",
        "Stopped.",
        True,
        [],
        [mine],
    )
    assert len(forged.call("GET", f"/api/chats/{chat}")["messages"]) == 2  # No review of nothing.
    stop()  # It is over, so nothing happens.
    assert not done.get("partial")  # Forge had not sent a preview yet.
    # With one, what there is stays as a picture that is not finished. The model does not get it by itself.
    begin(forged, message)
    extra = forged.message(chat, message)["extras"][-1]["id"]
    while not forged.call("GET", f"/api/messages/{message}/progress").get(extra, {}).get("picture"):
        time.sleep(0.05)
    stop()
    done = settled(forged, chat, message)
    assert (done["status"], done["partial"], done["shared"], len(done["images"])) == (
        "error",
        True,
        False,
        1,
    ) and forged.http.get(done["images"][0]).content.startswith(b"\x89PNG")
    assert done["data"]["Seed"] and done["data"]["Steps"]
    state.interrupts.pop()
    # One that waits behind someone else's is given up at once. Theirs goes on, and this one stops when its turn comes.
    state.busy = True
    try:
        begin(forged, message)
        while not state.waiting:
            time.sleep(0.02)
        waiting = state.waiting[0]
        stop()
        assert settled(forged, chat, message)["note"] == "Stopped." and len(state.interrupts) == 1
    finally:
        state.busy = False
    end = time.monotonic() + 5
    while len(state.interrupts) < 2 and time.monotonic() < end:
        time.sleep(0.05)
    assert state.interrupts == [mine, waiting]


def test_seeds(forged, forge):
    chat, message = reply_with(forged, "```forgeui\na fox\n```")
    sent = []
    for data in ({}, {"seed": 77}, {"seed": -5}, {"seed": "9"}, {"seed": True}):
        begin(forged, message, text="a fox", title="Fox", source="Fox", data=data)
        made = settled(forged, chat, message)
        sent.append((forge.app.state.requests[-1]["seed"], made["data"]["Seed"]))
    assert sent == [(4242, 4242), (77, 77), (4242, 4242), (4242, 4242), (4242, 4242)]
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [{"id": "a", "name": "A", "seed": 5}]}})
    begin(forged, message, text="a fox")
    settled(forged, chat, message)
    assert forge.app.state.requests[-1]["seed"] == 5


def start(client, message, text, action="attach", ok=True, **data):
    r = client.http.post(
        f"/api/messages/{message}/plugin",
        json={"plugin": "forge", "action": action, "source": "x", "title": "Tower", "text": text, "data": data},
        headers={"Origin": client.base},
    )
    assert r.status_code == 202
    return r.json()


def about(message, extra):
    return [{"type": "made", "message": message, "extra": extra}]


def test_a_message_waits_for_its_picture(forged, requests):
    chat, message = reply_with(forged, "Here")
    begun = start(forged, message, "slow tower")
    assert begun["attach"]
    files = about(message, begun["extra"])
    assert forged.call("POST", f"/api/chats/{chat}/send", {"text": "make it taller", "attachments": files})["queued"]
    [waiting] = forged.state(chat)["queue"]
    assert (
        waiting["attachments"] == [{**files[0], "name": "Tower", "status": "running", "images": []}]
        and begun["tag"] == "forge:tower-1"
    )
    assert (
        forged.http.post(f"/api/queue/{waiting['id']}/send", json={}, headers={"Origin": forged.base}).status_code
        == 400
    )  # There is nothing to send yet.
    forged.call(
        "PATCH", f"/api/queue/{waiting['id']}", {"text": "make it wider", "attachments": waiting["attachments"]}
    )
    assert len(finished(forged, chat)) == 4
    asked = path_of(forged.state(chat))[2]["parts"]
    extra = forged.message(chat, message)["extras"][0]
    assert (
        [p["type"] for p in asked] == ["image", "text"]
        and asked[0]["url"] == extra["images"][0]
        and asked[1]["text"] == "make it wider"
        and extra["attached"]
    )
    sent = requests[-1]["messages"][-1]["content"]
    assert [p["type"] for p in sent] == ["text", "text", "image_url", "text"] and "Seed: 4242" in sent[0]["text"]
    # One that is finished goes at once. Those of another chat stay there.
    assert "queued" not in forged.call("POST", f"/api/chats/{chat}/send", {"text": "again", "attachments": files})
    finished(forged, chat, 6)
    assert (
        forged.http.post(
            f"/api/chats/{forged.new_chat()}/send",
            json={"text": "mine", "attachments": files},
            headers={"Origin": forged.base},
        ).status_code
        == 404
    )


def test_a_message_whose_picture_never_comes(forged):
    chat, message = reply_with(forged, "Here")
    begun = start(forged, message, "slow tower")
    forged.call("POST", f"/api/chats/{chat}/send", {"text": "look", "attachments": about(message, begun["extra"])})
    forged.call("POST", f"/api/messages/{message}/extras/{begun['extra']}/stop")
    deadline = time.time() + 8
    while forged.state(chat)["chat"]["queue_paused"] != "made":
        assert time.time() < deadline
        time.sleep(0.03)
    assert len(path_of(forged.state(chat))) == 2
    forged.call("PATCH", f"/api/chats/{chat}/queue", {"paused": False})  # The user goes on without it.
    finished(forged, chat)
    assert [p["type"] for p in path_of(forged.state(chat))[2]["parts"]] == ["text"]


def test_batches(forged, forge):
    chat, message = reply_with(forged, "Here")
    start(forged, message, "a tower", "generate", count=2, batch=3, seed=10)
    deadline = time.time() + 8
    while (extra := forged.message(chat, message)["extras"][-1])["status"] == "running" and time.time() < deadline:
        time.sleep(0.03)
    sent = forge.app.state.requests[-1]
    assert (sent["n_iter"], sent["batch_size"], sent["seed"]) == (2, 3, 10)
    assert len(extra["images"]) == 6 and extra["data"]["Seeds"] == "10, 11, 12, 13, 14, 15"  # Without the sheet of all.


def test_a_size_and_hires_over_the_preset(forged, forge):
    forged.call(
        "PATCH",
        "/api/plugins/forge",
        {
            "settings": {
                "presets": [
                    {
                        "id": "a",
                        "name": "A",
                        "width": 1024,
                        "height": 1024,
                        "hires": True,
                        "hires_width": 3000,
                        "upscaler": "Sharp",
                        "denoising": 0.3,
                    }
                ]
            }
        },
    )
    values = next(p for p in forged.call("GET", "/api/plugins")["plugins"] if p["id"] == "forge")["values"]
    assert [(s["name"], len(s["sizes"]), len(s["qualities"])) for s in values["sizes"]] == [
        ("SDXL", 12, 5),
        ("Anima", 12, 5),
        ("Flux.2 Klein", 14, 5),
    ]
    chat, message = reply_with(forged, "Here")

    def sent(**data):
        before = len(forge.app.state.requests)
        start(forged, message, "a tower", "generate", preset="a", **data)
        deadline = time.time() + 8
        while (
            len(forge.app.state.requests) == before
            or forged.message(chat, message)["extras"][-1]["status"] == "running"
        ) and time.time() < deadline:
            time.sleep(0.03)
        return forge.app.state.requests[-1]

    size = lambda r: (r["width"], r["height"])  # noqa: E731
    plain = sent()
    assert size(plain) == (1024, 1024) and plain["hr_resize_x"] == 3000  # Without a choice, all as in the preset.
    picked = sent(width=832, height=1216, hires="h2")
    assert size(picked) == (832, 1216) and (
        picked["hr_scale"],
        picked["hr_resize_x"],
        picked["hr_upscaler"],
        picked["denoising_strength"],
    ) == (1.5, 0, "Sharp", 0.3)
    assert "enable_hr" not in sent(hires="off")
    typed = sent(
        hires={
            "hires_scale": 9,
            "denoising": 0.5,
            "hires_steps": 12,
            "upscaler": "ESRGAN",
            "hires_cfg": "7",
            "checkpoint": "other",
        }
    )
    assert (
        typed["hr_scale"],
        typed["hr_resize_x"],
        typed["denoising_strength"],
        typed["hr_second_pass_steps"],
        typed["hr_upscaler"],
    ) == (4, 0, 0.5, 12, "ESRGAN")
    kept = sent(hires={"denoising": 0.5})  # Without a scale of its own, the preset's fixed size stays.
    assert (kept["hr_resize_x"], kept["denoising_strength"], kept["hr_upscaler"]) == (3000, 0.5, "Sharp")
    assert size(sent(width=9, height=1216)) == size(sent(width="832", height=True)) == (1024, 1024)


def test_a_tool_for_the_model(forged, forge, requests):
    chat = forged.new_chat()

    def call(**args):
        return "call plugin_forge__generate_image " + json.dumps({"title": "Tower", "positive": "a tower", **args})

    message = forged.send(chat, call(), wait=False)
    part = wait_part(forged, chat, message, "approval")
    assert part["ask"]["controls"][0]["default"] == "generate" and part["ask"]["details"] == ["a tower"]
    forged.call(
        "POST",
        f"/api/chats/{chat}/approve",
        {"call_id": part["call_id"], "decision": "once", "answers": {"way": "show"}},
    )
    part = wait_part(forged, chat, message, "done")
    assert (
        part["data"]["show"]["label"] == "forgeui"
        and "<title>Tower</title>" in part["data"]["show"]["text"]
        and not forge.app.state.requests
    )
    forged.wait(chat)
    # Without a question, as the settings say. The seed comes from the picture before it.
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"direct": "Generate and review"}})
    forged.send(chat, call(negative="fog"))
    finished(forged, chat, 6)
    forged.wait(chat)
    assert (
        forge.app.state.requests[-1]["negative_prompt"] == "text, fog" and forge.app.state.requests[-1]["seed"] == 4242
    )
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"direct": "Generate"}})
    forged.send(chat, call(same_seed=True))
    deadline = time.time() + 5
    while len(forge.app.state.requests) < 2 and time.time() < deadline:
        time.sleep(0.03)
    assert forge.app.state.requests[-1]["seed"] == 4242
    part = tool_parts(forged.message(chat, forged.send(chat, call(positive=" "))))[0]
    assert part["status"] == "error" and "whole prompt" in part["result"]
    # It is only there while the plugin is on.
    forged.call("PATCH", "/api/plugins/forge", {"enabled": False, "settings": {"direct": "Ask me"}})
    forged.send(chat, "hello")
    assert "generate_image" not in json.dumps(requests[-1].get("tools") or [])


def test_auto_approve_may_make_a_picture(forged, forge):
    """It runs with what the card has chosen. Which of several pictures is meant is still the user's to say."""
    chat = forged.new_chat()
    forged.call("PATCH", f"/api/chats/{chat}", {"overrides": {"approval": "auto"}})
    forged.send(chat, "kindly do what I say, not markdown")
    call = "call plugin_forge__generate_image " + json.dumps({"title": "Tower", "positive": "a tower"})
    message = forged.send(chat, call)
    part = tool_parts(forged.message(chat, message))[0]
    assert part["auto"]["ok"] and part["answers"]["way"] == ["generate"] and part["answers"]["access"] == ["again"]
    until(lambda: forge.app.state.requests)
    assert forge.app.state.requests[-1]["prompt"].endswith("a tower")
    # Not wanted by the user: the card comes as before.
    other = forged.new_chat()
    forged.call("PATCH", f"/api/chats/{other}", {"overrides": {"approval": "auto"}})
    message = forged.send(other, call, wait=False)
    part = wait_part(forged, other, message, "approval")
    until(lambda: tool_parts(forged.message(other, message))[0].get("auto"))
    assert tool_parts(forged.message(other, message))[0]["auto"]["ok"] is False
    forged.call("POST", f"/api/chats/{other}/approve", {"call_id": part["call_id"], "decision": "deny"})
    forged.wait(other)


def test_run_again_as_it_was(forged, forge, start_app):
    forged.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"presets": [{"id": "a", "name": "A", "variation": 0.2, "seed_width": 512, "seed_height": 768}]}},
    )
    chat, message = reply_with(forged, "Here")
    begun = start(forged, message, "slow tower", seed=9)
    forged.call("POST", f"/api/chats/{chat}/send", {"text": "look", "attachments": about(message, begun["extra"])})
    time.sleep(0.3)
    first = forge.app.state.requests[-1]
    assert (first["seed"], first["subseed"], first["subseed_strength"], first["seed_resize_from_w"]) == (
        9,
        4242,
        0.2,
        512,
    )
    forged.served.stop()
    again = start_app()
    extra = again.message(chat, message)["extras"][0]
    assert extra["status"] == "error" and extra["again"]["saved"]["body"]["seed"] == 9
    again.call("PATCH", "/api/plugins/forge", {"settings": {"presets": []}})  # What was changed since does not matter.
    again.call("POST", f"/api/messages/{message}/extras/{extra['id']}/again", {}, expect=202)
    again.call("PATCH", f"/api/chats/{chat}/queue", {"paused": False})
    finished(again, chat)
    second = forge.app.state.requests[-1]
    assert {k: v for k, v in second.items() if k != "force_task_id"} == {
        k: v for k, v in first.items() if k != "force_task_id"
    }
    [extra] = again.message(chat, message)["extras"]
    assert (
        extra["status"] == "done"
        and extra["data"]["Variation"] == 0.2
        and extra["data"]["Preset"] == "A"
        and not extra["again"]
    )
    assert path_of(again.state(chat))[2]["parts"][0]["url"] == extra["images"][0]  # The message that waited has it.
    assert (
        again.http.post(
            f"/api/messages/{message}/extras/{extra['id']}/again", json={}, headers={"Origin": again.base}
        ).status_code
        == 400
    )


def test_what_was_waiting_at_a_close_is_made_again(forged, forge, start_app):
    chat, message = reply_with(forged, "Here")
    for name in ("very slow a", "very slow b", "very slow c"):
        start(forged, message, name)
    until(lambda: len(forge.app.state.requests) == 1)
    forged.served.stop()  # Forge goes on with the one it has.
    app, old = start_app(), [r["force_task_id"] for r in forge.app.state.requests]
    items = app.call("GET", "/api/unfinished")["items"]
    assert len(items) == 3 and {i["chat_id"] for i in items} == {chat}
    app.call("POST", "/api/unfinished", {"run": "yes"}, expect=400)
    assert app.call("POST", "/api/unfinished", {"run": True}) == {"begun": 3, "problem": ""}
    assert app.call("GET", "/api/unfinished")["items"] == []
    # The old one is taken back, and only that.
    until(lambda: set(old) <= set(forge.app.state.interrupts), 25)
    until(lambda: all(e["status"] == "done" for e in app.message(chat, message)["extras"]), 40)
    new = forge.app.state.requests[1:]
    assert sorted(r["prompt"].split()[-1] for r in new) == ["a", "b", "c"]
    assert not {r["force_task_id"] for r in new} & {*old, *forge.app.state.interrupts}


def test_the_order_and_the_pause_stay_over_a_restart(forged, forge, start_app):
    chat, message = reply_with(forged, "Here")
    first, b, c, d = (start(forged, message, name)["extra"] for name in ("endless a", "tower b", "tower c", "tower d"))
    until(lambda: forge.app.state.now)
    forged.call("POST", "/api/made/move", {"id": d, "before": ""})
    forged.call("POST", "/api/made/move", {"id": b, "before": None})
    late = start(forged, message, "tower e")["extra"]  # Comes after those that were moved.
    forged.call("POST", "/api/made/pause", {"paused": True})
    forged.served.stop()
    app, sent = start_app(), len(forge.app.state.requests)
    assert [i["id"] for i in app.call("GET", "/api/unfinished")["items"]] == [first, d, c, b, late]
    app.call("POST", "/api/unfinished", {"run": True})
    made = app.call("GET", f"/api/chats/{chat}/made")
    time.sleep(0.3)
    assert made["paused"] and len(forge.app.state.requests) == sent
    # And once more, with nothing moved since.
    app.served.stop()
    app = start_app()
    ids = [i["id"] for i in app.call("GET", "/api/unfinished")["items"]]
    assert ids[-4:] == [d, c, b, late] and len(ids) == 5
    app.call("POST", "/api/unfinished", {"run": True})
    app.call("POST", "/api/made/pause", {"paused": False})
    until(lambda: len(forge.app.state.requests) > sent)
    now = next(e for e in app.call("GET", f"/api/chats/{chat}/made")["items"] if e.get("turn") == 0)
    app.call("POST", f"/api/messages/{message}/extras/{now['id']}/stop")
    until(lambda: len(forge.app.state.requests) == sent + 5, 30)
    assert [r["prompt"].split()[-1] for r in forge.app.state.requests[sent:]] == ["a", "d", "c", "b", "e"]


def test_what_an_older_version_cut_off_is_offered_once(forged, start_app, tmp_path):
    chat, message = reply_with(forged, "Here")
    start(forged, message, "slow a")
    forged.served.stop()
    with closing(sqlite3.connect(tmp_path / "chat.db")) as c, c:
        c.execute("UPDATE messages SET extras = replace(extras, ?, '') WHERE extras IS NOT NULL", (', "closed": true',))
        assert not c.execute("SELECT 1 FROM messages WHERE extras LIKE '%closed\": true%'").fetchone()
        c.execute("DELETE FROM settings WHERE key = 'cut_off_marked'")
    app = start_app()
    assert len(app.call("GET", "/api/unfinished")["items"]) == 1
    app.call("POST", "/api/unfinished", {"run": False})
    app.served.stop()
    assert start_app().call("GET", "/api/unfinished")["items"] == []


def test_what_is_left_is_not_asked_about_again(forged, start_app):
    chat, message = reply_with(forged, "Here")
    start(forged, message, "slow a")
    forged.served.stop()
    app = start_app()
    assert len(app.call("GET", "/api/unfinished")["items"]) == 1
    app.call("POST", "/api/unfinished", {"run": False})
    [extra] = app.message(chat, message)["extras"]
    assert (
        app.call("GET", "/api/unfinished")["items"] == [] and extra["status"] == "error" and extra["again"]
    )  # Its own button is still there.


def test_a_quote_goes_with_a_copy(forged, client):
    """A branch and an import have new ids, and the quote follows them."""
    chat = client.new_chat()
    first = client.send(chat, "hello")
    client.send(chat, "darker", about={"message": first, "title": "Fox", "text": "a fox in snow"})

    def quote(state):
        path = path_of(state)
        return path[1]["id"], path[2]["parts"][-2]

    was, part = quote(client.state(chat))
    assert (
        part["about"] == {"message": was, "title": "Fox", "text": "a fox in snow"} and "a fox in snow" in part["text"]
    )
    branch = client.call("POST", f"/api/messages/{path_of(client.state(chat))[-1]['id']}/branch")
    new, part = quote(client.state(branch["id"]))
    assert part["about"]["message"] == new != was
    brought = client.call("POST", "/api/chats/import", client.call("GET", f"/api/chats/{chat}/export.json"))
    new, part = quote(client.state(brought["id"]))
    assert part["about"]["message"] == new != was
    # Only cards of the same chat, and only whole ones.
    for wrong in ({"message": first, "title": ""}, {"message": "nothing", "title": "Fox"}):
        client.call(
            "POST", f"/api/chats/{chat}/send", {"text": "x", "about": wrong}, expect=404 if wrong["title"] else 400
        )
    client.call(
        "POST",
        f"/api/chats/{brought['id']}/send",
        {"text": "x", "about": {"message": first, "title": "Fox"}},
        expect=400,
    )


def test_pictures_have_ids(forged, forge, requests):
    chat, message = reply_with(forged, "Here")
    tags = [start(forged, message, "tower", id=name)["tag"] for name in ("Old_Tower", "old-tower", "")]
    assert tags == ["forge:old-tower-1", "forge:old-tower-1.2", "forge:tower-1"]
    deadline = time.time() + 10
    while any(e["status"] == "running" for e in forged.message(chat, message)["extras"]):
        assert time.time() < deadline
        time.sleep(0.03)
    # Named for the first time, so the model gets the picture itself, with its id.
    forged.send(chat, "make #forge:old-tower-1.2 taller, not #forge:none-1")
    sent = requests[-1]["messages"][-1]["content"]
    assert [p["type"] for p in sent].count("image_url") == 1 and "Its id: #forge:old-tower-1.2." in str(sent)
    asked = path_of(forged.state(chat))[2]["parts"]
    [named] = [p for p in asked if p.get("tag")]
    assert (
        named["about"]["message"] == message and named["images"] == forged.message(chat, message)["extras"][1]["images"]
    )
    # It still has that one, so now the id is enough.
    forged.send(chat, "and #forge:old-tower-1.2 wider")
    assert "image_url" not in str(requests[-1]["messages"][-1]["content"]) and "means the picture with that id" in str(
        requests[-1]["messages"][-1]
    )
    assert str(requests[-1]["messages"]).count("'image_url':") == 1
    # The ids stay in a branch and an import, and go on counting there.
    end = path_of(forged.state(chat))[-1]["id"]
    branch = forged.call("POST", f"/api/messages/{end}/branch")["id"]
    brought = forged.call("POST", "/api/chats/import", forged.call("GET", f"/api/chats/{chat}/export.json"))["id"]
    for copy in (branch, brought):
        reply = path_of(forged.state(copy))[1]
        assert [e["tag"] for e in reply["extras"]] == tags
        assert start(forged, reply["id"], "tower", id="old-tower")["tag"] == "forge:old-tower-1.3"


def test_a_named_picture_is_sent_again_after_compaction():
    def load(url, side):
        return f"data:{url}"

    extra = {
        "status": "done",
        "shared": True,
        "images": ["/api/media/a.png"],
        "tag": "forge:fox-1",
        "label": "Fox",
        "title": "Forge",
        "note": "",
        "data": {},
    }
    old = [
        {"role": "user", "parts": [{"type": "text", "text": "a fox"}]},
        {"role": "assistant", "parts": [{"type": "text", "text": "Here"}], "extras": [extra]},
    ]
    ref = {
        "type": "context",
        "text": "#forge:fox-1 means it",
        "tag": "forge:fox-1",
        "images": ["/api/media/a.png"],
        "ids": ["forge:fox-1"],
        "about": {"title": "Fox"},
    }
    new = [{"role": "user", "parts": [ref, {"type": "text", "text": "darker"}]}]
    assert str(build_messages([*old, *new], "", True, load)).count("data:/api/media/a.png") == 1
    after = build_messages(new, "", True, load)
    assert str(after).count("data:/api/media/a.png") == 1 and "Its id: #forge:fox-1." in str(after)


def test_a_failed_result_can_be_taken_away(forged):
    chat, message = reply_with(forged, "Here")
    begun = start(forged, message, "slow tower")
    address = f"/api/messages/{message}/extras/{begun['extra']}"
    forged.call("DELETE", address, expect=404)  # It is still being made.
    forged.call("POST", f"{address}/stop")
    deadline = time.time() + 8
    while forged.message(chat, message)["extras"][0]["status"] == "running":
        assert time.time() < deadline
        time.sleep(0.03)
    forged.call("DELETE", address)
    assert not forged.message(chat, message)["extras"]


def test_what_was_taken_away_is_no_task_any_more(forged):
    """With X at the picture, or in the list of tasks itself: one of them, or all."""
    chat, message = reply_with(forged, "Here")

    def stopped():
        begun = start(forged, message, "slow tower", "generate")
        forged.call("POST", f"/api/messages/{message}/extras/{begun['extra']}/stop")
        until(lambda: forged.message(chat, message)["extras"][-1]["status"] != "running")
        return begun["extra"]

    def failed():
        return [t for t in forged.call("GET", "/api/tasks")["items"] if t["state"] == "failed"]

    first = stopped()
    assert [(t["kind"], t["why"], t["can"]) for t in failed()] == [("job", "Stopped.", ["dismiss"])]
    extra = forged.message(chat, message)["extras"][-1]
    address = f"/api/messages/{message}/extras/{first}"
    forged.call("DELETE", f"{address}/pictures/all" if extra.get("partial") else address)
    assert not failed()

    stopped()
    row = failed()[0]["id"]
    forged.call("POST", "/api/tasks", {"id": row, "do": "dismiss"})
    assert not failed() and forged.message(chat, message)["extras"]  # The chat keeps it.
    forged.call("POST", "/api/tasks", {"id": row, "do": "dismiss"}, expect=404)

    stopped()
    stopped()
    assert len(failed()) == 2
    forged.call("POST", "/api/tasks", {"id": "all", "do": "dismiss"})
    assert not failed()


def shelf(client):
    return {i["path"]: i for i in client.call("GET", "/api/library")["items"]}


def until(ready, seconds=10):
    deadline = time.time() + seconds
    while not ready():
        assert time.time() < deadline, "It did not happen in time"
        time.sleep(0.02)


def wait_for(client, chat, message):
    deadline = time.time() + 8
    while (extra := client.message(chat, message)["extras"][-1])["status"] == "running":
        assert time.time() < deadline
        time.sleep(0.02)
    return extra


def test_pictures_are_in_the_library_and_can_be_deleted(forged, requests):
    chat, message = reply_with(forged, "Here")
    begun = start(forged, message, "a tower")
    extra = wait_for(forged, chat, message)
    time.sleep(0.2)
    item = next(i for path, i in shelf(forged).items() if path.endswith("/Tower.png"))
    assert item["url"] == extra["images"][0] and item["about"] == "" and item["summary_of"] is None
    assert forged.call("GET", f"/api/library/{item['id']}")["made"]["prompt"] == "a tower"

    # Attached, it is still only one item. The message, the quote of its id and the Library all lose it.
    forged.call(
        "POST",
        f"/api/chats/{chat}/send",
        {"text": f"#{begun['tag']} is nice", "attachments": about(message, begun["extra"])},
    )
    path = finished(forged, chat)
    assert len(shelf(forged)) == 1 and any(p["type"] == "image" for p in path[2]["parts"])
    address = f"/api/messages/{message}/extras/{begun['extra']}/pictures"
    forged.call("DELETE", f"{address}/none.png", expect=404)
    forged.call("DELETE", f"{address}/{item['url'].split('/')[-1]}")
    after = path_of(forged.state(chat))
    assert not after[1]["extras"] and item["url"] not in str(after)
    assert any(p.get("gone") for p in after[2]["parts"]) and after[2]["parts"][-1]["text"] == f"#{begun['tag']} is nice"
    assert forged.call("GET", "/api/library")["items"] == []
    assert forged.http.get(item["url"]).status_code == 404  # The file too.
    forged.send(chat, "and now?")
    assert "deleted a picture" in str(requests[-1]["messages"]) and "image_url" not in str(requests[-1]["messages"])

    # Its id is not given to another picture, as the text still says it.
    assert start(forged, message, "a tower", "generate")["tag"] != begun["tag"]


def test_a_picture_is_deleted_while_a_reply_is_written(forged, tmp_path):
    """It is gone at once. Only its file waits, since the reply may still read it."""
    chat, message = reply_with(forged, "Here")
    begun = start(forged, message, "a tower")
    extra = wait_for(forged, chat, message)
    url = extra["images"][0]
    forged.call(
        "POST",
        f"/api/chats/{chat}/send",
        {"text": "slow " + "counting " * 40, "attachments": about(message, begun["extra"])},
    )
    assert path_of(forged.state(chat))[-1]["status"] == "streaming"
    forged.call("DELETE", f"/api/messages/{message}/extras/{begun['extra']}/pictures/all")
    state = forged.state(chat)
    assert path_of(state)[-1]["status"] == "streaming" and url not in str(path_of(state))
    assert forged.call("GET", "/api/library")["items"] == []
    file = tmp_path / "media" / url.removeprefix("/api/media/")
    assert file.exists() and forged.http.get(url).status_code == 404  # Nobody can open it any more.
    assert path_of(forged.wait(chat))[-1]["status"] == "done"
    until(lambda: not file.exists())
    assert url not in str(path_of(forged.state(chat)))


def test_a_picture_that_was_ticked_goes_to_the_model_at_its_next_step(forged, fake_server, requests):
    chat, message = reply_with(forged, "Here")
    begun = start(forged, message, "slow tower", "generate")
    address = f"/api/messages/{message}/extras/{begun['extra']}"
    forged.call("PATCH", address, {"shared": True})

    # While it is being made, a message goes without it.
    reply = forged.send(chat, 'call fake__echo {"text": "a"}', wait=False)
    first = wait_part(forged, chat, reply, "approval")
    assert "image_url" not in str(requests[-1]["messages"])
    until(lambda: forged.message(chat, message)["extras"][0]["status"] == "done")
    extra = forged.message(chat, message)["extras"][0]
    assert extra["shared"] and extra["wanted"] and not extra.get("attached")

    # The same reply has it once its call is over, behind the result, and only once.
    forged.call("POST", f"/api/chats/{chat}/approve", {"call_id": first["call_id"], "decision": "always"})
    reply_parts = path_of(forged.wait(chat))[-1]["parts"]
    assert [p["type"] for p in reply_parts] == ["tool", "image", "text"]
    sent = requests[-1]["messages"]
    assert [m["role"] for m in sent][-3:] == ["assistant", "tool", "user"] and "image_url" in str(sent[-1])
    assert "not a new message" in str(sent[-1]) and f"#{begun['tag']}" in str(sent[-1])
    assert forged.message(chat, message)["extras"][0]["attached"]
    for _ in range(2):
        assert str(requests[-1]["messages"]).count("'image_url': {") == 1
        forged.send(chat, "and now?")

    # Deleted, it is gone from that reply as well.
    forged.call("DELETE", f"{address}/pictures/all")
    assert extra["images"][0] not in str(path_of(forged.state(chat)))
    forged.send(chat, "and now?")
    assert "image_url" not in str(requests[-1]["messages"])


def test_a_picture_that_was_ticked_goes_with_the_next_message(forged, requests):
    """When no reply is being written. One that was stopped is not what was asked for."""
    chat, message = reply_with(forged, "Here")
    begun = start(forged, message, "slow tower", "generate")
    forged.call("PATCH", f"/api/messages/{message}/extras/{begun['extra']}", {"shared": True})
    until(lambda: forged.message(chat, message)["extras"][0]["status"] == "done")
    forged.send(chat, "nice?")
    assert str(requests[-1]["messages"]).count("'image_url': {") == 1

    begun = start(forged, message, "slow tower again", "generate")
    address = f"/api/messages/{message}/extras/{begun['extra']}"
    forged.call("PATCH", address, {"shared": True})
    forged.call("PATCH", address, {"shared": False})
    until(lambda: forged.message(chat, message)["extras"][1]["status"] == "done")
    assert not forged.message(chat, message)["extras"][1]["shared"]


def test_one_picture_of_a_batch_can_be_deleted(forged):
    chat, message = reply_with(forged, "Here")
    begun = start(forged, message, "a tower", "generate", batch=3)
    extra = wait_for(forged, chat, message)
    assert len(set(extra["images"])) == 3 and extra["sheet"] not in extra["images"]
    assert forged.http.get(extra["sheet"]).status_code == 200
    forged.call(
        "DELETE", f"/api/messages/{message}/extras/{begun['extra']}/pictures/{extra['images'][1].split('/')[-1]}"
    )
    left = forged.message(chat, message)["extras"][0]
    assert left["images"] == [extra["images"][0], extra["images"][2]] and left["numbers"] == [1, 3]
    assert "sheet" not in left and forged.http.get(extra["sheet"]).status_code == 404  # It showed the deleted one too.
    forged.send(chat, f"#{begun['tag']}.3 and #{begun['tag']}.2")
    named = [p for p in path_of(forged.state(chat))[2]["parts"] if p.get("tag")]
    assert [p["images"] for p in named] == [[extra["images"][2]]]
    forged.call("DELETE", f"/api/messages/{message}/extras/{begun['extra']}/pictures/all")
    assert not forged.message(chat, message)["extras"] and not shelf(forged)


def test_a_block_that_slipped_into_the_format_of_a_tool_call(forged, forge):
    chat, message = reply_with(forged, "Here")
    start(
        forged,
        message,
        '<title>Car</title>\n<parameter name="positive">a white car, rain</parameter>\n</function>\n</tool_call>',
        "generate",
    )
    wait_for(forged, chat, message)
    assert forge.app.state.requests[-1]["prompt"] == "best quality, a white car, rain"


def halted(forged, message, chat):
    """Starts a picture and stops it after its first preview."""
    begin(forged, message)
    extra = forged.message(chat, message)["extras"][-1]["id"]
    while not forged.call("GET", f"/api/messages/{message}/progress").get(extra, {}).get("picture"):
        time.sleep(0.05)
    forged.call("POST", f"/api/messages/{message}/extras/{extra}/stop")
    return settled(forged, chat, message)


def test_a_picture_that_is_not_finished_can_be_named(forged, forge, requests):
    chat, message = reply_with(forged, "```forgeui\nslow\n```")
    done = halted(forged, message, chat)
    url, tag, seed = done["images"][0], done["tag"], done["data"]["Seed"]
    # In the Library it is marked, with how it was made.
    item = next(i for i in forged.call("GET", "/api/library")["items"] if i["url"] == url)
    assert item["path"].endswith("(not finished).png") and item["made"] == {"partial": True}
    made = forged.call("GET", f"/api/library/{item['id']}")["made"]
    assert (made["prompt"], made["partial"], made["stopped"], made["data"]["Seed"]) == ("slow", True, True, seed)
    # The model does not get it by itself, but when it is named, with a word on what it is.
    requests.clear()
    forged.send(chat, "hello")
    assert "NOT finished" not in json.dumps(requests[-1]["messages"]) and "image_url" not in json.dumps(
        requests[-1]["messages"]
    )
    forged.send(chat, f"The hands in #{tag} are bad")
    sent = json.dumps(requests[-1]["messages"])
    assert "NOT finished: the user stopped it" in sent and f"Seed: {seed}" in sent and "image_url" in sent
    # From the Library the same, in another chat.
    other = forged.new_chat()
    forged.send(other, f"Look at #lib:{item['id']}")
    sent = json.dumps(requests[-1]["messages"])
    assert (
        "NOT finished: the user stopped it" in sent
        and f"Seed: {seed}" in sent
        and "Its prompt:" in sent
        and "image_url" in sent
    )
    # Run again, it is another picture, and what there was stays.
    forged.call("POST", f"/api/messages/{message}/extras/{done['id']}/again")
    settled(forged, chat, message)
    first, second = forged.message(chat, message)["extras"]
    assert (
        first["images"] == [url]
        and first["partial"]
        and (second["status"], second["data"]["Seed"]) == ("done", seed)
        and second["tag"] != tag
    )


def test_a_message_that_waits_is_not_sent_with_half_a_picture(forged, forge, requests):
    chat, message = reply_with(forged, "```forgeui\nslow\n```")
    begin(forged, message)
    extra = forged.message(chat, message)["extras"][-1]
    requests.clear()
    forged.call("POST", f"/api/chats/{chat}/send", {"text": f"What about #{extra['tag']}?"})
    assert len(forged.state(chat)["queue"]) == 1 and not requests
    while not forged.call("GET", f"/api/messages/{message}/progress").get(extra["id"], {}).get("picture"):
        time.sleep(0.05)
    forged.call("POST", f"/api/messages/{message}/extras/{extra['id']}/stop")
    settled(forged, chat, message)
    end = time.monotonic() + 5
    while forged.state(chat)["chat"]["queue_paused"] != "made" and time.monotonic() < end:
        time.sleep(0.05)
    assert forged.state(chat)["chat"]["queue_paused"] == "made" and not requests
    # The user goes on with what there is.
    forged.call("PATCH", f"/api/chats/{chat}/queue", {"paused": False})
    forged.wait(chat)
    assert "NOT finished" in json.dumps(requests[-1]["messages"]) and not forged.state(chat)["queue"]


def test_a_picture_that_failed_keeps_how_far_it_got(forged, forge, requests):
    chat, message = reply_with(forged, "```forgeui\nslow refuse\n```")
    begin(forged, message, text="slow refuse")
    done = settled(forged, chat, message)
    assert (done["status"], done["partial"], done.get("stopped"), len(done["images"])) == (
        "error",
        True,
        None,
        1,
    ) and "Sampler not found" in done["note"]
    forged.send(chat, f"Why is #{done['tag']} like this?")
    assert "NOT finished: it failed (Forge refused this" in json.dumps(requests[-1]["messages"])


# --- changing a picture ---------------------------------------------------

ANIMA = {
    "id": "a",
    "name": "Drawn",
    "kind": "Anima",
    "checkpoint": "anima-x.safetensors",
    "steps": 30,
    "cfg": 3,
    "positive": "masterpiece",
    "negative": "bad",
    "hires": True,
    "edit": True,
    "edit_suffix": "<lora:AnimeEditV2:1>",
    "edit_cfg": 4,
}
KLEIN = {
    "id": "k",
    "name": "Photo",
    "kind": "Flux.2 Klein",
    "checkpoint": "klein.safetensors",
    "about": "Real photos",
    "edit": True,
}
PLAIN = {"id": "p", "name": "Old", "kind": "SDXL", "edit": True}  # Its type cannot, whatever it says.
OFF = {"anima_do_reference": False, "klein_do_reference": False}


@pytest.fixture
def editing(forged):
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [PLAIN, ANIMA, KLEIN]}})
    chat = forged.new_chat()
    photo = forged.call(
        "POST",
        "/api/attachments",
        {"name": "car.png", "data": base64.b64encode(png((200, 30, 30), (300, 200))).decode()},
    )
    message = forged.send(chat, "look", attachments=[photo])
    forged.call("PATCH", f"/api/messages/{message}", {"texts": {"0": PROMPT}})
    return forged, chat, message


def change(client, chat, message, text="make it blue", pictures=("img:1",), ok=202, action="edit", **data):
    r = client.http.post(
        f"/api/messages/{message}/plugin",
        json={
            "plugin": "forge",
            "action": action,
            "source": "x",
            "title": "Blue car",
            "text": text,
            "data": data,
            "pictures": list(pictures),
        },
        headers={"Origin": client.base},
    )
    assert r.status_code == ok, r.text
    if ok != 202:
        return r.json()
    deadline = time.time() + 8
    while (extra := next(e for e in client.message(chat, message)["extras"] if e["id"] == r.json()["extra"]))[
        "status"
    ] == "running" and time.time() < deadline:
        time.sleep(0.02)
    return extra


def sizes_in(body):
    from PIL import Image

    return [
        Image.open(io.BytesIO(base64.b64decode(p))).size
        for p in body["alwayson_scripts"]["imagestitch integrated"]["args"][1]
    ]


def test_attached_pictures_have_numbers(requests, editing):
    client, chat, message = editing
    asked = path_of(client.state(chat))[0]["parts"]
    assert next(p for p in asked if p["type"] == "image")["tag"] == "img:1"
    assert "#img:1" in json.dumps(requests[-1]["messages"])
    client.send(
        chat,
        "again",
        attachments=[{k: v for k, v in next(p for p in asked if p["type"] == "image").items() if k != "tag"}],
    )
    assert [p["tag"] for m in path_of(client.state(chat)) for p in m["parts"] if p["type"] == "image"] == [
        "img:1",
        "img:2",
    ]


def test_changing_a_picture(editing, forge):
    client, chat, message = editing
    extra = change(client, chat, message, preset="a", id="car", seed=7)
    sent = forge.app.state.requests[-1]
    # The instruction, then the LoRA on a line of its own. Nothing else of the preset's words, and no hires fix.
    assert (
        sent["prompt"] == "make it blue\n<lora:AnimeEditV2:1>"
        and sent["negative_prompt"] == ""
        and "enable_hr" not in sent
    )
    assert (sent["steps"], sent["cfg_scale"], sent["seed"], sent["batch_size"], sent["distilled_cfg_scale"]) == (
        30,
        4,
        7,
        1,
        3,
    )
    # The shape of the picture, at about one megapixel.
    assert (sent["width"], sent["height"]) == (1248, 832) and sizes_in(sent) == [(1248, 832)]
    assert (
        sent["override_settings"]
        == {
            "sd_model_checkpoint": "Anima\\anima-x.safetensors [0123456789]",
            "reference_max_side": 0,
            "anima_do_reference": True,
            "klein_do_reference": False,
        }
        and sent["override_settings_restore_afterwards"]
    )
    assert sent["alwayson_scripts"]["dynamic prompts v2.17.1"] == {"args": [False]}
    assert (
        extra["status"] == "done"
        and extra["tag"] == "forge:car-1"
        and extra["data"]["Instruction"] == "make it blue"
        and extra["data"]["Preset"] == "Drawn"
    )
    assert [(p["tag"], p["label"]) for p in extra["from"]] == [("img:1", "car.png")]
    # Another model, from the changed one, in another quality. No setting of the first one comes along.
    again = change(client, chat, message, "silver wheels", ["forge:car-1"], preset="k", id="car", megapixels=0.5)
    sent = forge.app.state.requests[-1]
    assert sent["prompt"] == "silver wheels" and (
        sent["steps"],
        sent["cfg_scale"],
        sent["sampler_name"],
        sent["scheduler"],
        sent["distilled_cfg_scale"],
    ) == (4, 1, "Euler", "Beta", 2)
    assert (sent["width"], sent["height"]) == (864, 576) and sent["override_settings"] == {
        "sd_model_checkpoint": "klein.safetensors",
        "reference_max_side": 0,
        "anima_do_reference": False,
        "klein_do_reference": True,
    }
    assert again["tag"] == "forge:car-1.2" and again["from"][0]["tag"] == "forge:car-1.1"
    # An ordinary picture says that neither is on, whatever Forge has.
    press(client, chat, message)
    sent = forge.app.state.requests[-1]
    assert {k: v for k, v in sent["override_settings"].items() if k in OFF} == OFF and "alwayson_scripts" not in sent


def test_an_edit_in_another_size(editing, forge):
    client, chat, message = editing  # The picture is 300 × 200.

    def at(**data):
        extra = change(client, chat, message, **data)
        assert extra["status"] == "done", extra
        sent = forge.app.state.requests[-1]
        return (sent["width"], sent["height"]), sizes_in(sent)[0]

    # Klein gets the picture in its own shape, so that nothing is cut from it. Anima needs the size of the result.
    assert at(preset="k", size="16:9") == ((1360, 768), (864, 576)) and at(preset="a", size="16:9") == (
        (1680, 960),
        (1680, 960),
    )
    assert at(preset="k", size="landscape")[0] == (1248, 832) and at(preset="k", quality="Draft")[0] == (944, 624)
    assert at(preset="k", size="1:1", quality="High")[0] == (1280, 1280) and at(preset="k", width=1360, height=768)[
        0
    ] == (1360, 768)

    def call(**args):
        return "call plugin_forge__edit_image " + json.dumps(
            {"title": "Blue car", "pictures": ["#img:1"], "instruction": "Make it blue.", "older": True, **args}
        )

    client.call("PATCH", "/api/plugins/forge", {"settings": {"direct": "Show the prompt", "default_edit": "k"}})
    part = tool_parts(client.message(chat, client.send(chat, call(size="16:9", quality="High"))))[0]
    assert part["status"] == "done", part["result"]
    shown = part["data"]["show"]["text"]
    assert "<size>16:9</size>" in shown and "<quality>High</quality>" in shown
    for bad in ({"size": "huge"}, {"quality": "best"}):
        assert tool_parts(client.message(chat, client.send(chat, call(**bad))))[0]["status"] == "error"


def test_several_pictures_for_one(editing, forge):
    client, chat, message = editing
    tall = client.call(
        "POST", "/api/attachments", {"name": "hat.png", "data": base64.b64encode(png((9, 9, 9), (200, 400))).decode()}
    )
    message = client.send(chat, "a hat", attachments=[tall])
    change(client, chat, message, pictures=["img:1", "img:2"], preset="k")
    assert sizes_in(forge.app.state.requests[-1]) == [(1248, 832), (496, 1008)]
    change(client, chat, message, pictures=["img:1", "img:2"], preset="a")
    assert sizes_in(forge.app.state.requests[-1]) == [(1248, 832), (1248, 832)]
    # A large photo needs no more memory than others, unless its own size is asked for.
    photo = client.call(
        "POST",
        "/api/attachments",
        {"name": "photo.png", "data": base64.b64encode(png((9, 90, 9), (2410, 1600))).decode()},
    )
    message = client.send(chat, "a photo", attachments=[photo])
    change(client, chat, message, pictures=["img:3", "img:3"], preset="k")
    assert sizes_in(forge.app.state.requests[-1]) == [(1264, 832), (1264, 832)]
    change(client, chat, message, pictures=["img:3"], preset="k", megapixels="source")
    assert sizes_in(forge.app.state.requests[-1]) == [(2416, 1600)]


def test_an_edit_that_cannot_be(editing, forge):
    client, chat, message = editing
    assert "no picture #forge:none-1" in change(client, chat, message, pictures=["forge:none-1"], ok=400)["error"]
    assert "no id of a picture" in change(client, chat, message, pictures=["C:/secret.png"], ok=400)["error"]
    other = client.new_chat()
    assert (
        "no picture #img:1" in change(client, other, client.send(other, "hi"), ok=400)["error"]
    )  # It belongs to the other chat.
    use = lambda *presets: client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": list(presets)}})  # noqa: E731
    use({**ANIMA, "edit_suffix": "<lora:Nothing:1>"})
    assert "no LoRA called Nothing" in change(client, chat, message)["note"]
    use(PLAIN)
    assert "No preset supports editing" in change(client, chat, message)["note"]
    use(KLEIN)
    state = forge.app.state
    before, scripts, options = len(state.requests), state.scripts, state.options
    try:
        state.scripts = []
        assert "cannot edit pictures with Flux.2 Klein yet" in change(client, chat, message)["note"]
        state.scripts, state.options = scripts, {}
        assert "cannot edit pictures" in change(client, chat, message)["note"] and len(state.requests) == before
        press(client, chat, message)  # An older Forge is not told what it does not know.
        assert not OFF.keys() & state.requests[-1]["override_settings"].keys()
    finally:
        state.scripts, state.options = scripts, options


def test_an_edit_runs_again_and_outlives_its_source(editing, forge):
    client, chat, message = editing
    extra = change(client, chat, message, "refuse this")
    assert extra["status"] == "error" and extra["again"]
    first = change(client, chat, message, id="car")
    second = change(client, chat, message, "and a roof box", ["forge:car-1"], id="car")
    client.call("DELETE", f"/api/messages/{message}/extras/{first['id']}/pictures/all")
    second = next(e for e in client.message(chat, message)["extras"] if e["id"] == second["id"])
    assert second["from"][0]["tag"] == "forge:car-1.1" and not second["from"][0]["url"] and second["images"]


def test_the_model_edits(editing, forge, requests):
    client, chat, message = editing

    def call(**args):
        return "call plugin_forge__edit_image " + json.dumps(
            {"title": "Blue car", "instruction": "make it blue", **args}
        )

    client.call("PATCH", "/api/plugins/forge", {"settings": {"default_edit": "k"}})
    message = client.send(chat, call(pictures=["#img:1"]), wait=False)
    part = wait_part(client, chat, message, "approval")
    assert "Blue car" in part["ask"]["text"] and part["ask"]["details"] == ["make it blue"] and part["ask"]["images"]
    preset = next(c for c in part["ask"]["controls"] if c["id"] == "preset")
    assert preset["default"] == "k" and [o["label"] for o in preset["options"]] == ["Drawn", "Photo"]
    client.call(
        "POST",
        f"/api/chats/{chat}/approve",
        {"call_id": part["call_id"], "decision": "once", "answers": {"way": "generate", "preset": "a"}},
    )
    part = wait_part(client, chat, message, "done")
    assert part["data"]["show"]["label"] == "forgeedit" and "<picture>#img:1</picture>" in part["data"]["show"]["text"]
    client.wait(chat)
    deadline = time.time() + 5
    while (
        not [e for e in client.message(chat, message)["extras"] or [] if e["status"] == "done"]
        and time.time() < deadline
    ):
        time.sleep(0.03)
    assert "AnimeEditV2" in forge.app.state.requests[-1]["prompt"]
    client.call("PATCH", "/api/plugins/forge", {"settings": {"direct": "Show the prompt"}})
    said = lambda **args: tool_parts(client.message(chat, client.send(chat, call(**args))))[0]  # noqa: E731
    assert (
        "There is no preset “Old” that can edit. There are: Drawn, Photo."
        in said(pictures=["img:1"], preset="Old", older=True)["result"]
    )
    assert (
        "<preset>k</preset>" in said(pictures=["img:1"], older=True)["data"]["show"]["text"]
    )  # The default for edits.
    assert "<preset>a</preset>" in said(pictures=["img:1"], preset="drawn", older=True)["data"]["show"]["text"]
    assert "no picture #img:9" in said(pictures=["img:9"])["result"]
    listed = tool_parts(client.message(chat, client.send(chat, "call plugin_forge__list_presets {}")))[0]["result"]
    assert (
        "- Old (SDXL), 1024 × 1024, 1:1\n- Drawn (Anima), 1024 × 1024, 1:1 [can edit pictures]\n- Photo (Flux.2 Klein), 1024 × 1024, 1:1: Real photos [can edit pictures, the default for edits]"
        in listed
    )


def test_the_model_goes_on_with_the_latest_picture(editing, forge):
    """“Give her a scarf”, then “Now make her jumper blue”: that is about the picture with the scarf."""
    client, chat, message = editing
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [KLEIN], "direct": "Generate"}})

    def said(tool="edit_image", **args):
        id = client.send(chat, f"call plugin_forge__{tool} " + json.dumps(args))
        return tool_parts(client.message(chat, id))[0]["result"], id

    def edit(title, pictures, instruction="change it", **more):
        text, id = said(title=title, pictures=pictures, instruction=instruction, **more)
        deadline = time.time() + 6
        while (
            (extras := client.message(chat, id)["extras"] or [])
            and extras[-1]["status"] == "running"
            and time.time() < deadline
        ):
            time.sleep(0.03)
        return text, (extras[-1] if extras else None)

    assert "- #img:1: attached by the user [the latest]" in said("last_pictures")[0]
    text, scarf = edit("Scarf", ["img:1"], "Give her a scarf")
    assert "wait_for_picture" in text and scarf["from"][0]["tag"] == "img:1"
    # The model that takes the first one again hears which one is meant (with # the user would have named it), and nothing is made.
    text, none = edit("Jumper", ["img:1"])
    assert none is None and f"Its newest version is #{scarf['tag']}.1 (“Scarf”)" in text
    _, jumper = edit("Jumper", ["latest"], "Make her jumper blue")
    assert [p["tag"] for p in jumper["from"]] == [f"{scarf['tag']}.1"]
    text = said("last_pictures")[0].splitlines()
    assert (
        text[1] == f"- #{jumper['tag']}.1: “Jumper”, edited from #{scarf['tag']}.1: Make her jumper blue [the latest]"
    )
    assert (
        text[2].endswith(f"Give her a scarf [changed since, now #{jumper['tag']}.1]")
        and text[3] == "- #img:1: attached by the user"
    )
    assert len(said("last_pictures", count=1)[0].splitlines()) == 2
    assert f"#{jumper['tag']}" in edit("Hat", ["img:1"])[0]  # Over both steps.
    _, old = edit("Hat", ["img:1"], older=True)
    assert old["from"][0]["tag"] == "img:1"
    # While one is being made, an older one is not taken in its place, neither by its own name nor as the latest.
    slow = client.send(
        chat,
        "call plugin_forge__edit_image "
        + json.dumps({"title": "Slow one", "pictures": ["latest"], "instruction": "endless"}),
    )
    source = client.message(chat, slow)["extras"][-1]["from"][0]["tag"]
    for name in ("latest", source, "img:1"):
        text, none = edit("Boots", [name])
        assert none is None and "“Slow one” (#forge:" in text and "call wait_for_picture" in text
    assert "“Slow one” (#forge:" in said("last_pictures")[0]
    client.call("POST", f"/api/messages/{slow}/extras/{client.message(chat, slow)['extras'][-1]['id']}/stop")
    assert re.search(
        "“Slow one” \\(#forge:[^)]+\\) was not finished: Stopped|Nothing is being made. The latest is #",
        said("wait_for_picture")[0],
    )
    # What the user attaches after that is the latest.
    photo = client.call(
        "POST", "/api/attachments", {"name": "b.png", "data": base64.b64encode(png((1, 200, 30), (300, 200))).decode()}
    )
    client.send(chat, "look", attachments=[photo])
    _, last = edit("New", ["latest"])
    assert last["from"][0]["tag"] == "img:2"


def test_the_guides_follow_the_presets(forged, requests, monkeypatch):
    from . import fake_lmstudio

    for name in fake_lmstudio.LOADED:  # Room for all the tools. A smaller model gets them on demand.
        monkeypatch.setitem(fake_lmstudio.LOADED, name, {"context_length": 32768})

    def told(*presets, **settings):
        forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": list(presets), **settings}})
        forged.send(forged.new_chat(), "hello")
        return requests[-1]["messages"][0]["content"], {
            t["function"]["name"].split("__")[-1]: t["function"]
            for t in requests[-1].get("tools") or []
            if "forge" in t["function"]["name"]
        }

    prompt, tools = told(PLAIN)
    assert (
        "Changing a picture" not in prompt
        and "“Old” (SDXL): comma-separated tags" in prompt
        and "Which preset" not in prompt
        and set(tools) == {"generate_image", "read_image_guide"}
    )
    prompt, tools = told(ANIMA)
    assert (
        "Changing a picture" in prompt
        and "“Drawn” (Anima): for drawn and realistic" in prompt
        and "Klein" not in prompt.replace("FLUX.2 Klein, and what", "")
        and set(tools)
        == {"generate_image", "read_image_guide", "edit_image", "last_pictures", "wait_for_picture", "view_picture"}
    )
    prompt, tools = told(ANIMA, KLEIN, default_preset="k")
    assert (
        "<preset>Photo</preset>" in prompt
        and "Then it is “Photo”, the user's default." in prompt
        and "These can edit: “Drawn”, “Photo”." in prompt
    )
    assert all(
        "preset" not in t["parameters"].get("properties", {})
        for name, t in tools.items()
        if name not in ("generate_image", "edit_image", "read_preset_guide")
    )
    assert (
        "“Photo” (Flux.2 Klein): Flowing sentences" in prompt
        and "else “Photo”" in prompt
        and "up to four pictures" in prompt
    )
    assert "list_presets" in prompt or "list_presets" in tools  # This model is so small that it gets them on demand.


def test_the_model_knows_whether_the_user_is_asked(monkeypatch):
    from plugins.forge import plugin as forge

    manifest = json.loads((Path(forge.__file__).parent / "plugin.json").read_text(encoding="utf-8"))
    values = {s["key"]: s.get("default") for s in manifest["settings"]}
    for presets in ([PLAIN], [ANIMA, KLEIN]):
        for direct, says in (
            ("Ask me", "The user is asked whether"),
            ("Generate", "It starts at once."),
            ("Generate and review", "asked to review"),
            ("Show the prompt", "nothing is made by the call"),
        ):
            now = {**values, "presets": presets, "direct": direct}
            new = {t["name"]: t["description"] for t in forge.tools(json.loads(json.dumps(manifest["tools"])), now)}
            assert says in new["generate_image"] and ("The user is asked whether" in new["generate_image"]) == (
                direct == "Ask me"
            )
            assert "edit_image" not in new or (says in new["edit_image"]) == (direct != "Ask me")
            assert ("start at once, without asking" in forge.told(manifest["ui"]["prompt"], now)) == direct.startswith(
                "Generate"
            )


def test_compact_and_full_details(forged, requests, monkeypatch):
    from plugins.forge import plugin as forge

    from . import fake_lmstudio

    for name in fake_lmstudio.LOADED:
        monkeypatch.setitem(fake_lmstudio.LOADED, name, {"context_length": 32768})

    def told(*presets, **settings):
        forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": list(presets), **settings}})
        forged.send(forged.new_chat(), "hello")
        found = {t["function"]["name"].split("__")[-1]: t["function"] for t in requests[-1].get("tools") or []}
        return requests[-1]["messages"][0]["content"], found.get(
            "read_image_guide", {"parameters": {"properties": {"chapter": {"enum": []}}}}
        )["parameters"]["properties"]["chapter"]["enum"]

    # Only what the user's own models need.
    assert told({k: v for k, v in PLAIN.items() if k != "kind"})[1] == [
        "general",
        "sdxl",
        "anima",
        "klein",
    ]  # It could be any.
    assert told(PLAIN)[1] == ["general", "sdxl"]
    assert told(ANIMA)[1] == ["general", "anima", "editing", "edit-models", "failed"]
    prompt, chapters = told(ANIMA, KLEIN)
    assert (
        "references" in chapters
        and "- anima: Anima: drawn and realistic" in prompt
        and "## Building any image prompt" not in prompt
        and "How to write the instruction" in prompt
    )
    limit = "Adult content is only ever about adults."
    assert prompt.count(limit) == 1  # In both, and with no preset.
    chat = forged.new_chat()

    def read(name):
        return tool_parts(
            forged.message(chat, forged.send(chat, f'call plugin_forge__read_image_guide {{"chapter": "{name}"}}'))
        )[0]["result"]

    assert "and photorealism**" in read("anima") and "There is no chapter “sdxl”. There are: general, anima" in read(
        "sdxl"
    )
    # All of it, each thing once, and no tool to look it up.
    prompt, chapters = told(ANIMA, KLEIN, details="Full")
    assert chapters == [] and "read_image_guide" not in prompt and "How to write the instruction" not in prompt
    assert (
        all(prompt.count(text) == 1 for name, (_, _, text) in forge.CHAPTERS.items() if name != "sdxl")
        and "## SDXL" not in prompt
    )
    assert (
        "“Drawn” (Anima): see its chapter below." in prompt
        and "```forgeedit" in prompt
        and "<!--" not in prompt
        and prompt.count(limit) == 1
    )
    manifest = json.loads((Path(forge.__file__).parent / "plugin.json").read_text(encoding="utf-8"))
    assert limit in manifest["prompt"] and limit in manifest["ui"]["prompt"]
    told(PLAIN, details="Compact")


def test_the_full_guide_is_read_on_demand(forged, requests):
    manual = (
        "# Characters\n\nWrite the name first, such as fox girl.\n\n# Light\n\nrim light works well.\n\n"
        + "\n\n".join(f"Line {n} " + "word " * 60 for n in range(60))
    )
    drawn = {**ANIMA, "guide": "Danbooru tags,\nartist first.", "manual": manual}

    def told(*presets):
        forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": list(presets)}})
        forged.send(forged.new_chat(), "hello")
        return requests[-1]["messages"][0]["content"], {
            t["function"]["name"].split("__")[-1] for t in requests[-1].get("tools") or []
        }

    prompt, tools = told(PLAIN)
    assert "guides for their presets" not in prompt and "read_preset_guide" not in tools
    prompt, tools = told({**PLAIN, "guide": "Short sentences"})
    assert "“Old”: Short sentences" in prompt and "read_preset_guide" not in prompt and "read_preset_guide" not in tools
    prompt, tools = told(PLAIN, drawn)
    assert (
        "“Drawn”: Danbooru tags, artist first. (full guide)" in prompt
        and "`read_preset_guide`" in prompt
        and "fox girl" not in prompt
    )

    chat = forged.new_chat()
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [PLAIN, {**drawn, "manual": "All of it"}]}})
    assert (
        "All of it"
        in tool_parts(
            forged.message(chat, forged.send(chat, 'call plugin_forge__read_preset_guide {"preset": "Drawn"}'))
        )[0]["result"]
    )

    def read(**args):
        from plugins.forge import plugin as forge

        try:
            return forge.tool(
                SimpleNamespace(tool="read_preset_guide", args=args, answers={}, settings={"presets": [PLAIN, drawn]})
            ).text
        except forge.PluginError as error:
            return str(error)

    first = read(preset="drawn")
    assert "Write the name first" in first and "Part 1 of 3. Go on with part 2" in first and "Line 59" not in first
    assert "Line 59" in read(preset="Drawn", part=99) and "This is the end" in read(preset="Drawn", part=3)
    found = read(preset="Drawn", find="RIM light")
    assert "# Light\n\nrim light works well." in found and "Characters" not in found and "Part" not in found
    assert "Nothing in the guide" in read(preset="Drawn", find="spaceship") and "There is no preset" in read(
        preset="Old"
    )


def test_limits_and_settings_from_a_file(forged):
    long = {**PLAIN, "guide": "x" * 257}
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [long]}}, expect=400)
    # From a file, only what does not fit stays out.
    after = forged.call(
        "PATCH",
        "/api/plugins/forge",
        {
            "fit": True,
            "settings": {"presets": [{**long, "from_the_future": 1}, 5], "steps": "many", "width": 768, "unknown": 1},
        },
    )
    values = next(p for p in after["plugins"] if p["id"] == "forge")["values"]
    assert values["presets"] == [PLAIN] and values["width"] == 768 and values["steps"] != "many"


def test_the_default_preset(forged, forge):
    chat, message = reply_with(forged, PROMPT)
    forged.call(
        "PATCH",
        "/api/plugins/forge",
        {
            "settings": {
                "presets": [{"id": "x", "name": "X", "steps": 11}, {"id": "y", "name": "Y", "steps": 12}],
                "default_preset": "y",
            }
        },
    )
    press(forged, chat, message)
    assert forge.app.state.requests[-1]["steps"] == 12
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"default_preset": "gone"}})
    press(forged, chat, message)
    assert forge.app.state.requests[-1]["steps"] == 11


def test_a_workspace_picks_a_preset_and_no_address(forged, forge):
    presets = [
        {"id": "x", "name": "X", "steps": 11},
        {"id": "y", "name": "Y", "steps": 12},
        {"id": "z", "name": "Z", "steps": 13},
    ]
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": presets, "default_preset": "x"}})
    made = forged.call("POST", "/api/workspaces", {"name": "Art"}, expect=201)["workspaces"]
    art = next(w["id"] for w in made if w["name"] == "Art")
    chat, message = reply_with(forged, PROMPT)
    for bad in (
        "x",
        {"model": 5},
        {"plugins": {"forge": "y"}},
        {"plugins": {"forge": {"default_preset": 5}}},
        {"other": 1},
    ):
        forged.call("PATCH", f"/api/workspaces/{art}", {"defaults": bad}, expect=400)
    forged.call(
        "PATCH",
        f"/api/workspaces/{art}",
        {"defaults": {"plugins": {"forge": {"default_preset": "y", "url": "http://127.0.0.1:1", "steps": "99"}}}},
    )
    steps = lambda: (press(forged, chat, message), forge.app.state.requests[-1]["steps"])[1]  # noqa: E731
    assert steps() == 11
    forged.call("PATCH", f"/api/chats/{chat}", {"workspace_id": art})  # It gets those of the place it is in.
    assert steps() == 12  # And it arrived, so the address is still the general one.
    values = next(p for p in forged.call("GET", f"/api/plugins?chat={chat}")["plugins"] if p["id"] == "forge")["values"]
    assert values["default_preset"] == "y" and values["url"].endswith(f":{forge.port}/") and values["steps"] != 99
    forged.call("PATCH", f"/api/plugins/forge?chat={chat}", {"settings": {"default_preset": "z"}})
    assert steps() == 13
    forged.call("PATCH", f"/api/plugins/forge?chat={chat}", {"settings": {"default_preset": None}})
    forged.call("PATCH", f"/api/workspaces/{art}", {"defaults": None})
    assert steps() == 11


def test_presets_that_are_off_in_a_chat(forged, forge, requests, monkeypatch):
    from . import fake_lmstudio

    for name in fake_lmstudio.LOADED:
        monkeypatch.setitem(fake_lmstudio.LOADED, name, {"context_length": 131072})
    forged.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"presets": [PLAIN, ANIMA, KLEIN], "default_preset": "a", "direct": "Show the prompt"}},
    )
    chat, other = forged.new_chat(), forged.new_chat()
    here = f"/api/plugins/forge?chat={chat}"

    def told(where):
        forged.send(where, "hello")
        tools = {t["function"]["name"].split("__")[-1]: t["function"] for t in requests[-1]["tools"]}
        return requests[-1]["messages"][0]["content"], tools

    names = lambda tools, name: tools[name]["parameters"]["properties"]["preset"]["enum"]  # noqa: E731
    everything = told(other)
    assert names(everything[1], "generate_image") == ["Old", "Drawn", "Photo"]

    forged.call("PATCH", here, {"settings": {"presets_off": ["a"]}})
    prompt, tools = told(chat)
    assert names(tools, "generate_image") == ["Old", "Photo"] and "Drawn" not in prompt and "Drawn" not in str(tools)
    assert told(other)[0] == everything[0]  # Only in this chat.

    call = lambda tool, **args: tool_parts(  # noqa: E731
        forged.message(chat, forged.send(chat, f"call plugin_forge__{tool} " + json.dumps(args)))
    )[0]
    picture = {"title": "Cat", "positive": "a cat"}
    assert "turned off the preset “Drawn”" in call("generate_image", **picture, preset="Drawn")["result"]
    # The default is off, so it is the first of those that are left.
    assert "<preset>p</preset>" in call("generate_image", **picture)["data"]["show"]["text"]
    assert "Drawn" not in call("list_presets")["result"]

    forged.call("PATCH", here, {"settings": {"presets_off": [p["id"] for p in (PLAIN, ANIMA, KLEIN)]}})
    prompt, tools = told(chat)
    assert not any(f"“{n}”" in prompt for n in ("Old", "Drawn", "Photo")) and "edit_image" not in tools

    forged.call("PATCH", here, {"settings": {"presets_off": None}})
    assert told(chat)[0] == everything[0]
    forged.call("PATCH", here, {"settings": {"presets_off": [5]}}, expect=400)
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets_off": ["a"]}})  # Not for all chats.
    assert told(other)[0] == everything[0]


def test_the_model_of_a_workspace(client, requests):
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    home = client.call("GET", "/api/workspaces")["workspaces"][0]["id"]
    client.call("PATCH", f"/api/workspaces/{home}", {"defaults": {"model": "fake-noprefill"}})
    chat = client.call("POST", "/api/chats", {})["id"]
    client.send(chat, "hi")
    assert requests[-1]["model"] == "fake-noprefill"
    client.call("PATCH", f"/api/chats/{chat}", {"model": "fake-good"})
    client.send(chat, "again")
    assert requests[-1]["model"] == "fake-good"


def test_a_picture_goes_to_the_forge_of_its_chat(forged, forge):
    """Whatever is set elsewhere, and also when it is changed while the picture is made."""
    here, message = reply_with(forged, PROMPT)
    there, other = reply_with(forged, PROMPT)
    mine = f"http://127.0.0.1:{forge.port}/"
    forged.call("PATCH", f"/api/plugins/forge?chat={here}", {"settings": {"url": mine}})
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"url": "http://127.0.0.1:1/"}})
    assert press(forged, here, message)["status"] == "done"
    assert press(forged, there, other)["status"] != "done"  # That one has no address of its own.
    r = forged.http.post(
        f"/api/messages/{message}/plugin",
        json={
            "plugin": "forge",
            "action": "generate",
            "label": "imagegen.positive",
            "text": "a lighthouse at dusk, slow",
        },
        headers={"Origin": forged.base},
    )
    if r.status_code == 202:  # The text has to be in the message.
        while not forge.app.state.now:
            time.sleep(0.02)
        forged.call("PATCH", f"/api/plugins/forge?chat={here}", {"settings": {"url": None}})
        deadline = time.time() + 10
        while (extra := forged.message(here, message)["extras"][-1])["status"] == "running" and time.time() < deadline:
            time.sleep(0.02)
        assert extra["status"] == "done", extra


def test_forge_trips_when_it_is_stopped(editing, forge):
    client, chat, message = editing
    r = client.http.post(
        f"/api/messages/{message}/plugin",
        json={
            "plugin": "forge",
            "action": "edit",
            "source": "x",
            "title": "T",
            "text": "very slow, trips",
            "data": {},
            "pictures": ["img:1"],
        },
        headers={"Origin": client.base},
    ).json()
    while not forge.app.state.now:
        time.sleep(0.02)
    client.call("POST", f"/api/messages/{message}/extras/{r['extra']}/stop")
    while (extra := client.message(chat, message)["extras"][-1])["status"] == "running":
        time.sleep(0.02)
    assert extra["stopped"] and "refused" not in extra["note"]


def test_the_monitor_finds_forge_at_another_port(tmp_path):
    """Its venv only starts the Python that does the work, which is somewhere else."""
    from plugins.forge import plugin as forge
    from server.plugins import Look
    from server.programs import Process, Table

    home = tmp_path / "forge"
    (home / "modules_forge").mkdir(parents=True)
    (home / "launch.py").touch()
    table = Table(
        [
            Process(900001, 1, "python.exe", str(home / "venv" / "Scripts" / "python.exe"), 0, 1),
            Process(900002, 900001, "python.exe", str(tmp_path / "uv" / "python.exe"), 7, 2),
            Process(900003, 1, "python.exe", str(tmp_path / "other" / "venv" / "Scripts" / "python.exe"), 9, 1),
        ]
    )
    found = forge.monitor(Look({"url": "http://127.0.0.1:1", "folder": ""}, table))
    assert {p.pid for p in found.programs[0].processes} == {900001, 900002} and "port 1" in found.note
    assert not forge.monitor(Look({"url": "http://192.168.1.5:7860", "folder": ""}, table)).programs[0].running


def edit_asked(client, chat, **args):
    message = client.send(
        chat,
        "call plugin_forge__edit_image " + json.dumps({"title": "Hat", "instruction": "add a hat", **args}),
        wait=False,
    )
    return message, wait_part(client, chat, message, "approval")


def decide(client, chat, part, **answers):
    client.call(
        "POST", f"/api/chats/{chat}/approve", {"call_id": part["call_id"], "decision": "once", "answers": answers}
    )
    client.wait(chat)


def test_edits_need_not_be_asked_about_again(editing, forge):
    client, chat, message = editing

    def direct(of=""):
        return next(p for p in client.call("GET", f"/api/plugins{of}")["plugins"] if p["id"] == "forge")["values"][
            "direct"
        ]

    message, part = edit_asked(client, chat, pictures=["img:1"])
    again = next(c for c in part["ask"]["controls"] if c["id"] == "access")
    assert again["default"] == "again" and [o["value"] for o in again["options"]] == ["again", "chat", "always"]
    decide(client, chat, part, way="show", access="again")
    assert direct() == "Ask me"
    message, part = edit_asked(client, chat, pictures=["img:1"])
    decide(client, chat, part, way="show", access=["chat"])
    assert (
        client.state(chat)["chat"]["overrides"]["plugins"]["forge"]["settings"] == {"direct": "Show the prompt"}
        and direct() == "Ask me"
    )
    client.send(
        chat,
        "call plugin_forge__edit_image "
        + json.dumps({"title": "Hat", "instruction": "add a hat", "pictures": ["img:1"]}),
    )  # Ends by itself.
    # In every chat. What this chat had of its own goes, so the last choice counts here too.
    other = client.new_chat()
    photo = client.call(
        "POST", "/api/attachments", {"name": "b.png", "data": base64.b64encode(png((1, 200, 30), (300, 200))).decode()}
    )
    client.send(other, "look", attachments=[photo])
    message, part = edit_asked(client, other, pictures=["img:1"])
    decide(client, other, part, way="generate", access=["always"])
    assert direct() == "Generate" and "plugins" not in client.state(other)["chat"]["overrides"]


def test_the_user_picks_the_picture_the_model_is_not_sure_of(editing, forge):
    client, chat, message = editing
    photo = client.call(
        "POST", "/api/attachments", {"name": "b.png", "data": base64.b64encode(png((1, 200, 30), (300, 200))).decode()}
    )
    client.send(chat, "look", attachments=[photo])
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"presets": [KLEIN], "direct": "Generate"}}
    )  # Also when nothing else is asked.
    for args in ({"pictures": ["ask"]}, {}):
        message, part = edit_asked(client, chat, **args)
        [which] = part["ask"]["controls"]
        assert (
            which["id"] == "picture"
            and [o["label"] for o in which["options"] if "img" in o["label"]] == ["#img:2", "#img:1"]
            and which["default"] == which["options"][0]["value"]
        )
        decide(client, chat, part, picture=["img:1"])
        assert "<picture>#img:1</picture>" in tool_parts(client.message(chat, message))[0]["data"]["show"]["text"]
    message, part = edit_asked(client, chat, pictures=["img:2", "ask"])
    decide(client, chat, part, picture=["img:1"])
    assert "<picture>#img:2 #img:1</picture>" in tool_parts(client.message(chat, message))[0]["data"]["show"]["text"]


def test_only_who_may_makes_it_last(editing):
    from .test_users import share, visitor

    client, chat, message = editing
    bob = visitor(client, "Bob", computer=True)
    share(client, "chat", chat, bob, "interact")
    message, part = edit_asked(bob, chat, pictures=["img:1"])
    assert [o["value"] for o in next(c for c in part["ask"]["controls"] if c["id"] == "access")["options"]] == [
        "again",
        "chat",
    ]

    def say(access, expect):
        return bob.call(
            "POST",
            f"/api/chats/{chat}/approve",
            {"call_id": part["call_id"], "decision": "once", "answers": {"way": ["show"], "access": access}},
            expect=expect,
        )

    for form in (["chat"], "chat", ["always"], "always"):  # A list is what the page sends.
        say(form, 403)
    say(["again"], 200)
    bob.wait(chat)


def test_a_chat_does_not_wait_for_the_pictures_of_another(editing, forge):
    client, chat, _ = editing
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [KLEIN], "direct": "Generate"}})
    other = client.new_chat()
    client.call("PATCH", f"/api/chats/{other}", {"servers": client.state(chat)["chat"]["servers"]})
    busy = client.send(other, 'call plugin_forge__generate_image {"title": "Endless", "positive": "endless sea"}')
    tag = client.message(other, busy)["extras"][-1]["tag"]
    for args in ({}, {"pictures": [tag]}):
        began = time.monotonic()
        result = tool_parts(
            client.message(chat, client.send(chat, "call plugin_forge__wait_for_picture " + json.dumps(args)))
        )[0]["result"]
        assert time.monotonic() - began < 8 and "Endless" not in result, result
    assert client.message(other, busy)["extras"][-1]["status"] == "running"
    client.call("POST", f"/api/messages/{busy}/extras/{client.message(other, busy)['extras'][-1]['id']}/stop")


def test_the_model_waits_for_a_picture_and_looks_at_it(editing, forge, requests):
    """“Put a scarf on her” is still being made when “Change her shirt to dark ivory green” is sent."""
    client, chat, message = editing
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [KLEIN], "direct": "Generate"}})
    client.call("PATCH", "/api/settings", {"tool_timeout": 1})  # That is for tools that hang.

    def call(name, **args):
        return (
            id := client.send(chat, f"call plugin_forge__{name} " + json.dumps(args)),
            tool_parts(client.message(chat, id))[0],
        )

    scarf, _ = call("edit_image", title="Scarf", pictures=["img:1"], instruction="very slow scarf")
    _, waited = call("wait_for_picture")
    tag = client.message(chat, scarf)["extras"][-1]["tag"]
    assert waited["status"] == "done" and f"“Scarf” is finished: #{tag}.1, edited from #img:1" in waited["result"], (
        waited
    )
    _, seen = call("view_picture", pictures=[tag])
    assert seen["images"] and "What was changed in it: very slow scarf" in seen["result"]
    assert "data:image" in json.dumps(requests[-1]["messages"][-2:])  # The model has it.
    shirt, _ = call("edit_image", title="Shirt", pictures=[f"#{tag}"], instruction="dark ivory green")
    assert client.message(chat, shirt)["extras"][-1]["from"][0]["tag"] == f"{tag}.1"
    call("wait_for_picture")
    _, failed = call("edit_image", title="Bad", pictures=["latest"], instruction="very slow refuse this")
    assert "“Bad” (#forge:" in call("wait_for_picture")[1]["result"]
    assert "no picture #img:9" in call("view_picture", pictures=["img:9"])[1]["result"]
    # Only the one that is meant, whatever else is in the queue. The model knows its id from the start.
    first, said = call("edit_image", title="Boots", pictures=["latest"], instruction="slow boots")
    boots = client.message(chat, first)["extras"][-1]["tag"]
    assert f"queued as #{boots}." in said["result"] and f'["#{boots}"]' in said["result"]
    last, _ = call("generate_image", title="Endless", positive="endless sea")
    sea = client.message(chat, last)["extras"][-1]["tag"]
    assert f"(#{sea}) is still being made. Call wait_for_picture with that id" in call("last_pictures")[1]["result"]
    assert (
        f"(#{boots}) is still being made"
        in call("edit_image", title="Laces", pictures=[boots], instruction="laces")[1]["result"]
        or client.message(chat, first)["extras"][-1]["status"] == "done"
    )
    began = time.monotonic()
    _, got = call("wait_for_picture", pictures=[f"#{boots}"])
    assert (
        time.monotonic() - began < 10
        and f"“Boots” is finished: #{boots}.1" in got["result"]
        and f"“Endless” (#{sea}) is still being made" in got["result"]
    )
    assert "is finished" in call("wait_for_picture", pictures=[f"{boots}.1"])[1]["result"]  # It was before.
    assert "is not being made" in call("wait_for_picture", pictures=["forge:none-1"])[1]["result"]
    client.call("POST", f"/api/messages/{last}/extras/{client.message(chat, last)['extras'][-1]['id']}/stop")
    for _ in range(50):
        if client.message(chat, last)["extras"][-1]["status"] != "running":
            break
        time.sleep(0.1)
    # Stopping the reply ends the waiting, and not the picture.
    going, _ = call("edit_image", title="On", pictures=["latest"], instruction="very slow")
    client.send(chat, "call plugin_forge__wait_for_picture {}", wait=False)
    time.sleep(0.5)
    client.call("POST", f"/api/chats/{chat}/stop")
    client.wait(chat)
    assert client.message(chat, going)["extras"][-1]["status"] == "running"
    client.call("POST", f"/api/messages/{going}/extras/{client.message(chat, going)['extras'][-1]['id']}/stop")


def test_several_pictures_of_one_edit(editing, forge):
    """The button was pressed three times: none of the three is newer than the others, so the user picks."""
    client, chat, message = editing
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [KLEIN], "direct": "Generate"}})
    tags = [change(client, chat, message, "a red scarf", id="scarf")["tag"] for _ in range(3)]
    assert tags == ["forge:scarf-1", "forge:scarf-1.2", "forge:scarf-1.3"]

    def said(name, **args):
        return tool_parts(client.message(chat, client.send(chat, f"call plugin_forge__{name} " + json.dumps(args))))[0]

    assert said("last_pictures")["result"].count("[the latest]") == 3
    assert (
        "several new versions: #forge:scarf-1.1, #forge:scarf-1.2, #forge:scarf-1.3"
        in said("edit_image", title="Hat", instruction="hat", pictures=["img:1"])["result"]
    )
    assert len(said("view_picture", pictures=["latest"])["images"]) == 3
    _, part = edit_asked(client, chat, pictures=["latest"])
    [which] = part["ask"]["controls"]
    assert [o["value"] for o in which["options"]] == ["forge:scarf-1.3", "forge:scarf-1.2", "forge:scarf-1.1"]
    decide(client, chat, part, picture=["forge:scarf-1.1"])
    # One of them that the user named is taken as it is.
    result = said(
        "edit_image", title="Hat", instruction="hat", pictures=["#forge:scarf@1.2"]
    )  # Other ways to write it are understood.
    assert "<picture>#forge:scarf-1.2</picture>" in result["data"]["show"]["text"]


def test_a_picture_the_user_names_is_taken_as_it_is(editing, forge):
    """It was changed since, and the user names the old one all the same."""
    client, chat, message = editing
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [KLEIN], "direct": "Generate"}})
    old = change(client, chat, message, "a red scarf", id="scarf")["tag"] + ".1"
    newer = change(client, chat, message, "a hat", [old], id="hat")["tag"] + ".1"

    def edit(words, picture=old):
        return tool_parts(
            client.message(
                chat,
                client.send(
                    chat,
                    f"call plugin_forge__edit_image {json.dumps({'title': f'Blue{words}', 'instruction': 'blue', 'pictures': [picture]})}",
                ),
            )
        )[0]["result"]

    # The model alone: it hears of the newer one. The test names no picture with # here.
    assert f"#{old} was changed since" in edit("") and f"Its newest version is #{newer}" in edit("")
    assert "It is queued as" in edit(f", from #{old}")
    assert "was changed since" in edit(f", like #{newer}")  # Another one was named.


def test_many_pictures_of_one_run(editing, forge):
    client, chat, message = editing
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"presets": [{**PLAIN, "count": 10}, KLEIN], "direct": "Generate", "default_edit": "k"}},
    )

    def said(name, **args):
        return (
            id := client.send(chat, f"call plugin_forge__{name} " + json.dumps(args)),
            tool_parts(client.message(chat, id))[0],
        )[1]

    said("generate_image", id="fox", title="Fox", positive="a fox", preset="Old")
    waited = said("wait_for_picture")["result"]
    assert "#forge:fox-1.1 to #forge:fox-1.10 (10 pictures)" in (
        waited if "finished" in waited else said("last_pictures")["result"]
    )
    # The run is not a picture. Nothing is made, and the model hears how to go on.
    text = said("edit_image", title="Hat", instruction="hat", pictures=["forge:fox-1"])["result"]
    assert (
        text.startswith("Error: #forge:fox-1 made several pictures: #forge:fox-1.1 to #forge:fox-1.10 (10 pictures)")
        and "ask" in text
    )
    assert "made several pictures" in said("view_picture", pictures=["forge:fox-1"])["result"]
    assert "The latest are 10 pictures: #forge:fox-1.1 to" in said("view_picture", pictures=["latest"])["result"]
    seen = said("view_picture", pictures=["#forge:fox-1.7", "#forge:fox-1.10"])
    assert len(seen["images"]) == 2 and "Image 2: #forge:fox-1.10" in seen["result"]
    assert "At most four" in said("view_picture", pictures=[f"forge:fox-1.{n}" for n in range(1, 6)])["result"]
    lines = said("last_pictures")["result"].splitlines()
    assert lines[1].startswith("- #forge:fox-1.1 to #forge:fox-1.10 (10 pictures): “Fox”") and len(lines) == 3


def test_blocks_without_the_model(forged, forge, requests):
    client, before = forged, len(requests)
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [KLEIN]}})

    def typed(chat, text, expect=201, files=()):
        r = client.call(
            "POST",
            f"/api/chats/{chat}/send",
            {
                "text": text,
                "attachments": list(files),
                "command": {"plugin": "forge", "command": text.split()[0].split(":")[1]},
            },
            expect=expect,
        )
        return client.message(chat, r["message_id"])["parts"][0]["text"] if expect == 201 else r["error"]

    chat = client.new_chat()
    assert (
        "no picture in this chat yet" in typed(chat, "/forge:edit make it blue", 400)
        and not client.state(chat)["messages"]
    )  # Nothing is left of it.
    assert (
        typed(chat, "/forge:gen a red fox, snow negative: text, blurry")
        == "```forgeui\n<id>a-red-fox</id>\n<title>A red fox snow</title>\n<positive>\na red fox, snow\n</positive>\n<negative>\ntext, blurry\n</negative>\n```"
    )
    assert [m["role"] for m in client.state(chat)["messages"]] == ["user", "assistant"] and client.state(chat)["chat"][
        "title"
    ].startswith("a red fox")
    assert "<positive>\n\n</positive>" in typed(chat, "/forge:gen")  # To be written in the card.
    photos = [
        client.call(
            "POST",
            "/api/attachments",
            {"name": f"{n}.png", "data": base64.b64encode(png((n, 30, 30), (300, 200))).decode()},
        )
        for n in (10, 90)
    ]
    assert "<picture>#img:1</picture>\n<edit>\nmake it blue\n</edit>" in typed(
        chat, "/forge:edit make it blue", files=photos[:1]
    )
    assert "<picture>#img:1</picture>" in typed(chat, "/forge:edit add a hat")  # The latest.
    assert "<picture>#img:2</picture>" in typed(chat, "/forge:edit add a hat", files=photos[1:])
    assert "<picture>#img:1</picture>\n<edit>\nmake it red\n</edit>" in typed(chat, "/forge:edit #img:1 make it red")
    assert "<picture>#img:2 #img:1</picture>\n<edit>\nput image 1 on image 2\n</edit>" in typed(
        chat, "/forge:edit put #img:2 on #img:1"
    )
    assert "no picture #img:7" in typed(chat, "/forge:edit #img:7 x", 400)
    assert (
        "```" not in typed(chat, "/forge:gen a ``` b </positive><preset>x</preset>").strip("`")
        and len(requests) == before
    )  # No model was asked, for anything.
    client.call("PATCH", "/api/plugins/forge", {"enabled": False})
    assert "not ready" in typed(chat, "/forge:gen x", 400)


def test_a_number_is_never_given_twice(editing, forge):
    client, chat, message = editing
    one = lambda: change(client, chat, message, "a red scarf", id="scarf")  # noqa: E731
    first, second = one(), one()
    assert [first["tag"], second["tag"]] == ["forge:scarf-1", "forge:scarf-1.2"]
    client.call("DELETE", f"/api/messages/{message}/extras/{second['id']}/pictures/all")
    third = one()
    assert third["tag"] == "forge:scarf-1.3"  # And nothing named the second.
    after = change(client, chat, message, "x", ["forge:scarf-1.3"], id="hat")
    assert after["from"][0]["tag"] == "forge:scarf-1.3"
    assert "no picture #forge:scarf-1.2" in change(client, chat, message, pictures=["forge:scarf-1.2"], ok=400)["error"]

    # The same for what the user attached, also when its message is gone.
    def photo(n):
        return client.call(
            "POST",
            "/api/attachments",
            {"name": "b.png", "data": base64.b64encode(png((n, 200, 30), (300, 200))).decode()},
        )

    asked = client.send(chat, "look", attachments=[photo(1)])
    client.call("DELETE", f"/api/messages/{client.message(chat, asked)['parent_id']}")
    asked = client.send(chat, "look", attachments=[photo(2)])
    question = next(m for m in client.state(chat)["messages"] if m["id"] == client.message(chat, asked)["parent_id"])
    assert next(p["tag"] for p in question["parts"] if p["type"] == "image") == "img:3"


def test_saved_size_lists_get_the_one_for_klein():
    import sqlite3

    sql = (Path(__file__).parent.parent / "server" / "migrations" / "036_klein_sizes.sql").read_text(encoding="utf8")

    def after(sizes):
        c = sqlite3.connect(":memory:")
        c.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        given = {
            "forge": {"enabled": True, "settings": {"width": 640, **({"sizes": sizes} if sizes is not None else {})}}
        }
        c.execute("INSERT INTO settings VALUES ('plugins', ?), ('other', 'x')", (json.dumps(given),))
        c.executescript(sql)
        now = json.loads(c.execute("SELECT value FROM settings WHERE key = 'plugins'").fetchone()[0])
        assert now["forge"]["enabled"] is True and now["forge"]["settings"]["width"] == 640
        return now["forge"]["settings"].get("sizes")

    mine = {
        "id": "x",
        "name": "Mine",
        "kind": "SDXL",
        "sizes": [{"id": "s", "label": "One — 1:1", "width": 64, "height": 64}],
    }
    lists = after([mine])
    assert (
        lists[0] == mine
        and lists[1]["kind"] == "Flux.2 Klein"
        and {"id": "s13", "label": "Super Ultrawide — 32:9", "width": 1920, "height": 544} in lists[1]["sizes"]
    )
    own = [{**mine, "kind": "Flux.2 Klein"}]
    assert after(own) == own and after([]) == [] and after(None) is None


def test_a_picture_is_added_to_a_card(editing, forge):
    client, chat, message = editing
    photo = client.call(
        "POST", "/api/attachments", {"name": "hat.png", "data": base64.b64encode(png((9, 9, 200), (300, 200))).decode()}
    )
    tag = client.call("POST", f"/api/messages/{message}/pictures", {"picture": photo}, expect=201)["tag"]
    assert tag == "img:2"
    question = path_of(client.state(chat))[0]
    assert [p["tag"] for p in question["parts"] if p["type"] == "image"] == ["img:1", "img:2"] and question[
        "role"
    ] == "user"
    extra = change(client, chat, message, pictures=["img:1", tag], preset="k")
    assert [p["tag"] for p in extra["from"]] == ["img:1", "img:2"] and len(sizes_in(forge.app.state.requests[-1])) == 2
    for bad in ({"type": "text", "text": "x"}, {**photo, "url": "/api/media/none.png"}, None):
        client.call("POST", f"/api/messages/{message}/pictures", {"picture": bad}, expect=400)


def test_the_size_the_model_asked_for():
    """The same cases as in web/src/forgeUi.test.ts."""
    from plugins.forge.plugin import PluginError, by_scale, wished

    lists = [
        {
            "kind": "SDXL",
            "step": 64,
            "sizes": [
                {"label": "Square — 1:1", "width": 1024, "height": 1024},
                {"label": "Landscape — 16:9", "width": 1344, "height": 768},
                {"label": "Portrait — 2:3", "width": 832, "height": 1216},
            ],
        }
    ]
    at = lambda said, usual=(1024, 1024), most=4.2: wished(said, usual, lists, "SDXL", most)  # noqa: E731
    assert [
        at(s)
        for s in ("1280x1280", "1283 × 721 px", "widescreen", "16:9", "portrait", "Landscape", "3:2", "super-ultrawide")
    ] == [(1280, 1280), (1280, 720), (1344, 768), (1344, 768), (832, 1216), (1280, 832), (1280, 832), (1920, 512)]
    assert at("") is at("square") is at("portrait", (896, 1152)) is None
    lists[0]["sizes"].append({"label": "Phone wallpaper", "width": 640, "height": 1408})
    assert [
        at(s)
        for s in (
            "Landscape — 16:9",
            "landscape - 16:9, 1344 x 768",
            "Portrait – 2:3, 832 × 1216",
            "phone wallpaper",
            "Landscape - 3:2",
            "portrait 3:2",
        )
    ] == [(1344, 768), (1344, 768), (832, 1216), (640, 1408), (1280, 832), (832, 1216)]
    with pytest.raises(PluginError, match="Phone wallpaper"):
        at("tablet wallpaper")
    for bad, most in (("huge", 4.2), ("4096x4096", 4.2), ("20x20", 4.2), ("0:3", 4.2), ("1280x1280", 1)):
        with pytest.raises(PluginError):
            at(bad, most=most)
    size = {"width": 1344, "height": 768}
    assert by_scale({"width": 1024, "height": 1024, "hires_width": 1536, "hires_height": 1536}, size) == {
        "hires_width": 0,
        "hires_height": 0,
        "hires_scale": 1.5,
    }
    assert (
        by_scale({"width": 1024, "height": 1024, "hires_width": 2048}, size)["hires_scale"] == 2
        and by_scale({"hires_scale": 2}, size) == {}
    )


def test_the_model_knows_the_size_of_each_preset(forged, requests, monkeypatch):
    from . import fake_lmstudio

    for name in fake_lmstudio.LOADED:
        monkeypatch.setitem(fake_lmstudio.LOADED, name, {"context_length": 32768})
    from plugins.forge.plugin import ratio_of

    assert [
        ratio_of(*s)
        for s in ((1024, 1024), (832, 1216), (1680, 960), (960, 1680), (896, 1152), (1792, 512), (1000, 330))
    ] == ["1:1", "2:3", "16:9", "9:16", "4:5", "32:9", "3.03:1"]
    told = lambda: (forged.send(forged.new_chat(), "hello"), requests[-1])[1]  # noqa: E731
    presets = [
        {"id": "a", "name": "Drawn", "kind": "Anima", "width": 960, "height": 1680, "edit": True},
        {"id": "b", "name": "Old", "kind": "SDXL", "width": 1216, "height": 832, "about": "For drafts"},
    ]
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": presets, "default_preset": "a"}})
    sent = told()
    system, tools = (
        json.dumps(sent["messages"], ensure_ascii=False),
        {t["function"]["name"].split("__")[-1]: t["function"]["parameters"]["properties"] for t in sent["tools"]},
    )
    assert (
        "- Drawn [960 × 1680, 9:16]" in system
        and "- Old [1216 × 832, 3:2]: For drafts" in system
        and "it is made in “Recommended”" in system
    )
    assert tools["generate_image"]["size"]["description"].endswith("Without it: 960 × 1680, 9:16, from the preset.")
    assert (
        tools["generate_image"]["quality"]["enum"] == ["Draft", "Fast", "Recommended", "High", "Ultra"]
        and tools["edit_image"]["quality"]["enum"][-1] == "Source"
    )
    assert (
        "Landscape — 3:2; " in tools["generate_image"]["size"]["description"] and "The list: Square — 1:1; " in system
    )
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": presets[1:], "default_preset": ""}})
    assert "that of the preset, 1216 × 832, 3:2" in json.dumps(told()["messages"], ensure_ascii=False)


def test_a_picture_in_the_size_the_model_chose(forged, forge):
    forged.call(
        "PATCH",
        "/api/plugins/forge",
        {
            "settings": {
                "direct": "Generate",
                "presets": [
                    {
                        "id": "a",
                        "name": "A",
                        "kind": "SDXL",
                        "width": 832,
                        "height": 1216,
                        "hires": True,
                        "hires_width": 1664,
                        "hires_height": 2432,
                    }
                ],
            }
        },
    )
    chat = forged.new_chat()

    def call(**args):
        return "call plugin_forge__generate_image " + json.dumps({"title": "Tower", "positive": "a tower", **args})

    part = tool_parts(forged.message(chat, forged.send(chat, call(size="widescreen"))))[0]
    assert (
        "Its size is 1344 × 768, 16:9, before the hires fix." in part["result"]
        and "<size>widescreen</size>" in part["data"]["show"]["text"]
    )
    deadline = time.time() + 5
    while not forge.app.state.requests and time.time() < deadline:
        time.sleep(0.03)
    sent = forge.app.state.requests[-1]
    assert (sent["width"], sent["height"], sent["hr_resize_x"], sent["hr_scale"]) == (1344, 768, 0, 2)
    # The usual quality is that of the preset, and another one keeps the shape.
    for args, said, size in (
        ({}, "Its size is 832 × 1216, 2:3, from the preset, before", (832, 1216)),
        ({"quality": "Recommended"}, "from the preset", (832, 1216)),
        ({"quality": "draft"}, "Its size is 640 × 896", (640, 896)),
        ({"quality": "High", "size": "square"}, "Its size is 1280 × 1280, 1:1", (1280, 1280)),
        ({"quality": "High", "size": "1280x720"}, "Its size is 1280 × 720, 16:9", (1280, 720)),
    ):
        n = len(forge.app.state.requests)
        part = tool_parts(forged.message(chat, forged.send(chat, call(**args))))[0]
        assert said in part["result"], part["result"]
        deadline = time.time() + 5
        while len(forge.app.state.requests) == n and time.time() < deadline:
            time.sleep(0.03)
        assert (forge.app.state.requests[-1]["width"], forge.app.state.requests[-1]["height"]) == size
    n = len(forge.app.state.requests)
    part = tool_parts(forged.message(chat, forged.send(chat, call(quality="best"))))[0]
    assert part["status"] == "error" and "There are: Draft, Fast, Recommended, High, Ultra" in part["result"]
    part = tool_parts(forged.message(chat, forged.send(chat, call(size="9000x9000"))))[0]
    assert part["status"] == "error" and "not possible" in part["result"] and len(forge.app.state.requests) == n


def test_recommended_sizes(forged, forge):
    """The model is told the sizes of each preset. HR turns on the hires fix with what the preset has for it, also while it is off there."""
    preset = {
        "id": "a",
        "name": "A",
        "kind": "SDXL",
        "width": 832,
        "height": 1216,
        "hires": False,
        "hires_scale": 1.5,
        "denoising": 0.35,
        "upscaler": "Sharp",
        "recommended": ["544x868 HR", "3:2", "1288x766"],
    }

    def save(**more):
        forged.call(
            "PATCH", "/api/plugins/forge", {"settings": {"direct": "Generate", "presets": [{**preset, **more}]}}
        )
        values = next(p for p in forged.call("GET", "/api/plugins")["plugins"] if p["id"] == "forge")["values"]
        return values["presets"][0]

    bad = {"settings": {"presets": [{**preset, "recommended": ["as large as it goes"]}]}}
    forged.call("PATCH", "/api/plugins/forge", bad, expect=400)  # Not a size.
    assert save()["recommended"] == preset["recommended"]
    chat = forged.new_chat()

    def make(**args):
        n = len(forge.app.state.requests)
        said = json.dumps({"id": "tower", "title": "Tower", **args})
        part = tool_parts(forged.message(chat, forged.send(chat, f"call plugin_forge__generate_image {said}")))[0]
        deadline = time.time() + 5
        while len(forge.app.state.requests) == n and time.time() < deadline:
            time.sleep(0.03)
        return part, forge.app.state.requests[-1]

    part, sent = make(positive="a tower", size="544x868 HR")
    assert (sent["width"], sent["height"], sent["enable_hr"], sent["hr_scale"]) == (544, 872, True, 1.5)
    assert (sent["denoising_strength"], sent["hr_upscaler"]) == (0.35, "Sharp")
    assert (
        "Its size is 544 × 872" in part["result"]
        and "before the hires fix" in part["result"]
        and "<size>544x868 HR</size>" in part["data"]["show"]["text"]
    )
    # The same picture with a change keeps it, since it is one of the recommended sizes.
    deadline = time.time() + 5
    while time.time() < deadline and forged.call("GET", f"/api/chats/{chat}/made")["items"][0]["status"] != "done":
        time.sleep(0.05)
    part, sent = make(**{"from": "latest"}, add="at night")
    assert (sent["width"], sent["height"], sent.get("enable_hr")) == (544, 872, True), part["result"]
    part, sent = make(positive="a mill", size="3:2")
    assert (sent["width"], sent["height"], "enable_hr" in sent) == (1216, 832, False)
    part, sent = make(positive="a mill", size="HR")
    assert (sent["width"], sent["height"], sent["enable_hr"]) == (832, 1216, True)
    part, sent = make(positive="a barn", sets=[{"size": "portrait"}, {"size": "544x868 HR"}])
    assert part["result"].count("before the hires fix") == 1
    told = json.dumps(forged.call("GET", f"/api/chats/{chat}/context"), ensure_ascii=False)
    assert "- A: 544x868 HR, 3:2, 1288x766" in told


def where(client, chat):
    """The folders of the pictures of a chat, the newest last."""
    items = [i for i in client.call("GET", "/api/library")["items"] if i["chat_id"] == chat]
    return [i["path"].rsplit("/", 1)[0] for i in sorted(items, key=lambda i: i["created_at"])]


def test_each_chat_has_its_own_folder_in_the_library(forged, forge, monkeypatch):
    monkeypatch.setitem(forge.app.state._state, "varied", True)  # The Library has each picture only once.

    def picture(chat, message):
        before = len(where(forged, chat))
        start(forged, message, "tower" + "s" * len(shelf(forged)))
        until(lambda: len(where(forged, chat)) > before)
        return where(forged, chat)[-1]

    a, in_a = reply_with(forged, "Here")
    b, in_b = reply_with(forged, "Here")
    for chat in (a, b):
        forged.call("PATCH", f"/api/chats/{chat}", {"title": "A car / at night"})
    assert picture(a, in_a) == f"Forge/A car at night-{a[:6]}"
    assert picture(b, in_b) == f"Forge/A car at night-{b[:6]}"
    # It stays with it, whatever is renamed.
    forged.call("PATCH", f"/api/chats/{a}", {"title": "Something else"})
    assert picture(a, in_a) == f"Forge/A car at night-{a[:6]}"
    forged.call("PATCH", "/api/library/folders", {"path": f"Forge/A car at night-{a[:6]}", "to": "Cars"})
    assert picture(a, in_a) == "Cars"


def test_the_folder_can_follow_the_mount_and_the_folders(forged, forge, monkeypatch, tmp_path):
    monkeypatch.setitem(forge.app.state._state, "varied", True)
    (tmp_path / "devel").mkdir()
    at = "/api/workspaces/default"
    mount = forged.call("POST", f"{at}/mounts", {"path": str(tmp_path / "devel")})["id"]
    outer = forged.call("POST", f"{at}/folders", {"name": "Code", "mount_id": mount})["id"]
    inner = forged.call("POST", f"{at}/folders", {"name": "Terminal App", "parent_id": outer})["id"]

    def folder(template, **place):
        forged.call("PATCH", "/api/plugins/forge", {"settings": {"library_folder": template}})
        chat, message = reply_with(forged, "Here")
        forged.call("PATCH", f"/api/chats/{chat}", {"title": "Mine", **place})
        start(forged, message, "tower" + "s" * len(shelf(forged)))
        until(lambda: where(forged, chat))
        return where(forged, chat)[0]

    assert folder("{mount}/{folder}/{chat}", folder_id=inner) == "devel/Code/Terminal App/Mine"
    assert folder("Forge/{mount}/{folder}/{mount}-{chat}") == "Forge/Mine"  # In neither.
    # What cannot be a folder does not lose the picture.
    assert folder("../{chat}") == folder("") == folder("{folder}") == "Forge"
