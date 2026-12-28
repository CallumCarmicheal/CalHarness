"""Conversations of LM Studio, and the work that is made up for after an import. The data is made up; only the format is real."""

from __future__ import annotations

import json
import time

import pytest

from server import lmstudio_chat
from server.marks import Marks, blocks

from .conftest import path_of, text_of

LONG = "The user wants to know about the lamp, so I have to look at the lamp and measure it. " * 12


MARK = "__LM_STUDIO_INTERNAL_LSEP_SYNTHETIC_REASONING_END_f4e9a8d2c6b14d0c9e5f3a7b8c1d2e6a__"


def said(text: str, **more) -> dict:
    return {
        "type": "contentBlock",
        "content": [{"type": "text", "text": text, "tokensCount": 3}],
        "shouldIncludeInContext": True,
        **more,
    }


def thought(text: str, seconds: str = "8.20") -> dict:
    return said(
        text,
        style={"type": "thinking", "ended": True, "title": f"Thought for {seconds} seconds"},
        suffix="__INTERNAL_END__",
    )


def info(**stats) -> dict:
    return {
        "genInfo": {
            "identifier": "fake-good",
            "loadModelConfig": {"fields": [{"key": "template", "value": "x" * 5000}]},
            "stats": stats,
        }
    }


def user(*versions: str, selected: int = 0) -> dict:
    return {
        "versions": [
            {"type": "singleStep", "role": "user", "content": [{"type": "text", "text": v}]} for v in versions
        ],
        "currentlySelected": selected,
    }


def reply(*versions: list[dict], selected: int = 0) -> dict:
    return {
        "versions": [
            {"type": "multiStep", "role": "assistant", "senderInfo": {"senderName": "fake-good"}, "steps": v}
            for v in versions
        ],
        "currentlySelected": selected,
    }


def call(id: int, name: str = "run_js", args: dict | None = None) -> dict:
    return {
        "type": "contentBlock",
        "content": [
            {
                "type": "toolCallRequest",
                "callId": id,
                "name": name,
                "parameters": args or {"code": "3 + 4"},
                "pluginIdentifier": "lmstudio/js",
            }
        ],
        **info(stopReason="toolCalls"),
    }


def result(id: int, content: str) -> dict:
    return {
        "type": "contentBlock",
        "roleOverride": "tool",
        "content": [{"type": "toolCallResult", "callId": id, "name": "run_js", "content": content}],
    }


def status(id: int, kind: str, **more) -> dict:
    return {"type": "toolStatus", "callId": id, "statusState": {"status": {"type": kind, **more}}}


def confirm(id: int, answer: dict) -> dict:
    return {
        "type": "requestConfirmToolCall",
        "request": {"callId": id},
        "response": {"type": "confirmToolCall", "result": answer},
    }


@pytest.fixture
def conversation() -> dict:
    return {
        "name": "About a lamp",
        "createdAt": 1797874923891,
        "systemPrompt": "Be kind.",
        "usePerChatPredictionConfig": True,
        "perChatPredictionConfig": {
            "fields": [
                {"key": "llm.prediction.temperature", "value": 0.4},
                {"key": "llm.prediction.topPSampling", "value": {"checked": True, "value": 0.9}},
                {"key": "llm.prediction.repeatPenalty", "value": {"checked": False, "value": 1.1}},
                {"key": "llm.prediction.evil", "value": 3},
            ]
        },
        "messages": [
            user("How tall is the lamp?"),
            reply(
                [
                    thought(LONG),
                    status(7, "toolCallSucceeded", timeMs=183),
                    call(7),
                    confirm(7, {"type": "allow", "toolArgsOverride": {"code": "4 + 4"}}),
                    result(7, '[{"type":"text","text":"7 cm"}]'),
                    call(8),
                    status(8, "toolCallFailed", error="No such lamp"),
                    call(9),
                    confirm(9, {"type": "deny"}),
                    result(9, "User declined"),
                    {"type": "newThing", "value": "```odd```"},
                    said(
                        "It is 7 cm.",
                        **info(
                            stopReason="eosFound",
                            tokensPerSecond=16.608,
                            promptTokensCount=900,
                            predictedTokensCount=20,
                        ),
                    ),
                    {"type": "debugInfoBlock", "debugInfo": "naming"},
                ]
            ),
            user("Say hello", "Say hello twice", selected=1),
            reply(
                [said("Hello", **info(stopReason="userStopped"))],
                [said("Hello hello", **info(stopReason="eosFound"))],
                [said("Hi")],
                selected=1,
            ),
        ],
    }


