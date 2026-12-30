"""The image card of Forge as data. It has to be the same card as the one ui.js draws: the same job comes out of it, whatever was changed."""

from __future__ import annotations

import base64
import json
import sqlite3
from contextlib import closing

import pytest

from server.cards import block_id

from .fake_mcp import png
from .test_browser import SHOTS, browser, expect, page
from .test_panels import cards, field
from .test_plugins import ANIMA, KLEIN, PLAIN, forge, forged, reply_with, until
from .test_users import share, visitor

FOX = "<id>Fox snow</id>\n<title>{title}</title>\n<positive>\na red fox, snow\n</positive>"
FIXED = {
    **PLAIN,
    "id": "f",
    "name": "Fixed",
    "width": 832,
    "height": 1216,
    "hires": True,
    "hires_width": 1664,
    "hires_height": 2432,
    "count": 2,
    "variation": 0.1,
    "seed": 7,
}
PRESETS = [ANIMA, KLEIN, PLAIN, FIXED]
SIZE = "Portrait — 2:3"

# What stands in the block besides the prompt, and what the user changed, without the title before each name.
CASES = [
    ("", {}),
    ('<negative type="prepend">fog</negative><preset>Photo</preset><seed>12</seed>', {}),
    ("<negative>fog</negative>", {"negative": "", "type": "set", "prompt": "a blue fox", "seed": "99"}),
    ("<preset>nothing like it</preset><size>16:9</size><quality>High</quality>", {}),
    ("<preset>f</preset><size>landscape</size>", {"batches": "3", "batch size": "2", "variation": "0.25"}),
    ("<size>1280x720</size><quality>Ultra</quality>", {"hires": "off"}),
    ("<size>9000x9000</size><quality>Splendid</quality>", {"seed": ""}),
    ("<size>16:9</size>", {"size": "", "quality": "Draft"}),
    (
        "",
        {
            "size": SIZE,
            "quality": "Ultra",
            "hires": "own",
            "own hires": {"hires_scale": "9", "denoising": "0.4", "hires_steps": "12", "upscaler": "Latent"},
        },
    ),
    ("", {"size": "own", "own size": "1000 x 650", "preset": "p", "hires": "own", "own hires": {}}),
    ("", {"size": "own", "own size": "wide", "preset": ""}),
    ("<preset>Old</preset><size>portrait</size><quality>draft</quality>", {"variation": "1"}),
    (
        '<negative>fog</negative><seed>4</seed><set>{"replace": {"red fox": "white cat"}, "count": 3, "size": "square", "quality": "Fast"}</set>',
        {},
    ),
    ("<size>544x868 HR</size>", {}),
    ("<size>3:2 HR</size><quality>High</quality>", {"hires": ""}),
    ("<preset>f</preset><size>landscape hr</size>", {}),
    ("<size>HR</size>", {}),
    ("", {"hires": "on"}),
    ("", {"flipped": True, "preset": "a"}),
    ("<preset>f</preset>", {"flipped": True, "hires": "on"}),
    ("<size>3:2</size>", {"flipped": True, "quality": "High"}),
    ("", {"size": SIZE, "flipped": True, "quality": "Draft"}),
    ("", {"size": "own", "own size": "1000x650", "flipped": True}),
]


def text_of(n):
    return FOX.format(title=f"Card {n}") + "\n" + CASES[n][0]


@pytest.fixture
def deck(forged):
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": PRESETS}})
    chat, message = reply_with(forged, "\n\n".join(f"```forgeui\n{text_of(n)}\n```" for n in range(len(CASES))))
    for n, (_, state) in enumerate(CASES):
        if state:
            forged.call(
                "PUT",
                f"/api/messages/{message}/form-state",
                {
                    "block": block_id("forgeui", text_of(n)),
                    "state": {f"Card {n}: {k}": {"value": v, "componentType": "Saved"} for k, v in state.items()},
                },
            )
    return forged, chat, message


def jobs(tmp_path, message):
    with closing(sqlite3.connect(f"file:{(tmp_path / 'chat.db').as_posix()}?mode=ro", uri=True)) as db:
        extras = json.loads(db.execute("SELECT extras FROM messages WHERE id = ?", (message,)).fetchone()[0] or "[]")
    return [(e["source"], e["label"], e.get("job")) for e in extras]


