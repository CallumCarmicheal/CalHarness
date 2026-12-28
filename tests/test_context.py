"""The fixed start of the prompt, turn context, local images and saved form values."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from server import context
from server.config import DEFAULT_SETTINGS
from server.images import Refused, find_image
from server.prompt import build_messages

from .conftest import path_of, text_of
from .tool_helpers import allow, fake_server  # noqa: F401

AT = datetime(2026, 12, 26, 14, 5, tzinfo=timezone(timedelta(hours=1)))
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


def on(client, **settings):
    client.call("PATCH", "/api/settings", {"ui_mode": "auto", "turn_context": True, **settings})


def system_of(request: dict) -> str:
    first = request["messages"][0]
    return first["content"] if first["role"] == "system" else ""


# --- the fixed start ------------------------------------------------------


def test_bare_chat_sends_nothing_extra(client, requests):
    chat = client.new_chat()
    client.send(chat, "hello")
    assert requests[-1]["messages"] == [{"role": "user", "content": "hello"}]
    client.call("PATCH", f"/api/chats/{chat}", {"system_prompt": "You are a pirate."})
    client.send(chat, "again")
    assert system_of(requests[-1]) == "You are a pirate."


def test_every_request_extends_the_previous_one(client, requests):
    on(client, system_prompt="Be brief.")
    chat = client.new_chat()
    for text in ("one", "two", "three"):
        client.send(chat, text)
    first, second, third = (r["messages"] for r in requests[-3:])
    assert second[: len(first)] == first and third[: len(second)] == second
    system = system_of(requests[-1])
    assert system.index("chat app") < system.index("openui-lang") < system.index("Be brief.")
    assert system.endswith("## Instructions from the user\n\nBe brief.") and "{{MODE}}" not in system


def test_ui_mode_per_chat_and_prompt_size(client, requests):
    on(client)
    sizes = {}
    for mode in ("auto", "always", "off"):
        client.send(client.new_chat(ui_mode=mode), "hi")
        sizes[mode] = system_of(requests[-1])
    assert "every final reply as exactly one" in sizes["always"] and "ordinary answers" in sizes["auto"]
    assert "openui" not in sizes["off"].lower()
    client.call("PATCH", "/api/settings", {"openui_prompt": "full"})
    client.send(client.new_chat(), "hi")
    assert len(system_of(requests[-1])) > 2 * len(sizes["auto"])
    client.call("PATCH", f"/api/chats/{client.new_chat()}", {"ui_mode": "sideways"}, expect=400)


def test_a_changed_start_is_reported_once(client):
    on(client)
    chat = client.new_chat()
    first = client.send(chat, "one")
    assert "context_changed" not in client.message(chat, first)["usage"]
    client.call("PATCH", f"/api/chats/{chat}", {"ui_mode": "off", "system_prompt": "New"})
    second, third = client.send(chat, "two"), client.send(chat, "three")
    assert client.message(chat, second)["usage"]["context_changed"] == [
        "OpenUI instructions",
        "Live HTML and SVG",
        "Your system prompt",
    ]
    assert "context_changed" not in client.message(chat, third)["usage"]


# --- turn context ---------------------------------------------------------


def test_time_is_repeated_only_when_it_is_news():
    settings = {**DEFAULT_SETTINGS, "turn_context": True}
    first = context.turn_context(settings, [], AT)
    assert first[0]["text"] == "Date and time: Saturday 26 December 2026, 14:05 (UTC+01:00)"
    path = [{"role": "user", "parts": first + [{"type": "text", "text": "hi"}]}]
    assert context.turn_context(settings, path, AT + timedelta(minutes=59)) == []
    assert context.turn_context(settings, path, AT + timedelta(minutes=61))
    late = AT.replace(hour=23, minute=50)
    path[0]["parts"][0] = context.turn_context(settings, [], late)[0]
    assert context.turn_context(settings, path, late + timedelta(minutes=20))  # A new day.
    assert context.turn_context({**settings, "turn_context": False}, [], AT) == []


def test_turn_context_reaches_the_model_and_can_be_turned_off(client, requests):
    on(client)
    chat = client.new_chat()
    client.send(chat, "one")
    client.send(chat, "two")
    sent = [m["content"] for m in requests[-1]["messages"] if m["role"] == "user"]
    assert (
        sent[0].startswith("<context>\nDate and time: ") and sent[0].endswith("</context>\n\none") and sent[1] == "two"
    )
    on(client, turn_context=False)
    client.send(chat, "three")
    assert "<context>" not in str(requests[-1]["messages"])


def test_editing_keeps_one_time_stamp(client, requests):
    on(client)
    chat = client.new_chat()
    client.send(chat, "one")
    user = path_of(client.state(chat))[0]
    client.call("PATCH", f"/api/messages/{user['id']}", {"texts": {"1": "changed"}, "regenerate": True})
    parts = path_of(client.wait(chat))[0]["parts"]
    assert [p["type"] for p in parts] == ["context", "text"] and parts[1]["text"] == "changed"


def test_button_context_is_kept_even_with_facts_off():
    path = [
        {
            "role": "user",
            "parts": [
                {"type": "context", "at": 1, "text": "time"},
                {"type": "context", "text": "row 7"},
                {"type": "text", "text": "Open"},
            ],
        }
    ]
    assert build_messages(path, "", True)[0]["content"].count("<context>") == 2
    assert build_messages(path, "", False)[0]["content"] == "<context>\nrow 7\n</context>\n\nOpen"


def test_panel_shows_what_was_sent(client, requests):
    on(client, system_prompt="Be brief.")
    chat = client.new_chat()
    client.send(chat, "one", context="row 7")
    seen = client.call("GET", f"/api/chats/{chat}/context")
    assert [s["id"] for s in seen["sections"]] == ["basics", "openui", "live", "user"]
    assert all(s["text"] in system_of(requests[-1]) and s["tokens"] > 0 for s in seen["sections"])
    assert {k: v for k, v in seen["messages"][0].items() if k != "tokens"} == requests[-1]["messages"][
        1
    ] and "row 7" in seen["messages"][0]["content"]
    assert seen["last_prompt_tokens"] == path_of(client.state(chat))[-1]["usage"]["prompt_tokens"] > 42


# --- form values ----------------------------------------------------------


def test_form_values_are_saved_per_block(start_app):
    client = start_app()
    chat = client.new_chat()
    reply = client.send(chat, "hello")
    url = f"/api/messages/{reply}/form-state"
    client.call("PUT", url, {"block": "0.1", "state": {"trip": {"city": {"value": "Paris"}}}})
    client.call("PUT", url, {"block": "0.3", "state": {"x": 1}})
    client.call("PUT", url, {"block": "0.3", "state": {"x": "y" * 300_000}}, expect=413)
    client.call("PUT", url, {"block": "0.3"}, expect=400)
    client.served.stop()
    message = start_app().message(chat, reply)
    assert message["form_state"] == {"0.1": {"trip": {"city": {"value": "Paris"}}}, "0.3": {"x": 1}}
    assert text_of(message) == "You said: hello"


# --- images from disk -----------------------------------------------------


def test_images_only_from_allowed_folders(client, tmp_path):
    allowed, other = tmp_path / "My Pics", tmp_path / "My Pics private"
    for folder in (allowed, other):
        folder.mkdir()
        (folder / "a (1).png").write_bytes(PNG)
    (allowed / "notes.txt").write_text("secret")
    (allowed / "page.svg").write_text("<svg/>")
    client.call("PATCH", "/api/settings", {"image_folders": [str(allowed)]})

    def get(path):
        return client.http.get("/api/local-image", params={"path": str(path)})

    good = get(allowed / "a (1).png")
    assert good.status_code == 200 and good.content == PNG and good.headers["content-type"] == "image/png"
    assert get((allowed / "a (1).png").as_posix()).status_code == 200
    for bad in (
        other / "a (1).png",
        allowed / ".." / other.name / "a (1).png",
        allowed / "notes.txt",
        allowed / "page.svg",
        allowed / "missing.png",
        allowed,
        "a (1).png",
        "",
        r"\\evil\share\a.png",
        r"\\?\C:\a.png",
        "C:/a\0.png",
    ):
        assert get(bad).status_code == 404, bad
    client.call("PATCH", "/api/settings", {"image_folders": ["Pictures"]}, expect=400)


def test_network_paths_are_refused_before_they_are_opened(monkeypatch, tmp_path):
    monkeypatch.setattr("pathlib.Path.resolve", lambda *a, **k: pytest.fail("opened the path"))
    with pytest.raises(Refused):
        find_image(r"\\evil\share\a.png", [str(tmp_path)])


def test_a_link_out_of_the_folder_is_refused(tmp_path):
    inside, outside = tmp_path / "in", tmp_path / "out"
    inside.mkdir(), outside.mkdir()
    (outside / "a.png").write_bytes(PNG)
    try:
        (inside / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        import _winapi

        _winapi.CreateJunction(str(outside), str(inside / "link"))
    with pytest.raises(Refused):
        find_image(str(inside / "link" / "a.png"), [str(inside)])


def test_the_size_is_told_while_a_reply_is_written(client):
    chat = client.new_chat()
    client.send(chat, "slow story", wait=False)
    sizes, state = [], None
    for event in client.events(chat, lambda e: e["type"] == "state" and not e["running"]):
        if event["type"] == "size":
            sizes.append(event["size"])
            state = state or client.state(chat)["messages"][-1]
    assert state["size"]["context_length"] == 8192  # Also for someone who opens the chat now.
    assert len(sizes) >= 3 and [s["exact"] for s in sizes] == [False] * (len(sizes) - 1) + [True]
    assert all(a["tokens"] < b["tokens"] for a, b in zip(sizes[:-1], sizes[1:-1]))
    usage = client.state(chat)["messages"][-1]["usage"]
    assert sizes[-1]["tokens"] == usage["prompt_tokens"] + usage["completion_tokens"]
    assert "size" not in client.state(chat)["messages"][-1]


def test_the_size_grows_with_tool_results(fake_server):  # noqa: F811
    allow(fake_server, "big")
    chat = fake_server.new_chat()
    fake_server.send(chat, 'call fake__big {"length": 6000}', wait=False)
    sizes = [
        e["size"]
        for e in fake_server.events(chat, lambda e: e["type"] == "state" and not e["running"])
        if e["type"] == "size"
    ]
    assert max(s["tokens"] for s in sizes) - sizes[0]["tokens"] > 1000