def test_a_conversation_of_lm_studio(client, conversation):
    chat = client.call("POST", "/api/chats/import", conversation)
    assert (chat["title"], chat["system_prompt"], chat["sampling"]) == (
        "About a lamp",
        "Be kind.",
        {"temperature": 0.4, "top_p": 0.9},
    )
    state = client.state(chat["id"])
    path = path_of(state)
    assert [text_of(m) for m in path[2:]] == ["Say hello twice", "Hello hello"] and len(state["messages"]) == 7
    parts = path[1]["parts"]
    assert [p["type"] for p in parts] == ["reasoning", "tool", "tool", "tool", "text", "text"]
    assert parts[0]["seconds"] == 8.2 and "INTERNAL" not in json.dumps(state)
    good, failed, denied = parts[1:4]
    assert (good["tool"], good["server"], good["status"], good["result"], good["seconds"], good["step"]) == (
        "run_js",
        "lmstudio/js",
        "done",
        "7 cm",
        0.18,
        1,
    )
    assert good["changed"] and good["input"] == {"code": "4 + 4"} and good["args"] == {"code": "3 + 4"}
    assert (failed["status"], failed["result"], failed["step"]) == ("error", "No such lamp", 2)
    assert (denied["status"], denied["result"]) == ("denied", "User declined")
    assert "newThing" in parts[4]["text"] and "````json" in parts[4]["text"]
    assert (
        path[1]["usage"]["tokens_per_second"] == 16.6
        and path[1]["model"] == "fake-good"
        and path[1]["status"] == "done"
    )
    assert next(m for m in state["messages"] if text_of(m) == "Hello")["status"] == "stopped"
    # It can go on, and the model gets the whole chat.
    client.send(chat["id"], "hello")
    assert client.state(chat["id"])["messages"][-1]["status"] == "done"


def test_what_is_not_there_is_said(client):
    data = {
        "messages": [
            {
                "versions": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "file", "fileIdentifier": "17-cat.png"},
                            {"type": "text", "text": "What is this?"},
                        ],
                    }
                ],
                "currentlySelected": 0,
            },
            {"versions": [{"role": "system", "content": []}, 5], "currentlySelected": 9},
            {"versions": []},
        ]
    }
    out = client.call("POST", "/api/chats/convert", data)
    assert out["missing"] == ["file", "message with the role “system”"] and len(client.call("GET", "/api/chats")) == 0
    chat = client.call("POST", "/api/chats/import", data)
    assert "17-cat.png" in chat["title"] and "17-cat.png" in text_of(client.state(chat["id"])["messages"][0])
    client.call("POST", "/api/chats/convert", {"messages": [{"role": "user", "content": "x"}]}, expect=400)
    client.call("POST", "/api/chats/import", {"messages": [{"role": "user", "content": "x"}]}, expect=400)


@pytest.mark.parametrize(
    "junk",
    [
        None,
        5,
        "x",
        [],
        {},
        [5, None],
        {"type": 5},
        {"content": 5},
        [{"type": "contentBlock", "content": [{"type": "toolCallRequest", "callId": 1, "parameters": 5}]}],
    ],
)
def test_junk_never_breaks_the_reader(junk):
    for message in (
        {"versions": [{"role": "assistant", "steps": junk}]},
        {"versions": [{"role": "user", "content": junk}]},
        {"versions": junk if isinstance(junk, list) else []},
    ):
        lmstudio_chat.convert(
            {
                "messages": [message],
                "name": junk,
                "systemPrompt": junk,
                "createdAt": junk,
                "usePerChatPredictionConfig": True,
                "perChatPredictionConfig": junk,
            },
            "f",
            1,
        )


def wait_for(client, chat, ready, seconds=15):
    end = time.time() + seconds
    while not ready(state := client.state(chat)):
        assert time.time() < end, state["working"]
        time.sleep(0.05)
    return state