def test_the_page_and_the_panel_start_the_same(deck, page, forge, tmp_path):
    client, chat, message = deck
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()

    def done(n):
        return until(
            lambda: (
                len(there := client.message(chat, message)["extras"] or []) == n
                and all(e["status"] == "done" for e in there)
            )
        )

    for n in range(
        len(CASES)
    ):  # On the page a card remembers in the browser what was picked last, so nothing is picked there.
        page.get_by_role("region", name=f"Card {n}", exact=True).get_by_role(
            "button", name="Generate", exact=True
        ).click()
        done(n + 1)
    page.screenshot(path=SHOTS / "forge-panel-cases.png")
    shown = cards(client, message)
    assert [c["panel"]["title"] for c in shown] == [f"Card {n}" for n in range(len(CASES))]
    # A card now shows the preset it was made with. That is part of both, so it must not change anything.
    for n, card in enumerate(shown):
        client.call("POST", f"/api/messages/{message}/panels/{card['id']}/press", {"action": "generate"}, expect=202)
        done(len(CASES) + n + 1)
    all_ = jobs(tmp_path, message)
    for n, (by_page, by_panel) in enumerate(zip(all_[: len(CASES)], all_[len(CASES) :], strict=True)):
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
    assert (
        names
        == ["prompt", "negative", "preset", "size", "quality", "hires", "seed", "variation", "batches", "batch size"]
        and first["panel"]["about"] == "1024 × 1024 → 2048 × 2048, Drawn"
    )
    assert [(a["id"], a.get("main", False)) for a in first["panel"]["actions"]] == [
        ("generate", True),
        ("review", False),
        ("attach", False),
        ("refer", False),
        ("refine", False),
        ("several", False),
    ]
    assert field(first, "Card 0: seed")["usual"] == "random" and field(shown[4], "Card 4: seed")["usual"] == 7
    assert [e["text"] for e in shown[6]["panel"]["body"] if e.get("tone") == "muted"] == [
        "The model asked for the size “9000x9000”, which is not possible here, so this takes that of the preset.",
        "The model asked for the quality “Splendid”, which is not possible here, so this takes the usual one.",
    ]

    def put(card, state):
        return client.call(
            "PATCH",
            f"/api/messages/{message}/panels/{card['id']}",
            {"state": {f"{card['panel']['title']}: {k}": v for k, v in state.items()}},
        )

    # A size with the quality on it, and the fields that come with a choice.
    card = put(first, {"size": SIZE, "quality": "Draft"})
    assert (
        field(card, "Card 0: size")["value"] == SIZE
        and "832 × 1216" not in card["panel"]["about"]
        and card["panel"]["about"] != first["panel"]["about"]
    )
    card = put(first, {"size": "own"})
    assert field(card, "Card 0: own size")["value"] == "" and "problem" not in field(card, "Card 0: own size")
    assert "Write it like" in field(put(first, {"own size": "wide"}), "Card 0: own size")["problem"]
    card = put(first, {"hires": "own"})
    assert [f["part"] for f in card["panel"]["body"] if f.get("part")] == [
        "hires_scale",
        "denoising",
        "hires_steps",
        "hires_cfg",
        "upscaler",
    ]
    card = put(first, {"own hires": {"denoising": 0.4, "hires_steps": 12}})
    assert (
        field(card, "Card 0: own hires", "denoising")["value"] == 0.4
        and field(card, "Card 0: own hires", "hires_steps")["value"] == 12
    )
    assert field(put(first, {"own hires": {"denoising": ""}}), "Card 0: own hires", "denoising")["value"] is None
    # An empty seed is by chance, null is what the model wrote.
    assert (
        field(put(shown[1], {"seed": ""}), "Card 1: seed")["value"] is None
        and field(put(shown[1], {"seed": None}), "Card 1: seed")["value"] == 12
    )
    # Without a prompt nothing can be pressed.
    card = put(first, {"prompt": " "})
    assert all(a["off"] for a in card["panel"]["actions"])
    client.call("POST", f"/api/messages/{message}/panels/{first['id']}/press", {"action": "generate"}, expect=400)


