"""Components that plugins add to visual replies. Forge itself is never asked for anything here."""

from __future__ import annotations

import base64
import json
import re

import pytest

from .conftest import path_of
from .fake_mcp import png
from .test_browser import SHOTS, browser, choose_model, expect, finished, last, page, say
from .test_browser_look import settings, view
from .test_plugins import chance, forge, start, until
from .tool_helpers import fake_server

MANIFEST = {
    "name": "Counter",
    "prompt": "Write drafts in a code block.",
    "ui": {
        "script": "ui.js",
        "style": "ui.css",
        "components": ["Draft"],
        "prompt": "Draft(name: string, text: string)",
        "actions": [{"id": "count", "label": "Count"}],
    },
    "settings": [{"key": "limit", "label": "Limit", "type": "number", "default": 5}],
}
SCRIPT = """export default ({ h, z, define, useBlock, useSaved }) => [define({
  name: "Draft", props: z.object({ name: z.string(), text: z.string() }), description: "A draft",
  component: function Draft({ props }) {
    const block = useBlock("counter"), [text, setText] = useSaved(props.name, props.text), done = block.results(props.name);
    return h("div", { className: "draft" }, h("input", { value: text, "aria-label": props.name, onChange: (e) => setText(e.target.value) }),
      h("button", { type: "button", disabled: block.live, onClick: () => block.run("count", { text, title: props.name, source: props.name, data: { by: 2 } }) }, block.actions[0].label),
      h("output", null, `${done.map((d) => d.note).join()} limit ${block.settings.limit}, earlier ${block.earlier("Draft").map((e) => e.saved[e.props.name] ?? e.props.text).join()}`));
  },
})];"""
CODE = "from server.plugins import Result\nasync def run(job):\n    return Result(f'{len(job.block.text.split()) * job.data[\"by\"]} counted')\n"


def plugin(folder, manifest=MANIFEST, script=SCRIPT):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.json").write_text(json.dumps(manifest))
    (folder / "plugin.py").write_text(CODE)
    (folder / "ui.js").write_text(script)
    (folder / "ui.css").write_text(".draft { color: rgb(1, 2, 3) }")


def fresh(page):
    page.reload()
    choose_model(page, "fake-good")


def visual(page, client, code: str, ask: str = "hello"):
    before = page.locator("article").count()
    say(page, ask)
    expect(page.locator("article")).to_have_count(before + 2)
    finished(page, "You said")
    client.call(
        "PATCH",
        f"/api/messages/{last(page).get_attribute('data-message-id')}",
        {"texts": {"0": f"```openui-lang\n{code}\n```"}},
    )


def test_a_plugin_adds_a_component(page, client, tmp_path, requests):
    plugin(tmp_path / "plugins" / "counter")
    client.call("POST", "/api/plugins/reload", {})
    assert client.http.get("/api/plugins/counter/ui/ui.js").status_code == 404  # Off, so nothing of it is served.
    client.call("PATCH", "/api/plugins/counter", {"enabled": True})
    client.call("PATCH", "/api/settings", {"ui_mode": "auto"})
    for name in ("plugin.py", "plugin.json", "..%2Fplugin.json"):
        assert client.http.get(f"/api/plugins/counter/ui/{name}").status_code == 404
    fresh(page)
    visual(page, client, 'root = Card([d])\nd = Draft("One", "a b c")')
    assert (
        "Draft(name" in str(requests[-1]["messages"])
        and "code block." not in requests[-1]["messages"][0]["content"][-60:]
    )
    draft = page.locator(".draft")
    expect(draft).to_have_css("color", "rgb(1, 2, 3)")
    draft.get_by_role("textbox").fill("a b c d")
    draft.get_by_role("button", name="Count").click()
    expect(draft).to_contain_text("8 counted limit 5")
    page.wait_for_timeout(600)
    visual(page, client, 'root = Card([d])\nd = Draft("Two", "x")')
    expect(page.locator(".draft").last).to_contain_text("earlier a b c d")
    page.reload()
    expect(page.locator(".draft").first.get_by_role("textbox")).to_have_value("a b c d")
    # Off again: the reply says what is missing.
    client.call("PATCH", "/api/plugins/counter", {"enabled": False})
    page.reload()
    expect(last(page)).to_contain_text("uses the plugin Counter, which is off")
    client.call("PATCH", "/api/settings", {"ui_mode": "off"})
    client.call("PATCH", "/api/plugins/counter", {"enabled": True})
    say(page, "again")
    finished(page, "You said: again")
    assert "Write drafts in a code block." in str(requests[-1]["messages"])


def test_a_broken_component_is_explained(page, client, tmp_path):
    plugin(tmp_path / "plugins" / "counter", script="export default () => { throw new Error('no luck') }")
    client.call("POST", "/api/plugins/reload", {})
    client.call("PATCH", "/api/plugins/counter", {"enabled": True})
    fresh(page)
    visual(page, client, 'root = Card([d])\nd = Draft("One", "a b c")')
    last(page).get_by_text("Details").click()
    expect(last(page)).to_contain_text("The components of Counter could not be loaded: no luck")
    assert page.problems and all("no luck" in p for p in page.problems)
    page.problems.clear()  # This one was meant to happen.


FOX = 'root = Card([p])\np = ImagePrompt("Portrait", "1girl, solo, blonde hair, (blue eyes:1.2), red coat, night city, rain, <lora:ink:0.8>", "blurry, text", ["Black hair", "Golden hour", "Seen from behind"])'
SUNSETS = """root = Card([set])
set = PromptSet([a, b, c, d])
a = ImagePrompt("Sea", "A vast calm sea at sunset, the sky burning orange and violet. Long exposure, soft waves.", "people", ["Add a boat"])
b = ImagePrompt("Desert", "Dunes under a deep red sun, long shadows, a single line of footprints.", null, ["Add a caravan"])
c = ImagePrompt("City", "A skyline in silhouette against a golden sky, windows starting to glow.", null, ["Wet streets"])
d = ImagePrompt("Mountains", "Snow peaks catching the last pink light, mist in the valley below.", null, ["Add an eagle"])"""
MIXER = """root = Card([m])
m = PromptMixer("Portrait mixer", "portrait of a woman with {hair} hair, {light}, film grain", [h, l], "blurry")
h = PromptOption("hair", ["black", "red", "silver"])
l = PromptOption("light", ["golden hour", "neon signs", "candle light"])"""


@pytest.fixture
def forge_on(client, page):
    client.call("PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"url": "http://127.0.0.1:9"}})
    client.call("PATCH", "/api/settings", {"ui_mode": "auto"})
    fresh(page)


def test_prompt_cards(page, client, forge_on, requests):
    visual(page, client, FOX)
    assert "PromptSet(prompts" in str(requests[-1]["messages"])
    card = page.get_by_role("region", name="Portrait")
    expect(card.locator(".weighted")).to_have_text("(blue eyes:1.2)")
    card.get_by_role("button", name="red coat").click()
    card.get_by_role("button", name="Stronger").click()
    expect(card.locator(".forge-text").first).to_contain_text("(red coat:1.1), night city")
    card.get_by_role("button", name="solo").click()
    card.get_by_role("button", name="Remove").click()
    expect(card.locator(".forge-text").first).to_contain_text("1girl, blonde hair")
    page.wait_for_timeout(600)
    page.screenshot(path=SHOTS / "forge-card.png")
    card.get_by_role("button", name="Black hair").click()
    card.get_by_role("textbox", name="Change").fill("snow, not rain")
    card.get_by_role("button", name="Ask").click()
    finished(page, "Black hair; snow, not rain")
    said = path_of(client.state(client.call("GET", "/api/chats")[0]["id"]))[-2]["parts"]
    assert "(red coat:1.1)" in str(said) and "solo" not in str(said)
    client.call(
        "PATCH",
        f"/api/messages/{last(page).get_attribute('data-message-id')}",
        {
            "texts": {
                "0": '```openui-lang\nroot = Card([p])\np = ImagePrompt("Portrait", "1girl, black hair, (blue eyes:1.2), (red coat:1.1), night city, snow, <lora:ink:0.8>", "blurry, text", ["Closer"])\n```'
            }
        },
    )
    new = page.get_by_role("region", name="Portrait").last
    expect(new.locator(".forge-text ins")).to_have_text(["black", "snow"])
    expect(new.locator("del")).to_have_text(["blonde", "rain"])
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-change.png")


def test_prompt_set_and_mixer(page, client, forge_on):
    visual(page, client, SUNSETS)
    expect(page.locator(".forge-grid .forge-prompt")).to_have_count(4)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-set.png")
    # One of them, without unticking all others.
    top = page.get_by_role("region", name="For all prompts")
    everyone, nobody = (top.get_by_role("button", name=f"Select {n}") for n in ("all", "none"))
    expect(everyone).to_be_disabled()
    nobody.click()
    expect(top.get_by_role("button", name="Generate 0 of 4")).to_be_disabled()
    expect(nobody).to_be_disabled()
    page.get_by_role("region", name="Desert").get_by_role("checkbox").first.check()
    expect(top.get_by_role("button", name="Generate 1 of 4")).to_be_visible()
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / f"forge-select-{scheme}.png")
    everyone.click()
    expect(top.get_by_role("button", name="Generate all 4")).to_be_visible()
    page.get_by_role("region", name="Desert").get_by_role("button", name="Edit the text").click()
    page.get_by_role("region", name="Desert").get_by_role("textbox", name="Prompt").fill("Only dunes")
    page.get_by_role("region", name="Desert").get_by_role("button", name="Done").click()
    expect(page.get_by_role("region", name="Desert")).to_contain_text("Only dunes")
    visual(page, client, MIXER, "mix")
    mixer = page.get_by_role("region", name="Portrait mixer")
    mixer.get_by_role("radio", name="silver").click()
    mixer.get_by_role("radio", name="neon signs").click()
    expect(mixer.locator(".forge-text").first).to_have_text(
        "portrait of a woman with silver hair, neon signs, film grain"
    )
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-mixer.png")
    marks = mixer.locator(".forge-text").first.locator("mark")
    expect(marks).to_have_text(["silver", "neon signs"])
    colour = lambda of: of.evaluate("e => getComputedStyle(e).backgroundColor")  # noqa: E731
    assert (
        colour(marks.nth(0))
        == colour(mixer.locator(".forge-option mark").nth(0))
        == colour(mixer.get_by_role("radio", name="silver"))
        != colour(marks.nth(1))
    )
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-390.png")


CAR = """root = Card([m])
m = PromptMixer("Cool red car", "a red {hero}, {paint}, {style} body kit, {wheels} wheels, {setting}, {lights}, {angle}, shallow depth of field, automotive photography", [z, a, b, c, d, e, f])
z = PromptOption("Subject", ["sports car", "hypercar", "classic coupe", "convertible", "tuned drift car"])
a = PromptOption("paint", ["candy-apple red", "metallic red", "matte red", "deep maroon red"])
b = PromptOption("style", ["stock sleek", "wide-body", "aero", "classic curves"])
c = PromptOption("wheels", ["black alloy", "chrome", "gold", "dark graphite"])
d = PromptOption("setting", ["city street at night", "mountain road at dusk, fog", "race track", "coastal cliff road", "helipad rooftop", "old European square", "salt flat at sunrise"])
e = PromptOption("lighting", ["neon signs reflecting", "golden hour sun", "headlight beams in darkness"])
f = PromptOption("camera_angle", ["low front three-quarter view", "rear three-quarter view", "side profile from ground level"])"""


def test_a_shape_in_a_mixer_is_the_size(page, client, forge_on):
    shape = 's = PromptOption("Shape", ["Portrait — 9:16", "Landscape — 3:2", "Square — 1:1"])'
    visual(page, client, MIXER.replace("{light}, ", "{light}, {shape}, ").replace("[h, l]", "[h, l, s]") + "\n" + shape)
    mixer = page.get_by_role("region", name="Portrait mixer")
    size = mixer.get_by_label("Size for Portrait mixer", exact=True)
    chosen = size.locator("option:checked")
    expect(mixer.locator(".forge-text").first).to_have_text(
        "portrait of a woman with black hair, golden hour, film grain"
    )
    expect(chosen).to_contain_text("As chosen above, ")
    tall = chosen.text_content()
    mixer.get_by_role("radio", name="Landscape").click()
    expect(chosen).not_to_have_text(tall)
    w, h = (int(n) for n in chosen.text_content().split(", ")[1].split(" × "))
    assert w > h
    size.select_option("")
    expect(chosen).to_contain_text("As the preset")
    mixer.get_by_role("radio", name="Portrait").click()  # The last choice counts.
    expect(chosen).to_have_text(tall)
    mixer.screenshot(path=SHOTS / "forge-mixer-shape.png")


