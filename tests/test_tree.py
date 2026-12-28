from __future__ import annotations

from server.prompt import build_messages

from .conftest import path_of, text_of
from .fake_lmstudio import STORY


def texts(state):
    return [text_of(m) for m in path_of(state)]


def test_edit_and_regenerate_keeps_the_old_branch(client):
    chat = client.new_chat()
    client.send(chat, "one")
    first_user = path_of(client.state(chat))[0]
    client.send(chat, "two")
    client.call("PATCH", f"/api/messages/{first_user['id']}", {"texts": {"0": "uno"}, "regenerate": True})
    state = client.wait(chat)
    assert texts(state) == ["uno", "You said: uno"]
    client.call("POST", f"/api/messages/{first_user['id']}/activate")
    assert texts(client.state(chat)) == ["one", "You said: one", "two", "You said: two"]


def test_edit_in_place_changes_what_the_model_sees(client, requests):
    chat = client.new_chat()
    reply = client.send(chat, "one")
    client.call("PATCH", f"/api/messages/{reply}", {"texts": {"0": "edited reply"}})
    client.send(chat, "two")
    assert [m["content"] for m in requests[-1]["messages"]] == ["one", "edited reply", "two"]
    assert len(client.state(chat)["messages"]) == 4


def test_model_message_cannot_be_saved_and_regenerated(client):
    chat = client.new_chat()
    reply = client.send(chat, "one")
    client.call("PATCH", f"/api/messages/{reply}", {"texts": {"0": "x"}, "regenerate": True}, expect=400)
    assert client.call("PATCH", f"/api/messages/{reply}", {"texts": {"9": "x"}}, expect=400)
    assert text_of(client.message(chat, reply)) == "You said: one"


def test_regenerate_and_return_to_last_position(client):
    chat = client.new_chat()
    a = client.send(chat, "one")
    client.send(chat, "two")
    two_first = path_of(client.state(chat))[-1]["id"]
    client.call("POST", f"/api/messages/{two_first}/regenerate")
    client.wait(chat)
    client.call("POST", f"/api/messages/{two_first}/activate")  # View the older version of the second reply.

    b = client.call("POST", f"/api/messages/{a}/regenerate", {"model": "fake-empty"})["message_id"]
    state = client.wait(chat)
    assert state["chat"]["active_leaf_id"] == b
    assert client.message(chat, b)["model"] == "fake-empty"
    assert client.message(chat, b)["parent_id"] == client.message(chat, a)["parent_id"]
    client.call("POST", f"/api/messages/{a}/activate")
    assert client.state(chat)["chat"]["active_leaf_id"] == two_first


def test_versions_survive_a_restart(start_app):
    client = start_app()
    chat = client.new_chat()
    a = client.send(chat, "one")
    client.call("POST", f"/api/messages/{a}/regenerate")
    client.wait(chat)
    client.call("POST", f"/api/messages/{a}/activate")
    before = client.state(chat)
    client.served.stop()
    assert start_app().state(chat) == before


def test_delete_removes_what_follows_and_picks_a_neighbour(client):
    chat = client.new_chat()
    a = client.send(chat, "one")
    b = client.call("POST", f"/api/messages/{a}/regenerate")["message_id"]
    client.wait(chat)
    client.send(chat, "below b")
    client.call("DELETE", f"/api/messages/{path_of(client.state(chat))[-1]['id']}")
    client.call("DELETE", f"/api/messages/{path_of(client.state(chat))[-1]['id']}")
    client.call("DELETE", f"/api/messages/{b}")
    state = client.state(chat)
    assert state["chat"]["active_leaf_id"] == a and len(state["messages"]) == 2
    client.call("DELETE", f"/api/messages/{a}")
    assert texts(client.state(chat)) == ["one"]
    client.call("DELETE", f"/api/messages/{path_of(client.state(chat))[0]['id']}")
    state = client.state(chat)
    assert state["messages"] == [] and state["chat"]["active_leaf_id"] is None
    client.send(chat, "fresh")
    assert texts(client.state(chat)) == ["fresh", "You said: fresh"]


def test_delete_takes_only_the_one_message(client, requests):
    chat = client.new_chat()
    a = client.send(chat, "one")
    client.send(chat, "two")
    c = client.send(chat, "three")
    first, _, two, reply = (m["id"] for m in path_of(client.state(chat))[:4])
    client.call("DELETE", f"/api/messages/{a}")
    assert (
        texts(client.state(chat)) == ["one", "two", "You said: two", "three", "You said: three"]
        and client.state(chat)["chat"]["active_leaf_id"] == c
    )
    # Without the first question the model still gets one first, and never two replies in a row.
    client.call("DELETE", f"/api/messages/{first}")
    client.call("DELETE", f"/api/messages/{two}")
    assert texts(client.state(chat)) == ["You said: two", "three", "You said: three"]
    assert (
        client.http.post(f"/api/messages/{reply}/regenerate", json={}, headers={"Origin": client.base}).status_code
        == 400
    )
    client.call("DELETE", f"/api/messages/{path_of(client.state(chat))[1]['id']}")
    client.send(chat, "four")
    sent = [m for m in requests[-1]["messages"] if m["role"] != "system"]
    assert (
        [m["role"] for m in sent] == ["user", "assistant", "user"]
        and "deleted the message" in sent[0]["content"]
        and sent[1]["content"] == "You said: two\n\nYou said: three"
    )


