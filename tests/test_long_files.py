"""Attached texts that are longer than the context: what the model is told about them, and notes in the middle of a reply that reads one. See `Compactor.inside`."""

from __future__ import annotations

import json

import pytest

from server import context
from server.compaction import LISTED, _listed

from .conftest import path_of
from .test_library import attach


@pytest.fixture
def lib(client):
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    client.call("PATCH", "/api/settings", {"compact": True, "max_steps": 200})
    return client


def ledger(letters: int) -> tuple[bytes, int]:
    """A JSONL file, and the sum of its amounts."""
    lines, size, total = [], 0, 0
    while size < letters:
        n = len(lines) + 1
        lines.append(
            json.dumps(
                {"id": n, "date": "2026-12-28", "text": "Bread, milk and a lamp for the hall", "amount": n * 7 % 97}
            )
        )
        size, total = size + len(lines[-1]) + 1, total + n * 7 % 97
    return "\n".join(lines).encode(), total


def test_a_file_larger_than_the_context_is_read_to_its_end(lib, requests):
    data, total = ledger(120_000)
    part, chat = attach(lib, "ledger.jsonl", data), lib.new_chat()
    lib.send(chat, f"add up {part['id']}", attachments=[part])
    lib.wait(chat)
    asked, reply = path_of(lib.state(chat))
    assert reply["status"] == "done" and reply["parts"][-1]["text"] == f"The sum is {total}."
    # Every step fits, and the user has all of them.
    assert max(context.request_tokens(r["messages"], r.get("tools", [])) for r in requests) < 8192
    steps = [p for p in reply["parts"] if p["type"] == "tool"]
    marked = [i for i, p in enumerate(steps) if p.get("so_far")]
    assert (
        len(steps) >= 15 and len(marked) >= 2 and all(p["status"] == "done" and "amount" in p["result"] for p in steps)
    )
    assert (
        "it with what comes before" in steps[0]["result"]
        and f'library__view_item with item "{part["id"]}", from_line' in steps[0]["result"]
    )
    # The app says itself where it was, and the newest result is still there.
    facts = steps[marked[-1]]["so_far"]["facts"]
    assert (
        f'"from_line": {steps[marked[-1]]["args"]["from_line"]}' in facts
        and "Total so far" in steps[marked[-1]]["so_far"]["text"]
    )
    sent = requests[-1]["messages"]
    roles = [m["role"] for m in sent]
    assert (
        roles[roles.index("user") :][:3] == ["user", "assistant", "user"]
        and "stand for what you did" in sent[roles.index("user") + 2]["content"]
    )
    # What follows gets the notes too, not all that was read. A copy of the chat has them as well.
    lib.send(chat, "thanks")
    assert context.request_tokens(requests[-1]["messages"], []) < 8192 and "Total so far" in json.dumps(
        requests[-1]["messages"]
    )
    assert "Compaction" in [g["name"] for g in lib.call("GET", f"/api/chats/{chat}/size")["groups"]]
    copy = lib.call("POST", "/api/chats/import", lib.call("GET", f"/api/chats/{chat}/export.json"), expect=201)["id"]
    assert [p["so_far"] for p in path_of(lib.state(copy))[1]["parts"] if p.get("so_far")] == [
        p["so_far"] for p in steps if p.get("so_far")
    ]
    # Deleting the last ones brings those before back.
    at = f"/api/messages/{reply['id']}/compact?part={reply['parts'].index(steps[marked[-1]])}"
    lib.call("DELETE", at)
    left = [p["so_far"] for p in path_of(lib.state(chat))[1]["parts"] if p.get("so_far")]
    assert left == [steps[i]["so_far"] for i in marked[:-1]]
    lib.call("DELETE", at, expect=404)


def test_notes_come_before_the_context_is_full(lib, requests):
    """With a larger context there is more room for a long thought: 6,000 of 24,000 tokens, not 4,096."""
    lib.call("PATCH", "/api/admin/settings", {"model_rules": {"fake-good": {"context_length": 24_000}}})
    lib.call("PATCH", "/api/settings", {"tool_result_limit": 4000})
    data, total = ledger(120_000)
    part, chat = attach(lib, "ledger.jsonl", data), lib.new_chat()
    lib.send(chat, f"add up {part['id']}", attachments=[part])
    reply = path_of(lib.state(chat))[-1]
    assert reply["parts"][-1]["text"] == f"The sum is {total}." and any(p.get("so_far") for p in reply["parts"])
    steps = [r for r in requests if r.get("tools") and "Your context is full" not in str(r["messages"][-1]["content"])]
    assert max(context.request_tokens(r["messages"], r["tools"]) for r in steps) < 24_000 - 5_000


def test_not_when_it_is_off_or_fits(lib, requests):
    data, total = ledger(4_000)
    part, chat = attach(lib, "small.jsonl", data), lib.new_chat()
    lib.send(chat, f"add up {part['id']}", attachments=[part])
    reply = path_of(lib.state(chat))[-1]
    assert reply["parts"][-1]["text"] == f"The sum is {total}." and not any(p.get("so_far") for p in reply["parts"])
    lib.call("PATCH", "/api/settings", {"compact": False, "max_steps": 6})
    part, chat = attach(lib, "large.jsonl", ledger(60_000)[0]), lib.new_chat()
    lib.send(chat, f"add up {part['id']}", attachments=[part])
    assert not any(p.get("so_far") for p in path_of(lib.state(chat))[-1]["parts"])


def test_when_no_notes_come_it_is_tried_once(lib, requests):
    part, chat = attach(lib, "large.jsonl", ledger(40_000)[0]), lib.new_chat()
    lib.send(chat, f"without notes, add up {part['id']}", attachments=[part])
    assert not any(p.get("so_far") for p in path_of(lib.state(chat))[-1]["parts"])
    assert sum("Your context is full in the middle" in str(r["messages"][-1]["content"]) for r in requests) == 1


def test_only_tools_that_are_there_are_named(lib, requests):
    part = attach(lib, "long.txt", b"The lamp turned slowly.\n" * 4000)
    lib.call("PATCH", "/api/settings", {"attach_limit": 5000})
    chat = lib.new_chat()
    lib.send(chat, "here it is", attachments=[part])
    sent = json.dumps(requests[-1]["messages"])
    assert (
        f"the id {part['id']}. Read the parts you need by that id, with library__search_items or library__view_item.]"
        in sent
        and "read_attachment" not in sent
    )
    lib.call("PATCH", "/api/servers/library", {"enabled": False})
    lib.send(chat, "and now?")
    sent = json.dumps(requests[-1]["messages"])
    assert "with chat_files__read_attachment.]" in sent and "view_item" not in sent
    names = {t["function"]["name"] for t in requests[-1]["tools"]}
    assert "chat_files__read_attachment" in names


def test_no_text_falls_off_the_list():
    file = lambda n: {"type": "file", "id": f"text{n}", "name": f"{n}.txt", "text": "words"}  # noqa: E731
    parts = [file(1), *({"type": "image", "url": f"/api/media/{n}.png"} for n in range(60)), file(2), file(1)]
    listed = _listed([{"parts": parts, "extras": []}], True)
    assert (
        [line.split()[3] for line in listed[:2]] == ["text1:", "text2:"]
        and "20 older images" in listed[2]
        and len(listed) == 3 + LISTED
    )
