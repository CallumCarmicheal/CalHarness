"""The image card of Forge as data. It has to be the same card as the one ui.js draws: the same job comes out of it, whatever was changed."""

from __future__ import annotations

import base64
import json
import sqlite3
from contextlib import closing

import pytest

from server.cards import block_id

from .fake_mcp import png
from .test_browser import SHOTS, browser, expect, page  # noqa: F401

from .test_panels import cards, field
from .test_plugins import ANIMA, KLEIN, PLAIN, forge, forged, reply_with, until  # noqa: F401

FOX = "<id>Fox snow</id>\n<title>{title}</title>\n<positive>\na red fox, snow\n</positive>"
FIXED = {**PLAIN, "id": "f", "name": "Fixed", "width": 832, "height": 1216, "hires": True, "hires_width": 1664, "hires_height": 2432, "count": 2, "variation": 0.1, "seed": 7}
PRESETS = [ANIMA, KLEIN, PLAIN, FIXED]
SIZE = "Portrait — 2:3"

# What stands in the block besides the prompt, and what the user changed, without the title before each name.
CASES = [
    ("", {}),
    ("<negative type=\"prepend\">fog</negative><preset>Photo</preset><seed>12</seed>", {}),
    ("<negative>fog</negative>", {"negative": "", "type": "set", "prompt": "a blue fox", "seed": "99"}),
    ("<preset>nothing like it</preset><size>16:9</size><quality>High</quality>", {}),
    ("<preset>f</preset><size>landscape</size>", {"batches": "3", "batch size": "2", "variation": "0.25"}),
    ("<size>1280x720</size><quality>Ultra</quality>", {"hires": "off"}),
    ("<size>9000x9000</size><quality>Splendid</quality>", {"seed": ""}),
    ("<size>16:9</size>", {"size": "", "quality": "Draft"}),
    ("", {"size": SIZE, "quality": "Ultra", "hires": "own", "own hires": {"hires_scale": "9", "denoising": "0.4", "hires_steps": "12", "upscaler": "Latent"}}),
    ("", {"size": "own", "own size": "1000 x 650", "preset": "p", "hires": "own", "own hires": {}}),
    ("", {"size": "own", "own size": "wide", "preset": ""}),
    ("<preset>Old</preset><size>portrait</size><quality>draft</quality>", {"variation": "1"}),
    ('<negative>fog</negative><seed>4</seed><set>{"replace": {"red fox": "white cat"}, "count": 3, "size": "square", "quality": "Fast"}</set>', {}),
]


def text_of(n):
    return FOX.format(title=f"Card {n}") + "\n" + CASES[n][0]


@pytest.fixture
def deck(forged):  # noqa: F811
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": PRESETS}})
    chat, message = reply_with(forged, "\n\n".join(f"```forgeui\n{text_of(n)}\n```" for n in range(len(CASES))))
    for n, (_, state) in enumerate(CASES):
        if state:
            forged.call("PUT", f"/api/messages/{message}/form-state", {"block": block_id("forgeui", text_of(n)), "state": {f"Card {n}: {k}": {"value": v, "componentType": "Saved"} for k, v in state.items()}})
    return forged, chat, message


def jobs(tmp_path, message):
    with closing(sqlite3.connect(f"file:{(tmp_path / 'chat.db').as_posix()}?mode=ro", uri=True)) as db:
        extras = json.loads(db.execute("SELECT extras FROM messages WHERE id = ?", (message,)).fetchone()[0] or "[]")
    return [(e["source"], e["label"], e.get("job")) for e in extras]


def test_the_page_and_the_panel_start_the_same(deck, page, forge, tmp_path):  # noqa: F811
    client, chat, message = deck
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    done = lambda n: until(lambda: len(there := client.message(chat, message)["extras"] or []) == n and all(e["status"] == "done" for e in there))  # noqa: E731
    for n in range(len(CASES)):  # On the page a card remembers in the browser what was picked last, so nothing is picked there.
        page.get_by_role("region", name=f"Card {n}", exact=True).get_by_role("button", name="Generate", exact=True).click()
        done(n + 1)
    page.screenshot(path=SHOTS / "forge-panel-cases.png")
    shown = cards(client, message)
    assert [c["panel"]["title"] for c in shown] == [f"Card {n}" for n in range(len(CASES))]
    # A card now shows the preset it was made with. That is part of both, so it must not change anything.
    for n, card in enumerate(shown):
        client.call("POST", f"/api/messages/{message}/panels/{card['id']}/press", {"action": "generate"}, expect=202)
        done(len(CASES) + n + 1)
    all_ = jobs(tmp_path, message)
    for n, (by_page, by_panel) in enumerate(zip(all_[:len(CASES)], all_[len(CASES):], strict=True)):
        assert by_panel == by_page, f"case {n}: {CASES[n]}"
    # The sizes that are shown are those that were made, and both numbers count up together.
    made = client.message(chat, message)["extras"]
    for card in shown:
        first, second = (e for e in made if e["source"] == card["source"])
        facts = card["panel"]["body"][-1]["facts"]
        assert facts["Size"].split(" → ")[0] == first["data"]["Size"], card["panel"]["title"]
        assert second["tag"].startswith(f"{first['tag']}.")