def test_other_blocks_and_tools(forged, forge):
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"presets": PRESETS, "direct": "Generate"}})
    _, message = reply_with(forged, "```imagegen\na lighthouse\n```")
    assert cards(forged, message) == []  # A plain block with the buttons of `blocks`.
    # The card a tool shows: what it started belongs to it, and the last seed can be kept.
    chat = forged.new_chat()
    message = forged.send(
        chat, "call plugin_forge__generate_image " + json.dumps({"id": "car", "title": "Car", "positive": "a car"})
    )
    until(lambda: forged.message(chat, message)["extras"][0]["status"] == "done")
    [card] = cards(forged, message)
    extra = forged.message(chat, message)["extras"][0]
    assert (
        card["id"].startswith("tool-")
        and card["source"] == extra["source"]
        and field(card, "Car: preset")["value"] == "a"
    )
    keep = next(a for a in card["panel"]["actions"] if a["id"] == "keep_seed")
    assert keep["more"] and str(extra["data"]["Seed"]) in keep["hint"]
    done = forged.call(
        "POST", f"/api/messages/{message}/panels/{card['id']}/press", {"action": "keep_seed"}, expect=202
    )
    assert field(done["panel"], "Car: seed")["value"] == extra["data"]["Seed"] and "keep_seed" not in [
        a["id"] for a in done["panel"]["panel"]["actions"]
    ]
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
    (
        "#img:1",
        '<seed>4</seed><set>{"replace": {"red": "blue"}, "count": 20, "quality": "Fast", "pictures": ["#img:2"]}</set>',
        {},
    ),
    ("#img:1", "<set>{not a set}</set>", {}),
]


def edit_of(n):
    return f"<title>Edit {n}</title>\n<picture>{EDITS[n][0]}</picture>\n<edit>\nMake the red car shine.\n</edit>\n{EDITS[n][1]}"


@pytest.fixture
def edits(forged, forge):
    forged.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS, "default_edit": "k"}},
    )
    chat = forged.new_chat()
    photos = [
        forged.call(
            "POST",
            "/api/attachments",
            {"name": f"{n}.png", "data": base64.b64encode(png((200, 30 * n, 30), size)).decode()},
        )
        for n, size in enumerate([(300, 200), (200, 500)], 1)
    ]
    message = forged.send(chat, "look", attachments=photos)
    pair = "<id>pair</id><title>Pair</title><positive>two cars</positive>"
    forged.call("PATCH", f"/api/messages/{message}", {"texts": {"0": f"```forgeui\n{pair}\n```"}})
    url = f"/api/messages/{message}/panels/{block_id('forgeui', pair)}"
    forged.call("PATCH", url, {"state": {"Pair: batches": 2}})
    forged.call("POST", f"{url}/press", {"action": "generate"}, expect=202)
    until(lambda: forged.message(chat, message)["extras"][0]["status"] == "done")
    assert len(forged.message(chat, message)["extras"][0]["images"]) == 2
    # Only now, since an id that is written somewhere already is not given to something new.
    forged.call(
        "PATCH",
        f"/api/messages/{message}",
        {
            "texts": {
                "0": "\n\n".join(
                    [f"```forgeui\n{pair}\n```", *(f"```forgeedit\n{edit_of(n)}\n```" for n in range(len(EDITS)))]
                )
            }
        },
    )
    for n, (_, _, state) in enumerate(EDITS):
        if state:
            forged.call(
                "PUT",
                f"/api/messages/{message}/form-state",
                {
                    "block": block_id("forgeedit", edit_of(n)),
                    "state": {f"Edit {n}: {k}": {"value": v, "componentType": "Saved"} for k, v in state.items()},
                },
            )
    return forged, chat, message


