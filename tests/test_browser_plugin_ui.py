"""Components that plugins add to visual replies. Forge itself is never asked for anything here."""

from __future__ import annotations

import json

import pytest

from .conftest import path_of
from .test_browser import SHOTS, browser, choose_model, expect, finished, last, page, say  # noqa: F401

pytestmark = pytest.mark.browser

MANIFEST = {
    "name": "Counter", "prompt": "Write drafts in a code block.",
    "ui": {"script": "ui.js", "style": "ui.css", "components": ["Draft"], "prompt": "Draft(name: string, text: string)",
           "actions": [{"id": "count", "label": "Count"}]},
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
    client.call("PATCH", f"/api/messages/{last(page).get_attribute('data-message-id')}", {"texts": {"0": f"```openui-lang\n{code}\n```"}})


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
    assert "Draft(name" in str(requests[-1]["messages"]) and "code block." not in requests[-1]["messages"][0]["content"][-60:]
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
SUNSETS = '''root = Card([set])
set = PromptSet([a, b, c, d])
a = ImagePrompt("Sea", "A vast calm sea at sunset, the sky burning orange and violet. Long exposure, soft waves.", "people", ["Add a boat"])
b = ImagePrompt("Desert", "Dunes under a deep red sun, long shadows, a single line of footprints.", null, ["Add a caravan"])
c = ImagePrompt("City", "A skyline in silhouette against a golden sky, windows starting to glow.", null, ["Wet streets"])
d = ImagePrompt("Mountains", "Snow peaks catching the last pink light, mist in the valley below.", null, ["Add an eagle"])'''
MIXER = '''root = Card([m])
m = PromptMixer("Portrait mixer", "portrait of a woman with {hair} hair, {light}, film grain", [h, l], "blurry")
h = PromptOption("hair", ["black", "red", "silver"])
l = PromptOption("light", ["golden hour", "neon signs", "candle light"])'''


@pytest.fixture
def forge_on(client, page):
    client.call("PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"url": "http://127.0.0.1:9"}})
    client.call("PATCH", "/api/settings", {"ui_mode": "auto"})
    fresh(page)


def test_prompt_cards(page, client, forge_on, requests):
    visual(page, client, FOX)
    assert "ImagePrompt(title" in str(requests[-1]["messages"])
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
    card.get_by_role("textbox").fill("snow, not rain")
    card.get_by_role("button", name="Ask").click()
    finished(page, "Black hair; snow, not rain")
    said = path_of(client.state(client.call("GET", "/api/chats")[0]["id"]))[-2]["parts"]
    assert "(red coat:1.1)" in str(said) and "solo" not in str(said)
    client.call("PATCH", f"/api/messages/{last(page).get_attribute('data-message-id')}", {"texts": {"0":
        '```openui-lang\nroot = Card([p])\np = ImagePrompt("Portrait", "1girl, black hair, (blue eyes:1.2), (red coat:1.1), night city, snow, <lora:ink:0.8>", "blurry, text", ["Closer"])\n```'}})
    new = page.get_by_role("region", name="Portrait").last
    expect(new.locator(".added")).to_have_text(["black hair", "snow"])
    expect(new.locator("del")).to_have_text(["blonde hair", "rain"])
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-change.png")


def test_prompt_set_and_mixer(page, client, forge_on):
    visual(page, client, SUNSETS)
    expect(page.locator(".forge-grid .forge-prompt")).to_have_count(4)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-set.png")
    page.get_by_role("region", name="Desert").get_by_role("button", name="Edit the text").click()
    page.get_by_role("region", name="Desert").get_by_role("textbox", name="Prompt").fill("Only dunes")
    page.get_by_role("region", name="Desert").get_by_role("button", name="Done").click()
    expect(page.get_by_role("region", name="Desert")).to_contain_text("Only dunes")
    visual(page, client, MIXER, "mix")
    mixer = page.get_by_role("region", name="Portrait mixer")
    mixer.get_by_role("radio", name="silver").click()
    mixer.get_by_role("radio", name="neon signs").click()
    expect(mixer.locator(".forge-text").first).to_have_text("portrait of a woman with silver hair, neon signs, film grain")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-mixer.png")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-390.png")


def test_what_forge_would_be_sent():
    from plugins.forge.plugin import request_body
    from server.plugins import Block, Job

    settings = {"prefix": "best", "negative": "text", "width": 64, "height": 64, "steps": 1, "cfg": 1, "sampler": "", "scheduler": ""}
    body = request_body(Job("generate", Block("Sea", "a sea"), [], settings, {"negative": "people"}))
    assert (body["prompt"], body["negative_prompt"]) == ("best, a sea", "people, text")
    assert request_body(Job("generate", Block("Sea", "a sea"), [], settings, {"negative": 5}))["negative_prompt"] == "text"
