"""`/fork-with-edits`: an instruction worked into a whole chat, in a fork."""

from __future__ import annotations

import json
import time

import pytest

from server import rewriting

from .conftest import path_of, text_of
from .test_browser import SHOTS, browser, expect, last, page, say  # noqa: F401


def begin(client, chat: str, **body) -> str:
    return client.call("POST", f"/api/chats/{chat}/rewrite", body)["id"]


def until(client, chat: str, phase: str) -> dict:
    deadline = time.time() + 15
    while (state := client.call("GET", f"/api/chats/{chat}/rewrite"))["phase"] != phase:
        assert time.time() < deadline and state["paused"] in ("", "user"), state
        time.sleep(0.03)
    return state


def lamps(client) -> str:
    chat = client.new_chat()
    for text in ("a lamp for the hall", "nothing of that here", "the lamp again, only once"):
        client.message(chat, client.send(chat, text))
    return chat


def texts(client, chat: str) -> list[str]:
    return [text_of(m) for m in path_of(client.state(chat))]


def test_the_model_rewrites_the_whole_chat(client, fake):
    chat = lamps(client)
    before = client.state(chat)
    fork = begin(client, chat, instruction="Every lamp becomes a lantern")
    ready = until(client, fork, "ready")
    assert [i["state"] for i in ready["items"]] == ["touched", "touched", "touched", "same", "same", "touched", "touched"]  # The title first.
    assert ready["rules"] == "- lamp becomes lantern" and ready["from"]["id"] == chat
    client.call("PATCH", f"/api/chats/{fork}/rewrite", {"action": "write", "rules": ready["rules"], "chosen": [2, 3, 6]})
    review = until(client, fork, "review")
    assert [i["state"] for i in review["items"]] == ["same", "changed", "changed", "same", "same", "changed", "same"]
    assert "-a lamp for the hall" in review["items"][1]["changes"] and "+a lantern for the hall" in review["items"][1]["changes"]
    assert "shade stays shade" in review["rules"]
    assert texts(client, fork)[0] == "a lamp for the hall"  # Nothing counts yet.
    # A place that did not fit was asked for once more, as a whole.
    assert not review["items"][5]["note"] and "+the lantern again, only once" in review["items"][5]["changes"]

    client.call("PATCH", f"/api/chats/{fork}/rewrite", {"action": "again", "n": 2, "hint": "a torch here"})
    review = until(client, fork, "review")
    assert "+a torch for the hall" in review["items"][1]["changes"] and review["items"][5]["changes"]
    assert client.call("POST", f"/api/chats/{fork}/rewrite/apply", {"taken": [2, 6]}) == {"done": 2, "left": 0}
    after = texts(client, fork)
    assert after[0] == "a torch for the hall" and after[1] == "You said: a lamp for the hall" and after[4] == "the lantern again, only once"
    assert client.state(fork)["chat"]["rewrite"]["phase"] == "done"
    now = client.state(chat)
    assert now["messages"] == before["messages"] and now["chat"]["title"] == before["chat"]["title"]  # The original, to the letter.
    client.message(fork, client.send(fork, "still a chat"))
    client.call("DELETE", f"/api/chats/{fork}/rewrite")
    assert client.state(fork)["chat"]["rewrite"] is None


def test_find_and_replace_needs_no_model(client, fake):
    chat = lamps(client)
    sent = len(fake.app.state.requests)
    find = {"find": "LAMP", "with": r"\1 light", "words": True}
    assert client.call("POST", f"/api/chats/{chat}/rewrite", {"find": find, "what": ["mine", "replies"], "count": True}) == {"places": 4, "texts": 4}
    assert client.call("POST", f"/api/chats/{chat}/rewrite", {"find": {**find, "case": True}, "count": True}) == {"places": 0, "texts": 0}
    fork = begin(client, chat, find=find, what=["mine"])
    shown = client.call("GET", f"/api/chats/{fork}/rewrite")
    assert shown["phase"] == "review" and len(shown["items"]) == 2 and len(fake.app.state.requests) == sent
    first = client.state(fork)["messages"][0]
    client.call("PATCH", f"/api/messages/{first['id']}", {"texts": {"0": "written by hand"}})
    assert client.call("POST", f"/api/chats/{fork}/rewrite/apply", {"taken": [i["n"] for i in shown["items"]]}) == {"done": 1, "left": 1}
    assert texts(client, fork)[4] == r"the \1 light again, only once" and texts(client, fork)[0] == "written by hand"
    for body in ({}, {"instruction": " "}, {"instruction": "x", "what": ["tools"]}, {"find": {"find": "", "with": ""}}, {"find": {"find": "zebra", "with": "x"}}):
        assert client.http.post(f"/api/chats/{chat}/rewrite", json=body).status_code == 400, body


def test_it_waits_and_goes_on(client, fake):
    chat = lamps(client)
    fork = begin(client, chat, instruction="Every lamp becomes a lantern")
    until(client, fork, "ready")
    assert client.http.patch(f"/api/chats/{fork}/rewrite", json={"action": "go"}).status_code == 400
    api = client.served.app.state.api
    asked, held = api.rewriter._ask, []

    async def slowly(*args):
        import asyncio
        held.append(1)
        await asyncio.sleep(0.4)
        return await asked(*args)

    api.rewriter._ask = slowly
    client.call("PATCH", f"/api/chats/{fork}/rewrite", {"action": "write", "rules": "lamp becomes lantern", "chosen": [2, 3, 6]})
    while len(held) < 2:
        time.sleep(0.02)
    client.call("PATCH", f"/api/chats/{fork}/rewrite", {"action": "pause"})
    state = client.call("GET", f"/api/chats/{fork}/rewrite")
    assert state["paused"] == "user" and state["done"] == 1 and state["items"][1]["state"] == "changed"
    client.call("PATCH", f"/api/chats/{fork}/rewrite", {"action": "go"})
    assert [i["state"] for i in until(client, fork, "review")["items"]].count("changed") == 3
    api.rewriter._ask = asked
    # A fork that is stopped is still a chat, and a deleted one takes its work along.
    client.call("DELETE", f"/api/chats/{fork}/rewrite")
    assert texts(client, fork) == texts(client, chat)


