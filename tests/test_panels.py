"""Cards of plugins as data, see server/panels.py. With a small plugin that has one of everything, apart from Forge."""

from __future__ import annotations

import json
import time

import pytest

from server.cards import block_id
from server.panels import Element, Field, Panel, Wrong, changes, merged, opened, shaped

from .test_plugins import reply_with, until
from .test_users import share, visitor

MANIFEST = {
    "name": "Kitchen",
    "panels": {"labels": ["dish", "stuck", "broken", "odd", "shy"]},
    "settings": [{"key": "salt", "label": "Salt", "type": "number", "default": 1}],
    "ui": {
        "script": "ui.js",
        "components": ["Dish"],
        "actions": [{"id": "cook", "label": "Cook"}, {"id": "serve", "label": "Serve", "attach": True}],
    },
}
CODE = """
import time
from server.plugins import Action, Element, Field, Panel, PluginError, Pressed, Result, Start

async def run(job):
    return Result(f"{job.block.text} {job.data}")

def panel(view):
    if view.label == "stuck":
        time.sleep(4)
    if view.label == "broken":
        raise ValueError("x")
    if view.label == "odd":
        return Panel("Odd", body=[Field("dial", "a", "A")])
    if view.label == "shy":
        return None
    get = lambda name, usual=None: view.state.get(name, usual)
    options = [{"value": "a", "label": "A"}, {"value": "b", "label": "B", "off": "Sold out"}, {"value": "c", "label": "C", "hint": "Hot"}]
    return Panel("Soup", f"for {get('people', '2')}", [
        Element("heading", "What is in it"), Element("text", view.text, "Recipe", "muted", [(0, 2, "name")]), Element("facts", facts={"Salt": view.settings["salt"], "Made": len(view.made)}),
        Element("pictures", pictures=[{"tag": p["tag"], "label": p["label"], "url": p["url"]} for p in view.pictures]),
        Element("tabs", name="course", value=get("course", "a"), options=options), Element("heading", "More", fold=True),
        Field("text", "name", "Name", get("name", "Soup"), limit=8), Field("long", "steps", "Steps", get("steps", ""), rows=4), Field("number", "people", "People", float(get("people", "2") or 0), min=1, max=12, whole=True, empty=True, as_text=True, usual=2),
        Field("number", "heat", "Heat", get("heat", 0.5), min=0, max=1), Field("switch", "hot", "Hot", get("hot", True)), Field("choice", "spoon", "Spoon", get("spoon", "a"), options=options), Field("choice", "bowl", "Bowl", get("bowl", "a"), options=options, other=True),
        Field("choices", "herbs", "Herbs", get("herbs", []), options=options), Field("picture", "photo", "Photo", get("photo", []), most=1), Field("text", "fixed", "Fixed", "x", off="Not today"),
        Field("number", "fine", "Pepper", get("fine", {}).get("pepper"), part="pepper"), Field("text", "fine", "Oil", get("fine", {}).get("oil"), part="oil"),
    ], [Action("cook", "Cook", main=True), Action("serve", "Serve"), Action("name", "Name it", asks="A name", more=True), Action("burn", "Burn", danger=True, off="No fire"), Action("salt", "More salt"), Action("two", "Two"), Action("tell", "Tell"), Action("reset", "Reset")])

async def press(view, action):
    if action == "name":
        return Pressed(state={"name": view.said}, note=await view.ask("Say hello", view.said) and "Named")
    if action == "salt":
        return Pressed(save={"salt": 3})
    if action == "tell":
        return Pressed(write="Soup!", send=("Eat", "It is hot"))
    if action == "reset":
        return Pressed(state={"name": None, "fine": {"oil": None}})
    if action == "two":
        return Pressed([Start("cook", "one", "Soup, one"), Start("nothing", "two", "Soup, two")])
    return Pressed([Start(action, view.text, "Soup", data={"people": view.state.get("people")})])
"""
DISH = "```dish\nboil it\n```"


@pytest.fixture
def kitchen(client, tmp_path):
    folder = tmp_path / "plugins" / "kitchen"
    folder.mkdir(parents=True)
    (folder / "plugin.json").write_text(json.dumps(MANIFEST))
    (folder / "plugin.py").write_text(CODE)
    (folder / "ui.js").write_text("export default () => []")
    client.call("POST", "/api/plugins/reload", {})
    client.call("PATCH", "/api/plugins/kitchen", {"enabled": True})
    return client


def cards(client, message):
    return client.call("GET", f"/api/messages/{message}/panels")["panels"]


def put(client, message, state, expect=None, id=None):
    return client.call(
        "PATCH", f"/api/messages/{message}/panels/{id or block_id('dish', 'boil it')}", {"state": state}, expect=expect
    )