def test_the_page_and_the_panel_start_the_same_edit(edits, page, tmp_path):
    client, chat, message = edits
    before = cards(client, message)[1:]
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()

    def done(n):
        return until(
            lambda: (
                len(there := client.message(chat, message)["extras"]) == n + 1
                and all(e["status"] == "done" for e in there)
            )
        )

    for n in range(len(EDITS)):
        card = page.get_by_role("region", name=f"Edit {n}", exact=True)
        expect(card.locator(".forge-state")).to_contain_text(
            before[n]["panel"]["body"][-1]["facts"]["Size"]
        )  # The page knows it only when the picture is there.
        card.get_by_role("button", name="Edit", exact=True).click()
        done(n + 1)
    for n, card in enumerate(cards(client, message)[1:]):
        client.call("POST", f"/api/messages/{message}/panels/{card['id']}/press", {"action": "edit"}, expect=202)
        done(len(EDITS) + n + 1)
    made = client.message(chat, message)["extras"][1:]
    all_ = [
        (*job, [p["tag"] for p in e["from"]], e["data"]["Size"])
        for job, e in zip(jobs(tmp_path, message)[1:], made, strict=True)
    ]
    for n, (by_page, by_panel) in enumerate(zip(all_[: len(EDITS)], all_[len(EDITS) :], strict=True)):
        assert by_page[2]["data"]["preset"] and by_panel == by_page, f"case {n}: {EDITS[n]}"
        assert before[n]["panel"]["body"][-1]["facts"]["Size"] == by_page[4], f"case {n}"


def test_the_fields_of_an_edit(edits):
    client, _, message = edits
    shown = cards(client, message)[1:]

    def put(n, state):
        return client.call(
            "PATCH",
            f"/api/messages/{message}/panels/{shown[n]['id']}",
            {"state": {f"Edit {n}: {k}": v for k, v in state.items()}},
        )

    offs = lambda card: {a["off"] if "off" in a else "" for a in card["panel"]["actions"] if a["id"].startswith("edit")}  # noqa: E731
    first = shown[0]
    assert [f["name"].removeprefix("Edit 0: ") for f in first["panel"]["body"] if f.get("name")] == [
        "which",
        "instruction",
        "preset",
        "size",
        "quality",
        "seed",
        "batches",
    ]
    assert [(a["id"], a.get("main", False)) for a in first["panel"]["actions"]][:2] == [
        ("edit", True),
        ("edit-review", False),
    ] and first["panel"]["actions"][-1]["id"] == "several"
    assert [o["label"] for o in field(first, "Edit 0: preset")["options"]] == ["Drawn", "Photo"] and field(
        first, "Edit 0: preset"
    )["value"] == "k"  # Only those that can.
    assert (
        first["panel"]["body"][0]["pictures"][0]["tag"] == "img:1"
        and field(first, "Edit 0: quality")["options"][1]["value"] == "auto:source"
    )
    # Which of two pictures is meant has to be said.
    card = put(3, {"pictures": {"forge:pair-1": None}})
    assert (
        offs(card) == {"Choose which picture is meant."}
        and "several pictures" in field(card, "Edit 3: pictures", "forge:pair-1")["problem"]
    )
    client.call("POST", f"/api/messages/{message}/panels/{card['id']}/press", {"action": "edit"}, expect=400)
    assert offs(put(3, {"pictures": {"forge:pair-1": "forge:pair-1.2"}})) == {""}
    client.call(
        "PATCH",
        f"/api/messages/{message}/panels/{card['id']}",
        {"state": {"Edit 3: pictures": {"forge:pair-1": "img:1"}}},
        expect=400,
    )
    # Pictures that are not there, none, and no instruction.
    card = put(0, {"which": ["img:9"]})
    assert offs(card) == {"A picture is missing."} and any(
        e.get("tone") == "bad" and "#img:9" in e["text"] for e in card["panel"]["body"]
    )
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


# --- sets ---------------------------------------------------------------------