def test_a_mixer_on_a_phone(page, client, forge_on):
    page.emulate_media(color_scheme="dark")
    visual(page, client, CAR)
    mixer = page.get_by_role("region", name="Cool red car")
    mixer.get_by_role("radio", name="mountain road at dusk, fog").click()
    marks = mixer.locator(".forge-text").first.locator("mark")
    assert (
        "".join(marks.all_text_contents())
        == "sports carcandy-apple redstock sleekblack alloymountain road at dusk, fogneon signs reflectinglow front three-quarter view"
    )
    row = mixer.get_by_role("radiogroup", name="camera_angle")
    expect(row.locator("mark")).to_have_text("camera angle")
    name, choice = row.locator("mark"), row.get_by_role("radio").first
    assert name.bounding_box()["x"] + name.bounding_box()["width"] < choice.bounding_box()["x"]
    page.wait_for_timeout(300)
    expect(mixer.locator(".forge-text").first).not_to_contain_text("{")
    row.hover()
    expect(mixer.locator("mark.hot")).to_have_text("low front three-quarter view")
    marks.first.click()
    expect(mixer.get_by_role("radio", name="sports car")).to_be_focused()
    mixer.screenshot(path=SHOTS / "forge-mixer-dark.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(400)
    assert name.bounding_box()["y"] + name.bounding_box()["height"] < choice.bounding_box()["y"] and page.evaluate(
        "document.documentElement.scrollWidth <= innerWidth"
    )
    mixer.screenshot(path=SHOTS / "forge-mixer-390.png")
    # The head stays in view while the choices scroll by.
    mixer.locator(".forge-text").first.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    for part in (
        mixer.get_by_role("heading"),
        mixer.get_by_role("button", name="Surprise me"),
        mixer.get_by_role("button", name="Copy the prompt"),
    ):
        expect(part).to_be_in_viewport(ratio=1)
    top = page.locator(".chat-scroll, .messages").first.evaluate(
        "e => { while (e && !/auto|scroll/.test(getComputedStyle(e).overflowY)) e = e.parentElement; return e.getBoundingClientRect().top; }"
    )
    assert (
        mixer.bounding_box()["y"] < top - 50 and abs(mixer.locator("header").bounding_box()["y"] - top) < 2
    )  # It really was scrolled, with nothing left free above.
    page.screenshot(path=SHOTS / "forge-mixer-scrolled.png")
    before = mixer.locator(".forge-text").first.text_content()
    for _ in range(6):  # By chance it can be the same again.
        mixer.get_by_role("button", name="Surprise me").click()
        if mixer.locator(".forge-text").first.text_content() != before:
            break
    else:
        raise AssertionError("Surprise me did nothing")


SCROLLED = """(e, by) => { let s = e.parentElement; while (!/auto|scroll/.test(getComputedStyle(s).overflowY) || s.scrollHeight <= s.clientHeight + 5) s = s.parentElement;
    s.scrollTop += e.getBoundingClientRect().top - s.getBoundingClientRect().top + by; return s.getBoundingClientRect().top; }"""


def lines(name):
    return "\\n".join(f"{name}_{n} = {n}" for n in range(90))


def test_titles_of_code_stay_at_the_very_top(page, client, forge_on):
    visual(
        page,
        client,
        f'root = Card([g])\ng = Grid([[a], [b]], 2)\na = CodeBlock("python", "{lines("a")}")\nb = CodeBlock("javascript", "{lines("b")}")',
    )
    titles = page.locator(".openui-block .code-title")
    expect(titles).to_have_count(2)
    top = titles.first.evaluate(SCROLLED, 600)
    page.wait_for_timeout(500)
    for n in range(2):
        assert abs(titles.nth(n).bounding_box()["y"] - top) < 2
        expect(titles.nth(n).get_by_role("button").last).to_be_in_viewport(ratio=1)
    page.screenshot(path=SHOTS / "code-heads.png")
    # The code of the block has no other way back, so there its buttons stay in view.
    block = page.locator(".openui-block")
    block.evaluate("e => e.scrollIntoView()")
    block.hover()
    block.get_by_role("button", name="View code").click()
    block.locator(".code-title").first.evaluate(SCROLLED, 100)
    expect(block.get_by_role("button", name="View result")).to_be_in_viewport(ratio=1)


def test_tabs_stay_in_view(page, client, forge_on):
    visual(
        page,
        client,
        f'root = Card([t])\nt = Tabs([TabItem("py", "Python", [x]), TabItem("js", "JavaScript", [y]), TabItem("mix", "Mixer", [m])])\n'
        f'x = CodeBlock("python", "{lines("a")}")\ny = CodeBlock("javascript", "{lines("b")}")\n'
        + CAR.split("\n", 1)[1],
    )
    block = page.locator(".openui-block").first
    bar, tab = block.locator(".openui-tabs-list-container"), lambda name: block.get_by_role("tab", name=name)
    title = block.locator(".code-title:visible")
    expect(title).to_contain_text("python", ignore_case=True)

    def stuck(at, head):
        bars, heads = bar.bounding_box(), head.bounding_box()
        assert abs(bars["y"] - at) < 2 and abs(heads["y"] - bars["y"] - bars["height"]) < 2, (at, bars, heads)

    top = title.evaluate(SCROLLED, 700)
    page.wait_for_timeout(400)
    stuck(top, title)
    page.screenshot(path=SHOTS / "tabs-stuck.png")
    # Another tab begins at its beginning.
    tab("JavaScript").click()
    page.wait_for_timeout(400)
    expect(block.get_by_text("b_0 = 0")).to_be_in_viewport()
    # On a phone, with a mixer in a tab: its head stops below the tabs.
    page.set_viewport_size({"width": 390, "height": 844})
    tab("Mixer").click()
    mixer = block.get_by_role("region", name="Cool red car")
    top = mixer.evaluate(SCROLLED, 260)
    page.wait_for_timeout(400)
    stuck(top, mixer.locator("header").first)
    page.screenshot(path=SHOTS / "tabs-390.png")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    # In the side panel the buttons of the block are always there, and the tabs stop below them.
    page.set_viewport_size({"width": 1500, "height": 900})
    block.evaluate("e => e.scrollIntoView()")
    block.hover()
    block.get_by_role("button", name="Open in side panel").click()
    panel = page.locator(".side-panel .openui-block")
    head = panel.locator(".code-title:visible")
    head.evaluate(SCROLLED, 700)
    page.wait_for_timeout(400)
    tools, bars, heads = (
        panel.locator(of).first.bounding_box()
        for of in (".block-tools", ".openui-tabs-list-container", ".code-title:visible")
    )
    page.screenshot(path=SHOTS / "tabs-panel.png")
    assert abs(tools["y"] + tools["height"] - bars["y"]) < 1 and abs(bars["y"] + bars["height"] - heads["y"]) < 2, (
        tools,
        bars,
        heads,
    )


def test_several_prompts_share_their_settings(page, client, forge_on):
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": PRESETS}})
    fresh(page)
    page.set_viewport_size({"width": 1500, "height": 1000})
    visual(page, client, SUNSETS)
    bar, card = (
        page.get_by_role("region", name="For all prompts"),
        lambda name: page.get_by_role("region", name=name, exact=True),
    )
    expect(bar).to_contain_text("4 prompts")
    # The cards are small, and what the bar says holds for each.
    expect(page.locator(".forge-grid .forge-fields")).to_have_count(0)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-together.png")
    bar.get_by_role("combobox", name="Preset for all prompts").select_option(label="Illustrious: Calicome")
    bar.get_by_role("textbox", name="Seed for all prompts").fill("77")
    # One gets settings of its own, and keeps them.
    card("Sea").get_by_role("button", name="Settings only for Sea").click()
    expect(card("Sea").get_by_role("textbox", name="Seed for Sea")).to_have_value("77")
    card("Sea").get_by_role("textbox", name="Seed for Sea").fill("5")
    expect(bar).to_contain_text("Sea has settings of its own.")
    bar.get_by_role("textbox", name="Batches for all prompts").fill("2")
    expect(card("Sea").get_by_role("textbox", name="Batches for Sea")).to_have_value("")
    page.screenshot(path=SHOTS / "forge-together-own.png")
    page.get_by_role("checkbox", name="Make Desert too").uncheck()
    page.wait_for_timeout(600)
    page.reload()
    expect(bar.get_by_role("button", name="Generate 3 of 4")).to_be_visible()
    asked = []
    page.on(
        "request",
        lambda r: asked.append(r.post_data_json) if r.method == "POST" and r.url.endswith("/plugin") else None,
    )
    bar.get_by_role("button", name="Generate 3 of 4").click()
    expect(bar.get_by_role("button", name="Generate 3 of 4")).to_be_enabled(timeout=20_000)
    assert [(a["title"], a["data"]["preset"], a["data"]["seed"], a["data"].get("count")) for a in asked] == [
        ("Sea", "b", 5, None),
        ("City", "b", 77, 2),
        ("Mountains", "b", 77, 2),
    ]
    assert len({a["data"]["press"]["id"] for a in asked}) == 1 and asked[0]["data"]["press"]["of"] == 3
    bar.get_by_role("button", name="Same for all").click()
    expect(bar.get_by_role("button", name="Same for all")).to_have_count(0)
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(400)
    bar.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-together-390.png")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_the_mixer_sends_what_was_picked(page, client, forge_on):
    """The model named the places differently from the options. It stays picked after a reload, and Forge gets it."""
    visual(
        page,
        client,
        MIXER.replace("{hair}", "{Hair_Colour}")
        .replace('PromptOption("hair"', 'PromptOption("Hair colour"')
        .replace(", {light}", ""),
        "mix",
    )
    mixer = page.get_by_role("region", name="Portrait mixer")
    mixer.get_by_role("radio", name="silver").click()
    mixer.get_by_role("radio", name="candle light").click()
    text = "portrait of a woman with silver hair, film grain, candle light"
    expect(mixer.locator(".forge-text").first).to_have_text(text)
    page.wait_for_timeout(600)
    page.reload()
    expect(mixer.locator(".forge-text").first).to_have_text(text)
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/plugin")) as asked:
        mixer.get_by_role("button", name="Generate", exact=True).click()
    assert asked.value.post_data_json["text"] == text


def test_what_forge_would_be_sent():
    from plugins.forge.plugin import request_body
    from server.plugins import Block, Job

    settings = {
        "prefix": "best",
        "negative": "text",
        "width": 64,
        "height": 64,
        "steps": 1,
        "cfg": 1,
        "sampler": "",
        "scheduler": "",
    }
    body = request_body(Job("generate", Block("Sea", "a sea"), [], settings, {"negative": "people"}))
    assert (body["prompt"], body["negative_prompt"]) == ("best, a sea", "people, text")
    assert (
        request_body(Job("generate", Block("Sea", "a sea"), [], settings, {"negative": 5}))["negative_prompt"] == "text"
    )


PRESETS = [
    {
        "id": "a",
        "name": "Anima: Realistic",
        "checkpoint": "anima-x",
        "modules": ["qwen_vae.safetensors"],
        "positive": "masterpiece, {prompt}",
        "negative": "lowres",
        "width": 960,
        "height": 1680,
        "steps": 30,
        "cfg": 3,
        "shift": 3,
        "hires": True,
    },
    {"id": "b", "name": "Illustrious: Calicome", "width": 832, "height": 1216},
]
BLOCK = r"""Here it is.

```forgeui
<title>Night walk</title>
<positive>
masterpiece, 1girl, hatsune miku \(vocaloid\), (red coat:1.2), @wlop, night city, <lora:ink:0.8> BREAK
She waits at a tram stop in the rain, seen from behind.
</positive>
<negative type="prepend">umbrella</negative>
<ideas>Closer | Snow</ideas>

```

And more text."""


def test_a_block_with_tags(page, client, forge_on, requests):
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": PRESETS}})
    fresh(page)
    say(page, "hello")
    finished(page, "You said")
    assert "<positive>" in str(requests[-1]["messages"])
    message = last(page).get_attribute("data-message-id")
    client.call("PATCH", f"/api/messages/{message}", {"texts": {"0": BLOCK}})
    card = page.get_by_role("region", name="Night walk", exact=True)
    expect(card.locator(".subject")).to_have_text("1girl")
    expect(card.locator(".break")).to_have_text("BREAK")
    expect(card.locator(".forge-negative")).to_contain_text("umbrella")
    preset = card.get_by_role("combobox", name="Preset for Night walk")
    expect(preset).to_have_value("a")
    expect(card.locator(".forge-state")).to_contain_text("960 × 1680 → 1920 × 3392")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-block.png")
    preset.select_option(label="Illustrious: Calicome")
    expect(card.locator(".forge-state")).to_contain_text("832 × 1216")
    card.get_by_role("button", name="night city").click()
    card.get_by_role("button", name="Stronger").click()
    card.get_by_role("button", name="Generate", exact=True).click()  # Nothing answers at that address.
    expect(card.get_by_role("alert")).to_contain_text("Is it running?")
    expect(page.locator("section.extra")).to_have_count(1)  # In the card, and not below the reply too.
    page.wait_for_timeout(700)
    page.reload()
    card = page.get_by_role("region", name="Night walk", exact=True)
    expect(card).to_contain_text("(night city:1.1)")
    expect(card.get_by_role("combobox", name="Preset for Night walk")).to_have_value("b")
    expect(card.get_by_role("alert")).to_contain_text("Is it running?")


def test_presets_in_the_settings(page, client, forge_on, tmp_path):
    from PIL import Image
    from PIL.PngImagePlugin import PngInfo

    info = PngInfo()
    info.add_text(
        "parameters",
        "a cat\nNegative prompt: lowres, text,\nblurry\nSteps: 32, Sampler: ER SDE, Schedule type: Simple, CFG scale: 4, Shift: 3.0, Seed: 5, Size: 896x1152, Model: anima-y, Module 1: qwen_vae",
    )
    Image.new("RGB", (8, 8)).save(tmp_path / "made.png", pnginfo=info)
    page.set_viewport_size({"width": 1300, "height": 1000})
    settings(page, "Forge image generator")
    box = page.get_by_role("dialog")
    box.get_by_role("button", name="New preset").click()
    entry = box.get_by_role("region", name="New preset")
    entry.get_by_label("Name", exact=True).fill("Anima: Realistic")
    entry.get_by_label("Name", exact=True).press("Enter")
    entry = box.get_by_role("region", name="Anima: Realistic")
    expect(entry.get_by_label("Steps", exact=True)).to_have_attribute("placeholder", "25")
    entry.get_by_label("Type of model").select_option("Wan 2.2")
    expect(entry.get_by_label("Frames")).to_be_visible()
    entry.get_by_label("Type of model").select_option("Anima")
    expect(entry.get_by_label("Frames")).to_have_count(0)
    expect(entry.get_by_label("Steps", exact=True)).to_have_attribute("placeholder", "32")
    expect(
        entry.get_by_role("spinbutton", name="Shift").or_(entry.get_by_role("textbox", name="Shift")).first
    ).to_have_attribute("placeholder", "3")
    for field, name in (
        ("Checkpoint", "anima-x"),
        ("Add to VAE and text encoder", "qwen_vae"),
    ):  # Forge is off, so they are typed.
        entry.get_by_role("button", name=re.compile(f"^{field}:")).click()
        entry.get_by_role("combobox", name=f"Search {field}").fill(name)
        expect(entry.get_by_role("option", name=f"Use “{name}”")).to_be_visible()
        page.keyboard.press("Enter")
    entry.get_by_label("Width", exact=True).fill("960")
    # Sizes are typed, several at once, and what is none stays in the box.
    sizes = entry.get_by_role("group", name="Recommended sizes")
    sizes.get_by_role("textbox").fill("544x868 hr,3:2, huge")
    sizes.get_by_role("textbox").press("Enter")
    expect(sizes.locator(".name-chip")).to_have_text(["544x868 hr", "3:2"])
    expect(sizes.get_by_role("textbox")).to_have_value("huge")
    expect(sizes.get_by_role("alert")).to_contain_text("Write a size such as 832x1216")
    sizes.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-recommended.png")
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 800})
    sizes.scroll_into_view_if_needed()
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-recommended-390.png")
    page.set_viewport_size({"width": 1300, "height": 1000})
    sizes.get_by_role("textbox").fill("")
    for name in ("544x868 hr", "3:2"):
        sizes.get_by_role("button", name=f"Take out {name}").click()
    # What the hires fix does can be set while it is off.
    expect(entry.get_by_label("Upscale by")).to_be_visible()
    entry.get_by_label("Hires fix").click(force=True)
    entry.get_by_label("Upscale by").fill("1.5")
    entry.get_by_label("Upscale by").press("Enter")
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-preset.png")

    # A size pasted into one half fills both, each within its range.
    def paste(field, text):
        return (
            page.evaluate("t => navigator.clipboard.writeText(t)", text),
            field.click(),
            page.keyboard.press("Control+v"),
        )

    paste(entry.get_by_label("Resize width to"), "1440 × 99999")
    expect(entry.get_by_label("Resize width to")).to_have_value("1440")
    expect(entry.get_by_label("Resize height to")).to_have_value("8192")
    for label in ("Resize width to", "Resize height to"):
        entry.get_by_label(label).fill("")
        entry.get_by_label(label).press("Enter")
    paste(entry.get_by_label("Height", exact=True), "832x1216")
    expect(entry.get_by_label("Width", exact=True)).to_have_value("832")
    expect(entry.get_by_label("Height", exact=True)).to_have_value("1216")
    paste(entry.get_by_label("Width", exact=True), "960")  # One number is only for this box.
    entry.get_by_label("Width", exact=True).fill("960")
    entry.get_by_label("Height", exact=True).fill("")
    entry.get_by_label("Height", exact=True).press("Enter")
    box.get_by_label("From a picture made with Forge").set_input_files(tmp_path / "made.png")
    expect(box.get_by_role("region", name="made")).to_be_visible()
    page.wait_for_timeout(400)
    made = client.call("GET", "/api/plugins")["plugins"][0]["values"]["presets"][-1]
    assert made["negative"] == "lowres, text,\nblurry" and not {"positive", "offers"} & set(made)
    # Its prompt is only offered, to be edited into one for all pictures.
    entry = box.get_by_role("region", name="made")
    load, positive = entry.get_by_role("button", name="Load the prompt of the picture"), entry.get_by_label("Positive")
    load.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-load-prompt.png")
    load.click()
    expect(positive).to_have_value("a cat")
    expect(load).to_have_count(0)
    positive.fill("a cat, {prompt}")
    positive.press("Tab")
    page.wait_for_timeout(400)
    assert client.call("GET", "/api/plugins")["plugins"][0]["values"]["presets"][-1]["positive"] == "a cat, {prompt}"
    positive.fill("")
    positive.press("Tab")
    box.get_by_role("button", name="Copy made").click()
    box.get_by_role("button", name="Delete made", exact=True).click()
    box.get_by_role("button", name="Undo").click()
    box.get_by_role("button", name="Move made up").click()
    page.wait_for_timeout(400)
    got = client.call("GET", "/api/plugins")["plugins"][0]["values"]["presets"]
    assert [p["name"] for p in got] == ["made", "Anima: Realistic", "made 2"]
    assert {k: v for k, v in got[1].items() if k != "id"} == {
        "name": "Anima: Realistic",
        "kind": "Anima",
        "checkpoint": "anima-x",
        "modules": ["qwen_vae"],
        "width": 960,
        "hires": True,
        "hires_scale": 1.5,
    }
    assert (got[0]["shift"], got[0]["sampler"], got[0]["modules"], got[0]["height"]) == (
        3,
        "ER SDE",
        ["qwen_vae"],
        1152,
    )
    page.screenshot(path=SHOTS / "forge-presets.png")


