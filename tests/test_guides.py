"""Guides the model looks up, and results that notes only name."""

from __future__ import annotations

import json

from .conftest import path_of
from .test_context import on

READ = "guides__read"


def test_the_model_looks_up_what_the_short_instructions_leave_out(client, requests):
    on(client, ui_mode="auto")
    client.call("PATCH", "/api/servers/guides", {"enabled": True})
    chat = client.new_chat()
    client.send(chat, f'call {READ} {{"topics": ["visual-charts", "none"]}}')
    first, second = requests[-2], requests[-1]
    assert (
        f"first call {READ}" in first["messages"][0]["content"]
        and "OverviewCardBlock" not in first["messages"][0]["content"]
    )
    [tool] = first["tools"]
    assert (
        tool["function"]["name"] == READ and "- visual-cards: Visual replies: cards" in tool["function"]["description"]
    )
    assert (
        first["messages"][0] == second["messages"][0] and first["tools"] == second["tools"]
    )  # So what was read before counts still.
    result = second["messages"][-1]["content"]
    assert "RadialChart(" in result and "OverviewCardBlock(" not in result and "Input(" not in result
    [part] = [p for p in path_of(client.state(chat))[-1]["parts"] if p["type"] == "tool"]
    assert (part["status"], part["again"]) == ("done", "guide: visual-charts")  # Nobody was asked.

    client.send(chat, f'call {READ} {{"topics": ["none"]}}')
    assert "There is no such guide. Topics: visual-cards" in requests[-1]["messages"][-1]["content"]


def test_only_where_it_is_of_use(client, requests):
    on(client, ui_mode="auto")
    chat = client.new_chat()
    client.send(chat, "hello")  # The tool is off, so the text does not name it.
    assert "{{" not in requests[-1]["messages"][0]["content"] and READ not in json.dumps(requests[-1])
    client.call("PATCH", "/api/servers/guides", {"enabled": True})
    for change in ({"openui_prompt": "full"}, {"openui_prompt": "compact", "ui_mode": "off"}):
        client.call("PATCH", "/api/settings", change)
        client.send(chat, "hello")
        assert READ not in json.dumps(requests[-1])


def test_notes_only_name_a_guide():
    from server.compaction import note, pin_parts

    call = {
        "type": "tool",
        "name": READ,
        "args": {},
        "result": "A long guide",
        "status": "done",
        "again": "guide: visual-cards",
    }
    path = [
        {"id": "a", "role": "user", "parts": [{"type": "text", "text": "hi"}]},
        {
            "id": "b",
            "role": "assistant",
            "parts": [call, call, {"type": "text", "text": "Done."}],
            "compact": {"text": "They said hi."},
        },
    ]
    text = note(path)["text"]
    assert text.count("guide: visual-cards (guides__read)") == 1 and "A long guide" not in text
    assert "A long guide" not in str(pin_parts([(2, path[1])]))