def test_post_processing(client, conversation):
    conversation["name"] = ""
    conversation["messages"][3] = reply(
        [thought(LONG), said("Hello")], [thought(LONG), said("Hello hello")], selected=1
    )
    chat = client.call("POST", "/api/chats/import", conversation)["id"]
    assert client.state(chat)["chat"]["title"] == "How tall is the lamp?"
    client.call(
        "POST", f"/api/chats/{chat}/post-process"
    )  # Also with all of these turned off in the settings, as in every test.
    state = wait_for(client, chat, lambda s: not s["working"])
    thoughts = [p for m in state["messages"] for p in m["parts"] if p["type"] == "reasoning"]
    assert len(thoughts) == 3 and all(p["summary"] == "I worked out what the lamp is for." for p in thoughts)
    assert state["chat"]["title"] == "A fresh name" and path_of(state)[-1]["recap"].startswith("The lamp was measured")
    assert path_of(state)[1]["parts"][0]["worked"]["text"] == "Echoed the words back"


def test_a_reply_only_interrupts_it_and_it_can_be_stopped(client, conversation):
    chat = client.call("POST", "/api/chats/import", conversation)["id"]
    client.call("POST", f"/api/chats/{chat}/post-process")
    client.send(chat, "hello")
    state = wait_for(client, chat, lambda s: not s["working"])
    assert path_of(state)[1]["parts"][0]["summary"]
    client.call("POST", f"/api/chats/{chat}/post-process")
    client.call("DELETE", f"/api/chats/{chat}/post-process")
    assert client.state(chat)["working"] is None
    client.call("POST", f"/api/chats/{chat}/post-process")
    client.call("DELETE", f"/api/chats/{chat}")
    client.call("POST", f"/api/chats/{chat}/post-process", expect=404)


def test_marks_of_lm_studio_part_the_blocks(client):
    start = MARK.replace("END", "START")
    assert blocks("reasoning", MARK) == [] and blocks("text", "Plain __init__ text") == [
        ("text", "Plain __init__ text")
    ]
    assert blocks("reasoning", f"One.{MARK}\nTwo.{MARK}") == [("reasoning", "One."), ("reasoning", "Two.")]
    assert blocks("text", f"One.{MARK}Answer") == [("reasoning", "One."), ("text", "Answer")]
    assert blocks("text", f"Before {start}Hidden{MARK} after") == [
        ("text", "Before "),
        ("reasoning", "Hidden"),
        ("text", "after"),
    ]
    # However the pieces are cut, and what only looks like one comes through whole.
    for text in (
        f"One.{MARK}Answer __LM_STUDIO_",
        f"A {start}B{MARK}C __LM_STUDIO_INTERNAL_LSEP_SYNTHETIC_REASONING_ENDING__",
    ):
        for size in (1, 3, 7, 50):
            marks, out = Marks(), []
            for i in range(0, len(text), size):
                out += marks.feed("text", text[i : i + size])
            whole = blocks("text", text)
            assert "".join(t for _, t in [*out, *marks.finish()]) == "".join(t for _, t in whole)

    chat = client.call("POST", "/api/chats", {})["id"]
    for prompt, thoughts in (
        ("marked thoughts", ["First I look.", "Then I measure."]),
        ("marked text", ["I look at it first."]),
    ):
        client.send(chat, prompt)
        parts = path_of(client.state(chat))[-1]["parts"]
        assert [p["text"].strip() for p in parts if p["type"] == "reasoning"] == thoughts
        assert parts[-1]["type"] == "text" and prompt in parts[-1]["text"] and "INTERNAL" not in json.dumps(parts)

    data = {
        "messages": [user("Hi"), reply([thought(MARK), thought(f"One.{MARK}Two.", "6.00"), said(f"Three.{MARK}Hello")])]
    }
    parts = client.state(client.call("POST", "/api/chats/import", data)["id"])["messages"][1]["parts"]
    assert [(p["type"], p["text"], p.get("seconds")) for p in parts] == [
        ("reasoning", "One.", None),
        ("reasoning", "Two.", 6.0),
        ("reasoning", "Three.", None),
        ("text", "Hello", None),
    ]