def test_changes_since_the_last_version(page, client, forge_on):
    fresh(page)
    old = "a young woman with long wavy brown hair standing in a sunlit kitchen, soft light, calm face"
    new = "a young woman with brown hair in a loose low bun standing in a sunlit kitchen, soft light, calm face"
    for i, text in enumerate((old, new)):
        say(page, f"hello {i}")
        finished(page, f"You said: hello {i}")
        client.call(
            "PATCH",
            f"/api/messages/{last(page).get_attribute('data-message-id')}",
            {"texts": {"0": f"```forgeui\n<title>Girl</title>\n<positive>\n{text}\n</positive>\n```"}},
        )
        card = page.get_by_role("region", name="Girl", exact=True).last
        expect(card.locator(".forge-text")).to_contain_text("calm face")
        if not i:  # An edit that is taken back leaves nothing, which the next card must not trip over.
            card.get_by_role("button", name="soft light").click()
            expect(card.get_by_role("toolbar")).to_contain_text("Selected part")
            card.get_by_role("button", name="Stronger").click()
            card.get_by_role("button", name="Undo my changes").click()
            page.wait_for_timeout(900)
            page.reload()
            expect(card.locator(".forge-text")).to_contain_text("calm face")
    page.reload()
    card = page.get_by_role("region", name="Girl", exact=True).last
    expect(card.locator(".forge-text ins")).to_have_text(["loose low bun"])  # Only the words, not the whole part.
    expect(card.locator(".forge-gone del")).to_have_text(["long wavy"])
    expect(page.get_by_text("This block could not be shown")).to_have_count(0)
    page.screenshot(path=SHOTS / "forge-changes.png")


def test_versions_by_id(page, client, forge_on):
    fresh(page)
    sun, sofa = (
        "a woman standing in sunlight, long hair, soft smile, linen dress",
        "a woman relaxing on a sofa, long hair, soft smile, linen dress",
    )
    night = "a woman standing under street lamps at night, short hair, calm face"
    for i, (id, text) in enumerate((("girl-sunlight", sun), ("girl-sofa", sofa), ("Girl_Sunlight", night))):
        say(page, f"hello {i}")
        finished(page, f"You said: hello {i}")
        client.call(
            "PATCH",
            f"/api/messages/{last(page).get_attribute('data-message-id')}",
            {"texts": {"0": f"```forgeui\n<id>{id}</id>\n<title>Woman</title>\n<positive>\n{text}\n</positive>\n```"}},
        )
        card = page.get_by_role("region", name="Woman", exact=True).nth(i)
        expect(card.locator(".forge-text")).to_contain_text(text[:20])
    expect(card.locator("h4 small")).to_have_text("girl-sunlight")
    expect(card.locator(".forge-gone")).to_contain_text("sunlight")  # The first one, not the one just before it.
    expect(card.locator(".forge-gone")).not_to_contain_text("sofa")
    expect(page.get_by_role("region", name="Woman", exact=True).nth(1).locator("ins")).to_have_count(
        0
    )  # Alike, but another prompt.


CALL = (
    'call plugin_forge__generate_image {"title": "Night walk", "positive": "1girl, red coat, bun", "same_seed": true}'
)


def test_the_model_makes_an_image(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}}
    )
    fresh(page)
    say(page, CALL)
    ask = page.get_by_role("region", name="Allow generate_image?")
    expect(ask).to_contain_text("Make the image “Night walk”?")
    expect(ask).to_contain_text("1girl, red coat, bun")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-ask.png")
    ask.get_by_label("Illustrious: Calicome").check()
    ask.get_by_role("button", name="Proceed").click()
    finished(page, "It is queued")
    card = page.get_by_role("region", name="Night walk", exact=True)
    expect(card.locator(".collage img[alt^=Made]")).to_have_count(1, timeout=8000)
    expect(page.locator("section.extra")).to_have_count(1)
    expect(card.get_by_role("combobox", name="Preset for Night walk")).to_have_value("b")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-tool.png")
    say(page, CALL.replace("bun", "ponytail"))
    ask.get_by_label("Show me the prompt first").check()
    ask.get_by_role("button", name="Proceed").click()
    finished(page, "Nothing is generated yet")
    card = card.last
    expect(card.locator(".forge-text ins")).to_have_text(["ponytail"])
    expect(card.get_by_label("Seed for Night walk")).to_have_value("4242")  # That of the last one.
    card.get_by_role("button", name="Generate", exact=True).click()
    expect(card.locator(".collage img[alt^=Made]")).to_have_count(1, timeout=8000)


def test_a_size_the_model_chose(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}}
    )
    fresh(page)

    def block(size):
        return f"show me\n```forgeui\n<id>pier</id>\n<title>Pier</title>\n<size>{size}</size>\n<positive>\na pier\n</positive>\n```"

    say(page, block("1280x720"))
    card = page.get_by_role("region", name="Pier", exact=True).last
    size = card.get_by_label("Size for Pier", exact=True)
    expect(size).to_have_value("asked")
    expect(size.locator("option:checked")).to_have_text("As the model chose, 1280 × 720")
    page.screenshot(path=SHOTS / "forge-size.png")
    card.get_by_role("button", name="Generate", exact=True).click()
    expect(card.locator(".collage img[alt^=Made]")).to_have_count(1, timeout=8000)
    assert (forge.app.state.requests[-1]["width"], forge.app.state.requests[-1]["height"]) == (1280, 720)
    size.select_option("")
    card.get_by_role("button", name="Generate", exact=True).click()
    expect(card.locator(".collage img[alt^=Made]")).to_have_count(2, timeout=8000)
    assert forge.app.state.requests[-1]["height"] != 720


def test_a_quality_the_model_chose(page, client, forge_on, forge):
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {
            "settings": {
                "url": f"http://127.0.0.1:{forge.port}",
                "presets": [{"id": "x", "name": "X", "kind": "SDXL", "width": 832, "height": 1216}, EDITS[1]],
            }
        },
    )
    fresh(page)

    def block(name, more=""):
        return f"show me\n```forgeui\n<id>{name.lower()}</id>\n<title>{name}</title>\n<preset>X</preset>{more}\n<positive>\na pier\n</positive>\n```"

    say(page, block("Usual"))
    expect(page.get_by_label("Quality for Usual").locator("option:checked")).to_have_text("Recommended, 832 × 1216")
    say(page, block("Pier", "\n<size>16:9</size>\n<quality>High</quality>"))
    card = page.get_by_role("region", name="Pier", exact=True).last
    expect(card.get_by_label("Quality for Pier").locator("option:checked")).to_contain_text("High, 1.24×, 1664 × 960")
    page.screenshot(path=SHOTS / "forge-quality.png")
    card.get_by_role("button", name="Generate", exact=True).click()
    expect(card.locator(".collage img[alt^=Made]")).to_have_count(1, timeout=8000)
    assert (forge.app.state.requests[-1]["width"], forge.app.state.requests[-1]["height"]) == (1664, 960)
    card.get_by_label("Quality for Pier").select_option("Recommended")
    expect(card.get_by_label("Quality for Pier").locator("option:checked")).to_have_text("Recommended, 1344 × 768")
    # An edit in another shape.
    say(
        page,
        "show me\n```forgeedit\n<title>Wide</title>\n<picture>#forge:pier-1</picture>\n<size>1:1</size>\n<quality>High</quality>\n<edit>\nMake it blue.\n</edit>\n```",
    )
    card = page.get_by_role("region", name="Wide", exact=True).last
    expect(card.get_by_label("Size for Wide").locator("option:checked")).to_have_text("As the model chose, 1024 × 1024")
    expect(card.get_by_label("Quality for Wide").locator("option:checked")).to_have_text("High, 1280 × 1280")
    card.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-edit-size.png")
    card.get_by_role("button", name="Edit", exact=True).click()
    expect(card.locator(".collage img[alt^=Made]")).to_have_count(1, timeout=8000)
    assert (forge.app.state.requests[-1]["width"], forge.app.state.requests[-1]["height"]) == (1280, 1280)
    card.get_by_label("Size for Wide").select_option("")
    expect(card.get_by_label("Quality for Wide").locator("option").nth(1)).to_contain_text("Auto (Match Source)")


