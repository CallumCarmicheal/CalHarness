"""The card of one prompt with several sets."""

from __future__ import annotations

import json

from .test_browser import SHOTS, browser, expect, finished, page, say  # noqa: F401
from .test_browser_plugin_ui import PRESETS, forge_on, fresh  # noqa: F401
from .test_plugins import chance, forge  # noqa: F401

PROMPT = ("best quality, highres, a blue racing car parked on a wet harbour quay, three quarter front view, low camera angle, 35mm lens, glossy paint with crisp reflections of the warehouse lamps, "
          "the blue racing car casts a long soft shadow over the cobblestones, old brick warehouses with green shutters, moored fishing boats, distant lighthouse, early morning, soft golden sunlight, film grain")
BLOCK = f"""show me
```forgeui
<id>various-vehicles</id>
<title>Various vehicles</title>
<positive>
{PROMPT}
</positive>
<set>{{}}</set>
<set>{{"title": "Red bike", "replace": {{"blue racing car": "red bike"}}}}</set>
<set>{{"title": "At night", "replace": {{"early morning": "night", "soft golden sunlight": "moonlight"}}, "size": "3:2"}}</set>
<set>{{"title": "Fails", "add": "refuse"}}</set>
```"""


def test_a_card_with_sets(page, client, forge_on, forge):  # noqa: F811
    client.call("PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}})
    forge.app.state.requests.clear()
    fresh(page)
    say(page, BLOCK)
    card = page.get_by_role("region", name="Various vehicles", exact=True)
    tabs = card.get_by_role("group", name="Sets of Various vehicles")
    expect(tabs.get_by_role("button", pressed=True)).to_have_text("As it is")
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-sets.png")
    tabs.get_by_role("button", name="Red bike", exact=True).click()
    one = card.get_by_role("region", name="Various vehicles, Red bike")
    expect(one.locator(".forge-text ins")).to_have_text(["red bike", "red bike"])
    page.screenshot(path=SHOTS / "forge-sets-tab.png")
    # All at once, with one seed. What was picked in a tab counts.
    one.get_by_label("Batches for").fill("2")
    card.get_by_role("button", name="Generate all 4").click()
    side = card.locator(".forge-side")
    expect(side.locator("img[alt^=Made]")).to_have_count(4, timeout=9000)
    expect(side.get_by_role("alert")).to_be_visible()
    sent = {r["prompt"].split(", ")[-1] + str(r["width"]): r for r in forge.app.state.requests}
    assert len(forge.app.state.requests) == 4 and len({r["seed"] for r in sent.values()}) == 1 and sum(r.get("n_iter", 1) for r in forge.app.state.requests) == 5
    page.wait_for_timeout(400)
    card.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-sets-made.png")
    side.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-sets-side.png")
    # No empty bands around a picture that is wider than its column.
    assert page.evaluate("() => [...document.querySelectorAll('.forge-side img[alt^=Made]')].every((i) => Math.abs(i.clientWidth / i.clientHeight - i.naturalWidth / i.naturalHeight) < 0.05)")
    # Everything in the card starts at one edge.
    left = "(s) => Math.round(document.querySelector(s).getBoundingClientRect().left)"
    assert len({page.evaluate(left, s) for s in (".forge-tabs", ".forge-side", ".forge-all")}) == 1
    page.emulate_media(color_scheme="dark")
    tabs.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-sets-dark.png")
    page.emulate_media(color_scheme="light")
    # Only what failed, only some, only one.
    count = lambda n: page.wait_for_function(f"() => document.querySelectorAll('.forge-side section.extra').length === {n}")  # noqa: E731
    card.get_by_role("button", name="Only the one that failed").click()
    count(5)
    tabs.get_by_label("Make Fails too").uncheck()
    tabs.get_by_label("Make Red bike too").uncheck()
    card.get_by_role("button", name="Generate 2 of 4").click()
    count(7)
    tabs.get_by_role("button", name="At night", exact=True).click()
    card.get_by_role("button", name="Only this one").click()
    count(8)
    # One more, from what stands there, which can be taken out again.
    card.get_by_role("button", name="Add a set").click()
    mine = card.get_by_role("region", name="Various vehicles, At night, changed")
    expect(mine).to_contain_text("moonlight")
    mine.get_by_role("button", name="Edit the text").click()
    mine.get_by_label("Prompt", exact=True).fill("a tram at night")
    mine.get_by_role("button", name="Done").click()
    page.wait_for_timeout(700)
    page.reload()
    expect(card.get_by_role("region", name="Various vehicles, At night, changed")).to_contain_text("a tram at night")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(400)
    card.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-sets-phone.png")
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    card.get_by_role("button", name="Take this set out").click()
    expect(tabs.get_by_role("checkbox")).to_have_count(4)


def test_the_model_makes_sets(page, client, forge_on, forge):  # noqa: F811
    client.call("PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}})
    fresh(page)
    say(page, "call plugin_forge__generate_image " + json.dumps({"id": "cars", "title": "Cars", "positive": PROMPT, "sets": [{}, {"replace": {"blue racing car": "red bike"}}, {"title": "Wide", "size": "16:9"}]}))
    ask = page.get_by_role("region", name="Allow generate_image?")
    expect(ask).to_contain_text("Make 3 images “Cars”?")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-sets-ask.png")
    ask.get_by_role("button", name="Proceed").click()
    finished(page, "They are queued")
    card = page.get_by_role("region", name="Cars", exact=True)
    expect(card.locator(".forge-side img[alt^=Made]")).to_have_count(3, timeout=9000)
    expect(page.locator("section.extra")).to_have_count(3)  # Each stands once.