BIKE = '<set>{}</set>\n<set>{"title": "Bike", "replace": {"blue car": "red bike"}}</set>\n<set>{"title": "Night", "replace": {"morning": "night"}, "size": "3:2", "preset": "Photo"}</set>'
CAR = "<id>car</id>\n<title>{}</title>\n<positive>\na blue car, morning\n</positive>\n<negative>\nfog\n</negative>\n"
# A card with sets, and what the user changed. The names in the state are whole here.
SETS = [
    ("forgeui", CAR.format("S0") + BIKE, {}),
    (
        "forgeui",
        CAR.format("S1") + BIKE + '\n<set>{"count": 3, "add": "rain"}</set>\n<set>{not one}</set>',
        {
            "S1: left out": ["Bike"],
            "S1: added": [
                {"title": "Mine", "positive": "a tram", "negative": "", "size": "", "seed": 9},
                {"title": "Bike", "replace": {"nothing": "x"}},
            ],
            "S1, Night: quality": "Draft",
            "S1, Night: batches": "2",
        },
    ),
    (
        "forgeui",
        CAR.format("S2") + "<seed>5</seed>" + BIKE,
        {
            "S2: taken out": ["As it is", "gone"],
            "S2, Bike: prompt": "a green bike",
            "S2, Bike: seed": "",
            "S2: open": "Night",
        },
    ),
    (
        "forgeui",
        CAR.format("S3"),
        {
            "S3: as sets": {
                "positive": "two cars",
                "negative": "",
                "type": "set",
                "size": "1280x720",
                "quality": "preset",
                "preset": "Photo",
                "seed": 8,
            },
            "S3: added": [{"title": "Snow", "add": "snow"}],
        },
    ),
    (
        "forgeui",
        CAR.format("S4") + '<set>{"title": "Odd", "replace": {"nothing": "x"}}</set>',
        {},
    ),  # One set, but not the same as none.
    (
        "forgeedit",
        '<title>S5</title><picture>#img:1</picture><edit>\nMake the car red.\n</edit>\n<set>{}</set><set>{"title": "Green", "replace": {"red": "green"}, "size": "1:1"}</set><set>{"instruction": "Add snow.", "pictures": ["#img:2"], "count": 20}</set>',
        {
            "S5, Green: seed": "4",
            "S5: added": [
                {"title": "Both", "pictures": ["img:2", "img:1"], "quality": "source"},
                {"title": "None", "pictures": []},
            ],
        },
    ),
    (
        "forgeedit",
        "<title>S6</title><picture>#img:1</picture><edit>\nMake the car red.\n</edit>",
        {
            "S6: as sets": {"text": "Make it grey.", "pictures": ["img:2"], "quality": "source"},
            "S6: added": [{"title": "Hat", "positive": "Give it a hat."}],
            "S6, Hat: preset": "a",
        },
    ),
]


@pytest.fixture
def many_sets(forged, forge):
    forged.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS, "default_edit": "k"}},
    )
    chat = forged.new_chat()
    photos = [
        forged.call(
            "POST",
            "/api/attachments",
            {"name": f"{n}.png", "data": base64.b64encode(png((200, 30 * n, 30), size)).decode()},
        )
        for n, size in enumerate([(300, 200), (200, 500)], 1)
    ]
    message = forged.send(chat, "look", attachments=photos)
    forged.call(
        "PATCH",
        f"/api/messages/{message}",
        {"texts": {"0": "\n\n".join(f"```{label}\n{text}\n```" for label, text, _ in SETS)}},
    )
    for label, text, state in SETS:
        if state:
            forged.call(
                "PUT",
                f"/api/messages/{message}/form-state",
                {
                    "block": block_id(label, text),
                    "state": {k: {"value": v, "componentType": "Saved"} for k, v in state.items()},
                },
            )
    return forged, chat, message


def test_the_page_and_the_panel_start_the_same_sets(many_sets, page, tmp_path):
    client, chat, message = many_sets
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    began, shown = 0, cards(client, message)

    def alike(found):
        """Without what is by chance, but with whether it is the same for all of them."""
        seeds = {}
        return [
            (
                source,
                {
                    **job,
                    "data": {
                        **{k: v for k, v in job["data"].items() if k not in ("press", "seed")},
                        "seed": job["data"].get("seed")
                        if job["data"].get("seed", 0) < 100
                        else seeds.setdefault(job["data"]["seed"], f"chance {len(seeds)}"),
                    },
                },
                job["data"].get("press", {}).get("of"),
            )
            for source, _, job in found
        ]

    def all_done(n):
        until(
            lambda: (
                len(there := client.message(chat, message)["extras"] or []) == n
                and all(e["status"] == "done" for e in there)
            ),
            20,
        )
        return n

    for n, card in enumerate(shown):
        assert not card.get("error"), card
        label = card["panel"]["actions"][0]["label"]
        of = int(label.split(" of ")[0].split()[-1]) - (1 if n == 5 else 0)  # “None” has no picture, so it is not made.
        page.get_by_role("region", name=f"S{n}", exact=True).get_by_role("button", name=label, exact=True).click()
        began = all_done(began + of)
        done = client.call(
            "POST",
            f"/api/messages/{message}/panels/{card['id']}/press",
            {"action": card["panel"]["actions"][0]["id"]},
            expect=202,
        )
        began = all_done(began + of)
        found = jobs(tmp_path, message)[-2 * of :]
        assert alike(found[of:]) == alike(found[:of]), f"card {n}"
        assert len(done["started"]) == of and ("None" in done["note"]) == (n == 5)
    assert shown[1]["panel"]["body"][0]["options"][-1]["value"] == "Bike 2"