def test_write_while_the_picture_is_made(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}}
    )
    page.set_viewport_size({"width": 1400, "height": 1000})
    fresh(page)
    say(page, "hello")
    finished(page, "You said")
    message = last(page).get_attribute("data-message-id")
    client.call(
        "PATCH", f"/api/messages/{message}", {"texts": {"0": BLOCK.replace("night city", "night city, very slow")}}
    )
    card = page.get_by_role("region", name="Night walk", exact=True)
    card.get_by_label("Batches for Night walk").fill("2")
    card.get_by_label("Batch size for Night walk").fill("20")
    expect(card.get_by_label("Batch size for Night walk")).to_have_value("8")  # The most there can be.
    card.get_by_label("Batch size for Night walk").fill("2")
    expect(card.locator(".forge-state")).to_contain_text("2 × 2 pictures")
    card.get_by_role("button", name="Review and Attach").click()
    # It goes in the message box, where it grows while the message is written.
    composer = page.locator("form.composer")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(composer.get_by_alt_text("How it looks so far")).to_be_visible()
    expect(composer).to_contain_text("waits in the queue until the picture is finished")
    page.keyboard.type("Make the coat longer")
    page.screenshot(path=SHOTS / "forge-write.png")
    page.keyboard.press("Enter")
    expect(composer.locator(".attachments")).to_have_count(0)
    queue = page.get_by_role("region", name="Queue")
    expect(queue).to_contain_text("Sent as soon as the picture is finished")
    expect(queue.get_by_alt_text("How it looks so far")).to_be_visible()
    expect(queue.get_by_role("button", name="Send now")).to_be_disabled()
    page.screenshot(path=SHOTS / "forge-waiting.png")
    expect(queue).to_have_count(0, timeout=20000)
    finished(page, "You said: Make the coat longer")
    asked = page.locator("article.user").last
    expect(asked.locator(".attachments img")).to_have_count(4)
    expect(asked.get_by_title("Go to where it was made")).to_have_text("Night walk")
    # Side by side in the card, which folds without them, as they fold without it.
    expect(card.locator(".collage .extra :not(.sheet) > .picture img")).to_have_count(4)
    card.get_by_role("button", name="Generate", exact=True).click()
    expect(card.locator(".collage img[alt^=Made]")).to_have_count(8, timeout=8000)
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-collage.png")
    card.get_by_role("button", name="Fold Night walk").click()
    expect(card.locator(".forge-body")).to_have_count(0)
    expect(card.locator(".collage")).to_have_count(0)  # The pictures fold with it, and can be opened alone.
    card.get_by_role("button", name="8 pictures").click()
    expect(card.locator(".collage")).to_be_visible()
    card.get_by_role("heading", name="Night walk").click()
    card.get_by_role("heading", name="Night walk").click()
    expect(card.locator(".collage")).to_have_count(0)
    page.wait_for_timeout(700)
    page.screenshot(path=SHOTS / "forge-folded.png")
    page.reload()
    expect(card.get_by_role("button", name="Unfold Night walk")).to_be_visible()
    card.get_by_role("heading", name="Night walk").click()  # The whole title does the same as the arrow.
    expect(card.locator(".forge-body")).to_be_visible()
    expect(card.locator(".collage")).to_be_visible()  # The pictures were open before, so they are again.
    card.get_by_role("button", name="8 pictures").click()
    for _ in range(2):
        card.get_by_role("heading", name="Night walk").click()
    expect(card.locator(".forge-body")).to_be_visible()
    expect(card.locator(".collage")).to_have_count(0)  # Folded by hand, they stay folded.
    # Opened again while the card is folded, they stay open when it unfolds.
    card.get_by_role("heading", name="Night walk").click()
    card.get_by_role("button", name="8 pictures").click()
    expect(card.locator(".collage")).to_be_visible()
    card.get_by_role("heading", name="Night walk").click()
    expect(card.locator(".forge-body")).to_be_visible()
    expect(card.locator(".collage")).to_be_visible()
    # Folded alone there, they stay folded too.
    card.get_by_role("heading", name="Night walk").click()
    for _ in range(2):
        card.get_by_role("button", name="8 pictures").click()
    card.get_by_role("heading", name="Night walk").click()
    expect(card.locator(".forge-body")).to_be_visible()
    expect(card.locator(".collage")).to_have_count(0)
    card.get_by_role("button", name="8 pictures").click()
    expect(card.locator(".collage")).to_be_visible()
    card.get_by_role("heading", name="Night walk").click()
    expect(card.locator(".forge-body")).to_have_count(0)
    expect(card.locator(".collage")).to_have_count(0)
    # About one that is there already.
    card.get_by_role("button", name="8 pictures").click()
    card.get_by_role("button", name="Attach to your message").last.click()
    page.keyboard.type("And this?")
    page.keyboard.press("Enter")
    finished(page, "You said: And this?")


def test_detectors_of_a_preset(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}}
    )
    page.set_viewport_size({"width": 1400, "height": 1000})
    page.reload()
    settings(page, "Forge image generator")
    box = page.get_by_role("dialog").get_by_role("region", name="Illustrious: Calicome")
    box.get_by_role("button", name="Illustrious: Calicome", exact=False).first.click()
    box.get_by_role("switch", name="ADetailer").click()
    expect(box.get_by_role("region", name="Detector 1")).to_have_count(0)  # None at first.
    box.get_by_role("button", name="Add a detector").click()
    one = box.get_by_role("region", name="Detector 1")
    expect(one.get_by_label("Confidence", exact=True)).to_have_value("0.3")
    expect(one.get_by_role("slider", name="Drag to set: Confidence")).to_be_visible()
    one.get_by_role("button", name=re.compile("^Detector:")).click()
    one.get_by_role("option", name="face_yolov8n").click()  # As Forge lists them.
    one.get_by_label("Confidence", exact=True).fill("0.45")
    one.get_by_label("Confidence", exact=True).press("Enter")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-detector.png")
    for n in range(2, 10):
        box.get_by_role("button", name="Add another detector").click()
        other = box.get_by_role("region", name=f"Detector {n}")
        other.get_by_role("button", name=re.compile("^Detector:")).click()
        other.get_by_role("option", name="hand_yolov8n").click()
    box.get_by_role("button", name="Delete Detector 4").click()
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-detectors.png")
    got = client.call("GET", "/api/plugins")["plugins"][0]["values"]["presets"][1]
    assert len(got["detectors"]) == 8 and {k: v for k, v in got["detectors"][0].items() if k != "id"} == {
        "model": "face_yolov8n.pt",
        "confidence": 0.45,
    }

    # Down by a button, and back up by dragging.
    def faces():
        return [
            d["model"][:4]
            for d in client.call("GET", "/api/plugins")["plugins"][0]["values"]["presets"][1]["detectors"]
        ]

    box.get_by_role("button", name="Move Detector 1 down").click()
    page.wait_for_timeout(300)
    assert faces()[:3] == ["hand", "face", "hand"]
    expect(box.get_by_role("button", name="Move Detector 8 down")).to_be_disabled()
    box.get_by_title("Drag to move Detector 2").drag_to(
        box.get_by_role("region", name="Detector 1"), target_position={"x": 200, "y": 15}
    )
    page.wait_for_timeout(300)
    assert faces()[:3] == ["face", "hand", "hand"]
    box.get_by_role("switch", name="ADetailer").scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "forge-order.png")


def test_presets_and_tags_make_the_request():
    from pathlib import Path

    from server.plugins import Block, Job, Plugin

    plugin = Plugin(Path(__file__).parent.parent / "plugins" / "forge", True)
    assert not plugin.error
    from plugins.forge import plugin as forge

    def body(text, **data):
        return forge.request_body(
            Job("generate", Block("", text), [], plugin.values({"presets": PRESETS, "negative": "general"}), data)
        )

    one = body('<positive>a cat</positive><negative type="prepend">x</negative>')
    assert (one["prompt"], one["negative_prompt"], one["distilled_cfg_scale"], forge.size_of(one)) == (
        "masterpiece, a cat",
        "x, lowres",
        3,
        "1920 × 3392",
    )
    assert one["override_settings"] == {
        "sd_model_checkpoint": "anima-x",
        "forge_additional_modules": ["qwen_vae.safetensors"],
        "klein_do_reference": False,
        "anima_do_reference": False,
    } and one["hr_additional_modules"] == ["Use same choices"]
    assert body("<positive>a</positive><negative>x</negative>")["negative_prompt"] == "lowres, x"
    assert body('<positive>a</positive><negative type="set">x</negative>')["negative_prompt"] == "x"
    assert body('<positive>a</positive><negative type="set"></negative>')["negative_prompt"] == "lowres"
    two = body("a dog", preset="b")
    assert (two["prompt"], two["width"], two["negative_prompt"], len(two["override_settings"])) == (
        "a dog",
        832,
        "general",
        2,
    )
    assert body("a dog", preset="")["width"] == 1024

    # Each type of model has its own usual values, and its own fields.
    def of(**preset):
        return forge.request_body(
            Job("generate", Block("", "x"), [], plugin.values({"presets": [{"id": "a", "name": "A", **preset}]}), {})
        )

    flux, xl, wan = (
        of(kind="Flux.1", clip_skip=2),
        of(kind="SDXL", steps=30, frames=81),
        of(kind="Wan 2.2", frames=80, refiner="low", hires=False),
    )
    assert (
        flux["cfg_scale"],
        flux["steps"],
        flux["sampler_name"],
        flux["distilled_cfg_scale"],
        len(flux["override_settings"]),
    ) == (1, 20, "Euler", 3, 2)
    assert (xl["cfg_scale"], xl["steps"], "distilled_cfg_scale" in xl, "batch_size" in xl) == (4.5, 30, False, False)
    assert (wan["batch_size"], wan["refiner_checkpoint"], wan["refiner_switch_at"], wan["distilled_cfg_scale"]) == (
        77,
        "low",
        0.875,
        5,
    )
    assert of(kind="SD 1.5", clip_skip=2, low_bits="float8-e5m2")["override_settings"] == {
        "CLIP_stop_at_last_layers": 2,
        "forge_unet_storage_dtype": "float8-e5m2",
        "klein_do_reference": False,
        "anima_do_reference": False,
    }
    assert forge.PRESETS["usual"]["kind"].keys() == set(
        next(f for f in forge.PRESETS["fields"] if f["key"] == "kind")["options"]
    )
    # What does not fit is left out, and costs nothing else.
    kept = plugin.values(
        {"presets": [{"id": "a", "name": "A", "width": "wide", "steps": 9, "more": 1}, {"id": "a", "name": "again"}, 5]}
    )["presets"]
    assert kept == [{"id": "a", "name": "A", "steps": 9}]


def test_frames_become_a_moving_picture():
    import io

    from PIL import Image

    from plugins.forge.plugin import moving

    def frame(color):
        out = io.BytesIO()
        Image.new("RGB", (64, 32), color).save(out, "PNG")
        return out.getvalue()

    made = Image.open(io.BytesIO(moving([frame(c) for c in ("red", "green", "blue")])))
    assert (made.format, made.n_frames, made.size) == ("WEBP", 3, (64, 32))


def test_dismissing_what_did_not_work(page, client, forge_on, forge):
    client.call("PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}"}})
    chat = client.new_chat()
    message = client.send(chat, "hello")

    def stopped():
        begun = start(client, message, "slow tower", "generate")
        client.call("POST", f"/api/messages/{message}/extras/{begun['extra']}/stop")
        until(lambda: client.message(chat, message)["extras"][-1]["status"] != "running")

    for _ in range(3):
        stopped()
    page.goto(client.base)
    page.get_by_role("button", name="Tasks", exact=True).click()
    view = page.get_by_role("complementary", name="Tasks")
    failed = view.get_by_role("region", name="Did not work")
    expect(failed.get_by_role("listitem")).to_have_count(3)
    page.screenshot(path=SHOTS / "tasks-dismiss.png")
    failed.get_by_role("button", name=re.compile("^Dismiss: ")).first.click()
    expect(failed.get_by_role("listitem")).to_have_count(2)
    page.set_viewport_size({"width": 1600, "height": 900})  # On a phone the panel closes, as it lies over the chat.
    failed.get_by_role("button", name="Dismiss all").click()
    expect(failed).to_have_count(0)


def test_the_overview(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS[1:]}}
    )
    fresh(page)
    say(page, "hello")
    finished(page, "You said")
    client.call(
        "PATCH",
        f"/api/messages/{last(page).get_attribute('data-message-id')}",
        {"texts": {"0": BLOCK.replace("night city", "slow night city")}},
    )
    card = page.get_by_role("region", name="Night walk", exact=True)
    page.get_by_role("button", name="Generated", exact=True).click()
    view = page.get_by_role("complementary", name="Generated")
    expect(view).to_contain_text("Nothing yet")
    card.get_by_role("button", name="Generate", exact=True).click()
    expect(card.get_by_role("progressbar")).to_be_visible()  # With the picture so far, in the card and in the overview.
    expect(card.get_by_role("img", name="How it looks so far")).to_be_visible()
    expect(view.get_by_role("progressbar")).to_be_visible()
    card.get_by_label("The model can see this image").check()
    page.screenshot(path=SHOTS / "generated-now.png")
    expect(view.locator("figure img")).to_be_visible(timeout=15000)
    expect(card.locator("section.extra img")).to_be_visible()
    expect(view).to_contain_text("1 picture")
    expect(card.get_by_role("button", name="Hide from the model")).to_have_attribute("aria-pressed", "true")
    # The same seed again, then a random one.
    card.get_by_role("button", name="Keep the last seed").click()
    expect(card.get_by_role("textbox", name="Seed for Night walk")).to_have_value("4242")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-seed.png")
    card.get_by_role("button", name="Generate", exact=True).click()
    view.get_by_role("button", name="Stop").click()
    expect(card.get_by_text("Stopped.")).to_be_visible()
    assert forge.app.state.requests[-1]["seed"] == 4242
    card.get_by_role("button", name="Back to a random seed").click()
    expect(card.get_by_role("textbox", name="Seed for Night walk")).to_have_value("")
    page.get_by_role("button", name="New chat (Alt+N)").click()
    expect(view.get_by_role("radio", name="Workspace")).to_be_checked()
    page.screenshot(path=SHOTS / "generated.png")
    view.locator("figure").get_by_role("button", name="hello").first.click()
    expect(page.get_by_role("region", name="Night walk", exact=True)).to_be_in_viewport()


