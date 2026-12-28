"""`/fork-with-edits`: an instruction worked into a whole chat, in a fork."""

from __future__ import annotations

import re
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
    assert [i["state"] for i in ready["items"]] == [
        "touched",
        "touched",
        "touched",
        "same",
        "same",
        "touched",
        "touched",
    ]  # The title first.
    assert ready["rules"] == "- lamp becomes lantern" and ready["from"]["id"] == chat
    client.call(
        "PATCH", f"/api/chats/{fork}/rewrite", {"action": "write", "rules": ready["rules"], "chosen": [2, 3, 6]}
    )
    review = until(client, fork, "review")
    assert [i["state"] for i in review["items"]] == ["same", "changed", "changed", "same", "same", "changed", "same"]
    assert (
        "-a lamp for the hall" in review["items"][1]["changes"]
        and "+a lantern for the hall" in review["items"][1]["changes"]
    )
    assert "shade stays shade" in review["rules"]
    assert texts(client, fork)[0] == "a lamp for the hall"  # Nothing counts yet.
    # A place that did not fit was asked for once more, as a whole.
    assert not review["items"][5]["note"] and "+the lantern again, only once" in review["items"][5]["changes"]

    client.call("PATCH", f"/api/chats/{fork}/rewrite", {"action": "again", "n": 2, "hint": "a torch here"})
    review = until(client, fork, "review")
    assert "+a torch for the hall" in review["items"][1]["changes"] and review["items"][5]["changes"]
    assert client.call("POST", f"/api/chats/{fork}/rewrite/apply", {"taken": [2, 6]}) == {"done": 2, "left": 0}
    after = texts(client, fork)
    assert (
        after[0] == "a torch for the hall"
        and after[1] == "You said: a lamp for the hall"
        and after[4] == "the lantern again, only once"
    )
    assert client.state(fork)["chat"]["rewrite"]["phase"] == "done"
    now = client.state(chat)
    assert (
        now["messages"] == before["messages"] and now["chat"]["title"] == before["chat"]["title"]
    )  # The original, to the letter.
    client.message(fork, client.send(fork, "still a chat"))
    client.call("DELETE", f"/api/chats/{fork}/rewrite")
    assert client.state(fork)["chat"]["rewrite"] is None


def test_find_and_replace_needs_no_model(client, fake):
    chat = lamps(client)
    sent = len(fake.app.state.requests)
    find = {"find": "LAMP", "with": r"\1 light", "words": True}
    assert client.call(
        "POST", f"/api/chats/{chat}/rewrite", {"find": find, "what": ["mine", "replies"], "count": True}
    ) == {"places": 4, "texts": 4}
    assert client.call("POST", f"/api/chats/{chat}/rewrite", {"find": {**find, "case": True}, "count": True}) == {
        "places": 0,
        "texts": 0,
    }
    fork = begin(client, chat, find=find, what=["mine"])
    shown = client.call("GET", f"/api/chats/{fork}/rewrite")
    assert shown["phase"] == "review" and len(shown["items"]) == 2 and len(fake.app.state.requests) == sent
    first = client.state(fork)["messages"][0]
    client.call("PATCH", f"/api/messages/{first['id']}", {"texts": {"0": "written by hand"}})
    assert client.call("POST", f"/api/chats/{fork}/rewrite/apply", {"taken": [i["n"] for i in shown["items"]]}) == {
        "done": 1,
        "left": 1,
    }
    assert texts(client, fork)[4] == r"the \1 light again, only once" and texts(client, fork)[0] == "written by hand"
    for body in (
        {},
        {"instruction": " "},
        {"instruction": "x", "what": ["tools"]},
        {"find": {"find": "", "with": ""}},
        {"find": {"find": "zebra", "with": "x"}},
    ):
        assert client.http.post(f"/api/chats/{chat}/rewrite", json=body).status_code == 400, body