def test_the_fields_of_a_card(deck):
    client, _, message = deck
    shown = cards(client, message)
    first = shown[0]
    names = [f["name"].removeprefix("Card 0: ") for f in first["panel"]["body"] if f.get("name")]
    assert names == ["prompt", "negative", "preset", "size", "quality", "hires", "seed", "variation", "batches", "batch size"] and first["panel"]["about"] == "1024 × 1024 → 2048 × 2048, Drawn"
    assert [(a["id"], a.get("main", False)) for a in first["panel"]["actions"]] == [("generate", True), ("review", False), ("attach", False), ("refer", False)]
    assert field(first, "Card 0: seed")["usual"] == "random" and field(shown[4], "Card 4: seed")["usual"] == 7
    assert [e["text"] for e in shown[6]["panel"]["body"] if e.get("tone") == "muted"] == ["The model asked for the size “9000x9000”, which is not possible here, so this takes that of the preset.", "The model asked for the quality “Splendid”, which is not possible here, so this takes the usual one."]
    put = lambda card, state: client.call("PATCH", f"/api/messages/{message}/panels/{card['id']}", {"state": {f"{card['panel']['title']}: {k}": v for k, v in state.items()}})  # noqa: E731
    # A size with the quality on it, and the fields that come with a choice.
    card = put(first, {"size": SIZE, "quality": "Draft"})
    assert field(card, "Card 0: size")["value"] == SIZE and "832 × 1216" not in card["panel"]["about"] and card["panel"]["about"] != first["panel"]["about"]
    card = put(first, {"size": "own"})
    assert field(card, "Card 0: own size")["value"] == "" and "problem" not in field(card, "Card 0: own size")
    assert "Write it like" in field(put(first, {"own size": "wide"}), "Card 0: own size")["problem"]
    card = put(first, {"hires": "own"})
    assert [f["part"] for f in card["panel"]["body"] if f.get("part")] == ["hires_scale", "denoising", "hires_steps", "hires_cfg", "upscaler"]
    card = put(first, {"own hires": {"denoising": 0.4, "hires_steps": 12}})
    assert field(card, "Card 0: own hires", "denoising")["value"] == 0.4 and field(card, "Card 0: own hires", "hires_steps")["value"] == 12
    assert field(put(first, {"own hires": {"denoising": ""}}), "Card 0: own hires", "denoising")["value"] is None
    # An empty seed is by chance, null is what the model wrote.
    assert field(put(shown[1], {"seed": ""}), "Card 1: seed")["value"] is None and field(put(shown[1], {"seed": None}), "Card 1: seed")["value"] == 12
    # Without a prompt nothing can be pressed.
    card = put(first, {"prompt": " "})
    assert all(a["off"] for a in card["panel"]["actions"])
    client.call("POST", f"/api/messages/{message}/panels/{first['id']}/press", {"action": "generate"}, expect=400)