def test_the_model_gets_a_ticked_picture_in_its_reply(page, client, forge_on, forge, fake_server):
    client.call("PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}"}})
    fresh(page)
    say(page, "hello")
    finished(page, "You said")
    client.call(
        "PATCH",
        f"/api/messages/{last(page).get_attribute('data-message-id')}",
        {"texts": {"0": BLOCK.replace("night city", "slow night city")}},
    )
    card = page.get_by_role("region", name="Night walk", exact=True)
    card.get_by_role("button", name="Generate", exact=True).click()
    card.get_by_label("The model can see this image").check()
    say(page, 'call fake__echo {"text": "a"}')
    proceed = page.get_by_role("button", name="Proceed")
    expect(proceed).to_be_visible()
    expect(card.locator("section.extra .tool-images img")).to_be_visible(timeout=15000)
    proceed.click()
    finished(page, "You said")
    expect(last(page)).to_contain_text("The model got #forge:")
    expect(card).to_contain_text("The model has it")
    page.screenshot(path=SHOTS / "picture-given.png")
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 800})
    page.screenshot(path=SHOTS / "picture-given-390.png")


def test_a_change_quotes_its_prompt(page, client, forge_on, requests):
    visual(page, client, FOX)
    chat = client.call("GET", "/api/chats")[0]["id"]
    first = last(page).get_attribute("data-message-id")
    card = page.get_by_role("region", name="Portrait")
    card.get_by_role("textbox", name="Change").fill("make it snow")
    card.get_by_role("button", name="Ask").click()
    finished(page, "make it snow")
    quote = page.get_by_role("button", name="Go to the original: Portrait")
    expect(quote).to_contain_text("1girl, solo, blonde hair")
    expect(page.get_by_text("Sent with the button")).to_have_count(0)
    assert "Start from this version" in str(requests[-1]["messages"][-1]) and "blonde hair" in str(
        requests[-1]["messages"][-1]
    )
    page.wait_for_timeout(400)
    quote.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "quote.png")
    # Far away, where a long chat does not draw what is not in view.
    for n in range(24):
        parent = client.state(chat)["chat"]["active_leaf_id"]
        client.call("POST", f"/api/chats/{chat}/send", {"text": f"filler {n}", "parent_id": parent})
        client.wait(chat)
    last_quote = {"message": first, "title": "Portrait", "text": "1girl, solo", "source": "Portrait"}
    client.call("POST", f"/api/chats/{chat}/send", {"text": "the far one", "about": last_quote})
    finished(page, "the far one")
    expect(card).not_to_be_in_viewport()
    page.get_by_role("button", name="Go to the original: Portrait").last.click()
    expect(page.get_by_role("region", name="Portrait").first).to_be_in_viewport()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "quote-original.png")


def test_buttons_quote_their_block(page, client, forge_on):
    """What a button sends along is shown as a quote of its block, also in messages from before there were quotes."""
    visual(
        page,
        client,
        'root = Card([h, t, b])\nh = CardHeader("Weekend plans", "Two days outside")\nt = TextContent("A long walk by the sea.")\nb = Buttons([Button("Plan it", Action([@ToAssistant("Plan the weekend", "for two people")]))])',
    )
    chat = client.call("GET", "/api/chats")[0]["id"]
    page.get_by_role("button", name="Plan it").click()
    finished(page, "Plan the weekend")
    quote = page.get_by_role("button", name="Go to the original: Weekend plans")
    expect(quote).to_contain_text("A long walk by the sea")
    client.call(
        "POST",
        f"/api/chats/{chat}/send",
        {"text": "an older one", "context": "The block in question:\n<title>Old card</title>"},
    )
    finished(page, "an older one")
    old = page.get_by_role("button", name="Go to the original: From the reply above")
    expect(old).to_contain_text("Old card")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "quote-button.png")
    quote.click()
    expect(page.get_by_role("region", name="Visual reply").first).to_be_in_viewport()


def test_pictures_named_in_a_message(page, client, forge_on, forge):
    """#forge:… in the text: a list while writing, a chip in the box and in the chat, and a way back to the picture."""
    client.call("PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}"}})
    say(page, "hello")
    finished(page, "You said")
    message = last(page).get_attribute("data-message-id")
    client.call(
        "PATCH", f"/api/messages/{message}", {"texts": {"0": BLOCK.replace("night city", "night city, very slow")}}
    )
    card = page.get_by_role("region", name="Night walk", exact=True)
    card.get_by_role("button", name="Generate as a reference").click()
    box, composer = page.get_by_label("Message", exact=True), page.locator("form.composer")
    expect(box).to_have_value(re.compile(r"^#forge:[\w-]+-1 $"))
    tag = box.input_value().strip()
    expect(composer.locator(".composer-tags mark")).to_have_text(tag)
    expect(composer.locator(".attachments")).to_contain_text("Reference")
    page.keyboard.type("is too dark")
    page.screenshot(path=SHOTS / "tag-running.png")
    page.keyboard.press("Enter")
    expect(page.get_by_role("region", name="Queue")).to_contain_text("Sent as soon as the picture is finished")
    expect(page.get_by_role("region", name="Queue")).to_have_count(0, timeout=20000)
    finished(page, "is too dark")
    asked = page.locator("article.user").last
    expect(asked.locator(".tag-chip img")).to_be_visible()
    expect(asked.locator(".quoted")).to_have_count(0)  # Once is enough.
    tag += ".1"  # Finished, so the picture has its own number.
    # Anywhere in the text, picked from the list.
    box.fill("Compare  with the sea")
    for _ in range(len(" with the sea")):
        page.keyboard.press("ArrowLeft")
    page.keyboard.type("#nig")
    choices = page.get_by_role("listbox", name="What can be named")
    expect(choices.get_by_role("option")).to_have_count(1)
    page.screenshot(path=SHOTS / "tag-list.png")
    page.keyboard.press("Enter")
    expect(box).to_have_value(f"Compare {tag} with the sea")
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "tag-box.png")
    page.keyboard.press("Backspace")  # As a whole, and back again.
    expect(box).to_have_value("Compare  with the sea")
    page.keyboard.press("Control+z")
    expect(box).to_have_value(f"Compare {tag} with the sea")
    composer.get_by_role("button", name=re.compile("^Remove")).click()
    expect(box).to_have_value("Compare with the sea")
    # The list is not in the way of other text.
    box.fill("")
    page.keyboard.type("# Heading #123")
    expect(choices).to_have_count(0)
    box.fill("")
    # Resting on it shows the picture, its small one opens it large, and its words lead to the card.
    chip, tip = asked.locator(".tag-chip"), page.locator(".hover-tip")
    chip.locator(".go").hover()
    expect(tip.locator("img")).to_be_visible()
    page.wait_for_timeout(200)
    seen = tip.bounding_box()
    assert seen["width"] > 200 and seen["y"] >= 0 and seen["x"] >= 0
    page.screenshot(path=SHOTS / "tag-hover.png")
    chip.locator(".picture").click()
    expect(page.locator("dialog[open] img").first).to_be_visible()
    page.screenshot(path=SHOTS / "tag-large.png")
    page.keyboard.press("Escape")
    expect(page.locator("dialog[open]")).to_have_count(0)
    chip.locator(".go").click()
    expect(card).to_be_in_viewport()
    # The model can write one too.
    client.call(
        "PATCH",
        f"/api/messages/{last(page).get_attribute('data-message-id')}",
        {"texts": {"0": f"I would keep **{tag}**, not #forge:none-1."}},
    )
    expect(last(page).locator(".tag-chip")).to_have_text(tag)
    page.wait_for_timeout(300)
    last(page).scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "tag-chat.png")


def test_a_failed_picture_can_be_cleared(page, client, forge_on):
    say(page, "hello")
    finished(page, "You said")
    client.call("PATCH", f"/api/messages/{last(page).get_attribute('data-message-id')}", {"texts": {"0": BLOCK}})
    card = page.get_by_role("region", name="Night walk", exact=True)
    card.get_by_role("button", name="Generate", exact=True).click()  # No Forge runs at this address.
    expect(card.get_by_role("alert")).to_be_visible(timeout=10000)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-failed.png")
    card.get_by_role("button", name="Remove this note").click()
    expect(card.get_by_role("alert")).to_have_count(0)
    page.reload()
    expect(card).to_be_visible()
    expect(card.locator(".extras")).to_have_count(0)


def test_icons_say_what_they_do(page, client, forge_on):
    visual(page, client, FOX)
    card, tip = page.get_by_role("region", name="Portrait"), page.locator(".hover-tip")
    expect(tip).to_be_hidden()
    card.get_by_role("button", name="Edit the text").hover()
    expect(tip).to_have_text("Edit the text")
    expect(tip).to_be_visible()
    card.get_by_role("button", name="Copy the prompt").hover()
    expect(tip).to_have_text("Copy the prompt")
    page.screenshot(path=SHOTS / "tip.png")
    # A long one has several lines, all of them inside.
    card.get_by_role("button", name="Generate as a reference").hover()
    expect(tip).to_contain_text("only if it does not have it.")
    assert tip.evaluate("e => e.scrollWidth <= e.clientWidth && e.clientHeight > 40")
    page.screenshot(path=SHOTS / "tip-long.png")
    # Those of other things look the same, and what they are called stays.
    attach = card.get_by_role("button", name="Review and Attach")
    attach.hover()
    expect(tip).to_contain_text("puts the picture in your message box")
    assert attach.get_attribute("title") == ""
    page.mouse.move(700, 700)
    assert "message box" in attach.get_attribute("title")
    page.mouse.move(700, 700)
    expect(tip).to_be_hidden()
    page.get_by_role("button", name="Settings", exact=True).first.click()  # Also above a dialog.
    page.get_by_role("dialog").get_by_role("button", name="Full screen").hover()
    expect(tip).to_have_text("Full screen")
    expect(tip).to_be_visible()
    page.screenshot(path=SHOTS / "tip-dialog.png")


def test_pictures_can_be_deleted(page, client, forge_on, forge):
    client.call("PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}/"}})
    visual(page, client, FOX)
    card = page.get_by_role("region", name="Portrait", exact=True)
    card.get_by_label("Batch size for Portrait").fill("3")
    card.get_by_role("button", name="Generate", exact=True).click()
    pictures = card.locator(".tool-images .one-of:not(.sheet) img")
    expect(pictures).to_have_count(3, timeout=10000)
    expect(card.locator(".sheet img")).to_be_visible()
    box = page.get_by_label("Message", exact=True)
    pictures.nth(1).hover()
    card.get_by_role("button", name="Name picture 2 in your message").click()
    expect(box).to_have_value(re.compile(r"^#forge:portrait-1\.2\s*$"))
    expect(page.locator(".composer .made-preview img")).to_have_count(1)
    page.screenshot(path=SHOTS / "forge-one-of.png")
    box.fill("")
    card.get_by_role("button", name="Name all in your message").click()
    expect(page.locator(".composer .made-preview img")).to_have_count(3)
    box.fill("")
    pictures.nth(1).hover()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-delete.png")
    card.get_by_role("button", name="Delete picture 2").click()
    asked = page.get_by_role("dialog", name="Delete this picture?")
    expect(asked).to_contain_text("and from the Library")
    page.screenshot(path=SHOTS / "forge-delete-ask.png")
    asked.get_by_role("button", name="Delete", exact=True).click()
    expect(pictures).to_have_count(2)
    page.get_by_role("button", name="Library", exact=True).first.click()
    page.get_by_role("list", name="Library").get_by_role("button", name="Forge", exact=False).first.click()
    page.locator(".library-row").filter(has_text=re.compile(r"-[0-9a-f]{6}")).first.click()  # That of the chat.
    page.wait_for_timeout(500)
    page.screenshot(path=SHOTS / "forge-library.png")
    expect(page.locator(".library-row:has(img)")).to_have_count(2)
    card.get_by_role("button", name="Delete these 2 pictures").click()
    page.get_by_role("dialog", name="Delete these 2 pictures?").get_by_role("button", name="Delete", exact=True).click()
    expect(pictures).to_have_count(0)
    assert client.call("GET", "/api/library")["items"] == []