def test_it_waits_and_goes_on(client, fake, monkeypatch):
    monkeypatch.setattr(rewriting, "BATCH", 10)  # One at a time.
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
    client.call(
        "PATCH", f"/api/chats/{fork}/rewrite", {"action": "write", "rules": "lamp becomes lantern", "chosen": [2, 3, 6]}
    )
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

    two = {1: "a b\n", 2: "a b a"}
    assert rewriting.edited(
        '<text n="1">\nc\n</text><edit n="2"><old>b a</old><new>c</new></edit><rule>b  a is c</rule><edit n="7"><old>x</old><new>y</new></edit>',
        two,
    ) == ({1: "c\n", 2: "a c"}, ["b a is c"], {})
    assert rewriting.edited("<same/>", two) == (two, [], {})
    with pytest.raises(rewriting.Failed):
        rewriting.edited("Sure!", two)
    for bad in (
        '<text n="2">cut',
        '<text n="2"></text>',
        '<edit n="2"><old>a</old><new>x</new></edit>',
        '<edit n="2"><old>b</old><new>x</new></edit><edit n="2"><old>b',
    ):  # The other one counts all the same.
        new, _, wrong = rewriting.edited('<edit n="1"><old>b</old><new>c</new></edit>' + bad, two)
        assert new == {1: "a c\n", 2: "a b a"} and list(wrong) == [2], bad

    words = [["Forge", "Comfy"], ["Comfy", "Other"], ["std::vector", "List"], ["C++", "C#"]]
    assert rewriting.with_words("Forge, Comfy, forge, Forges, #forge:Forge-1 and std::vector<int> in C++.", words) == (
        "Comfy, Other, forge, Forges, #forge:Forge-1 and List<int> in C#.",
        {"Forge": 1, "Comfy": 1, "std::vector": 1, "C++": 1},
    )
    assert rewriting._pairs([["a", "a"], [" b", "c "], ["b", "d"], "x", ["", "y"], ["z", ""]]) == [
        ["b", "c"],
        ["z", ""],
    ]
    assert rewriting.joined("- A is B", ["a is b", "C is D"]) == "- A is B\n- C is D"
    assert "#img:2" in rewriting.lost("see #img:2 and #img:3", "see #img:3") and not rewriting.lost(
        "#img:2", "x #img:2."
    )


def test_words_need_no_model(client, fake):
    """What is only another word, the app replaces. The model gets the rest, and several texts at once."""
    chat = client.new_chat()
    for text in ("the hall is long", "a lamp for the hall", "a lamp for you"):
        client.send(chat, text)
    fork = begin(
        client, chat, instruction="Every lamp becomes a lantern, and the hall is a corridor", what=["mine", "replies"]
    )
    ready = until(client, fork, "ready")
    assert ready["words"] == [["hall", "corridor", 4]] and [i["state"] for i in ready["items"]] == [
        "words",
        "words",
        "touched",
        "touched",
        "touched",
        "touched",
    ]
    sent = len(fake.app.state.requests)
    client.call(
        "PATCH",
        f"/api/chats/{fork}/rewrite",
        {
            "action": "write",
            "rules": ready["rules"],
            "words": [["hall", "passage"]],
            "chosen": [1, 2, 3, 4, 5, 6],
            "plain": [1, 2, 4],
        },
    )
    review = until(client, fork, "review")
    assert len(fake.app.state.requests) == sent + 1 and review["left"] == 0
    assert (
        "+a lantern for the passage" in review["items"][2]["changes"]
        and "+You said: a lamp for the passage" in review["items"][3]["changes"]
        and "+a lantern for you" in review["items"][4]["changes"]
    )
    assert [i["state"] for i in review["items"]] == ["changed"] * 6

    # Asked for more, it goes on from there, and the diff is still against the original.
    client.call("PATCH", f"/api/chats/{fork}/rewrite", {"action": "further", "instruction": "the hall is a corridor"})
    ready = until(client, fork, "ready")
    assert ready["words"] == [["hall", "corridor", 0 + 4]] and {i["state"] for i in ready["items"]} == {
        "same",
        "touched",
    }
    client.call(
        "PATCH",
        f"/api/chats/{fork}/rewrite",
        {"action": "write", "rules": "", "words": [["passage", "corridor"]], "chosen": [1, 3], "plain": [1, 3]},
    )
    review = until(client, fork, "review")
    assert (
        "+the corridor is long" in review["items"][0]["changes"]
        and "-the hall is long" in review["items"][0]["changes"]
        and "+a lantern for the corridor" in review["items"][2]["changes"]
        and "passage" in review["items"][1]["changes"]
    )
    client.call("POST", f"/api/chats/{fork}/rewrite/apply", {"taken": [1, 3]})
    assert texts(client, fork)[0] == "the corridor is long" and texts(client, fork)[2] == "a lantern for the corridor"


