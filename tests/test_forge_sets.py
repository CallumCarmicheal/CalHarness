"""Several pictures from one prompt (sets), and that calls and blocks from before them still give the same."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from plugins.forge import plugin
from server.plugins import PluginError

from . import forge_today as today
from .test_plugins import ANIMA, chance, finished, forge, forged, path_of, until, wait_part
from .tool_helpers import tool_parts

SHARED = json.loads((Path(__file__).parent / "forge_sets.json").read_text(encoding="utf-8"))
LONG = "best quality, <lora:R:0.6>, a blue racing car on a quay, the blue racing car casts a shadow, lighthouse, early morning"
MADE = {**today.MADE, "job": {"text": LONG, "data": {"negative": "fog", "type": "append", "preset": "x"}}}


def call(args, made=(), direct="Generate", **more):
    reply = plugin.tool(today.wish({"id": "tower", "title": "Tower", **args}, made, direct=direct, **more))
    return reply, reply.start if isinstance(reply.start, list) else [reply.start] if reply.start else []


def test_what_was_there_before_stays():
    old, now = json.loads(today.FILE.read_text(encoding="utf-8")), today.now()
    for was, is_ in zip(old["calls"], now["calls"], strict=True):
        if was.get("ask"):
            was["ask"]["auto"] = True  # Since 28 Dec 2026 auto-approve may answer it, with what the card has chosen.
        assert is_["error"].startswith(was["error"]) if "error" in was else is_ == was
    for was, is_ in zip(old["blocks"], now["blocks"], strict=True):
        assert is_ == {k: was[k] for k in is_}


def test_words_are_replaced():
    """The same cases as in web/src/forgeUi.test.ts."""
    for text, replace, add, gives, missing in SHARED["changed"]:
        assert plugin.changed(text, replace, add) == (gives, missing)
    for case in SHARED["runs"]:
        assert plugin.runs_of(case["main"], case["sets"]) == case["gives"]
    assert plugin.parse('<positive>a car\n<set>{"add": "x"}</set>')[0] == "a car"


def test_sets_from_a_prompt(chance):
    reply, starts = call(
        {
            "positive": LONG,
            "sets": [
                {"preset": "Klein 4B", "positive": "A car."},
                {},
                {"title": "Red bike", "replace": {"a blue racing car": "a red bike"}},
                {"size": "3:2"},
            ],
        }
    )
    assert [s.data["preset"] for s in starts] == ["k", "a", "a", "a"]
    by = {s.source.split(", ")[1]: s for s in starts}
    assert (
        by["Red bike"].text.count("red bike") == 2
        and "racing" not in by["Red bike"].text
        and by["Klein 4B"].text == "A car."
    )
    assert (by["3:2"].data["width"], by["3:2"].data["height"]) == (1520, 1040) and "width" not in by["Red bike"].data
    assert (
        {s.data["seed"] for s in starts} == {4242}
        and {s.data["press"]["of"] for s in starts} == {4}
        and len({s.data["press"]["id"] for s in starts}) == 1
    )
    assert reply.show[1].count(LONG) == 1 and reply.show[1].count("<set>") == 4 and "- Red bike: {id" in reply.text
    # Also as text, and one set is the same as none.
    assert len(call({"positive": LONG, "sets": '[{"add": "rain"}, {"add": "snow"}]'})[1]) == 2
    reply, [one] = call({"positive": LONG, "sets": [{"add": "rain"}]})
    assert (
        one.text.endswith(", rain")
        and "press" not in one.data
        and "<set>" not in reply.show[1]
        and one.source == "Tower"
    )


def test_what_differs_at_the_top_too(chance):
    bike = {"blue racing car": "red bike"}
    _, starts = call(
        {
            "positive": LONG,
            "size": "3:2",
            "sets": [{}, {"replace": bike}, {"size": "3:2"}, {"replace": bike, "size": "3:2"}],
        }
    )
    assert (
        sorted(("bike" in s.text, s.data.get("width")) for s in starts if "width" in s.data)
        == [(False, 1520), (True, 1520)]
        and len(starts) == 4
    )
    with pytest.raises(PluginError, match="exactly the same"):
        call({"positive": LONG, "size": "3:2", "sets": [{}, {}]})


def test_from_a_picture(chance):
    _, [one] = call({"from": "#forge:tower-1.1", "replace": {"early morning": "night", "lighthouse": ""}}, (MADE,))
    assert (
        one.text == LONG.replace("lighthouse, early morning", "night")
        and one.data["seed"] == 777
        and one.data["preset"] == "x"
        and one.data["negative"] == "fog"
    )
    # Its id is not even needed for the same scene. More tries need another seed, or the first would be the same picture.
    _, [one] = call({"count": 3}, (MADE,))
    assert one.text == LONG and one.data["count"] == 3 and one.data["batch"] == 1 and "seed" not in one.data
    _, tries = call({"sets": [{"count": 2}, {"count": 2, "replace": {"blue racing car": "bike"}}]}, (MADE,))
    assert [t.data["seed"] for t in tries] == [4242, 777]
    # A size of its own stays, as a shape where another quality or model is asked for.
    wide = {**MADE, "data": {**MADE["data"], "Size": "1344 × 768"}}
    _, [one] = call({"from": "forge:tower-1", "add": "rain"}, (wide,))
    assert (one.data["width"], one.data["height"]) == (1344, 768)
    _, [draft] = call({"from": "forge:tower-1", "quality": "Draft"}, (wide,))
    assert draft.data["width"] < 1100 and draft.data["width"] > draft.data["height"] * 1.6
    # One that is still being made, one from the Library, and one the user attached with its prompt in the file.
    going = {
        **MADE,
        "status": "running",
        "images": [],
        "job": None,
        "data": {},
        "again": {"blocks": [{"label": "", "text": LONG}], "data": MADE["job"]["data"], "saved": {"body": {"seed": 5}}},
    }
    assert call({"from": "forge:tower-1", "add": "x"}, running=(going,))[1][0].data["seed"] == 5
    picture = {
        "tag": "img:1",
        "label": "a",
        "url": "/api/media/x.png",
        "made": {
            "prompt": "a tree",
            "read": True,
            "data": {"Negative prompt": "blur", "Seed": "9", "Size": "1280x720"},
        },
    }
    one = call({"from": "#img:1", "add": "rain"}, pictures=(picture,))[1][0]
    assert (one.text, one.data["negative"], one.data["seed"], one.data["width"]) == ("a tree, rain", "blur", 9, 1280)
    old = {**MADE, "job": None}
    with pytest.raises(PluginError, match="not known"):
        call({"from": "forge:tower-1"}, (old,))
    with pytest.raises(PluginError, match="edit_image"):
        call({"from": "forge:tower-1"}, ({**MADE, "data": {"Instruction": "blue"}, "from": [{"tag": "img:1"}]},))


def test_mistakes_are_said_before_anything_is_made():
    for args, says in (
        ({"sets": [{}, {}]}, "exactly the same"),
        ({"sets": [{"replace": {"red": "x"}}]}, "“red” does not stand in the prompt"),
        ({"count": 9}, "This would be 9 images, and the user allows 8"),
        ({"sets": [{}, {"preset": "Klein 4B"}]}, "another type of model"),
        ({"from": "forge:none-1"}, "There are: #forge:tower-1.1"),
        ({"sets": ["x"]}, "Set 1 must be an object"),
        ({"sets": [{"steps": 9}]}, "“steps”"),
        ({"sets": [{}, {"size": "huge"}]}, "size cannot be"),
        ({"sets": "nonsense"}, "list of objects"),
    ):
        for direct in ("Ask me", "Generate"):
            with pytest.raises(PluginError, match=says):
                plugin.ask(today.wish({"id": "tower", "title": "T", **args}, (MADE,), direct=direct))
    assert len(call({"count": 9}, (MADE,), most=12)[1]) == 1
    # What the user picks in the question counts, also for a model of another type.
    assert (
        call({"add": "x"}, (MADE,), direct="Ask me", answers={"way": ["generate"], "preset": ["k"]})[1][0].data[
            "preset"
        ]
        == "k"
    )
    asked = plugin.ask(
        today.wish(
            {"id": "t", "title": "T", "positive": "a car", "sets": [{}, {"replace": {"car": "bus"}}]}, direct="Ask me"
        )
    )
    assert asked.text == "Make 2 images “T”?" and asked.details == [
        "a car",
        "As it is: as it is above",
        "Bus: “car” becomes “bus”",
    ]


def test_sets_are_made_and_reviewed_once(forged, forge, requests):
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"direct": "Generate and review", "presets": [ANIMA]}})
    chat = forged.new_chat()
    ask = lambda name="generate_image", **args: "call plugin_forge__" + name + " " + json.dumps(args)  # noqa: E731
    message = forged.send(
        chat,
        ask(
            id="car",
            title="Car",
            positive="slow blue car",
            sets=[{}, {"replace": {"blue car": "red bike"}}, {"replace": {"blue car": "refuse"}}],
        ),
    )
    part = tool_parts(forged.message(chat, message))[0]
    assert "- As it is: #forge:car-1, " in part["result"] and "#forge:car-3" in part["result"]
    finished(forged, chat, 4)
    forged.wait(chat)
    extras = forged.message(chat, message)["extras"]
    assert [e["status"] for e in extras] == ["done", "done", "error"] and [
        e["source"].split("/", 1)[1] for e in extras
    ] == ["Car, As it is", "Car, Red bike", "Car, Refuse"]
    assert all("job" not in e for e in extras)  # Only the server needs it.
    sent = json.dumps(requests[-1]["messages"][-1]["content"], ensure_ascii=False)
    assert sent.count('"image_url"') >= 2 and "compare them" in sent and len(finished(forged, chat, 4)) == 4
    # A change needs no prompt.
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"direct": "Generate"}})
    part = tool_parts(
        forged.message(
            chat, forged.send(chat, ask(id="car", title="Car", **{"from": "#forge:car-2.1"}, replace={"red": "green"}))
        )
    )[0]
    assert (
        "The prompt is that of #forge:car-2.1" in part["result"] and "slow green bike" in part["data"]["show"]["text"]
    )


def test_all_of_one_press_are_the_latest():
    pressed = [
        {
            **MADE,
            "id": str(n),
            "tag": f"forge:tower-{n}",
            "label": f"T, {n}",
            "source": str(n),
            "press": {"id": "abcd", "of": 2},
            "data": {"Preset": name},
        }
        for n, name in ((1, "Drawn"), (2, "Klein 4B"))
    ]
    wish = today.wish({"pictures": ["latest"]}, tuple(pressed))
    assert [p["tag"] for p in plugin._latest(wish)] == ["forge:tower-1.1", "forge:tower-2.1"]
    assert plugin._last_preset(wish) == "a"  # Not that of the last try with another one.
    wish.running, wish.tool, wish.args = (
        [{**e, "status": "running", "started": 5 + n} for n, e in enumerate(pressed)],
        "wait_for_picture",
        {},
    )
    assert plugin.tool(wish).wait == ["1", "2"]


KLEIN = {**today.KLEIN, "id": "k", "name": "Klein 4B"}
RED = "Change the car's paint to deep red. Keep the rest."
IMAGES = (
    {"tag": "img:1", "label": "a", "url": "/api/media/a.png"},
    {"tag": "img:2", "label": "b", "url": "/api/media/b.png"},
)


def edit(args, made=(), direct="Generate", pictures=IMAGES, answers=None, running=(), **more):
    wish = today.wish(
        {"title": "Paint", "pictures": ["#img:1"], "instruction": RED, **args},
        made,
        pictures=pictures,
        answers=answers,
        running=running,
        direct=direct,
        **more,
    )
    wish.tool = "edit_image"
    asked, reply = plugin.ask(wish), plugin.tool(wish)
    return asked, reply, reply.start if isinstance(reply.start, list) else [reply.start] if reply.start else []


def test_edits_by_sets(chance):
    for case in SHARED["edits"]:
        assert plugin.edits_of(case["main"], case["sets"]) == case["gives"]
    _, reply, starts = edit(
        {
            "sets": [
                {"title": "Red"},
                {"title": "Green", "replace": {"deep red": "dark green"}},
                {"pictures": ["#img:2"], "count": 2},
            ]
        }
    )
    assert [(s.source, s.pictures) for s in starts] == [
        ("Paint, Red", ["img:1"]),
        ("Paint, Green", ["img:1"]),
        ("Paint, #img:2", ["img:2"]),
    ]
    assert (
        "dark green" in starts[1].text
        and starts[2].text == RED
        and starts[2].data["count"] == 2
        and {s.data["seed"] for s in starts} == {4242}
        and starts[0].data["press"]["of"] == 3
    )
    assert (
        reply.show[0] == "forgeedit"
        and reply.show[1].count("<set>") == 3
        and reply.show[1].count(RED) == 1
        and "- Green: {id2}, from #img:1" in reply.text
    )
    # One set, or some tries, is one edit.
    _, reply, [one] = edit({"sets": [{"replace": {"deep red": "blue"}}]})
    assert "blue" in one.text and one.source == "Paint" and "press" not in one.data and "<set>" not in reply.show[1]
    _, reply, [one] = edit({"count": 3})
    assert one.data["count"] == 3 and '<set>{"count": 3}</set>' in reply.show[1]
    # Without sets it goes as before.
    _, reply, [one] = edit({})
    assert one.text == RED and "It is queued as {id}" in reply.text


def test_edits_are_checked_first(chance):
    for args, says in (
        ({"sets": [{}, {}]}, "exactly the same"),
        ({"sets": [{}, {"replace": {"purple": "x"}}]}, "does not stand in the instruction"),
        ({"sets": [{}, {"pictures": ["#img:9"]}]}, "no picture #img:9"),
        ({"sets": [{"pictures": ["ask"]}, {}]}, "by its id"),
        ({"sets": [{"count": 9}]}, "allows"),
        ({"sets": [{"size": "huge"}, {}]}, "huge"),
        ({"sets": [{"positive": "x"}]}, "cannot have"),
    ):
        with pytest.raises(PluginError, match=says):
            edit(args)
    # A picture at the top is not needed when each set has its own.
    assert len(edit({"pictures": [], "sets": [{"pictures": ["#img:1"]}, {"pictures": ["#img:2"]}]})[2]) == 2


def test_the_question_for_edits(chance):
    asked, reply, starts = edit(
        {"sets": [{"title": "Red"}, {"pictures": ["#img:2"]}]}, direct="Ask me", answers={"way": ["generate"]}
    )
    assert (
        asked.text == "Make 2 edited pictures “Paint”?"
        and asked.images == ["/api/media/a.png", "/api/media/b.png"]
        and asked.details[2] == "#img:2: from #img:2"
        and len(starts) == 2
    )
    # Which one is meant is asked for those that have none of their own.
    asked, _, starts = edit(
        {"pictures": ["ask"], "sets": [{}, {"replace": {"deep red": "blue"}}]},
        direct="Ask me",
        answers={"way": ["review"], "picture": ["img:1"]},
    )
    assert (
        asked.controls[0].id == "picture"
        and {tuple(s.pictures) for s in starts} == {("img:1",)}
        and starts[0].action == "edit-review"
    )


def test_what_was_changed_together_belongs_to_its_own_picture():
    """Two pictures changed with one press: the newer version of the first is not the other one."""

    def made(n, source):
        return {
            **MADE,
            "id": f"p{n}",
            "tag": f"forge:p-{n}",
            "label": "Snow",
            "from": [{"tag": source}],
            "press": {"id": "x", "of": 2},
            "data": {"Instruction": "snow", "Preset": "Klein 4B"},
            "started": n,
        }

    both = (made(1, "img:1"), made(2, "img:2"))
    with pytest.raises(PluginError, match="changed since") as error:
        edit({"pictures": ["#img:1"]}, both)
    assert "#forge:p-1.1" in str(error.value) and "forge:p-2" not in str(error.value)
    assert len(edit({"pictures": ["#img:1"], "older": True}, both)[2]) == 1


def test_the_tools_fit_where_the_context_is_small():
    """A tenth of 32K. Above that the model only gets a list of their names, and has to look each up."""
    import copy

    from server.tools import size

    presets = [{**ANIMA, "id": f"a{n}", "name": f"Anima: Realistic {n}", "edit": True} for n in range(4)] + [
        KLEIN,
        today.SDXL,
    ]
    tools = plugin.tools(copy.deepcopy(today.MANIFEST["tools"]), today.settings(presets=presets))
    assert (
        size(
            [
                {
                    "type": "function",
                    "function": {
                        "name": f"plugin_forge__{t['name']}",
                        "description": t["description"],
                        "parameters": t["parameters"],
                    },
                }
                for t in tools
            ]
        )
        <= 32768 // 10
    )


def test_smart_reads_what_the_model_wrote():
    import asyncio

    presets = [{"id": "a", "name": "Nova"}]
    read = lambda text, editing=False: plugin._smart_sets(text, editing, presets, {"img:1", "img:2"})  # noqa: E731
    assert read(
        '<think>{"sets": []}</think>Sure:\n```json\n{"sets": [{"title": "Yellow", "prompt": "a yellow\nbike", "preset": "nova", "mood": "x"}]}\n```'
    ) == [{"title": "Yellow", "positive": "a yellow\nbike", "preset": "Nova"}]
    assert read('{"title": "Tall", "size": "2:3", "preset": "Unknown", "seed": "7"}') == [
        {"title": "Tall", "size": "2:3", "seed": 7}
    ]
    assert read(
        '[{"instruction": "Paint it", "pictures": ["#img:2"]}, {"instruction": "Paint", "pictures": ["#img:9"]}]', True
    ) == [{"instruction": "Paint it", "pictures": ["img:2"]}, {"instruction": "Paint"}]
    assert (
        read("I would rather not.")
        == read('{"sets": [{"title": "Nothing"}]}')
        == read('{"sets": [{"prompt": "cut')
        == []
    )
    assert len(read(json.dumps([{"prompt": "x"}] * 20))) == 8
    asked = []

    async def ask(system, text):
        asked.append((system, text))
        return "no" if len(asked) == 1 else '{"prompt": "a yellow bike"}'

    data = {
        "wish": "yellow",
        "open": "Red",
        "sets": [
            {"title": "Blue", "positive": "a blue bike"},
            {"title": "Red", "positive": "a red bike", "size": "3:2"},
        ],
    }
    assert asyncio.run(plugin.think(data, {"presets": presets, "sizes": [], "width": 512, "height": 512}, ask)) == {
        "sets": [{"positive": "a yellow bike"}]
    }
    assert (
        len(asked) == 2
        and "Selected: 2, “Red”" in asked[0][1]
        and '"size": "3:2"' in asked[0][1]
        and "“Nova”" in asked[0][0]
    )


def test_one_of_several_is_finished(forged, forge, requests):
    """The one that is meant, with its own seed and size, as it was made and not as its card is now."""
    client, sent = forged, forge.app.state.requests
    draft = {**ANIMA, "hires": True, "hires_scale": 1.5, "upscaler": "Latent"}
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {
            "settings": {
                "presets": [draft, {**ANIMA, "id": "plain", "name": "Plain", "hires": False}],
                "quick_hires": [{"id": "q", "name": "Quick", "hires_scale": 1.25}],
            }
        },
    )
    chat = client.new_chat()
    message = client.send(chat, "a card")

    def done(n):
        extras = lambda: client.message(chat, message)["extras"] or []  # noqa: E731
        until(lambda: len(extras()) == n and all(e["status"] != "running" for e in extras()))
        return extras()[-1]

    def make(n, **data):
        return (
            client.call(
                "POST",
                f"/api/messages/{message}/plugin",
                {
                    "plugin": "forge",
                    "action": "generate",
                    "text": "a red fox",
                    "title": "Fox",
                    "source": "Fox",
                    "data": {"id": "fox", "negative": "fog", "seed": 40, **data},
                },
                expect=202,
            ),
            done(n),
        )[1]

    def press(extra, number=1, expect=202):
        return client.call(
            "POST",
            f"/api/messages/{message}/plugin",
            {"plugin": "forge", "action": "finish", "of": extra["id"], "number": number},
            expect=expect,
        )

    first = make(1, preset=draft["id"], hires="off", count=3, width=640, height=960)
    assert "enable_hr" not in sent[-1] and "Hires fix" not in first["data"]
    press(first, 3)
    finer, body = done(2), sent[-1]
    assert (
        (body["seed"], body["width"], body["height"], body["hr_scale"], body["prompt"])
        == (42, 640, 960, 1.5, sent[-2]["prompt"])
        and body["enable_hr"]
        and "n_iter" not in body
        and body["negative_prompt"] == sent[-2]["negative_prompt"]
    )
    assert (
        finer["tag"] == "forge:fox-1.4"
        and finer["source"] == "Fox"
        and finer["label"] == "Fox"
        and finer["data"]["Hires fix"] == "960 × 1472"
    )  # In steps of 64, as Forge does.
    assert "already" in press(finer, 1, 400)["error"]
    # Without a hires fix in its preset, the first quick one. With a variation, it is the second seed that counts up.
    other = make(3, preset="plain", variation=0.3, variation_seed=7, batch=2)
    press(other, 6)  # The second of forge:fox-1.5 and forge:fox-1.6.
    done(4)
    assert (sent[-1]["seed"], sent[-1]["subseed"], sent[-1]["subseed_strength"], sent[-1]["hr_scale"]) == (
        40,
        8,
        0.3,
        1.25,
    ) and "batch_size" not in sent[-1]
    assert (
        "not known"
        in client.call(
            "POST",
            f"/api/messages/{message}/plugin",
            {"plugin": "forge", "action": "finish", "of": "nothing"},
            expect=400,
        )["error"]
    )
    client.call(
        "POST",
        f"/api/messages/{message}/plugin",
        {"plugin": "forge", "action": "generate", "of": first["id"]},
        expect=400,
    )  # Only what is a button there.

    # Go on: a card with what it was made with. No model is asked.
    before = len(requests)

    def on(tag, expect=201):
        return client.call(
            "POST",
            f"/api/chats/{chat}/send",
            {"text": f"/forge:on {tag}", "attachments": [], "command": {"plugin": "forge", "command": "on"}},
            expect=expect,
        )

    text = client.message(chat, on("#forge:fox-1.2")["message_id"])["parts"][0]["text"]
    assert (
        text
        == f'```forgeui\n<id>fox</id>\n<title>Fox</title>\n<positive>\na red fox\n</positive>\n<negative type="append">\nfog\n</negative>\n<preset>{draft["id"]}</preset>\n<size>640x960</size>\n<seed>41</seed>\n```'
    )
    assert "no picture" in on("#forge:fox-9", 400)["error"] and len(requests) == before


def test_pictures_of_one_card_count_up_together(forged, forge):
    """The model makes the first one, the user presses Generate at its card: 1.1, 1.2, 1.3, and not 2.1 and 3.1."""
    forged.call("PATCH", "/api/plugins/forge", {"settings": {"direct": "Generate", "presets": [ANIMA]}})
    chat = forged.new_chat()
    tool = lambda name, **args: "call plugin_forge__" + name + " " + json.dumps(args)  # noqa: E731
    said = lambda name, **args: tool_parts(forged.message(chat, forged.send(chat, tool(name, **args))))[0]["result"]  # noqa: E731
    message = forged.send(chat, tool("generate_image", id="red-car", title="Cool red car", positive="a red car"))
    extras = lambda: forged.message(chat, message)["extras"]  # noqa: E731
    until(lambda: extras()[0]["status"] == "done")
    source = extras()[0]["source"]

    def press(at=message, source=source, **data):
        return forged.call(
            "POST",
            f"/api/messages/{at}/plugin",
            {
                "plugin": "forge",
                "action": "generate",
                "text": "a red car",
                "title": "Cool red car",
                "source": source,
                "data": {"id": "red-car", "seed": 40, **data},
            },
            expect=202,
        )["tag"]

    settled = lambda: until(lambda: all(e["status"] == "done" for e in extras()))  # noqa: E731
    assert extras()[0]["tag"] == "forge:red-car-1" and press() == "forge:red-car-1.2" and press() == "forge:red-car-1.3"
    settled()
    # Several at once keep numbers in a row, also when the next one is started before they are there.
    assert press(count=3) == "forge:red-car-1.4" and press() == "forge:red-car-1.7"
    settled()
    pictures = [e["images"] for e in extras()]
    assert [len(p) for p in pictures] == [1, 1, 1, 3, 1] and not any(e.get("numbers") for e in extras())
    # Each id is that one picture, for the model, for the plugin and in a message.
    seen = said("view_picture", pictures=["#forge:red-car-1.2", "#forge:red-car-1.5"])
    assert "Image 1: #forge:red-car-1.2" in seen and "Image 2: #forge:red-car-1.5" in seen
    assert "#forge:red-car-1.4, #forge:red-car-1.5, #forge:red-car-1.6: " in said(
        "last_pictures"
    ) and "is finished: #forge:red-car-1.3" in said("wait_for_picture", pictures=["#forge:red-car-1.3"])
    assert "made several pictures" in said("view_picture", pictures=["#forge:red-car-1"])
    assert "no picture #forge:red-car-1.8" in said("view_picture", pictures=["#forge:red-car-1.8"])

    def named(text):
        return [
            p["images"]
            for p in forged.message(chat, forged.message(chat, forged.send(chat, text))["parent_id"])["parts"]
            if p.get("tag")
        ]

    assert named("like #forge:red-car-1.3, not #forge:red-car-1.6") == [pictures[2], pictures[3][2:]] and named(
        "and #forge:red-car-1"
    ) == [pictures[0]]

    def text(tag):
        return forged.message(
            chat,
            forged.call(
                "POST",
                f"/api/chats/{chat}/send",
                {"text": f"/forge:on {tag}", "attachments": [], "command": {"plugin": "forge", "command": "on"}},
                expect=201,
            )["message_id"],
        )["parts"][0]["text"]

    assert "<seed>42</seed>" in text("#forge:red-car-1.6") and "<seed>40</seed>" in text(
        "#forge:red-car-1.7"
    )  # Its own seed, wherever its numbers begin.
    # A number is not given again. The others keep theirs.
    many = extras()[3]["id"]
    forged.call("DELETE", f"/api/messages/{message}/extras/{many}/pictures/{pictures[3][0].rsplit('/', 1)[1]}")
    forged.call("DELETE", f"/api/messages/{message}/extras/{extras()[4]['id']}/pictures/all")
    assert (
        extras()[3]["numbers"] == [5, 6]
        and named("#forge:red-car-1.5") == [pictures[3][1:2]]
        and press() == "forge:red-car-1.8"
    )
    settled()
    # Another card has a number of its own, and a branch goes on where this one is.
    other = forged.send(chat, tool("generate_image", id="red-car", title="Cool red car", positive="a red car"))
    assert forged.message(chat, other)["extras"][0]["tag"] == "forge:red-car-2"
    branch = forged.call("POST", f"/api/messages/{other}/branch")["id"]
    first = next(m for m in path_of(forged.state(branch)) if m["extras"])
    assert (
        [e["tag"] for e in first["extras"]] == [e["tag"] for e in extras()]
        and press(first["id"]) == "forge:red-car-1.9"
        and press() == "forge:red-car-1.9"
    )
