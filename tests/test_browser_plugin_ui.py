"""Components that plugins add to visual replies. Forge itself is never asked for anything here."""

from __future__ import annotations

import json

import pytest

from .conftest import path_of
from .test_browser import SHOTS, browser, choose_model, expect, finished, last, page, say  # noqa: F401
from .test_browser_look import settings
from .test_plugins import forge  # noqa: F401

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


PRESETS = [
    {"id": "a", "name": "Anima: Realistic", "checkpoint": "anima-x", "modules": ["qwen_vae.safetensors"], "positive": "masterpiece, {prompt}", "negative": "lowres", "width": 960, "height": 1680, "steps": 30, "cfg": 3, "shift": 3, "hires": True},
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
    info.add_text("parameters", "a cat\nNegative prompt: x\nSteps: 32, Sampler: ER SDE, Schedule type: Simple, CFG scale: 4, Shift: 3.0, Seed: 5, Size: 896x1152, Model: anima-y, Module 1: qwen_vae")
    Image.new("RGB", (8, 8)).save(tmp_path / "made.png", pnginfo=info)
    page.set_viewport_size({"width": 1300, "height": 1000})
    settings(page, "Forge image generator")
    box = page.get_by_role("dialog")
    box.get_by_role("button", name="New preset").click()
    entry = box.get_by_role("region", name="New preset")
    entry.get_by_label("Name").fill("Anima: Realistic")
    entry.get_by_label("Name").press("Enter")
    entry = box.get_by_role("region", name="Anima: Realistic")
    expect(entry.get_by_label("Steps", exact=True)).to_have_attribute("placeholder", "25")
    entry.get_by_label("Type of model").select_option("Wan 2.2")
    expect(entry.get_by_label("Frames")).to_be_visible()
    entry.get_by_label("Type of model").select_option("Anima")
    expect(entry.get_by_label("Frames")).to_have_count(0)
    expect(entry.get_by_label("Steps", exact=True)).to_have_attribute("placeholder", "32")
    expect(entry.get_by_role("spinbutton", name="Shift").or_(entry.get_by_role("textbox", name="Shift")).first).to_have_attribute("placeholder", "3")
    entry.get_by_label("Checkpoint").fill("anima-x")
    entry.get_by_label("Add to VAE and text encoder").fill("qwen_vae")
    entry.get_by_label("Add to VAE and text encoder").press("Enter")
    entry.get_by_label("Width", exact=True).fill("960")
    entry.get_by_label("Hires fix").click(force=True)
    entry.get_by_label("Upscale by").fill("1.5")
    entry.get_by_label("Upscale by").press("Enter")
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-preset.png")
    box.get_by_label("From a picture made with Forge").set_input_files(tmp_path / "made.png")
    expect(box.get_by_role("region", name="made")).to_be_visible()
    box.get_by_role("button", name="Copy made").click()
    box.get_by_role("button", name="Delete made", exact=True).click()
    box.get_by_role("button", name="Undo").click()
    box.get_by_role("button", name="Move made up").click()
    page.wait_for_timeout(400)
    got = client.call("GET", "/api/plugins")["plugins"][0]["values"]["presets"]
    assert [p["name"] for p in got] == ["made", "Anima: Realistic", "made 2"]
    assert {k: v for k, v in got[1].items() if k != "id"} == {"name": "Anima: Realistic", "kind": "Anima", "checkpoint": "anima-x", "modules": ["qwen_vae"], "width": 960, "hires": True, "hires_scale": 1.5}
    assert (got[0]["shift"], got[0]["sampler"], got[0]["modules"], got[0]["height"]) == (3, "ER SDE", ["qwen_vae"], 1152)
    page.screenshot(path=SHOTS / "forge-presets.png")


def test_presets_and_tags_make_the_request():
    from pathlib import Path

    from server.plugins import Block, Job, Plugin

    plugin = Plugin(Path(__file__).parent.parent / "plugins" / "forge", True)
    assert not plugin.error
    from plugins.forge import plugin as forge

    def body(text, **data):
        return forge.request_body(Job("generate", Block("", text), [], plugin.values({"presets": PRESETS, "negative": "general"}), data))

    one = body('<positive>a cat</positive><negative type="prepend">x</negative>')
    assert (one["prompt"], one["negative_prompt"], one["distilled_cfg_scale"], forge.size_of(one)) == ("masterpiece, a cat", "x, lowres", 3, "1920 × 3392")
    assert one["override_settings"] == {"sd_model_checkpoint": "anima-x", "forge_additional_modules": ["qwen_vae.safetensors"]} and one["hr_additional_modules"] == ["Use same choices"]
    assert body("<positive>a</positive><negative>x</negative>")["negative_prompt"] == "lowres, x"
    assert body('<positive>a</positive><negative type="set">x</negative>')["negative_prompt"] == "x"
    assert body('<positive>a</positive><negative type="set"></negative>')["negative_prompt"] == "lowres"
    two = body("a dog", preset="b")
    assert (two["prompt"], two["width"], two["negative_prompt"], "override_settings" in two) == ("a dog", 832, "general", False)
    assert body("a dog", preset="")["width"] == 1024
    # Each type of model has its own usual values, and its own fields.
    def of(**preset):
        return forge.request_body(Job("generate", Block("", "x"), [], plugin.values({"presets": [{"id": "a", "name": "A", **preset}]}), {}))

    flux, xl, wan = of(kind="Flux.1", clip_skip=2), of(kind="SDXL", steps=30, frames=81), of(kind="Wan 2.2", frames=80, refiner="low", hires=False)
    assert (flux["cfg_scale"], flux["steps"], flux["sampler_name"], flux["distilled_cfg_scale"], "override_settings" in flux) == (1, 20, "Euler", 3, False)
    assert (xl["cfg_scale"], xl["steps"], "distilled_cfg_scale" in xl, "batch_size" in xl) == (4.5, 30, False, False)
    assert (wan["batch_size"], wan["refiner_checkpoint"], wan["refiner_switch_at"], wan["distilled_cfg_scale"]) == (77, "low", 0.875, 5)
    assert of(kind="SD 1.5", clip_skip=2, low_bits="float8-e5m2")["override_settings"] == {"CLIP_stop_at_last_layers": 2, "forge_unet_storage_dtype": "float8-e5m2"}
    assert forge.PRESETS["usual"]["kind"].keys() == set(next(f for f in forge.PRESETS["fields"] if f["key"] == "kind")["options"])
    # What does not fit is left out, and costs nothing else.
    kept = plugin.values({"presets": [{"id": "a", "name": "A", "width": "wide", "steps": 9, "more": 1}, {"id": "a", "name": "again"}, 5]})["presets"]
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


def test_the_overview(page, client, forge_on, forge):
    client.call("PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS[1:]}})
    fresh(page)
    say(page, "hello")
    finished(page, "You said")
    client.call("PATCH", f"/api/messages/{last(page).get_attribute('data-message-id')}", {"texts": {"0": BLOCK.replace("night city", "slow night city")}})
    card = page.get_by_role("region", name="Night walk", exact=True)
    page.get_by_role("button", name="Generated", exact=True).click()
    view = page.get_by_role("complementary", name="Generated")
    expect(view).to_contain_text("Nothing yet")
    card.get_by_role("button", name="Generate", exact=True).click()
    expect(card.get_by_role("progressbar")).to_be_visible()  # With the picture so far, in the card and in the overview.
    expect(card.get_by_role("img", name="How it looks so far")).to_be_visible()
    expect(view.get_by_role("progressbar")).to_be_visible()
    page.screenshot(path=SHOTS / "generated-now.png")
    expect(view.locator("figure img")).to_be_visible(timeout=15000)
    expect(card.locator("section.extra img")).to_be_visible()
    expect(view).to_contain_text("1 picture")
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
