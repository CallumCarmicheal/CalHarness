"""Summaries of the Library's files, written while nothing else is to do."""

from __future__ import annotations

import json
import sqlite3
import time

import pytest

from server import describing

from .fake_lmstudio import text_of
from .fake_mcp import png
from .test_library import attach

LOG = "The lamp was red again. " * 40


def until(check, seconds=15):
    end = time.time() + seconds
    while not (found := check()):
        assert time.time() < end, "It did not happen in time"
        time.sleep(0.05)
    return found


@pytest.fixture
def quick(start_app, monkeypatch):
    """As if minutes were moments."""
    monkeypatch.setattr(describing, "TICK", 0.1)
    client = start_app()
    client.served.app.state.api.describer.minute = 0.3
    client.call("PATCH", "/api/settings", {"library_idle": 1, "ui_mode": "off"})
    return client


def add(client, name, text, folder=""):
    return client.call("POST", "/api/library", {"name": name, "folder": folder, "text": text})


def item(client, id):
    return client.call("GET", f"/api/library/{id}")


def ours(requests):
    return [r for r in requests if text_of(r["messages"][0]["content"]).startswith("You describe files")]


def test_the_answer_is_read():
    assert describing.read('**Summary:** A log.\n\n**Tags:** Lamp, sea;  lamp, "Red light".') == (
        "A log.",
        "lamp, sea, red light",
    )
    assert describing.read("Only this.") == ("Only this.", "")
    assert len(describing.read("word " * 400)[0]) <= describing.SUMMARY + 1


def test_a_long_text_comes_in_pieces():
    text = "".join(chr(97 + i % 26) for i in range(1000))
    assert describing.pieces(text, 1000) == [text] and "".join(describing.pieces(text, 300)) == text
    few = describing.pieces(text, 50)
    assert len(few) == describing.PIECES and few[0] == text[:50] and few[-1] == text[-50:]


def test_files_get_a_summary_when_all_is_quiet(quick, requests):
    log, short = add(quick, "log.md", LOG), add(quick, "short.md", "Hello.")
    done = until(lambda: (i := item(quick, log["id"]))["summary"] and i)
    assert (
        done["summary"].startswith("A keeper's log")
        and done["tags"] == "lamp, harbour, log"
        and done["summary_of"] == done["version"]
        and done["about"] == ""
    )
    state = quick.call("GET", "/api/library/describing")
    assert state["left"] == 0 and item(quick, short["id"])["summary"] == ""
    assert [h["id"] for h in quick.call("GET", "/api/library/search?q=harbour")["found"]] == [log["id"]]
    # A new version gets a new one.
    count = len(ours(requests))
    quick.call("PATCH", f"/api/library/{log['id']}", {"text": LOG + "The end."})
    until(lambda: len(ours(requests)) > count and (i := item(quick, log["id"]))["summary_of"] == i["version"])
    assert quick.call("GET", "/api/chats") == []  # Hidden.


def test_turned_off_only_what_is_asked_for_is_described(quick, requests):
    quick.call("PATCH", "/api/settings", {"library_summaries": False})
    a, b = add(quick, "a.md", LOG), add(quick, "b.md", LOG)
    time.sleep(1)
    assert not ours(requests)
    quick.call("POST", f"/api/library/{b['id']}/describe")
    until(lambda: item(quick, b["id"])["summary"])
    time.sleep(0.5)
    assert item(quick, a["id"])["summary"] == ""


def test_it_stops_for_a_chat_and_goes_on_later(quick, requests, tmp_path):
    slow = add(quick, "slow.md", "This is a slow text. " + LOG)
    until(lambda: ours(requests))
    until(lambda: quick.call("GET", "/api/library/describing")["now"] == "slow.md")
    time.sleep(0.4)  # Something of it is written.
    # A long quiet time, so that it does not come back by itself.
    quick.call("PATCH", "/api/settings", {"library_idle": 1000})
    quick.send(quick.new_chat(), "hello")
    base = sqlite3.connect(tmp_path / "chat.db")
    draft = base.execute("SELECT text, version, failed FROM library_drafts").fetchone()
    base.close()
    assert "A keeper's log".startswith(draft[0][:14]) and draft[0] and draft[2] == 0
    assert item(quick, slow["id"])["summary"] == ""
    count = len(ours(requests))
    quick.call("PATCH", "/api/settings", {"library_idle": 1})
    until(lambda: item(quick, slow["id"])["summary"])
    again = ours(requests)[count]
    assert again["messages"][-1] == {"role": "assistant", "content": draft[0]}
    done = item(quick, slow["id"])
    assert done["summary"].startswith("A keeper's log of the red lamp") and done["tags"] == "lamp, harbour, log"


