"""Settings that differ in one chat."""

from __future__ import annotations

from .conftest import path_of


def patch(client, path, body):
    return client.http.patch(path, json=body, headers={"Origin": client.base}).status_code


def test_a_chat_goes_its_own_way(client, requests):
    client.call("PATCH", "/api/settings", {"turn_context": True, "sampling": {"temperature": 0.4, "top_k": 7}})
    chat, other = client.new_chat(), client.new_chat()
    client.call(
        "PATCH",
        f"/api/chats/{chat}",
        {"overrides": {"turn_context": False, "max_steps": 3}, "sampling": {"temperature": 1.1}},
    )
    client.send(chat, "hello")
    assert "Date and time" not in str(requests[-1]["messages"]) and (
        requests[-1]["temperature"],
        requests[-1]["top_k"],
    ) == (1.1, 7)
    client.send(other, "hello")
    assert "Date and time" in str(requests[-1]["messages"]) and requests[-1]["temperature"] == 0.4
    # Changes are added to the others, and None goes back to the general setting.
    changed = client.call("PATCH", f"/api/chats/{chat}", {"overrides": {"turn_context": None, "suggestions": False}})
    assert changed["overrides"] == {"max_steps": 3, "suggestions": False}
    branch = client.call("POST", f"/api/messages/{path_of(client.state(chat))[-1]['id']}/branch")
    assert branch["overrides"] == changed["overrides"]
    assert client.call("GET", "/api/settings")["max_steps"] == 20


def test_only_what_makes_sense_in_a_chat(client):
    chat = client.new_chat()
    for own in (
        {"lmstudio_url": "http://x"},
        {"image_folders": ["C:/"]},
        {"max_steps": 0},
        {"max_steps": True},
        {"summaries": 1},
        {"continue_mode": "x"},
        {"plugins": {"forge": {"enabled": True}}},
        [],
    ):
        assert patch(client, f"/api/chats/{chat}", {"overrides": own}) == 400, own
    for sampling in (
        {"temperature": "hot"},
        {"model": 1},
        {"top_k": True},
        {"top_k": 1.5},
        {"top_p": 1.2},
        {"max_tokens": 0},
    ):
        assert patch(client, "/api/settings", {"sampling": sampling}) == 400, sampling
    assert client.call("GET", f"/api/chats/{chat}")["chat"]["overrides"] == {}


def test_what_the_model_sees_in_numbers(client):
    chat = client.new_chat()
    client.send(chat, "one")
    seen = client.call("GET", f"/api/chats/{chat}/context")
    assert seen["changed"] == [] and seen["options"]["model"] and seen["context_length"] > seen["room"] > 0
    assert all(m["tokens"] > 0 for m in seen["messages"])
    client.call("PATCH", f"/api/chats/{chat}", {"system_prompt": "Be brief."})
    assert client.call("GET", f"/api/chats/{chat}/context")["changed"] == ["Your system prompt"]
