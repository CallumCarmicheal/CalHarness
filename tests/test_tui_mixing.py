"""Forge's components in visual replies: one prompt, several that are made together, and a mixer. With a Forge that draws samples."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from textual.widgets import Input, TextArea

from tui.box import Box
from tui.forms import Row
from tui.incard import Head
from tui.mixing import filled, is_fresh, size_option
from tui.partcard import PartCard
from tui.pictures import Picture

from .test_plugins import reply_with
from .test_tui import Screen, home, play
from .test_tui_cards import on
from .test_tui_pages import forge

WEB = Path(__file__).parent.parent / "web"
NAMES = ["Subject", "Paint", "Finish", "Body kit", "Wheels", "Interior glimpse", "Fine details", "Setting", "Weather"]
NAMES += ["Time", "People", "Sky", "Lighting", "Extras", "Camera angle", "Lens", "Mood", "Final touch"]
PLACES = "hero paint finish bodykit wheels interior detail setting weather time crowd sky lights extras angle lens mood"
MANY = {name: [f"{name.lower()} {n}" for n in range(8)] for name in NAMES}

SET = """```openui-lang
root = Card([set])
set = PromptSet([a, b, c])
a = ImagePrompt("Red car", "a red car at night", null, ["Falling snow"], null, "red-car")
b = ImagePrompt("Blue car", "a blue car in a garage", "people", null, null, null, "Night")
c = ImagePrompt("Old car", "an old car", null, null, null, null, null, "7", "640x480")
```"""
MIXER = """```openui-lang
root = Card([m])
m = PromptMixer("Car mixer", "a {hero}, {paint} paint, wide shot", [o, p], "people")
o = PromptOption("Subject", ["sports car", "old van"])
p = PromptOption("Paint", ["red", "matte black"])
```"""


@pytest.fixture
def painter(client, forge):
    presets = [{"id": "d", "name": "Day", "steps": 5}, {"id": "n", "name": "Night", "steps": 9}]
    settings = {"url": f"http://127.0.0.1:{forge.port}/", "presets": presets, "default_preset": "d"}
    client.call("PATCH", "/api/plugins/forge", {"enabled": True, "settings": settings})
    return client


def extras(client, chat: str, message: str) -> list[dict]:
    return client.message(chat, message)["extras"] or []


def test_a_prompt_is_mixed_as_on_the_page(tmp_path):
    cases = [
        ("a {Subject} at {time}", {"Subject": ["fox"], "Time": ["night"]}),
        ("{light} and {angle}", {"Camera angle": ["low"], "Lighting": ["soft"]}),
        ("a {red|blue} car, {other}", {"Colour": ["blue", "red"], "Place": ["{garage}"]}),
        ("a [Colour] car, <place>, $time", {"Colour": ["red"], "Place": ["garage"], "Time": ["noon"]}),
        ("a whole prompt with a red car, ", {"Colour": ["blue", "red"], "Lens": ["35mm"]}),
        ("nothing {here}, {{twice}} {twice}", {"Twice": ["2x"]}),
        ("{a|b} stays", {"C": ["d"]}),
        ("predawn red", {"Time": ["dawn", "red"]}),
        (", ".join(f"{{{p}}}" for p in [*PLACES.split(), "extra"]), MANY),
    ]
    ratios = ["Portrait — 9:16", "Square — 1:1"]
    shaped = [
        ("a car,\n{color},\n{shape},\nat night", {"Color": ["red"], "Shape": ratios}),
        ("{Shape}, a car, {color}", {"Shape": ratios, "Color": ["red"]}),
        ("a car in {color}", {"Aspect ratio": ["1080 x 1920", "wide"], "Color": ["red"]}),
        ("a {format} photo, {{color}}", {"image_size": ["16:9"], "Color": ["red"]}),
        ("a face, {shape}", {"Face shape": ["square", "wide"], "Shape": ["round", "square"]}),
        ("a clock at {time}", {"Time": ["10:30", "9:15"]}),
    ]
    sizes = [list(size_option(t, o)) for t, o in shaped]
    assert sizes == [
        ["Shape", "a car,\n{color},\nat night"],
        ["Shape", "a car, {color}"],
        ["Aspect ratio", "a car in {color}"],
        ["image_size", "a photo, {{color}}"],
        [None, "a face, {shape}"],
        [None, "a clock at {time}"],
    ]
    mine = [[list(p) for p in filled(t, {k: v[0] for k, v in o.items()}, o)] for t, o in cases]
    assert mine[-1][0] == ["subject 0", "Subject"] and ["people 0", "People"] in mine[-1]

    # The computers of this project have Node.js through pnpm, see scripts/lint/run.py.
    node, pnpm = shutil.which("node"), shutil.which("pnpm")

    if not node and pnpm:
        asked = subprocess.run(
            [pnpm, "exec", "node", "-p", "process.execPath"], cwd=WEB, capture_output=True, text=True
        )
        node = asked.stdout.strip()

    if not node:
        pytest.skip("Node.js is not there")

    shutil.copy(WEB.parent / "plugins/forge/ui.js", tmp_path / "ui.mjs")
    (tmp_path / "try.mjs").write_text(
        "import { filledParts, sizeOption } from './ui.mjs';\n"
        f"const cases = {json.dumps(cases)};\nconst shaped = {json.dumps(shaped)};\n"
        "const first = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, v[0]]));\n"
        "const parts = ([t, o]) => filledParts(t, first(o), o).map((p) => [p.text, p.name ?? '']);\n"
        "console.log(JSON.stringify([cases.map(parts), shaped.map(([t, o]) => sizeOption(t, o))]));\n"
    )
    page = subprocess.run([node, "try.mjs"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert page.returncode == 0, page.stderr
    assert [mine, sizes] == json.loads(page.stdout)


def test_which_prompts_are_new():
    failed = {"status": "error", "images": []}
    assert is_fresh([]) and is_fresh([failed])
    for one in (
        {"status": "running", "images": []},
        {"status": "done", "images": ["a"]},
        {**failed, "stopped": True},
        {**failed, "partial": True, "images": ["a"]},
    ):
        assert not is_fresh([one]) and not is_fresh([one, failed])


def test_several_prompts_by_keyboard(painter):
    chat, message = reply_with(painter, SET)

    async def story(s: Screen):
        await s.until(lambda: len(s.app.main.query(PartCard)) == 4, "a card for all, and one for each")
        all_, red, blue, old = s.app.main.query(PartCard)
        assert "could not be shown" not in s.text()
        s.app.to_control(all_, None)
        await on(s, "Blue car")
        await s.press("enter")
        await s.shows("Generate 2 of 3")
        await on(s, "Seed")
        assert "Different for some" in str(all_.chosen_row().render())
        await s.press("enter")
        await s.until(lambda: s.app.screen.query(Input), "the line")
        s.app.screen.query_one(Input).value = "42"
        await s.press("enter")
        await s.until(lambda: red.known["job"]["data"].get("seed") == 42, "the seed in each card")
        s.app.to_control(red, None)
        await on(s, "Prompt")
        await s.press("enter")
        await s.until(lambda: s.app.screen.query(TextArea) and not s.app.screen.query(Box), "the editor")
        s.app.screen.query_one(TextArea).text = "a red car at noon"
        await s.press("ctrl+s")
        await s.until(lambda: red.known["job"]["text"] == "a red car at noon", "the prompt")
        s.app.to_control(all_, None)
        await s.press("g")
        await s.until(lambda: len(red.query(Picture)) == 1 and len(old.query(Picture)) == 1, "both pictures")
        assert not blue.query(Picture)
        # Not once more at the end of the reply.
        assert len(s.app.main.query(Picture)) == 2

    play(painter, story, size=(120, 60), chat=chat)
    made = {e["source"]: e for e in extras(painter, chat, message)}
    assert set(made) == {"Red car", "Old car"} and all(e["data"]["Seed"] == 42 for e in made.values())
    assert made["Red car"]["data"]["Preset"] == "Day" and made["Old car"]["data"]["Size"] == "640 × 480"
    # The names are those of the page.
    state = painter.message(chat, message)["form_state"]["0.0"]
    assert state["Red car: prompts left out"]["value"] == ["Blue car"] and state["Old car: seed"]["value"] == "42"

    async def again(s: Screen):
        await s.shows("Generate 2 of 3")
        all_ = next(c for c in s.app.main.query(PartCard) if c.together)
        action = lambda id: next(a for a in all_.known["panel"]["actions"] if a["id"] == id)  # noqa: E731
        all_.press(action("none"))
        await s.until(lambda: not all_.known["ticked"], "none of them")
        all_.press(action("all"))
        await s.until(lambda: len(all_.known["ticked"]) == 3, "all of them")
        assert "all" not in [a["id"] for a in all_.known["panel"]["actions"]]
        all_.press(action("new"))
        await s.until(lambda: all_.known["ticked"] == ["Blue car"], "only the one without a picture")
        blue = next(c for c in s.app.main.query(PartCard) if c.title == "Blue car")
        s.app.to_control(blue, None)
        await s.press("g")
        await s.until(lambda: blue.query(Picture), "its picture")

    play(painter, again, size=(120, 60), chat=chat)
    [blue] = [e for e in extras(painter, chat, message) if e["source"] == "Blue car"]
    assert blue["data"]["Preset"] == "Night"  # As the model named it.


def test_a_mixer_by_mouse(painter):
    chat, message = reply_with(painter, MIXER)

    async def story(s: Screen):
        await s.shows("a sports car, red paint, wide shot")
        card = s.app.main.query_one(PartCard)
        subject = next(r for r in card.query(Row) if r.item[1].get("label") == "Subject")
        x = str(subject.render()).index("›")
        await s.pilot.click(subject, offset=(x + 1, 0))
        await s.shows("a old van, red paint, wide shot")
        generate = next(r for r in card.query(Row) if r.item[1].get("id") == "generate")
        generate.scroll_visible(animate=False)
        await s.pilot.pause(0.2)
        await s.pilot.click(generate, offset=(4, 0))
        await s.until(lambda: card.query(Picture), "the picture")
        await s.pilot.click(card.query_one(Head), offset=(6, 0))
        await s.until(lambda: card.region.height == 3, "one line of it")

    play(painter, story, size=(120, 50), chat=chat)
    [made] = extras(painter, chat, message)
    assert made["data"]["Prompt"] == "a old van, red paint, wide shot" and made["source"] == "Car mixer"
    kept = painter.message(chat, message)["form_state"]["0.0"]["Car mixer: picks"]["value"]
    assert kept == {"Subject": "old van", "Paint": "red"}


def test_a_shape_in_a_mixer_is_the_size(painter):
    shape = 's = PromptOption("Shape", ["Landscape — 2:1", "Exactly 640x480"])'
    code = MIXER.replace("[o, p]", "[o, p, s]").replace("\n```", f"\n{shape}\n```")
    chat, message = reply_with(painter, code)

    async def story(s: Screen):
        await s.shows("a sports car, red paint, wide shot")
        card = s.app.main.query_one(PartCard)
        assert "2:1" not in card.known["job"]["text"]
        s.app.to_control(card, None)

        for n in (1, 2):
            await s.press("g")
            await s.until(lambda n=n: len(card.query(Picture)) == n, "the picture")
            await on(s, "Shape")
            await s.press("right")
            await s.until(lambda: "640x480" in str(card.known["job"]["data"]), "the other shape")

    play(painter, story, size=(120, 50), chat=chat)
    wide, exact = [e["data"] for e in extras(painter, chat, message)]
    w, h = map(int, wide["Size"].split(" × "))
    assert w == 2 * h or abs(w / h - 2) < 0.2
    assert exact["Size"] == "640 × 480" and exact["Prompt"] == wide["Prompt"] == "a sports car, red paint, wide shot"


def test_a_mixer_by_keyboard(painter):
    chat, _ = reply_with(painter, MIXER)

    async def story(s: Screen):
        await s.shows("wide shot")
        await s.press("ctrl+x", "f")
        card = s.app.inside
        await on(s, "Paint")
        await s.press("right")
        await s.shows("a sports car, matte black paint, wide shot")
        await s.press("z")
        await s.shows("a sports car, red paint, wide shot")
        seen = set()
        for _ in range(12):
            await s.press("u")
            seen.add(card.known["job"]["text"])
        assert len(seen) > 1

    play(painter, story, size=(120, 50), chat=chat)


def test_what_an_option_changes_can_be_seen(painter):
    """Each option has its colour, also in the prompt, and its words get a background while one is at it."""
    chat, _ = reply_with(painter, MIXER)

    async def story(s: Screen):
        await s.shows("wide shot")
        card = s.app.main.query_one(PartCard)
        rows = {r.item[1].get("label"): r for r in card.query(Row)}
        prompt = next(r for r in card.query(Row) if r.item[1].get("bands"))
        words = {"Subject": "sports car", "Paint": "red"}

        def style(row: Row, word: str):
            """Of the first letter of a word, as it is drawn."""
            line = str(row.render()).index(word)
            return row.screen.get_style_at(row.content_region.x + line, row.content_region.y)

        def lit() -> list[str]:
            back = style(prompt, "wide shot").bgcolor
            return [name for name, word in words.items() if style(prompt, word).bgcolor != back]

        colours = [style(prompt, word).color for word in words.values()]
        assert len({*colours, style(prompt, "wide shot").color}) == 3 and lit() == []
        assert [style(rows[name], name).color for name in words] == colours

        for name in words:
            await s.pilot.hover(rows[name], offset=(3, 0))
            await s.until(lambda name=name: lit() == [name], "the words below the mouse")

        await s.press("ctrl+x", "f")
        await on(s, "Subject")  # The keys count, although the mouse still rests on the other.
        await s.until(lambda: lit() == ["Subject"], "the words of the chosen row")
        await s.pilot.hover(s.app.main.query_one(Box))
        await s.press("escape")
        await s.until(lambda: lit() == [], "none of them")
        await s.pilot.click(prompt, offset=(str(prompt.render()).index("red") + 2, 0))
        await s.until(lambda: card.chosen_row() is rows["Paint"] and s.app.inside is card, "its option")

    play(painter, story, size=(120, 50), chat=chat)


def test_another_version_is_asked_for(painter):
    chat, _ = reply_with(painter, SET)

    async def story(s: Screen):
        await s.until(lambda: len(s.app.main.query(PartCard)) == 4, "the cards")
        red = list(s.app.main.query(PartCard))[1]
        idea = next(a for a in red.panel["actions"] if a["label"] == "Falling snow")
        red.press(idea)
        await s.until(lambda: len(s.app.chat.path) == 4, "the message")
        await s.done()

    play(painter, story, size=(120, 50), chat=chat)
    parts = [p for m in painter.call("GET", f"/api/chats/{chat}")["messages"] for p in m["parts"]]
    assert any(p.get("text") == "Change the image prompt “Red car” (red-car): Falling snow." for p in parts)


def test_very_many_options_in_every_size(painter):
    options = "\n".join(
        f"o{n} = PromptOption({json.dumps(k)}, {json.dumps(v)})" for n, (k, v) in enumerate(MANY.items())
    )
    template = ", ".join(f"{{{p}}}" for p in [*PLACES.split(), "extra"])
    names = ", ".join(f"o{n}" for n in range(len(MANY)))
    code = f'root = Card([m])\nm = PromptMixer("Everything", "{template}", [{names}])\n{options}'
    chat, _ = reply_with(painter, f"```openui-lang\n{code}\n```")

    async def story(s: Screen):
        await s.until(lambda: s.app.main.query(PartCard), "the card")
        card = s.app.main.query_one(PartCard)
        # The card is there a moment before its rows.
        await s.until(lambda: len([r for r in card.query(Row) if r.item[1].get("part")]) == 18, "all options")
        for size in ((200, 50), (40, 16), (24, 10), (120, 36)):
            await s.pilot.resize_terminal(*size)
            await s.pilot.pause(0.2)
            assert card.region.right <= size[0]

    play(painter, story, chat=chat)


def test_without_the_plugin_the_prompts_can_be_read(client):
    chat, _ = reply_with(client, SET)

    async def story(s: Screen):
        await s.shows("a blue car in a garage")
        assert not s.app.main.query(PartCard) and "could not be shown" not in s.text()

    play(client, story, chat=chat)
