from __future__ import annotations

import pytest

from server.continuation import join, judge

from .conftest import text_of
from .fake_lmstudio import CUT_MARK, STORY, TABLE, TABLE_THOUGHT
from .test_describing import until


def cut_story(client, model: str, length: int = 20) -> tuple[str, str, str]:
    """A story reply stopped by the token limit. length counts five-character pieces."""
    chat = client.new_chat(model, sampling={"max_tokens": length})
    reply = client.send(chat, "tell me a story")
    message = client.message(chat, reply)
    assert text_of(message) == STORY[: length * 5] and message["usage"]["finish_reason"] == "length"
    return chat, reply, text_of(message)


def resume(client, chat: str, reply: str) -> dict:
    client.call("POST", f"/api/messages/{reply}/continue")
    client.wait(chat)
    return client.message(chat, reply)


@pytest.mark.parametrize(
    "model, calls, remembered",
    [
        ("fake-good", 1, "prefill"),
        ("fake-overlap", 1, "prefill"),
        ("fake-restart", 2, "instruction"),
        ("fake-empty", 2, "instruction"),
    ],
)
def test_auto_continue(client, requests, model, calls, remembered):
    chat, reply, partial = cut_story(client, model)
    requests.clear()
    message = resume(client, chat, reply)
    assert text_of(message) == STORY and message["status"] == "done"
    assert len(requests) == calls
    assert requests[0]["messages"][-1] == {"role": "assistant", "content": partial}
    assert len(client.state(chat)["messages"]) == 2 and CUT_MARK not in str(client.state(chat))

    # The method that worked is used straight away next time.
    chat, reply, _ = cut_story(client, model)
    requests.clear()
    assert text_of(resume(client, chat, reply)) == STORY
    assert len(requests) == 1
    assert (requests[0]["messages"][-1]["role"] == "user") == (remembered == "instruction")


def test_failed_continue_leaves_the_reply_alone(client):
    chat, reply, partial = cut_story(client, "fake-hopeless")
    before = client.message(chat, reply)
    message = resume(client, chat, reply)
    assert text_of(message) == partial
    assert {k: message[k] for k in ("status", "usage", "undo")} == {k: before[k] for k in ("status", "usage", "undo")}


def test_method_setting_is_respected(client, requests):
    client.call("PATCH", "/api/settings", {"continue_mode": "prefill"})
    chat, reply, partial = cut_story(client, "fake-restart")
    requests.clear()
    assert text_of(resume(client, chat, reply)) == partial and len(requests) == 1
    client.call("PATCH", "/api/settings", {"continue_mode": "instruction"})
    requests.clear()
    assert text_of(resume(client, chat, reply)) == STORY and len(requests) == 1


def test_undo_restores_the_text_from_before(client):
    chat, reply, partial = cut_story(client, "fake-good")
    before = client.message(chat, reply)
    resume(client, chat, reply)
    client.call("POST", f"/api/messages/{reply}/undo-continue")
    after = client.message(chat, reply)
    assert text_of(after) == partial and after["usage"] == before["usage"] and after["undo"] is None
    client.call("POST", f"/api/messages/{reply}/undo-continue", expect=400)


def test_editing_clears_undo(client):
    chat, reply, _ = cut_story(client, "fake-good")
    resume(client, chat, reply)
    client.call("PATCH", f"/api/messages/{reply}", {"texts": {"0": "mine"}})
    client.call("POST", f"/api/messages/{reply}/undo-continue", expect=400)
    assert text_of(client.message(chat, reply)) == "mine"


def test_continue_after_stop_and_after_a_dropped_connection(client):
    chat = client.new_chat()
    reply = client.send(chat, "slow story", wait=False)
    client.wait_text(chat, reply, 90)
    client.call("POST", f"/api/chats/{chat}/stop")
    assert text_of(resume(client, chat, reply)) == STORY
    chat = client.new_chat()
    reply = client.send(chat, "drop story")
    message = resume(client, chat, reply)
    assert text_of(message) == STORY and message["status"] == "done" and message["error"] is None


def test_continue_an_empty_reply_writes_it(client):
    chat = client.new_chat()
    client.call("PATCH", "/api/settings", {"lmstudio_url": "http://127.0.0.1:9/v1"})
    reply = client.send(chat, "hi")
    assert client.message(chat, reply)["parts"] == []
    client.call("PATCH", "/api/settings", {"lmstudio_url": client.fake_url})
    assert text_of(resume(client, chat, reply)) == "You said: hi"


def test_only_the_last_reply_can_be_continued(client):
    chat = client.new_chat()
    first = client.send(chat, "one")
    client.send(chat, "two")
    client.call("POST", f"/api/messages/{first}/continue", expect=400)


def stopped_thought(client, words: str) -> tuple[str, str, str]:
    """A reply that was stopped while the model still thought."""
    chat = client.new_chat()
    reply = client.send(chat, words, wait=False)

    def thought():
        parts = client.message(chat, reply)["parts"]
        return parts[0]["text"] if parts and len(parts[0]["text"]) > 30 else ""

    until(thought)
    client.call("POST", f"/api/chats/{chat}/stop")
    message = client.message(chat, reply)
    assert [p["type"] for p in message["parts"]] == ["reasoning"] and message["status"] == "stopped"
    return chat, reply, message["parts"][0]["text"]