def test_delete_with_everything_after_takes_all_versions(client):
    chat = client.new_chat()
    a = client.send(chat, "one")
    client.send(chat, "below a")
    b = client.call("POST", f"/api/messages/{a}/regenerate")["message_id"]
    client.wait(chat)
    client.send(chat, "below b")
    client.call("DELETE", f"/api/messages/{b}?below=1")
    state = client.state(chat)
    assert texts(state) == ["one"] and len(state["messages"]) == 1


def test_delete_one_message_with_versions_below(client):
    chat = client.new_chat()
    a = client.send(chat, "one")
    b = client.send(chat, "two")
    other = client.call("POST", f"/api/messages/{b}/regenerate")["message_id"]
    client.wait(chat)
    client.call("DELETE", f"/api/messages/{path_of(client.state(chat))[2]['id']}")
    state = client.state(chat)
    assert state["chat"]["active_leaf_id"] == other and {m["id"] for m in state["messages"] if m["parent_id"] == a} == {
        b,
        other,
    }  # Both versions are kept.


def test_deleting_a_hidden_version_keeps_the_view(client):
    chat = client.new_chat()
    a = client.send(chat, "one")
    b = client.call("POST", f"/api/messages/{a}/regenerate")["message_id"]
    client.wait(chat)
    client.call("DELETE", f"/api/messages/{a}")
    assert client.state(chat)["chat"]["active_leaf_id"] == b


def test_branch_into_a_new_chat(client):
    chat = client.new_chat(system_prompt="Hello")
    a = client.send(chat, "one")
    client.send(chat, "two")
    new = client.call("POST", f"/api/messages/{a}/branch")
    assert new["system_prompt"] == "Hello" and new["title"] == "one (branch)"
    assert texts(client.state(new["id"])) == ["one", "You said: one"]
    client.call("DELETE", f"/api/chats/{chat}")
    client.call("GET", f"/api/chats/{chat}", expect=404)
    assert texts(client.state(new["id"])) == ["one", "You said: one"]


def test_stop_keeps_the_partial_text(client):
    chat = client.new_chat()
    reply = client.send(chat, "slow story", wait=False)
    client.wait_text(chat, reply, 30)
    client.call("POST", f"/api/chats/{chat}/stop")
    message = client.message(chat, reply)
    assert message["status"] == "stopped"
    assert STORY.startswith(text_of(message)) and 30 <= len(text_of(message)) < len(STORY)


def test_very_deep_chat_can_be_deleted(client):
    import asyncio

    from server import store

    api = client.served.app.state.api
    chat = client.new_chat()

    def grow(c):
        parent = None
        for n in range(1500):
            parent = store.add_message(c, chat, parent, "user", [{"type": "text", "text": str(n)}], activate=False)[
                "id"
            ]
        return parent

    loop = asyncio.new_event_loop()
    loop.run_until_complete(api.db.run(grow))
    loop.close()
    root = client.state(chat)["messages"][0]["id"]
    client.call("DELETE", f"/api/messages/{root}?below=1")
    assert client.state(chat)["messages"] == []


def test_request_building_from_parts():
    def text(t):
        return {"type": "text", "text": t}

    path = [
        {"role": "user", "parts": [text("look"), {"type": "image", "url": "data:image/png;base64,AA"}]},
        {
            "role": "assistant",
            "parts": [
                {"type": "reasoning", "text": "secret"},
                text("Checking."),
                {"type": "tool", "call_id": "c1", "name": "files__read", "args": {"p": 1}, "result": "A"},
                {"type": "tool", "call_id": "c2", "name": "files__read", "args": {"p": 2}, "result": "[1]"},
                text("Done."),
            ],
        },
        {"role": "user", "parts": [text("more")]},
        {"role": "assistant", "parts": []},
        {"role": "user", "parts": [text("again")]},
    ]
    messages = build_messages(path, "Sys", load_image=lambda url, side: url)
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "tool", "tool", "assistant", "user"]
    assert messages[1]["content"][2] == {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA"}}
    assert [c["id"] for c in messages[2]["tool_calls"]] == ["c1", "c2"]
    assert messages[2]["tool_calls"][0]["function"] == {"name": "files__read", "arguments": '{"p": 1}'}
    assert messages[4] == {"role": "tool", "tool_call_id": "c2", "content": "[1]"}
    assert messages[6]["content"] == "more\n\nagain"
    assert "secret" not in str(messages)
    # With its thoughts, each goes in front of what the model did after it.
    path[1]["parts"][4:] = [{"type": "reasoning", "text": " so far so good\n"}, text("Done.")]
    messages = build_messages(path, "Sys", thoughts=True)
    assert [m.get("reasoning_content") for m in messages if m["role"] == "assistant"] == ["secret", "so far so good"]
    assert messages[2]["content"] == "Checking." and messages[5]["content"] == "Done."