def test_other_blocks_and_tools(forged, forge):  # noqa: F811
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": PRESETS, "direct": "Generate"}})
    sets = '<title>Two</title><positive>a fox</positive><set>{"seed": 1}</set><set>{"seed": 2}</set>'
    _, message = reply_with(forged, f"```imagegen\na lighthouse\n```\n```forgeui\n{sets}\n```")
    [card] = cards(forged, message)  # The first is a plain block with the buttons of `blocks`.
    assert "only in the browser" in card["panel"]["problem"] and card["panel"]["actions"] == []
    # The card a tool shows: what it started belongs to it, and the last seed can be kept.
    chat = forged.new_chat()
    message = forged.send(chat, "call plugin_forge__generate_image " + json.dumps({"id": "car", "title": "Car", "positive": "a car"}))
    until(lambda: forged.message(chat, message)["extras"][0]["status"] == "done")
    [card] = cards(forged, message)
    extra = forged.message(chat, message)["extras"][0]
    assert card["id"].startswith("tool-") and card["source"] == extra["source"] and field(card, "Car: preset")["value"] == "a"
    keep = next(a for a in card["panel"]["actions"] if a["id"] == "keep_seed")
    assert keep["more"] and str(extra["data"]["Seed"]) in keep["hint"]
    done = forged.call("POST", f"/api/messages/{message}/panels/{card['id']}/press", {"action": "keep_seed"}, expect=202)
    assert field(done["panel"], "Car: seed")["value"] == extra["data"]["Seed"] and "keep_seed" not in [a["id"] for a in done["panel"]["panel"]["actions"]]
    done = forged.call("POST", f"/api/messages/{message}/panels/{card['id']}/press", {"action": "refer"}, expect=202)
    assert done["started"][0]["tag"] == "forge:car-1.2" and done["started"][0]["attach"] == "reference"


# --- edits ------------------------------------------------------------------

# The same for forgeedit: the pictures, what else stands in the block, and what the user changed. forge:pair-1 has two pictures, img:1 is 300 x 200 and img:2 is 200 x 500.
EDITS = [
    ("#img:1", "", {}),
    ("#img:2, #img:1", "<preset>Photo</preset><quality>source</quality><seed>5</seed>", {}),
    ("#forge:pair-1.2", "<preset>Old</preset><size>16:9</size><quality>High</quality>", {}),
    ("#forge:pair-1", "<size>square</size>", {"pictures": {"forge:pair-1": "forge:pair-1.1"}, "batches": "3"}),
    ("#img:1", "<size>1000x700</size><quality>Ultra</quality>", {"instruction": "Make it green."}),
    ("#img:1", "<size>portrait</size>", {"size": "", "quality": "Draft", "preset": "a"}),
    ("#img:1", "<size>9000x9000</size><quality>Splendid</quality>", {"quality": "auto:source", "seed": "3"}),
    ("#img:1", "<quality>source</quality>", {"size": SIZE, "which": ["img:2", "forge:pair-1.1"]}),
    ("#img:1", '<seed>4</seed><set>{"replace": {"red": "blue"}, "count": 20, "quality": "Fast", "pictures": ["#img:2"]}</set>', {}),
    ("#img:1", "<set>{not a set}</set>", {}),
]


def edit_of(n):
    return f"<title>Edit {n}</title>\n<picture>{EDITS[n][0]}</picture>\n<edit>\nMake the red car shine.\n</edit>\n{EDITS[n][1]}"


@pytest.fixture
def edits(forged, forge):  # noqa: F811
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS, "default_edit": "k"}})
    chat = forged.new_chat()
    photos = [forged.call("POST", "/api/attachments", {"name": f"{n}.png", "data": base64.b64encode(png((200, 30 * n, 30), size)).decode()}) for n, size in enumerate([(300, 200), (200, 500)], 1)]
    message = forged.send(chat, "look", attachments=photos)
    pair = "<id>pair</id><title>Pair</title><positive>two cars</positive>"
    forged.call("PATCH", f"/api/messages/{message}", {"texts": {"0": f"```forgeui\n{pair}\n```"}})
    url = f"/api/messages/{message}/panels/{block_id('forgeui', pair)}"
    forged.call("PATCH", url, {"state": {"Pair: batches": 2}})
    forged.call("POST", f"{url}/press", {"action": "generate"}, expect=202)
    until(lambda: forged.message(chat, message)["extras"][0]["status"] == "done")
    assert len(forged.message(chat, message)["extras"][0]["images"]) == 2
    # Only now, since an id that is written somewhere already is not given to something new.
    forged.call("PATCH", f"/api/messages/{message}", {"texts": {"0": "\n\n".join([f"```forgeui\n{pair}\n```", *(f"```forgeedit\n{edit_of(n)}\n```" for n in range(len(EDITS)))])}})
    for n, (_, _, state) in enumerate(EDITS):
        if state:
            forged.call("PUT", f"/api/messages/{message}/form-state", {"block": block_id("forgeedit", edit_of(n)), "state": {f"Edit {n}: {k}": {"value": v, "componentType": "Saved"} for k, v in state.items()}})
    return forged, chat, message


