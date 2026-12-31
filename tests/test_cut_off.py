"""The last resort: the context runs full while the model is thinking or writing. See `Agent._go_on` and `Compactor.cut_off`."""

from __future__ import annotations

import json
import re

import pytest

from server import context

from .conftest import path_of, text_of
from .test_asking import call
from .test_browser import SHOTS, browser, expect, last, page, say


@pytest.fixture(autouse=True)
def turned_on(client):
    client.call("PATCH", "/api/settings", {"compact": True, "ui_mode": "off", "suggestions": False})


def reply(client, text, chat=None, **more):
    chat = chat or client.new_chat()
    client.send(chat, text, **more)
    return path_of(client.state(chat))[-1]


def noted(message):
    return [i for i, p in enumerate(message["parts"]) if p.get("so_far")]


def test_the_room_between_two_steps():
    assert context.step_room(8192, None) == context.reply_room(8192, None) == 2048
    assert context.step_room(32_768, None) == 8192
    assert context.step_room(100_000, None) == 16_000
    assert context.step_room(262_144, None) == 26_214
    assert context.step_room(262_144, 3000) == 3000


def test_a_thought_goes_on_in_a_new_one(client, requests):
    message = reply(client, "a thought without end")
    assert message["status"] == "done" and message["usage"]["finish_reason"] == "stop"
    assert [p["type"] for p in message["parts"]] == ["reasoning", "reasoning", "text"] and noted(message) == [0]
    assert text_of(message) == "The answer without end is 4,200."
    asked, went_on = (r["messages"] for r in requests[-2:])
    assert "ran full while you were thinking" in asked[-1]["content"]
    assert "[The middle is left out here.]" in asked[-1]["content"]
    assert all(context.request_tokens(r["messages"], r.get("tools", [])) < 8192 for r in requests)
    assert went_on[-2]["content"].endswith("The total so far is 4,120.")
    end = re.search(r"It ended with:\n(.*)\n</context>", went_on[-1]["content"], re.S)[1]
    assert message["parts"][0]["text"].endswith(end)


def test_an_answer_goes_on_in_the_same_text(client, requests):
    chat = client.new_chat()
    message = reply(client, "an answer without end", chat)
    [part] = message["parts"]
    assert part["text"].startswith("Item 1 of") and part["text"].endswith(" and so the list ends.")
    went_on = requests[-1]["messages"]
    assert went_on[-1]["role"] == "assistant" and part["text"].endswith(
        went_on[-1]["content"] + " and so the list ends."
    )
    assert "Write on from exactly there" in went_on[-2]["content"]
    # The next question brings the notes and the end of the answer.
    client.send(chat, "thanks")
    sent = json.dumps(requests[-1]["messages"])
    assert "4,120" in sent and "and so the list ends." in sent and "Item 1 of" not in sent
    copy = client.call("POST", "/api/chats/import", client.call("GET", f"/api/chats/{chat}/export.json"), expect=201)
    assert path_of(client.state(copy["id"]))[1]["parts"][0]["so_far"] == part["so_far"]
    client.call("DELETE", f"/api/messages/{message['id']}/compact?part=0")
    assert not noted(path_of(client.state(chat))[1])
    client.call("DELETE", f"/api/messages/{message['id']}/compact?part=7", expect=404)


def test_it_ends_after_two(client):
    message = reply(client, "a thought without end, again and again")
    assert message["usage"]["finish_reason"] == "length" and noted(message) == [0, 1]
    assert [p["type"] for p in message["parts"]] == ["reasoning"] * 3
    message = reply(client, "an answer without end, again and again")
    assert message["usage"]["finish_reason"] == "length" and len(message["parts"]) == 1


def test_without_notes_it_stays_as_it_was(client):
    message = reply(client, "a thought without end, no notes")
    assert message["status"] == "done" and message["usage"]["finish_reason"] == "length" and not noted(message)


def test_not_when_it_is_off_or_the_user_set_a_limit(client):
    client.call("PATCH", "/api/settings", {"sampling": {"max_tokens": 5}})
    message = reply(client, "an answer without end")
    assert message["usage"]["finish_reason"] == "length" and not noted(message)
    client.call("PATCH", "/api/settings", {"sampling": {}, "compact": False})
    message = reply(client, "an answer without end")
    assert len(message["parts"]) == 1 and not noted(message)


def test_older_messages_make_room_before_the_context_is_full(client, requests):
    """Between two steps, and while everything still fits."""
    client.call(
        "PATCH", "/api/admin/settings", {"model_rules": {"fake-good": {"context_length": 24_000}}}
    )  # 6,000 stay free, not 4,096.
    client.call("PATCH", "/api/settings", {"compact_at": 95})
    chat = client.new_chat()
    for n in range(4):
        client.send(chat, f"turn {n} " + "The lamp turned slowly over the water. " * 232)
    size = client.call("GET", f"/api/chats/{chat}/size")
    assert 24_000 - 6_000 < size["tokens"] < 24_000 - 4_096, size["tokens"]
    client.send(chat, "and now?")
    path = path_of(client.state(chat))
    assert any(m["compact"] for m in path[:-2]) and not path[-1]["usage"].get("left_out")


def test_on_the_page(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    page.goto(client.base)
    say(page, "a thought without end")
    expect(last(page)).to_contain_text("The answer without end is 4,200.", timeout=20000)
    line = last(page).get_by_role("region", name="Notes to go on")
    expect(line).to_be_visible()
    page.screenshot(path=SHOTS / "cut-off.png")
    line.get_by_role("button").first.click()
    expect(line).to_contain_text("The total so far is 4,120.")
    page.set_viewport_size({"width": 390, "height": 800})
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(300)
    line.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "cut-off-390.png")
    line.get_by_role("button", name="Delete the notes").click()
    expect(line).to_have_count(0)