def test_pieces_and_answers():
    code = "```cpp\n" + "int a;\n\n" * 60 + "```\n"
    text = "One.\n\n" + code + "\nTwo.\n\nThree."
    cut = rewriting.pieces(text, 300)
    assert "".join(cut) == text and any(code in p for p in cut)  # A block stays whole, up to twice the limit.
    long = "x" * 5000 + "\n" + "y" * 900
    assert "".join(rewriting.pieces(long, 1000)) == long and max(map(len, rewriting.pieces(long, 1000))) <= 2000
    assert rewriting.pieces("short", 10_000) == ["short"]

    assert rewriting.changed("a b\n", "<text>\nc\n</text>") == ("c\n", [])
    assert rewriting.changed("a b a", "<change><old>b a</old><new>c</new></change><rule>b  a is c</rule>") == ("a c", ["b a is c"])
    assert rewriting.changed("same", "<same/>") == ("same", [])
    for bad in ("Sure!", "<text>cut", "<text></text>", "<change><old>a</old><new>x</new></change>"):
        with pytest.raises(rewriting.Failed):
            rewriting.changed("a b a", bad)
    assert rewriting.joined("- A is B", ["a is b", "C is D"]) == "- A is B\n- C is D"
    assert "#img:2" in rewriting.lost("see #img:2 and #img:3", "see #img:3") and not rewriting.lost("#img:2", "x #img:2.")


def test_thoughts_notes_and_files_but_no_tools():
    parts = [{"type": "reasoning", "text": "think", "summary": "short"}, {"type": "tool", "name": "t", "args": "lamp", "result": "lamp", "worked": {"text": "did"}}, {"type": "text", "text": "said"}]
    path = [{"id": "u", "role": "user", "parts": [{"type": "file", "name": "a.txt", "text": "file"}, {"type": "text", "text": "ask"}], "compact": None}, {"id": "a", "role": "assistant", "parts": parts, "compact": {"text": "notes"}}]
    found = rewriting.places({"title": "T"}, path, list(rewriting.KINDS))
    assert [p["text"] for p in found] == ["T", "file", "ask", "think", "short", "did", "said", "notes"]
    chat = {"title": "T"}
    assert all(rewriting.text_at(chat, next((m for m in path if m["id"] == p["message"]), None), p["part"]) == p["text"] for p in found)


def test_fork_with_edits_in_the_page(page, client):  # noqa: F811
    say(page, "a lamp for the hall")
    expect(last(page)).to_contain_text("You said")
    expect(page.get_by_role("button", name="Regenerate", exact=True)).to_be_visible()
    page.get_by_role("textbox", name="Message").fill("/fork-with-edits Every lamp becomes a lantern")
    expect(page.get_by_role("button", name="Run /fork-with-edits")).to_be_enabled()
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog", name="Fork with edits")
    expect(dialog.get_by_label("What to change")).to_have_value("Every lamp becomes a lantern")
    page.screenshot(path=SHOTS / "rewrite-ask.png")
    dialog.get_by_role("button", name="Fork and look through it").click()
    bar = page.get_by_role("region", name="Fork with edits")
    bar.get_by_role("button", name="Look and start").click()
    dialog = page.get_by_role("dialog", name="What will be rewritten")
    expect(dialog.get_by_role("textbox")).to_have_value("- lamp becomes lantern")
    page.screenshot(path=SHOTS / "rewrite-ready.png")
    dialog.get_by_role("button", name="Rewrite 3 texts").click()
    bar.get_by_role("button", name="Look at them").click()
    dialog = page.get_by_role("dialog", name="What was rewritten")
    expect(dialog.locator(".diff .added").nth(1)).to_contain_text("a lantern for the hall")
    page.screenshot(path=SHOTS / "rewrite-review.png")
    dialog.get_by_role("checkbox").first.uncheck()
    dialog.get_by_role("button", name="Change 2 texts").click()
    expect(page.locator(".message.user")).to_contain_text("a lantern for the hall")
    bar.get_by_role("button", name="The original").click()
    expect(page.locator(".message.user")).to_contain_text("a lamp for the hall")


def test_long_lines_stay_in_the_window(page, client):  # noqa: F811
    chat = client.new_chat()
    for n in range(4):
        client.send(chat, f"lamp {n} " + "alongwordwithoutaspace" * 40 + "\n" + "a very long line about the lamp " * 30)
    fork = begin(client, chat, find={"find": "lamp", "with": "lantern"})
    page.goto(f"{client.base}/#/chat/{fork}")
    page.get_by_role("region", name="Fork with edits").get_by_role("button", name="Look at them").click()
    dialog = page.get_by_role("dialog", name="What was rewritten")
    expect(dialog.locator(".diff").first).to_be_visible()
    for name, size in (("", (1500, 900)), ("-phone", (390, 844))):
        page.set_viewport_size({"width": size[0], "height": size[1]})
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / f"rewrite-long{name}.png")
        assert dialog.evaluate("d => d.scrollWidth - d.clientWidth") <= 0
        # The buttons are there without scrolling to the end.
        assert dialog.evaluate("d => d.scrollHeight - d.clientHeight") > 100
        button, window = dialog.get_by_role("button", name="Later").bounding_box(), dialog.bounding_box()
        assert button["y"] + button["height"] <= window["y"] + window["height"]