def test_the_user_talks_to_it_while_it_works(client, fake):
    chat = client.new_chat()
    for n in range(3):
        client.send(chat, f"a lamp {n} " + "and more of it " * 500)
    fork = begin(client, chat, instruction="Every lamp becomes a lantern", what=["mine"])
    until(client, fork, "ready")
    rewriter = client.served.app.state.api.rewriter
    asked, held, seen = rewriter._ask, [], []

    async def slowly(*args):
        import asyncio

        seen.append([m["content"] for m in args[3]])
        held.append(1)
        await asyncio.sleep(0.5)
        return await asked(*args)

    rewriter._ask = slowly
    assert (
        client.http.patch(f"/api/chats/{fork}/rewrite", json={"action": "tell", "text": "say candle"}).status_code
        == 400
    )
    client.call(
        "PATCH", f"/api/chats/{fork}/rewrite", {"action": "write", "rules": "lamp becomes lantern", "chosen": [1, 2, 3]}
    )
    while not held:
        time.sleep(0.02)
    client.call("PATCH", f"/api/chats/{fork}/rewrite", {"action": "tell", "text": "say candle"})
    review = until(client, fork, "review")
    rewriter._ask = asked
    assert (
        "+a lantern 0" in review["items"][0]["changes"]
        and "+a candle 1" in review["items"][1]["changes"]
        and "+a candle 2" in review["items"][2]["changes"]
    )
    assert (
        review["said"] == ["say candle"]
        and "say candle" in "".join(seen[1])
        and all("".join(s).count("say candle") == 1 for s in seen[1:])
    )


def test_thoughts_notes_and_files_but_no_tools():
    parts = [
        {"type": "reasoning", "text": "think", "summary": "short"},
        {"type": "tool", "name": "t", "args": "lamp", "result": "lamp", "worked": {"text": "did"}},
        {"type": "text", "text": "said"},
    ]
    path = [
        {
            "id": "u",
            "role": "user",
            "parts": [{"type": "file", "name": "a.txt", "text": "file"}, {"type": "text", "text": "ask"}],
            "compact": None,
        },
        {"id": "a", "role": "assistant", "parts": parts, "compact": {"text": "notes"}},
    ]
    found = rewriting.places({"title": "T"}, path, list(rewriting.KINDS))
    assert [p["text"] for p in found] == ["T", "file", "ask", "think", "short", "did", "said", "notes"]
    chat = {"title": "T"}
    assert all(
        rewriting.text_at(chat, next((m for m in path if m["id"] == p["message"]), None), p["part"]) == p["text"]
        for p in found
    )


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
    panel = page.get_by_role("complementary", name="Fork with edits")  # It opens by itself.
    expect(panel.get_by_label("Rules for the model")).to_have_value("- lamp becomes lantern")
    page.screenshot(path=SHOTS / "rewrite-ready.png")
    panel.get_by_role("button", name="Close sidebar").click()
    bar.get_by_role("button", name="Look and start").click()
    panel.get_by_role("button", name="Rewrite 3 texts").click()
    expect(panel.locator(".rewrite-sum")).to_have_text("3 texts changed in 2 messages")
    expect(panel.locator(".diff .added mark").first).to_have_text("lantern")
    page.screenshot(path=SHOTS / "rewrite-review.png")
    # By keyboard: the first one is left out, and that is still so after closing it.
    first = panel.locator(".rewrite-change").first
    first.focus()
    with page.expect_response(lambda r: r.url.endswith("/rewrite") and r.request.method == "PATCH"):
        page.keyboard.press("x")
    expect(panel.get_by_role("button", name="Accept 2 of 3")).to_be_visible()
    expect(panel.locator(".rewrite-change").nth(1)).to_be_focused()
    page.reload()
    if not panel.count():
        bar.get_by_role("button", name="Look at them").click()
    expect(panel.get_by_role("button", name="Accept 2 of 3")).to_be_visible()
    panel.get_by_role("button", name="Filter").click()
    page.get_by_role("menuitemradio", name="Left out").or_(page.get_by_role("menuitemcheckbox", name="Left out")).or_(
        page.get_by_role("menuitem", name="Left out")
    ).click()
    expect(panel.locator(".rewrite-change")).to_have_count(1)
    panel.get_by_role("button", name="Accept 2 of 3").click()
    expect(page.locator(".message.user")).to_contain_text("a lantern for the hall")
    bar.get_by_role("button", name="The original").click()
    expect(page.locator(".message.user")).to_contain_text("a lamp for the hall")