def test_a_preview_goes_on_in_the_large_view(page, client, forge_on, forge):
    client.call("PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}"}})
    visual(page, client, 'root = Card([p])\np = ImagePrompt("Tower", "a very slow tower by the sea")')
    card = page.get_by_role("region", name="Tower", exact=True)
    card.get_by_role("button", name="Generate", exact=True).click()
    card.get_by_role("img", name="How it looks so far").click()
    box = page.locator("dialog.spotlight")
    picture = box.locator(".stage-of-one img")
    expect(picture).to_have_attribute("alt", "How it looks so far")
    first, wide = picture.get_attribute("src"), "e => e.getBoundingClientRect().width"
    expect(box.get_by_role("progressbar")).to_be_visible()
    assert picture.evaluate(wide) > 900  # It is 64 wide itself.
    expect(picture).not_to_have_attribute("src", first)  # The next preview.
    page.screenshot(path=SHOTS / "forge-preview-large.png")
    box.get_by_role("button", name="Show at its real size (S)").click()
    assert picture.evaluate(wide) == 64
    page.keyboard.press("s")
    before = picture.evaluate(wide)
    assert before > 900
    # Then the finished one takes its place, as large.
    expect(picture).to_have_attribute("alt", "Made from Tower", timeout=9000)
    expect(box.locator("header small")).to_contain_text("320 × 200")
    expect(box.get_by_role("progressbar")).to_have_count(0)
    assert abs(picture.evaluate(wide) - before) < 40
    expect(box.get_by_role("button", name="Follow up")).to_be_visible()
    # Stopped, it says so and keeps what was there.
    for i in client.call("GET", "/api/library")[
        "items"
    ]:  # The Forge of the tests makes the same picture again, and one is kept only once.
        client.call("DELETE", f"/api/library/{i['id']}")
    page.keyboard.press("Escape")
    card.get_by_role("button", name="Generate", exact=True).click()
    card.get_by_role("img", name="How it looks so far").click()
    expect(picture).to_have_attribute("alt", "How it looks so far")
    message = last(page).get_attribute("data-message-id")
    extra = next(
        e["id"]
        for c in client.call("GET", "/api/chats")
        for m in client.state(c["id"])["messages"]
        for e in m.get("extras") or []
        if e["status"] == "running"
    )
    client.call("POST", f"/api/messages/{message}/extras/{extra}/stop")
    expect(box.get_by_role("progressbar")).to_have_count(0)
    expect(picture).to_have_attribute("alt", "Not finished: Tower")
    expect(box.locator("header small")).to_contain_text("Stopped.")
    page.keyboard.press("Escape")
    page.reload()
    expect(
        card.get_by_role("img", name="Not finished: Tower")
    ).to_be_visible()  # The last preview stays, marked as one.
    card.get_by_text("Stopped.").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-stopped.png")
    # It can be named, and the Library has it with how it was made.
    card.get_by_role("button", name="Name it in your message").last.click()
    expect(page.locator("#composer")).to_have_value(re.compile(r"^#forge:tower-1\.\d+ $"))
    item = next(i for i in client.call("GET", "/api/library")["items"] if "not finished" in i["path"])
    page.get_by_role("button", name="Library", exact=True).first.click()
    page.get_by_role("list", name="Library").get_by_text("Forge").click()
    page.get_by_role("list", name="Library").get_by_text(item["path"].split("/")[1]).click()
    page.get_by_role("list", name="Library").get_by_text(item["path"].split("/")[-1]).click()
    how = page.get_by_role("region", name="How it was made")
    expect(how).to_contain_text("This picture is not finished. You stopped it")
    expect(how).to_contain_text("Seed")
    how.scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "forge-partial-library.png")


def test_phrases_have_colours(page, client, forge_on):
    text = "a rain-soaked cyberpunk alley at night, neon signs reflecting on wet pavement, a lone figure with a transparent umbrella, shallow depth of field, cinematic lighting"
    visual(page, client, f'root = Card([p])\np = ImagePrompt("Neon alley", "{text}")')
    prompt = page.get_by_label("Prompt", exact=True)
    expect(prompt).to_have_text(text)
    expect(prompt.locator(".is-light").last).to_have_text("cinematic lighting")
    colours = prompt.evaluate(
        "p => [...new Set([...p.querySelectorAll('[class^=is-]')].map(e => getComputedStyle(e).color))].length"
    )
    assert colours >= 5
    page.screenshot(path=SHOTS / "forge-colours.png")


def test_how_a_prompt_is_coloured(page, client, forge_on):
    def card(text):
        return f'root = Card([p])\np = ImagePrompt("Car", "{text}", null, [], null, "car")'

    text = "a vintage 1960s white convertible sports car, palm trees against a golden sunset, (film grain:1.2), long warm shadows"
    visual(page, client, card(text.replace("golden", "red")))
    visual(page, client, card(text), "again")
    prompt = page.get_by_label("Prompt", exact=True).last
    expect(prompt).to_have_text(text)
    expect(prompt.locator("ins")).to_have_text("golden")
    expect(prompt.locator(".is-who")).to_have_text(["convertible", "car"])
    colour = "e => getComputedStyle(e).color"
    white = prompt.evaluate(colour)
    for name in ("Whole phrases", "Green", "None"):
        client.call("PATCH", "/api/plugins/forge", {"settings": {"colours": name}})
        page.reload()
        expect(prompt).to_have_text(text)
        expect(prompt.locator("ins")).to_have_text("golden")  # What is new shows with each of them.
        seen = prompt.locator("> :not(.gap)").evaluate_all("list => list.map((e) => getComputedStyle(e).color)")
        if name == "Whole phrases":
            expect(prompt.locator(".is-who")).to_have_text("vintage 1960s white convertible sports car")
            assert prompt.locator("ins .is-light").evaluate(colour) == prompt.locator(
                ".is-light", has_text="sunset"
            ).evaluate(colour)
        else:
            expect(prompt.locator("[class^=is-]")).to_have_count(0)
            assert len(set(seen)) == (2 if name == "Green" else 1) and (white in seen) == (name == "None"), seen
        page.wait_for_timeout(200)
        page.screenshot(path=SHOTS / f"forge-colours-{name.split()[-1].lower()}.png")


def test_swap_width_and_height(page, client, forge_on):
    """The size of the preset, of the list and one that was typed, on their side."""
    presets = [
        {"id": "x", "name": "Tall", "kind": "SDXL", "width": 1024, "height": 1344},
        {"id": "q", "name": "Square", "kind": "SDXL", "width": 1024, "height": 1024},
    ]
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": presets}})
    visual(page, client, 'root = Card([p])\np = ImagePrompt("Tower", "a tower by the sea")')
    size, state = page.get_by_label("Size for Tower", exact=True), page.locator(".forge-state")
    swap = page.get_by_role("button", name="Flip Tower")
    expect(state).to_contain_text("1024 × 1344")
    swap.click()
    expect(swap).to_have_attribute("aria-pressed", "true")
    expect(size.locator("option:checked")).to_have_text("As the preset, 1344 × 1024")
    expect(state).to_contain_text("1344 × 1024")
    with page.expect_request(lambda r: r.method == "POST" and "generate" in (r.post_data or "")) as asked:
        page.get_by_role("button", name="Generate", exact=True).click()
    data = asked.value.post_data_json["data"]
    assert (data["width"], data["height"], data["preset"]) == (1344, 1024, "x")
    expect(page.locator(".collage, .extra img").first).to_be_visible()
    page.wait_for_timeout(700)
    page.reload()
    expect(state).to_contain_text("1344 × 1024")  # Kept with the card.
    for scheme in ("light", "dark"):
        for name, width in (("wide", 1300), ("phone", 390)):
            page.emulate_media(color_scheme=scheme)
            page.set_viewport_size({"width": width, "height": 850})
            page.wait_for_timeout(250)
            swap.scroll_into_view_if_needed()
            page.screenshot(path=SHOTS / f"forge-swap-{name}-{scheme}.png")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    swap.click()
    expect(state).to_contain_text("1024 × 1344")
    swap.click()
    size.select_option("Portrait — 2:3")  # Another size starts as it is written.
    expect(state).to_contain_text("832 × 1216")
    swap.click()
    expect(size.locator("option:checked")).to_have_text("Portrait — 2:3, 1216 × 832")
    expect(state).to_contain_text("1216 × 832")
    size.select_option("own")
    page.get_by_label("Width and height for Tower").fill("960x1680")
    swap.click()
    expect(page.get_by_label("Width and height for Tower")).to_have_value("1680x960")
    expect(state).to_contain_text("1680 × 960")
    size.select_option("")
    page.get_by_label("Preset for Tower").select_option("q")
    expect(swap).to_be_disabled()


def test_pick_a_size_and_hires(page, client, forge_on):
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {
            "settings": {
                "presets": [
                    {"id": "x", "name": "Mine", "kind": "SDXL", "width": 896, "height": 896, "upscaler": "Mine 4x"},
                    {"id": "a", "name": "Other", "kind": "Anima", "width": 1024, "height": 1024},
                ]
            }
        },
    )
    visual(page, client, 'root = Card([p])\np = ImagePrompt("Tower", "a tower by the sea")')
    size, quality, hires, state = (
        page.get_by_label("Size for Tower", exact=True),
        page.get_by_label("Quality for Tower"),
        page.get_by_label("Hires for Tower", exact=True),
        page.locator(".forge-state"),
    )
    expect(size.locator("option:checked")).to_have_text("As the preset, 896 × 896")
    expect(state).to_contain_text("896 × 896")
    size.select_option("Portrait — 2:3")
    expect(state).to_contain_text("832 × 1216")
    expect(quality.locator("option:checked")).to_have_text("Recommended, 832 × 1216")
    expect(quality.locator("option").first).to_have_text("Draft, 0.77×, 640 × 896")
    page.get_by_label("Preset for Tower").select_option("a")  # The same shape, by the list for its type of model.
    expect(state).to_contain_text("1040 × 1520")
    quality.select_option("Draft")
    expect(state).to_contain_text("624 × 928")
    quality.select_option("Recommended")
    hires.select_option("h2")
    expect(state).to_contain_text("1040 × 1520 → 1536 × 2304")
    page.screenshot(path=SHOTS / "forge-sizes.png")
    with page.expect_request(lambda r: r.method == "POST" and "generate" in (r.post_data or "")) as asked:
        page.get_by_role("button", name="Generate", exact=True).click()
    data = asked.value.post_data_json["data"]
    assert (data["width"], data["height"], data["hires"]) == (1040, 1520, "h2")
    expect(page.locator(".collage, .extra img").first).to_be_visible()
    with page.expect_response("**/api/plugins/forge/choices"):
        hires.select_option("own")
    expect(page.get_by_label("Upscaler for Tower").locator("option")).to_have_text(
        ["As the preset, Latent", "Mine 4x"]
    )  # Forge is off: the names in the settings.
    hires.select_option("off")
    page.route(
        "**/api/plugins/forge/choices",
        lambda r: r.fulfill(json={"lists": {"upscalers": ["Latent", "ESRGAN"]}, "note": ""}),
    )
    hires.select_option("own")
    page.get_by_label("Upscale by for Tower").fill("1,25")
    page.get_by_label("Denoising for Tower").fill("0.35")
    page.get_by_label("Upscaler for Tower").select_option("ESRGAN")
    expect(state).to_contain_text("1040 × 1520 → 1280 × 1920")
    page.wait_for_timeout(700)
    page.reload()
    expect(page.get_by_label("Denoising for Tower")).to_have_value("0.35")
    page.screenshot(path=SHOTS / "forge-hires-own.png")
    with page.expect_request(lambda r: r.method == "POST" and "generate" in (r.post_data or "")) as asked:
        page.get_by_role("button", name="Generate", exact=True).click()
    assert asked.value.post_data_json["data"]["hires"] == {"hires_scale": 1.25, "denoising": 0.35, "upscaler": "ESRGAN"}
    size.select_option("own")
    page.get_by_label("Width and height for Tower").fill("960x1680")
    expect(state).to_contain_text("960 × 1680")
    size.select_option("")
    hires.select_option("")
    expect(state).to_contain_text("1024 × 1024")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(300)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=SHOTS / "forge-sizes-phone.png")
    page.set_viewport_size({"width": 1600, "height": 900})
    page.get_by_role("button", name="Settings", exact=True).first.click()
    page.get_by_role("dialog").get_by_role("button", name="Forge image generator").first.click()
    lists = page.get_by_role("dialog").get_by_role("region", name="Anima", exact=True)
    lists.get_by_role("button", name="Anima", exact=False).first.click()
    expect(lists.get_by_text("Super Ultrawide — 32:9")).to_be_visible()
    lists.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-sizes-settings.png")


NAMES = {
    "checkpoints": [
        "Anima\\Nova\\NovaAsian_INT8_long_name_that_goes_on_and_on_3520500.safetensors [81c0a2aebb]",
        "Anima\\anima_fp16.safetensors [2978255d02]",
        "XL\\wai_fp16.safetensors",
        "loose.safetensors",
    ],
    "samplers": ["Euler", "Euler a", "ER SDE", "LCM"],
    "schedulers": ["Automatic", "Beta"],
    "modules": ["qwen_vae.safetensors", "xl_vae.safetensors"],
}