def press(client, message, action, expect=202, **more):
    return client.call(
        "POST",
        f"/api/messages/{message}/panels/{block_id('dish', 'boil it')}/press",
        {"action": action, **more},
        expect=expect,
    )


def field(card, name, part=None):
    return next(f for f in card["panel"]["body"] if f.get("name") == name and f.get("part") == part)


def test_the_name_of_a_block_is_that_of_the_page():
    """The same cases are in web/src/pluginUi.test.ts."""
    assert [block_id(*x) for x in (("Dish", " boil it\n"), ("dish", "Füße 🍲"), ("dish", ""))] == [
        "dish:11i3w5s",
        "dish:18osr93",
        "dish:45h",
    ]


def test_a_card_and_its_fields(kitchen, requests):
    chat, message = reply_with(kitchen, f"One\n```python\nx\n```\nand\n{DISH}\n\n```shy\nx\n```")
    assert (
        next(p for p in kitchen.call("GET", "/api/plugins")["plugins"] if p["id"] == "kitchen")["panels"]
        == MANIFEST["panels"]
    )
    [card] = cards(kitchen, message)  # The shy one stays a block of code.
    assert (card["plugin"], card["part"], card["block"], card["id"], card["source"], card["scope"]) == (
        "kitchen",
        0,
        1,
        block_id("dish", "boil it"),
        f"{card['id']}/Soup",
        f"{card['id']}/",
    )
    assert (
        card["panel"]["title"] == "Soup"
        and card["panel"]["about"] == "for 2"
        and [a["id"] for a in card["panel"]["actions"] if a.get("main")] == ["cook"]
    )
    assert card["panel"]["body"][1] == {
        "kind": "text",
        "text": "boil it",
        "label": "Recipe",
        "tone": "muted",
        "marks": [[0, 2, "name"]],
    }
    assert field(card, "people") == {
        "kind": "number",
        "name": "people",
        "label": "People",
        "value": 2,
        "usual": 2,
        "min": 1,
        "max": 12,
        "whole": True,
        "empty": True,
    }  # as_text is nobody's business.
    # Only what is named changes, and it is kept as the page keeps it.
    kitchen.call(
        "PUT",
        f"/api/messages/{message}/form-state",
        {
            "block": card["id"],
            "state": {
                "Soup: folded": {"value": True, "componentType": "Saved"},
                "name": {"value": "Stew", "componentType": "Saved"},
            },
        },
    )
    assert field(cards(kitchen, message)[0], "name")["value"] == "Stew"
    card = put(kitchen, message, {"people": 40.4, "herbs": ["a", "c"], "fine": {"pepper": 2}, "course": "c"})
    assert (
        field(card, "people")["value"] == 12
        and card["panel"]["about"] == "for 12"
        and field(card, "fine", "pepper")["value"] == 2
    )
    put(kitchen, message, {"fine": {"oil": "much"}, "people": ""})
    kept = kitchen.message(chat, message)["form_state"][card["id"]]
    assert {k: v["value"] for k, v in kept.items()} == {
        "Soup: folded": True,
        "name": "Stew",
        "people": "",
        "herbs": ["a", "c"],
        "fine": {"pepper": 2, "oil": "much"},
        "course": "c",
    } and kept["fine"]["componentType"] == "Saved"
    assert "name" not in opened(
        put(kitchen, message, {"name": None}) and kitchen.message(chat, message)["form_state"][card["id"]]
    )
    # What is not possible is said, and nothing of it is kept.
    for state, why in (
        ({"salt": 1}, "no field"),
        ({"name": "far too long"}, "at most 8"),
        ({"name": 3}, "text"),
        ({"people": "3"}, "number"),
        ({"people": True}, "number"),
        ({"hot": 1}, "on or off"),
        ({"spoon": "b"}, "Sold out"),
        ({"spoon": "x"}, "no option"),
        ({"herbs": "a"}, "list"),
        ({"herbs": ["x"]}, "no option"),
        ({"photo": ["a", "b"]}, "at most 1"),
        ({"fixed": "y"}, "Not today"),
        ({"fine": 3}, "parts"),
        ({"fine": {"salt": 3}}, "parts"),
        ({}, "what was changed"),
        ("x", "what was changed"),
    ):
        assert why in put(kitchen, message, state, 400)["error"], state
    assert (
        put(kitchen, message, {"bowl": "my own"})
        and put(kitchen, message, {"steps": "x" * 199_000})
        and put(kitchen, message, {"bowl": "y"})
        and put(kitchen, message, {"steps": "x" * 201_000}, 400)
    )
    kitchen.call("PATCH", f"/api/messages/{message}/panels/nothing", {"state": {"name": "x"}}, expect=404)