def test_watching_it_and_words_taken_back(page, client):  # noqa: F811
    chat = client.new_chat()
    for n in range(2):
        client.send(chat, f"the hall {n} is long, slow and has a lamp")
    client.send(chat, "only the hall")
    fork = begin(client, chat, instruction="Every lamp becomes a lantern, and the hall is a corridor", what=["mine"])
    until(client, fork, "ready")
    rewriter = client.served.app.state.api.rewriter
    asked = rewriter._ask

    async def slowly(settings, model, info, messages, size, chat_id):
        import asyncio

        for text in ('<edit n="1"><old>a lamp', '<edit n="1"><old>a lamp</old><new>a lantern'):
            rewriter.agent.publish(
                chat_id, {"type": "rewriting", "step": "writing", "text": text, "texts": rewriter.texts[chat_id]}
            )
            await asyncio.sleep(1.5)
        return await asked(settings, model, info, messages, size, chat_id)

    page.set_viewport_size({"width": 1500, "height": 950})
    page.goto(f"{client.base}/#/chat/{fork}")
    page.get_by_role("region", name="Fork with edits").get_by_role("button", name="Look and start").click()
    panel = page.get_by_role("complementary", name="Fork with edits")
    rewriter._ask = slowly
    panel.get_by_role("button", name="Rewrite 3 texts").click()
    live = panel.get_by_role("region", name="What it does now")
    expect(live).to_contain_text("Writes")
    expect(live.locator(".added")).to_have_text("a lantern")
    panel.get_by_label("Say something to it").fill("leave the numbers alone")
    page.keyboard.press("Enter")
    expect(panel.get_by_role("list", name="What you said to it")).to_contain_text("leave the numbers alone")
    page.screenshot(path=SHOTS / "rewrite-live.png")
    rewriter._ask = asked
    same = panel.get_by_role("region", name="Replaced everywhere")
    expect(same).to_contain_text("hall → corridor")
    expect(panel.get_by_role("button", name="Accept all 3")).to_be_visible()
    fold = panel.get_by_role("button", name="1 text where only words were replaced")
    fold.click()
    expect(panel.locator(".rewrite-change")).to_have_count(3)
    page.screenshot(path=SHOTS / "rewrite-words.png")
    same.get_by_role("checkbox").uncheck()
    expect(panel.get_by_role("button", name="Accept all 2")).to_be_visible()
    same.get_by_role("checkbox").check()
    expect(panel.get_by_role("button", name="Accept all 3")).to_be_visible()
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 844})
    if not panel.count():
        page.get_by_role("region", name="Fork with edits").get_by_role("button", name="Look at them").click()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "rewrite-phone.png")
    assert panel.evaluate("d => d.scrollWidth - d.clientWidth") <= 0
    panel.get_by_label("Ask for more changes").fill("Every lamp becomes a candle")
    page.keyboard.press("Enter")
    until(client, fork, "ready")