def test_pick_a_checkpoint_from_the_list(page, client, forge_on):
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {
            "settings": {
                "presets": [
                    {"id": "a", "name": "One", "kind": "Anima"},
                    {"id": "b", "name": "Two", "checkpoint": "wai_fp16", "modules": ["gone"]},
                ]
            }
        },
    )
    answers = [{"lists": {}, "note": "Forge is not answering."}, {"lists": NAMES, "note": ""}]
    page.route(
        "**/api/plugins/forge/choices", lambda r: r.fulfill(json=answers.pop(0) if len(answers) > 1 else answers[0])
    )
    page.set_viewport_size({"width": 1300, "height": 1000})
    fresh(page)
    settings(page, "Forge image generator")
    box = page.get_by_role("dialog")
    one = box.get_by_role("region", name="One", exact=True)
    one.get_by_role("button", name="One", exact=False).first.click()
    button = one.get_by_role("button", name=re.compile("^Checkpoint:"))
    expect(button).to_have_accessible_name("Checkpoint: The one picked in Forge")
    button.click()
    options = one.get_by_role("listbox", name="Checkpoint").get_by_role("option")
    expect(one.get_by_text("Forge is not answering.")).to_be_visible()
    expect(options).to_have_count(2)  # None, and the one of the other preset.
    one.get_by_role("button", name="Look again").click()
    expect(options).to_have_count(5)
    expect(one.locator(".model-list:popover-open h4")).to_have_text(["In use in your settings", "Others", "Anima"])
    page.screenshot(path=SHOTS / "forge-checkpoints.png")
    search = one.get_by_role("combobox", name="Search Checkpoint")
    search.fill("int8 nova")
    expect(options.first).to_contain_text("NovaAsian_INT8_long_name_that_goes_on_and_on_3520500")
    page.keyboard.press("Enter")
    expect(button).to_be_focused()
    expect(button).to_contain_text("NovaAsian_INT8")
    button.click()
    page.keyboard.press("Escape")  # Closes the list, and not the settings.
    expect(options).to_have_count(0)
    expect(box).to_be_visible()
    one.get_by_role("button", name=re.compile("^Sampler:")).click()
    sampler = one.get_by_role("listbox", name="Sampler").get_by_role("option")
    expect(sampler.first).to_contain_text("ER SDE")  # What is usual for Anima.
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "forge-samplers.png")
    search, listed = (
        one.get_by_role("combobox", name="Search Sampler").bounding_box(),
        one.locator(".model-list:popover-open").bounding_box(),
    )
    assert search["x"] + search["width"] < listed["x"] + listed["width"]
    assert (
        one.get_by_role("button", name=re.compile("^Sampler:")).bounding_box()["height"]
        == one.get_by_label("Seed", exact=True).bounding_box()["height"]
    )
    sampler.filter(has_text="LCM").click()
    page.wait_for_timeout(400)
    got = client.call("GET", "/api/plugins")["plugins"][0]["values"]["presets"][0]
    assert (got["checkpoint"], got["sampler"]) == (NAMES["checkpoints"][0], "LCM")
    page.set_viewport_size({"width": 390, "height": 844})
    button.scroll_into_view_if_needed()
    button.click()
    listed = one.locator(".model-list:popover-open").bounding_box()
    assert (
        listed["x"] >= 0
        and listed["x"] + listed["width"] <= 390
        and listed["y"] >= 0
        and listed["y"] + listed["height"] <= 844
    )
    page.screenshot(path=SHOTS / "forge-checkpoints-phone.png")


EDITS = [
    {
        "id": "a",
        "name": "Anime",
        "kind": "Anima",
        "checkpoint": "anima-x.safetensors",
        "edit": True,
        "edit_suffix": "<lora:AnimeEditV2:1>",
    },
    {
        "id": "k",
        "name": "Klein",
        "kind": "Flux.2 Klein",
        "checkpoint": "klein.safetensors",
        "about": "Real photos",
        "edit": True,
    },
    {"id": "p", "name": "SDXL", "kind": "SDXL"},
]
EDIT = "```forgeedit\n<title>Blue car</title>\n<picture>#img:1</picture>\n<edit>\nChange the car's red paint to deep metallic blue.\nKeep everything else unchanged.\n</edit>\n```"


def test_pictures_are_changed(page, client, forge_on, forge):
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": EDITS, "default_edit": "k"}},
    )
    page.set_viewport_size({"width": 1400, "height": 1000})
    chat = client.new_chat()
    photo = client.call(
        "POST",
        "/api/attachments",
        {"name": "car.png", "data": base64.b64encode(png((190, 40, 40), (600, 400))).decode()},
    )
    message = client.send(chat, "Make it blue", attachments=[photo])
    client.call("PATCH", f"/api/messages/{message}", {"texts": {"0": EDIT}})
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    card = page.get_by_role("region", name="Blue car", exact=True)
    expect(card.get_by_alt_text("To change: car.png")).to_be_visible()
    choose = card.get_by_role("combobox", name="Preset for Blue car")
    expect(choose).to_have_value("k")
    expect(choose.locator("option")).to_have_text(["Anime", "Klein"])  # Only those that can.
    expect(card.locator(".forge-state")).to_contain_text("1248 × 832")
    sizes = card.get_by_label("Quality for Blue car")
    expect(sizes.locator("option").nth(0)).to_have_text("Auto (Match Aspect Ratio), 1248 × 832")
    sizes.select_option(label="Auto (Match Source), 608 × 400")
    expect(card.locator(".forge-state")).to_contain_text("608 × 400")
    page.screenshot(path=SHOTS / "forge-edit-sizes.png")
    sizes.select_option("")
    choose.select_option("a")
    expect(card).to_contain_text("<lora:AnimeEditV2:1>")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-edit.png")
    card.get_by_role("button", name="Edit", exact=True).click()
    expect(card.locator(".collage img[alt^=Made]")).to_have_count(1, timeout=8000)
    assert forge.app.state.requests[-1]["prompt"].endswith("unchanged.\n<lora:AnimeEditV2:1>")
    # Large, next to the picture before it.
    card.locator(".collage img[alt^=Made]").click()
    large = page.locator("dialog.spotlight")
    hold = large.get_by_role("button", name="Hold to compare")
    hold.hover()
    page.mouse.down()
    expect(large.locator("img.was")).to_be_visible()
    page.screenshot(path=SHOTS / "forge-compare.png")
    page.mouse.up()
    expect(large.locator("img.was")).to_be_hidden()
    page.keyboard.press("b")
    expect(large.locator(".side-name").first).to_contain_text("car.png")
    expect(large.locator(".half")).to_have_count(2)
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-compare-beside.png")
    page.keyboard.press("b")
    # From there on to the next change.
    large.get_by_role("button", name="Edit this picture").click()
    box = page.get_by_role("dialog", name="Edit this picture")
    box.get_by_label("Instruction for Edit").fill("Make the wheels silver.")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-edit-box.png")
    box.get_by_role("button", name="Edit", exact=True).click()
    expect(box.locator(".collage img[alt^=Made]")).to_have_count(1, timeout=8000)
    page.keyboard.press("Escape")
    expect(page.locator(".edited-from")).to_have_count(1)
    expect(page.locator(".edited-from img")).to_have_count(1)
    extras = client.message(chat, message)["extras"]
    assert extras[1]["from"][0]["tag"] == f"{extras[0]['tag']}.1"
    # Also from the picture in the user's own message.
    page.get_by_alt_text("car.png").first.hover()
    page.get_by_role("button", name="Edit car.png").click()
    expect(box.get_by_alt_text("To change: car.png")).to_be_visible()
    page.keyboard.press("Escape")
    # Without a preset that can, the card says what to do.
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": EDITS[2:]}})
    page.reload()
    expect(card).to_contain_text("No preset can edit yet")


def test_the_presets_that_are_picked_already(page, client, forge_on):
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": EDITS}})
    page.reload()
    box = settings(page, "Forge image generator")
    box.get_by_label("Preset for new images").select_option("k")
    pick = box.get_by_label("Preset for edits")
    expect(pick.locator("option")).to_have_count(3)  # None, and the two that can.
    pick.select_option("a")
    expect(box.locator(".entries").first.locator("em")).to_have_text(["For edits", "Default"])
    box.get_by_role("button", name="Klein", exact=False).first.click()
    expect(box.get_by_label("Description")).to_have_value("Real photos")
    box.get_by_label("Add after the instruction").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-edit-preset.png")


def test_settings_go_to_another_calharness(page, client, forge_on, tmp_path):
    forge = lambda: next(p for p in client.call("GET", "/api/plugins")["plugins"] if p["id"] == "forge")["values"]  # noqa: E731
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": PRESETS, "default_preset": "b", "width": 640}})
    page.set_viewport_size({"width": 1500, "height": 1000})
    page.reload()
    box = settings(page, "Forge image generator")
    # The guides of a preset.
    box.get_by_role("button", name=re.compile(f"^{re.escape(PRESETS[0]['name'])}")).first.click()
    entry = box.get_by_role("region", name=PRESETS[0]["name"])
    entry.get_by_text("Knowledge base").click()
    short = entry.get_by_label("In short")
    short.fill("x" * 300)
    expect(short).to_have_value("x" * 256)
    expect(entry).to_contain_text("256 of 256 letters")
    short.fill("Danbooru tags, artist first.")
    entry.get_by_label("In full").fill("# Light\n\nrim light works well.")
    page.keyboard.press("Tab")
    entry.get_by_text("Knowledge base").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-guide.png")
    assert forge()["presets"][0]["guide"].startswith("Danbooru") and "rim light" in forge()["presets"][0]["manual"]
    # Out, and back in beside what is there.
    with page.expect_download() as got:
        box.get_by_role("button", name="Export these settings").click()
    file = tmp_path / got.value.suggested_filename
    got.value.save_as(file)
    before = forge()
    assert file.name == "forge-settings.json" and json.loads(file.read_text("utf-8"))["settings"] == before
    own = {"id": "z", "name": PRESETS[1]["name"], "steps": 3}
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"presets": [own], "default_preset": "z", "width": 512, "url": "http://127.0.0.1:9"}},
    )
    page.reload()
    box = settings(page, "Forge image generator")

    def bring():
        box.get_by_label(re.compile("^Settings for Forge")).set_input_files(file)
        return page.get_by_role("dialog", name=re.compile("^Import settings for"))

    ask = bring()
    ask.get_by_label(re.compile("^Connection")).uncheck()
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "forge-import.png")
    ask.get_by_role("button", name="Import", exact=True).click()
    expect(box.get_by_text("Imported.")).to_be_visible()
    now = forge()
    assert (
        [p["name"] for p in now["presets"]] == [own["name"], PRESETS[0]["name"], f"{own['name']} 2"]
        and now["default_preset"] == "z"
        and now["width"] == 640
        and now["url"] == "http://127.0.0.1:9"
    )
    ask = bring()
    ask.get_by_role("radio", name="Replace mine").check()
    ask.get_by_role("button", name="Import", exact=True).click()
    expect(ask).to_have_count(0)
    assert forge() == before


def test_pictures_of_an_edit_are_chosen_in_the_card(page, client, forge_on, forge):
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": EDITS, "default_edit": "k"}},
    )
    chat = client.new_chat()
    pictures = [
        client.call(
            "POST", "/api/attachments", {"name": f"{name}.png", "data": base64.b64encode(png(colour, size)).decode()}
        )
        for name, colour, size in (
            ("car", (190, 40, 40), (600, 400)),
            ("hat", (40, 160, 60), (400, 600)),
            ("sea", (40, 60, 190), (400, 400)),
        )
    ]
    message = client.send(chat, "Make it blue", attachments=pictures)
    client.call("PATCH", f"/api/messages/{message}", {"texts": {"0": EDIT}})
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    card = page.get_by_role("region", name="Blue car", exact=True)
    card.get_by_role("button", name="Add a picture").click()
    there = card.get_by_role("group", name="Pictures of this chat")
    expect(there.get_by_role("button")).to_have_count(3)  # Not the one that is in it, and the one to upload.
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-edit-choose.png")
    there.get_by_role("button", name="Add #img:2").click()
    expect(there).to_have_count(0)
    expect(card.locator(".forge-state")).to_contain_text("1248 × 832")
    card.locator("figure").nth(1).hover()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-edit-two.png")
    card.get_by_role("button", name="Make #img:2 the one to change").click()
    expect(card.locator(".forge-state")).to_contain_text("832 × 1248")  # The shape of the first.
    card.get_by_role("button", name="Edit", exact=True).click()
    expect(card.locator(".collage img[alt^=Made]")).to_have_count(1, timeout=8000)
    extra = client.message(chat, message)["extras"][0]
    assert [p["tag"] for p in extra["from"]] == ["img:2", "img:1"]
    # Kept with the message, and it goes back to what was written.
    page.reload()
    expect(card.locator("figure:has(.forge-order)")).to_have_count(2)
    card.get_by_role("button", name="Undo my changes").click()
    expect(card.get_by_alt_text("To change: car.png")).to_be_visible()
    card.get_by_role("button", name="Take out #img:1").click()
    expect(card.get_by_role("button", name="Choose a picture")).to_be_visible()
    expect(card.get_by_role("button", name="Edit", exact=True)).to_be_disabled()