def test_what_a_press_does(kitchen):
    chat, message = reply_with(kitchen, DISH)
    put(kitchen, message, {"people": 3})
    done = press(kitchen, message, "cook")
    [begun] = done["started"]
    assert (
        begun["tag"] == "kitchen:soup-1"
        and begun["attach"] is False
        and press(kitchen, message, "serve")["started"][0]["attach"] is True
    )
    until(lambda: all(e["status"] == "done" for e in kitchen.message(chat, message)["extras"]))
    extras = kitchen.message(chat, message)["extras"]
    [card] = cards(kitchen, message)
    assert (
        extras[0]["note"] == "boil it {'people': '3'}"
        and extras[0]["source"] == card["source"]
        and card["panel"]["body"][2]["facts"] == {"Salt": 1, "Made": 2}
    )
    assert "needs a text" in press(kitchen, message, "name", 400)["error"]
    done = press(kitchen, message, "name", said="Broth")
    assert done["note"] == "Named" and field(done["panel"], "name")["value"] == "Broth"
    assert press(kitchen, message, "salt")["panel"]["panel"]["body"][2]["facts"]["Salt"] == 3
    done = press(kitchen, message, "tell")
    assert done["write"] == "Soup!" and done["send"] == ["Eat", "It is hot"] and done["started"] == []
    put(kitchen, message, {"fine": {"oil": "x", "pepper": 1}})
    done = press(kitchen, message, "reset")["panel"]
    assert (
        field(done, "name")["value"] == "Soup"
        and field(done, "fine", "oil")["value"] is None
        and field(done, "fine", "pepper")["value"] == 1
    )
    assert (
        press(kitchen, message, "burn", 400)["error"] == "No fire"
        and "no such button" in press(kitchen, message, "eat", 400)["error"]
    )
    done = press(kitchen, message, "two")  # What was started goes on.
    assert len(done["started"]) == 1 and done["note"].startswith("1 of 2 were started.")


def test_one_that_fails_does_not_take_the_others_along(kitchen):
    _, message = reply_with(kitchen, f"```stuck\na\n```\n{DISH}\n```broken\nb\n```\n```odd\nc\n```")
    began = time.time()
    stuck, dish, broken, odd = cards(kitchen, message)
    assert time.time() - began < 3.5 and dish["panel"]["title"] == "Soup"
    assert (
        stuck["panel"] is broken["panel"] is odd["panel"] is None
        and "too long" in stuck["error"]
        and "ValueError" in broken["error"]
        and "dial" in odd["error"]
    )
    assert "ValueError" in put(kitchen, message, {"a": 1}, 400, broken["id"])["error"]


def test_who_gets_a_card(kitchen):
    chat, message = reply_with(kitchen, DISH)
    ann, bob = visitor(kitchen, "Ann"), visitor(kitchen, "Bob")
    ann.call("GET", f"/api/messages/{message}/panels", expect=404)
    share(kitchen, "chat", chat, ann, "read")
    share(kitchen, "chat", chat, bob, "interact")
    assert len(cards(ann, message)) == 1
    put(ann, message, {"name": "Mine"}, 403)
    press(ann, message, "cook", 403)
    assert field(put(bob, message, {"name": "Bobs"}), "name")["value"] == "Bobs"
    press(bob, message, "cook", 403)  # That runs something on this computer.
    kitchen.call("PATCH", "/api/plugins/kitchen", {"enabled": False})
    assert cards(kitchen, message) == []
    put(kitchen, message, {"name": "x"}, 404)


def test_a_reply_that_is_still_written_has_no_cards(kitchen):
    chat = kitchen.new_chat()
    message = kitchen.send(chat, "slow", wait=False)
    assert cards(kitchen, message) == []
    kitchen.call("POST", f"/api/chats/{chat}/stop")
    kitchen.wait(chat)


def test_shapes():
    for wrong in (
        None,
        Panel(""),
        Panel("A", body=[Element("text", "abc", marks=[(0, 9, "name")])]),
        Panel("A", body=[Field("text", "a", "A"), Field("text", "a", "B")]),
        Panel("A", body=[Element("facts", facts={"a": object()})]),
        Panel("A", body=[Field("choice", "a", "A", options=[{"value": 1, "label": "x"}])]),
        Panel("A", body=[Element("tabs")]),
        Panel("A", body=[Element("text", "a", tone="loud")]),
    ):
        with pytest.raises(Wrong):
            shaped(wrong)
    assert changes(Panel("A", body=[Field("number", "a", "A", min=0, max=1, as_text=True)]), {"a": 0.25}) == {
        "a": "0.25"
    }
    assert opened(merged({"a": {"value": {"x": 1}}, "b": 2}, {"a": {"y": 2, "x": None}, "b": None})) == {"a": {"y": 2}}