def test_the_page_and_the_panel_start_the_same_edit(edits, page, tmp_path):  # noqa: F811
    client, chat, message = edits
    before = cards(client, message)[1:]
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    done = lambda n: until(lambda: len(there := client.message(chat, message)["extras"]) == n + 1 and all(e["status"] == "done" for e in there))  # noqa: E731
    for n in range(len(EDITS)):
        card = page.get_by_role("region", name=f"Edit {n}", exact=True)
        expect(card.locator(".forge-state")).to_contain_text(before[n]["panel"]["body"][-1]["facts"]["Size"])  # The page knows it only when the picture is there.
        card.get_by_role("button", name="Edit", exact=True).click()
        done(n + 1)
    for n, card in enumerate(cards(client, message)[1:]):
        client.call("POST", f"/api/messages/{message}/panels/{card['id']}/press", {"action": "edit"}, expect=202)
        done(len(EDITS) + n + 1)
    made = client.message(chat, message)["extras"][1:]
    all_ = [(*job, [p["tag"] for p in e["from"]], e["data"]["Size"]) for job, e in zip(jobs(tmp_path, message)[1:], made, strict=True)]
    for n, (by_page, by_panel) in enumerate(zip(all_[:len(EDITS)], all_[len(EDITS):], strict=True)):
        assert by_page[2]["data"]["preset"] and by_panel == by_page, f"case {n}: {EDITS[n]}"
        assert before[n]["panel"]["body"][-1]["facts"]["Size"] == by_page[4], f"case {n}"


def test_the_fields_of_an_edit(edits):
    client, _, message = edits
    shown = cards(client, message)[1:]
    put = lambda n, state: client.call("PATCH", f"/api/messages/{message}/panels/{shown[n]['id']}", {"state": {f"Edit {n}: {k}": v for k, v in state.items()}})  # noqa: E731
    offs = lambda card: {a["off"] if "off" in a else "" for a in card["panel"]["actions"]}  # noqa: E731
    first = shown[0]
    assert [f["name"].removeprefix("Edit 0: ") for f in first["panel"]["body"] if f.get("name")] == ["which", "instruction", "preset", "size", "quality", "seed", "batches"]
    assert [(a["id"], a.get("main", False)) for a in first["panel"]["actions"]][:2] == [("edit", True), ("edit-review", False)] and all(a["id"].startswith("edit") for a in first["panel"]["actions"])
    assert [o["label"] for o in field(first, "Edit 0: preset")["options"]] == ["Drawn", "Photo"] and field(first, "Edit 0: preset")["value"] == "k"  # Only those that can.
    assert first["panel"]["body"][0]["pictures"][0]["tag"] == "img:1" and field(first, "Edit 0: quality")["options"][1]["value"] == "auto:source"
    # Which of two pictures is meant has to be said.
    card = put(3, {"pictures": {"forge:pair-1": None}})
    assert offs(card) == {"Choose which picture is meant."} and "several pictures" in field(card, "Edit 3: pictures", "forge:pair-1")["problem"]
    client.call("POST", f"/api/messages/{message}/panels/{card['id']}/press", {"action": "edit"}, expect=400)
    assert offs(put(3, {"pictures": {"forge:pair-1": "forge:pair-1.2"}})) == {""}
    client.call("PATCH", f"/api/messages/{message}/panels/{card['id']}", {"state": {"Edit 3: pictures": {"forge:pair-1": "img:1"}}}, expect=400)
    # Pictures that are not there, none, and no instruction.
    card = put(0, {"which": ["img:9"]})
    assert offs(card) == {"A picture is missing."} and any(e.get("tone") == "bad" and "#img:9" in e["text"] for e in card["panel"]["body"])
    assert offs(put(0, {"which": []})) == {"There is no picture to change yet."}
    assert offs(put(0, {"which": None, "instruction": " "})) == {"Say what to change."}
    # Without a preset that can edit it says what to do.
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [PLAIN]}})
    assert "No preset supports editing" in cards(client, message)[1]["panel"]["problem"]


def test_a_photo_that_was_turned(tmp_path):
    from PIL import Image

    from server.pictures import size_of
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (300, 200)).save(tmp_path / "a.jpg", exif=exif)
    (tmp_path / "b.png").write_bytes(b"no picture")
    assert size_of(tmp_path / "a.jpg") == (200, 300) and size_of(tmp_path / "b.png") is None