def test_a_stopped_thought_goes_on(client, requests):
    chat, reply, thought = stopped_thought(client, "slow strict table")
    assert TABLE_THOUGHT.startswith(thought) and thought != TABLE_THOUGHT
    requests.clear()
    message = resume(client, chat, reply)
    assert [(p["type"], p["text"]) for p in message["parts"]] == [("reasoning", TABLE_THOUGHT), ("text", TABLE)]
    assert message["status"] == "done" and len(requests) == 1
    assert requests[0]["messages"][-1] == {"role": "assistant", "content": "", "reasoning_content": thought}
    assert requests[0]["continue_final_message"] is True and requests[0]["add_generation_prompt"] is False
    client.call("POST", f"/api/messages/{reply}/undo-continue")
    assert client.message(chat, reply)["parts"][0]["text"] == thought


def test_a_thought_that_was_changed_goes_on_from_there(client, requests):
    chat, reply, _ = stopped_thought(client, "slow strict table")
    mine = "I think of something else: | Plum | pur"
    client.call("PATCH", f"/api/messages/{reply}", {"texts": {"0": mine}})
    requests.clear()
    message = resume(client, chat, reply)
    assert message["parts"][0]["text"] == mine + " So on it goes." and text_of(message) == TABLE
    assert requests[0]["messages"][-1]["reasoning_content"] == mine


def test_text_goes_on_inside_the_message(client, requests):
    """Without the flag this server begins a new turn, thoughts and all."""
    chat = client.new_chat(sampling={"max_tokens": 10})
    reply = client.send(chat, "strict table")
    partial = text_of(client.message(chat, reply))
    assert partial == TABLE[:50]
    client.call("PATCH", f"/api/chats/{chat}", {"overrides": {}})
    requests.clear()
    message = resume(client, chat, reply)
    assert text_of(message) == TABLE and [p["type"] for p in message["parts"]] == ["reasoning", "text"]
    assert len(requests) == 1 and requests[0]["messages"][-1]["content"] == partial
    assert requests[0]["messages"][-1]["reasoning_content"] == TABLE_THOUGHT


def test_the_rest_of_a_thought_as_plain_text(client):
    chat, reply, _ = stopped_thought(client, "slow strict table as plain text")
    message = resume(client, chat, reply)
    assert [(p["type"], p["text"].strip()) for p in message["parts"]] == [("reasoning", TABLE_THOUGHT), ("text", TABLE)]


def test_a_server_that_refuses_the_flag(client):
    """Then a thought is written anew, as nothing else is possible, and the old one can be had back."""
    chat, reply, thought = stopped_thought(client, "slow strict table that refuses the flag")
    message = resume(client, chat, reply)
    assert [p["text"] for p in message["parts"]] == [TABLE_THOUGHT, TABLE] and message["status"] == "done"
    client.call("POST", f"/api/messages/{reply}/undo-continue")
    assert client.message(chat, reply)["parts"][0]["text"] == thought


@pytest.mark.parametrize(
    "old, new, joined",
    [
        ("The quick bro", "wn fox jumps", "The quick brown fox jumps"),  # inside a word
        ("The quick", " brown fox", "The quick brown fox"),
        ("The quick ", " brown fox", "The quick brown fox"),  # space written twice
        ("```python\ndef f():\n", "    return 1\n```", "```python\ndef f():\n    return 1\n```"),
        ('root = Card([TextContent("Hel', 'lo there")])', 'root = Card([TextContent("Hello there")])'),
        ("hel", "lo", "hello"),  # one shared letter is chance
        ("|---|---|", "---|---|\n| a |", "|---|---|---|---|\n| a |"),  # table borders repeat normally
        ("and then the storm came", "the storm came over the hill", "and then the storm came over the hill"),
        ("Hello", "Hello world", "Hello world"),
    ],
)
def test_joining(old, new, joined):
    assert old + join(old, new) == joined


def test_judging():
    old = "Once upon a time there was a small village by the sea, where nobody ever locked a door at night."
    assert judge(old, "", True, False).kind == "empty"
    assert judge(old, " \n", True, False).kind == "empty"
    assert judge(old, "short", False, False).kind == "wait"
    assert judge(old, "short", True, False).text == "short"
    assert judge(old, old[:80], False, False).kind == "restart"
    assert (
        judge(
            old, "  Once upon a  time there was a small village by the sea and other wording entirely", False, False
        ).kind
        == "restart"
    )
    # With no further method to try, a full repeat is trimmed instead.
    assert judge(old, old[:80], False, True).kind == "wait"
    assert judge(old, old + " The end.", True, True).text == " The end."
    assert judge(old, "Certainly! " + old[:69], False, True).kind == "restart"
    long = " ".join(f"word{n}" for n in range(600))
    assert judge(long, long + "END", True, True).text == "END"
    # A repeated ending longer than the held text is waited out, then trimmed.
    tail = old[10:]
    assert judge(old, tail[:82], False, False).kind == "wait"
    assert judge(old, tail + " Then", False, False).text == " Then"