def test_pictures_are_edited_from_everywhere(page, client, forge_on, forge):
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": EDITS, "default_edit": "k"}},
    )
    chat = client.new_chat()
    message = client.send(
        chat,
        "Make it blue",
        attachments=[
            client.call(
                "POST",
                "/api/attachments",
                {"name": "car.png", "data": base64.b64encode(png((190, 40, 40), (600, 400))).decode()},
            )
        ],
    )
    client.call("PATCH", f"/api/messages/{message}", {"texts": {"0": EDIT}})
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    card = page.get_by_role("region", name="Blue car", exact=True)
    card.get_by_role("button", name="Edit", exact=True).click()
    expect(card.locator(".collage img[alt^=Made]")).to_have_count(1, timeout=8000)
    tag = client.message(chat, message)["extras"][0]["tag"]
    box, composer = page.get_by_role("dialog", name="Edit this picture"), page.locator("#composer")
    # The large view can put it in the message as well.
    card.locator(".collage img[alt^=Made]").click()
    page.locator("dialog.spotlight").get_by_role("button", name="Name it in your message").click()
    expect(composer).to_have_value(re.compile(re.escape(f"#{tag}")))
    composer.fill("")
    # From another chat, "Generated" of the workspace opens the one it belongs to.
    other = client.new_chat()
    client.send(other, "hello")
    page.goto(f"{client.base}/#/chat/{other}")
    page.get_by_role("button", name="Generated").first.click()
    side = page.get_by_role("complementary", name="Generated")
    side.get_by_role("radio", name="Workspace").click()
    side.locator(".made-tools").first.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "made-edit.png")
    side.get_by_role("button", name=re.compile("^Edit ")).first.click()
    expect(box.get_by_alt_text(re.compile("^To change"))).to_be_visible()
    assert chat in page.url
    page.keyboard.press("Escape")
    # So does the Library, and a picture without a chat goes along with a message.
    client.call(
        "POST", "/api/library", {"name": "loose.png", "data": base64.b64encode(png((1, 200, 1), (300, 300))).decode()}
    )
    page.goto(f"{client.base}/#/chat/{other}")
    page.get_by_role("button", name="Library", exact=True).click()
    library = page.get_by_role("complementary", name="Library")
    library.locator(".library-row", has_text="loose.png").click()
    library.get_by_role("button", name="Edit this picture").click()
    expect(composer).to_have_value("Edit this picture: ")
    expect(page.locator(".composer img")).to_have_count(1)


def test_the_model_picks_a_preset(page, client, forge_on):
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [*PRESETS, EDITS[1]], "default_preset": "b"}})
    fresh(page)
    say(page, "hello")
    finished(page, "You said")
    message = last(page).get_attribute("data-message-id")
    write = lambda text: client.call("PATCH", f"/api/messages/{message}", {"texts": {"0": text}})  # noqa: E731
    write(BLOCK.replace("<positive>", "<preset>anima: realistic</preset>\n<positive>"))
    card = page.get_by_role("region", name="Night walk", exact=True)
    preset = card.get_by_role("combobox", name="Preset for Night walk")
    expect(preset).to_have_value("a")
    expect(card).not_to_contain_text("There is no preset")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-named-preset.png")
    preset.select_option("k")  # What the user picks counts more.
    expect(preset).to_have_value("k")
    expect(card.locator(".forge-state")).to_contain_text("klein")
    write(BLOCK.replace("Night walk", "Day walk").replace("<positive>", "<preset>Oil</preset>\n<positive>"))
    card = page.get_by_role("region", name="Day walk", exact=True)
    expect(card).to_contain_text("There is no preset “Oil”, so this takes “Illustrious: Calicome”.")
    page.screenshot(path=SHOTS / "forge-unknown-preset.png")
    # At the end, and with a closing tag that does not belong there.
    write(
        BLOCK.replace("Night walk", "Bedroom").replace(
            "Snow</ideas>\n", "Snow</ideas>\n<preset>Klein</preset>\n</forgeui>"
        )
    )
    expect(page.get_by_role("combobox", name="Preset for Bedroom")).to_have_value("k")
    write(EDIT.replace("<edit>", "<preset>Klein</preset>\n<edit>"))
    expect(page.get_by_role("combobox", name="Preset for Blue car")).to_have_value("k")


def test_klein_has_sizes_of_its_own(page, client, forge_on):
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": EDITS, "default_preset": "k"}})
    visual(page, client, FOX)
    card = page.get_by_role("region", name="Portrait", exact=True)
    size = card.get_by_label("Size for Portrait", exact=True)
    size.select_option("Landscape — 4:3")
    expect(card.locator(".forge-state")).to_contain_text("1184 × 880")
    size.select_option("Portrait — 3:4")
    expect(card.locator(".forge-state")).to_contain_text("880 × 1184")
    page.screenshot(path=SHOTS / "forge-klein-sizes.png")


def test_a_picture_is_uploaded_to_an_edit(page, client, forge_on, forge):
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": EDITS, "default_edit": "k"}},
    )
    chat = client.new_chat()
    photo = client.call(
        "POST",
        "/api/attachments",
        {"name": "car.png", "data": base64.b64encode(png((190, 40, 40), (600, 400))).decode()},
    )
    message = client.send(chat, "Make it blue", attachments=[photo])
    client.call("PATCH", f"/api/messages/{message}", {"texts": {"0": EDIT}})
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    card = page.get_by_role("region", name="Blue car", exact=True)
    card.get_by_role("button", name="Add a picture").click()
    choose = card.get_by_role("group", name="Pictures of this chat")
    expect(choose.get_by_text("Upload")).to_be_visible()
    page.screenshot(path=SHOTS / "forge-upload.png")
    choose.get_by_label("Upload a picture").set_input_files(
        [{"name": "wheels.png", "mimeType": "image/png", "buffer": png((60, 60, 200), (300, 300))}]
    )
    expect(card.get_by_alt_text(re.compile("wheels.png"))).to_be_visible()
    expect(choose).to_have_count(0)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-uploaded.png")
    card.get_by_role("button", name="Edit", exact=True).click()
    expect(card.locator(".collage img[alt^=Made]")).to_have_count(1, timeout=8000)
    assert [p["tag"] for p in client.message(chat, message)["extras"][0]["from"]] == ["img:1", "img:2"]


def test_several_questions_do_not_share_their_choices(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": EDITS}}
    )
    chat = client.new_chat()
    photo = client.call(
        "POST",
        "/api/attachments",
        {"name": "car.png", "data": base64.b64encode(png((190, 40, 40), (600, 400))).decode()},
    )
    calls = [f'plugin_forge__generate_image {{"title": "{t}", "positive": "a {t}"}}' for t in ("fox", "owl")] + [
        'plugin_forge__edit_image {"title": "hat", "instruction": "add a hat", "pictures": ["img:1"]}'
    ]
    client.send(chat, "call " + " ;; ".join(calls), attachments=[photo], wait=False)
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    asks = page.get_by_role("region", name=re.compile("^Allow "))
    expect(asks).to_have_count(3)

    def chosen():
        return [
            [
                r.evaluate("e => e.closest('label').innerText.split('\\n')[0]")
                for r in ask.locator("input[type=radio]:checked").all()
            ]
            for ask in asks.all()
        ]

    before = chosen()
    assert all(len(c) == 3 for c in before), before  # How, which preset, and whether to ask again: each has one.
    asks.nth(0).get_by_label(re.compile("^Show me")).check()
    asks.nth(1).locator("fieldset", has_text="Preset").get_by_role("radio").last.check()
    after = chosen()
    assert after[0][1:] == before[0][1:] and after[0][0] != before[0][0]
    assert after[1][0] == before[1][0] and after[1][2] == before[1][2]
    assert after[2] == before[2]
    asks.nth(2).get_by_label(re.compile("^Show me")).check()
    assert chosen()[:2] == after[:2]
    page.screenshot(path=SHOTS / "forge-three-questions.png")
    # What is shown is what counts.
    asks.nth(0).get_by_role("button", name="Proceed").click()
    expect(asks).to_have_count(2)
    assert [c[0] for c in chosen()] == [after[1][0], "Show me the edit first"]


def test_pictures_that_were_cut_off_are_offered(page, client, forge):
    client.call("PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"url": f"http://127.0.0.1:{forge.port}"}})
    chat = client.new_chat("fake-good")
    message = client.send(chat, "Here")
    client.wait(chat)
    jobs = client.served.app.state.api.plugins.jobs

    def cut_off(*names):
        for name in names:
            start(client, message, name)
        for job in list(jobs):
            job.get_loop().call_soon_threadsafe(job.cancel)  # As when CalHarness closes.
        until(lambda: not jobs)
        page.reload()

    cut_off("slow a", "slow b")
    offer = page.locator(".unfinished")
    expect(offer).to_contain_text("2 pictures were not finished when CalHarness closed, in ")
    page.screenshot(path=SHOTS / "unfinished.png")
    page.set_viewport_size({"width": 430, "height": 850})
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "unfinished-430.png")
    page.set_viewport_size({"width": 1600, "height": 900})
    offer.get_by_role("button", name="Make them now").click()
    expect(offer).to_have_count(0)
    until(lambda: {e["status"] for e in client.message(chat, message)["extras"]} == {"done"}, 20)
    cut_off("slow c")
    offer.get_by_role("button", name="Leave it").click()
    expect(offer).to_have_count(0)
    # Without asking.
    client.call("PATCH", "/api/settings", {"finish_jobs": True})
    cut_off("slow d")
    until(lambda: client.message(chat, message)["extras"][-1]["status"] == "done", 20)
    assert client.message(chat, message)["extras"][-2]["status"] == "error"


SLOW = "Look:\n```forgeui\n<title>Slow</title>\n<positive>\na fox\n</positive>\n```"


def other_script(page, old: str, new: str) -> None:
    from pathlib import Path

    script = Path("plugins/forge/ui.js").read_text(encoding="utf-8")
    assert old in script
    page.route(
        "**/api/plugins/forge/ui/ui.js*",
        lambda r: r.fulfill(body=script.replace(old, new), content_type="text/javascript"),
    )


def test_a_card_that_is_slow_to_draw_is_still_shown(page, client, forge_on):
    """It was looked at once, after 0.3 seconds, and then called empty for good."""
    other_script(
        page,
        "return [ImagePrompt,",
        "return [{ ...ImagePrompt, component: function Late(all) { const [late, setLate] = useState(false); useEffect(() => { const t = setTimeout(() => setLate(true), 4000); "
        "return () => clearTimeout(t); }, []); return late ? h(ImagePrompt.component, all) : null; } },",
    )
    fresh(page)
    say(page, SLOW)
    notice = page.locator(".block-notice")
    expect(notice).to_contain_text("nothing came out of Card, ImagePrompt")
    page.screenshot(path=SHOTS / "block-empty.png")
    expect(page.get_by_role("region", name="Slow", exact=True)).to_be_visible(timeout=8000)
    expect(notice).to_have_count(0)


def test_an_old_page_says_that_it_is_old(page, client, forge_on):
    one = "component: function One({ props }) {"
    other_script(page, one, one + " if (!window.fixed) return null;")
    fresh(page)
    say(page, SLOW)
    notice = page.locator(".block-notice")
    expect(notice.get_by_role("button", name="Try again")).to_be_visible()
    page.evaluate("window.fixed = true")
    notice.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("region", name="Slow", exact=True)).to_be_visible()
    # The server gives out another page now.
    page.route(
        client.base + "/",
        lambda r: (
            r.fulfill(body='<script type="module" src="/assets/index-other.js"></script>', content_type="text/html")
            if r.request.resource_type == "fetch"
            else r.continue_()
        ),
    )
    page.evaluate("window.fixed = false")
    say(page, "again\n" + SLOW)
    expect(notice.last).to_contain_text("was updated while this page was open")
    expect(notice.last.get_by_role("button", name="Refresh the page")).to_be_visible()
    page.screenshot(path=SHOTS / "block-old-page.png")


def test_presets_are_turned_off_in_a_chat(page, client, forge_on):
    presets = [
        {"id": "a", "name": "Drawn", "kind": "Anima", "width": 1024, "height": 1024, "about": "Anime and drawings."},
        {"id": "s", "name": "Real", "kind": "SDXL", "width": 832, "height": 1216, "about": "Photos of people."},
        {"id": "k", "name": "Klein", "kind": "Flux.2 Klein", "width": 1024, "height": 1024},
    ]
    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": presets, "default_preset": "a"}})
    fresh(page)
    visual(page, client, 'root = Card([p])\np = ImagePrompt("Fox", "a red fox", "", [], "", "", "Drawn")')
    pick = page.get_by_role("combobox", name="Preset for Fox")
    expect(pick).to_have_value("a")

    page.get_by_role("button", name="Chat settings").click()
    offered = page.get_by_role("group", name="Presets the model may suggest")
    offered.scroll_into_view_if_needed()
    expect(offered).to_contain_text("3 of 3 on")
    drawn = offered.get_by_role("switch", name="Drawn")
    drawn.click()
    offered.get_by_role("switch", name="Klein").click()
    expect(offered).to_contain_text("1 of 3 on")
    expect(pick).to_have_value("s")  # The first of those that are left.
    expect(page.get_by_text("“Drawn”, which is turned off in this chat")).to_be_visible()
    expect(page.get_by_text("There is no preset")).to_have_count(0)
    for name, width, height, scheme in (
        ("wide", 1500, 950, "light"),
        ("wide-dark", 1500, 950, "dark"),
        ("phone", 390, 844, "light"),
        ("phone-dark", 390, 844, "dark"),
    ):
        page.set_viewport_size({"width": width, "height": height})
        page.emulate_media(color_scheme=scheme)
        page.wait_for_timeout(300)
        if not offered.is_visible():
            view(page, "Chat settings")
        offered.scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        page.screenshot(path=SHOTS / f"presets-off-{name}.png")
    page.set_viewport_size({"width": 1500, "height": 950})
    pick.select_option("a")  # By hand each of them can still be picked.
    expect(pick).to_have_value("a")
    expect(page.get_by_text("which is turned off in this chat")).to_have_count(0)

    chat = page.url.rsplit("/", 1)[1]
    off = lambda: client.state(chat)["chat"]["overrides"].get("plugins", {}).get("forge", {})  # noqa: E731
    assert off() == {"settings": {"presets_off": ["a", "k"]}}
    offered.get_by_role("button", name="None").click()
    expect(offered).to_contain_text("0 of 3 on")
    offered.get_by_role("button", name="All").click()
    expect(offered).to_contain_text("3 of 3 on")
    expect(page.locator(".own.changed .offered")).to_have_count(0)
    assert off() == {}