def test_what_can_be_done_with_sets(many_sets, forge, fake, requests):
    client, chat, message = many_sets
    first = cards(client, message)[0]
    url = f"/api/messages/{message}/panels/{first['id']}"

    def press(action, expect=202, **more):
        return client.call("POST", f"{url}/press", {"action": action, **more}, expect=expect)

    def put(**state):
        return client.call("PATCH", url, {"state": {f"S0: {k.replace('_', ' ')}": v for k, v in state.items()}})

    tabs = lambda card: [o["value"] for o in card["panel"]["body"][0]["options"]]  # noqa: E731
    open_ = lambda card: card["panel"]["body"][0]["value"]  # noqa: E731
    ids = lambda card: {a["id"]: a for a in card["panel"]["actions"]}  # noqa: E731
    assert (
        first["panel"]["about"] == "3 sets, 0 made"
        and tabs(first) == ["As it is", "Bike", "Night"]
        and ids(first)["generate"]["label"] == "Generate all 3"
    )
    card = put(open="Bike")
    changed = next(e for e in card["panel"]["body"] if e.get("marks"))
    said = lambda of: " ".join(changed["text"][a:b].strip() for a, b, kind in changed["marks"] if kind == of)  # noqa: E731
    assert said("gone") == "blue car" and said("added") == "red bike"
    assert field(card, "S0, Bike: prompt")["value"] == "a red bike, morning"
    client.call("PATCH", url, {"state": {"S0: open": "nothing"}}, expect=400)
    # Another one from what stands there, with what was changed by hand.
    client.call("PATCH", url, {"state": {"S0, Bike: prompt": "a red bike in the rain", "S0, Bike: preset": "p"}})
    card = press("add")["panel"]
    assert (
        open_(card) == "Bike, changed"
        and field(card, "S0, Bike, changed: prompt")["value"] == "a red bike in the rain"
        and field(card, "S0, Bike, changed: preset")["value"] == "p"
    )
    # Taken out and back, left out.
    card = press("take_out")["panel"]
    assert tabs(card) == ["As it is", "Bike", "Night"] and open_(card) == "Night"
    card = press("back:Bike, changed")["panel"]
    assert open_(card) == "Bike, changed" and len(tabs(card)) == 4
    card = press("none")["panel"]
    assert "none" not in ids(card) and ids(card)["generate"]["label"] == "Generate 0 of 4"
    card = press("all")["panel"]
    assert "all" not in ids(card) and "none" in ids(card)
    card = press("new")["panel"]
    assert ids(card)["generate"]["label"] == "Generate all 4"  # Nothing was made of any.
    card = press("alone")["panel"]
    assert ids(card)["generate"]["label"] == "Generate 1 of 4" and field(card, "S0: left out")["value"] == [
        "As it is",
        "Bike",
        "Night",
    ]
    card = put(left_out=[], open="Bike")
    # "Smart": the model writes a new one, beside the chat. What was changed meanwhile stays.
    done = press("smart", said="Change it to a yellow bike instead")["panel"]
    assert (
        open_(done) == "Yellow bike"
        and field(done, "S0, Yellow bike: prompt")["value"] == "a yellow bike in the rain"
        and tabs(done)[-1] == "Yellow bike"
    )
    press("smart", 400)
    assert "Try it again" in press("smart", 400, said="badly")["error"]
    # Every one of some with every one of others.
    press("take_out")
    put(open="Bike, changed")
    press("take_out")
    put(open="Bike")
    card = client.call("PATCH", url, {"state": {"S0, Bike: prompt": None, "S0, Bike: preset": None}})
    assert (
        field(card, "S0: combine")["value"] == ["Bike"]
        and field(card, "S0: combine with")["value"] == ["Night"]
        and ids(card)["combine"]["label"] == "Add 1 combined set"
    )
    card = press("combine")["panel"]
    assert (
        open_(card) == "Bike + Night"
        and field(card, "S0, Bike + Night: prompt")["value"] == "a red bike, night"
        and field(card, "S0: left out")["value"] == ["Bike", "Night"]
    )
    # Kept in the settings, and used in another card.
    note = press("save", said="Times")["note"]
    assert note == "Saved as “Times”." and press("save", said="Times")["note"] == "Replaced “Times”."
    [saved] = next(p for p in client.call("GET", "/api/plugins")["plugins"] if p["id"] == "forge")["values"][
        "saved_sets"
    ]
    assert [json.loads(x)["title"] for x in saved["sets"].splitlines()] == ["Bike + Night"] and saved[
        "for"
    ] == "Prompts"
    other = cards(client, message)[3]
    done = client.call(
        "POST", f"/api/messages/{message}/panels/{other['id']}/press", {"action": f"saved:{saved['id']}"}, expect=202
    )["panel"]
    assert open_(done) == "Bike + Night" and any(
        "do not stand in the prompt" in e.get("text", "") for e in done["panel"]["body"]
    )
    assert all(
        not a["id"].startswith("saved:") for a in cards(client, message)[5]["panel"]["actions"]
    )  # That one is an edit.
    # Only one, and only what failed.
    put(left_out=[], open="Night")
    client.call("PATCH", url, {"state": {"S0, Night: prompt": "refuse"}})
    press("this")

    def ended(n):
        return until(
            lambda: (
                len(there := client.message(chat, message)["extras"]) == n
                and all(e["status"] != "running" for e in there)
            )
        )

    ended(1)
    card = cards(client, message)[0]
    assert "failed" in ids(card) and card["panel"]["body"][0]["options"][2]["hint"] == "failed"
    assert len(press("failed")["started"]) == 1
    # Asked for in the chat: the client sends it.
    send = press("refine", said="more snow")["send"]
    assert (
        send[0] == "Change the image prompt “S0, Night” (car): more snow."
        and send[1].startswith("I changed this prompt myself.")
        and "Kept out of the image:\nfog" in send[1]
    )