def test_a_long_text_keeps_the_notes_on_its_pieces(quick, requests, monkeypatch):
    monkeypatch.setattr(describing, "PIECE", 400)
    long = add(quick, "long.md", "".join(f"Night {i}. The lamp was red. " for i in range(200)))
    until(lambda: item(quick, long["id"])["summary"])
    asked = [text_of(r["messages"][1]["content"]) for r in ours(requests)]
    assert sum("Below is piece" in a for a in asked) == len(asked) - 1 >= 3 and "1. Notes on a piece." in asked[-1]


def test_an_image_is_shown_to_the_model(quick, requests):
    part = attach(quick, "dot.png", png())
    quick.send(quick.new_chat(), "look", attachments=[part])
    until(lambda: item(quick, part["id"])["summary"])
    assert ours(requests)[-1]["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/png")


def test_no_model_is_loaded_for_it(quick, requests, monkeypatch):
    async def none(settings):
        return [{"id": "fake-good", "loaded": False, "vision": True, "context_length": 8192}]

    monkeypatch.setattr(quick.served.app.state.api.agent, "list_models", none)
    add(quick, "log.md", LOG)
    time.sleep(1)
    assert not ours(requests)


def test_a_knowledge_base_gets_its_text(client, requests):
    add(client, "log.md", LOG, "sea")
    add(client, "plan.md", "Build it.", "sea/deep")
    client.call("PUT", "/api/library/knowledge", {"path": "sea", "on": True})
    assert (
        client.call("POST", "/api/library/knowledge/suggest", {"path": "sea"})["about"]
        == "The harbour and its lamp: logs and notes. Knows only names."
    )
    sent = text_of(requests[-1]["messages"][1]["content"])
    assert "- log.md: starts with: The lamp was red" in sent and "- deep/plan.md" in sent
    client.call("POST", "/api/library/folders", {"path": "empty"})
    assert "nothing to describe" in json.dumps(
        client.call("POST", "/api/library/knowledge/suggest", {"path": "empty"}, expect=400)
    )


def test_a_made_picture_is_described_from_what_is_seen(quick, requests):
    """Its prompt is no description, and is not shown to the model, which would copy it."""
    from server import library
    from server import media as files

    api = quick.served.app.state.api
    folder, media = api.config.library_dir, api.config.media_dir
    urls = {name: files.save(media, png((ord(name), 9, 9), (64, 40)), "image/png") for name in "abcd"}
    quick.call("PATCH", "/api/settings", {"library_summaries": False})
    chat = quick.new_chat()
    prompt = "masterpiece, best quality, red lamp"

    def fill(c):
        for name in ("a", "b", "c", "d"):
            library.file_made(
                c,
                folder,
                media,
                chat,
                {"plugin": "forge", "label": f"Lamp {name}", "images": [urls[name]], "partial": name == "d"},
                prompt,
            )
        # As it was before: the prompt stood as the description. The user wrote one of them anew.
        c.execute("UPDATE library_items SET about = ?, summary_of = 'x'", (prompt,))
        c.execute("UPDATE library_items SET about = 'My lamp' WHERE path LIKE '%Lamp b%'")
        library.drop_prompts(c)
        return {i["path"][11:12]: i for i in library.within(c, "*", library.listed)}

    async def run():
        return await api.db.run(fill)

    import asyncio

    found = asyncio.run_coroutine_threadsafe(run(), api.describer.loop.get_loop()).result(10)
    assert [found[n]["about"] for n in "abcd"] == ["", "My lamp", "", ""] and [
        found[n]["summary_of"] for n in "abcd"
    ] == [None, None, None, "x"]
    assert found["a"]["made"]["prompt"] == prompt
    assert len(quick.call("GET", "/api/library/search?q=masterpiece")["found"]) == 4  # It can still be found by it.
    count = len(ours(requests))
    quick.call("POST", f"/api/library/{found['a']['id']}/describe", {})
    done = until(lambda: (i := item(quick, found["a"]["id"]))["summary"] and i)
    asked = str(ours(requests)[count]["messages"][1]["content"][0])
    assert "own words" in asked and "red lamp" not in asked and done["about"] == ""