def test_what_is_left_out_and_words(client, fake):
    chat = client.new_chat()
    for text in ("the hall is long", "a lamp for the hall"):
        client.send(chat, text)
    fork = begin(client, chat, instruction="Every lamp becomes a lantern, and the hall is a corridor", what=["mine"])
    until(client, fork, "ready")
    path = f"/api/chats/{fork}/rewrite"
    assert client.http.patch(path, json={"action": "leave", "off": [1]}).status_code == 400
    client.call(
        "PATCH",
        path,
        {"action": "write", "rules": "lamp becomes lantern", "chosen": [1, 2], "words": [["hall", "corridor"]]},
    )
    review = until(client, fork, "review")
    one, two = review["items"]
    assert (one["plain"], one["words"], one["kind"], two["plain"], two["words"]) == (
        True,
        {"hall": 1},
        "mine",
        False,
        {},
    ) and review["words"] == [["hall", "corridor", 1]]
    client.call("PATCH", path, {"action": "word", "word": "hall", "on": False})
    state = client.call("GET", path)
    assert (
        state["words_off"] == ["hall"]
        and not state["items"][0]["changes"]
        and state["items"][1]["changes"] == two["changes"]
        and state["words"] == [["hall", "corridor", 1]]
    )
    client.call("PATCH", path, {"action": "word", "word": "hall", "on": True})
    assert client.call("GET", path)["items"][0]["changes"] == one["changes"]
    assert client.http.patch(path, json={"action": "word", "word": "lamp", "on": False}).status_code == 400
    # More starts from what is taken.
    client.call("PATCH", path, {"action": "leave", "off": [2, "x"]})
    assert client.call("GET", path)["off"] == [2]
    client.call("PATCH", path, {"action": "further", "instruction": "Every lamp becomes a lantern"})
    ready = until(client, fork, "ready")
    assert ready["off"] == [] and "corridor" in ready["items"][0]["changes"] and not ready["items"][1]["changes"]


def test_long_lines_stay_in_the_window(page, client):  # noqa: F811
    chat = client.new_chat()
    for n in range(4):
        client.send(chat, f"lamp {n} " + "alongwordwithoutaspace" * 40 + "\n" + "a very long line about the lamp " * 30)
    fork = begin(client, chat, find={"find": "lamp", "with": "lantern"})
    page.goto(f"{client.base}/#/chat/{fork}")
    page.get_by_role("region", name="Fork with edits").get_by_role("button", name="Look at them").click()
    dialog = page.locator(".rewrite-view")
    expect(dialog.locator(".diff").first).to_be_visible()
    for name, size in (("", (1500, 900)), ("-phone", (390, 844))):
        page.set_viewport_size({"width": size[0], "height": size[1]})
        page.wait_for_timeout(300)
        if not dialog.count():  # The sidebar goes when the window gets narrow.
            page.get_by_role("region", name="Fork with edits").get_by_role("button", name="Look at them").click()
        expect(dialog.locator(".diff").first).to_be_visible()
        page.screenshot(path=SHOTS / f"rewrite-long{name}.png")
        assert dialog.evaluate("d => d.scrollWidth - d.clientWidth") <= 0
        # The buttons are there without scrolling to the end.
        assert dialog.evaluate("d => d.scrollHeight - d.clientHeight") > 100
        button, window = (
            dialog.get_by_role("button", name=re.compile("^Accept all")).bounding_box(),
            dialog.bounding_box(),
        )
        assert button["y"] + button["height"] <= window["y"] + window["height"]