def test_one_card_becomes_several(many_sets):
    client, _, message = many_sets
    client.call(
        "PATCH",
        f"/api/messages/{message}",
        {
            "texts": {
                "0": "```forgeui\n<title>Fox</title><positive>a fox</positive><ideas>snow | night</ideas>\n```\n```forgeedit\n<title>Coat</title><picture>#img:1</picture><edit>Make it red.</edit>\n```"
            }
        },
    )
    fox, coat = cards(client, message)
    assert "snow, night" in next(a for a in fox["panel"]["actions"] if a["id"] == "refine")["hint"]
    for card, name in ((fox, "Fox"), (coat, "Coat")):
        url = f"/api/messages/{message}/panels/{card['id']}"
        client.call("PATCH", url, {"state": {f"{name}: seed": 7}})
        done = client.call("POST", f"{url}/press", {"action": "several"}, expect=202)["panel"]["panel"]
        assert (
            done["about"] == "One set"
            and next(f["value"] for f in done["body"] if f.get("name") == f"{name}, As it is: seed") == 7
        )
        assert "Back to one" in next(a for a in done["actions"] if a["id"] == "one")["label"]
        done = client.call("POST", f"{url}/press", {"action": "one"}, expect=202)["panel"]["panel"]
        assert field({"panel": done}, f"{name}: seed")["value"] == 7


def test_who_may_save_sets(many_sets):
    client, chat, message = many_sets
    bob = visitor(client, "Bob", computer=True)
    share(client, "chat", chat, bob, "interact")
    card = cards(bob, message)[0]
    assert "save" not in [a["id"] for a in card["panel"]["actions"]] and "save" in [
        a["id"] for a in cards(client, message)[0]["panel"]["actions"]
    ]
    bob.call("POST", f"/api/messages/{message}/panels/{card['id']}/press", {"action": "save", "said": "x"}, expect=400)
