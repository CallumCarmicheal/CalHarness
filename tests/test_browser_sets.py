"""The card of one prompt with several sets."""

from __future__ import annotations

import json

from .test_browser import SHOTS, browser, expect, finished, page, say
from .test_browser_palette import palette
from .test_browser_plugin_ui import PRESETS, forge_on, fresh
from .test_plugins import chance, forge

PROMPT = (
    "best quality, highres, a blue racing car parked on a wet harbour quay, three quarter front view, low camera angle, 35mm lens, glossy paint with crisp reflections of the warehouse lamps, "
    "the blue racing car casts a long soft shadow over the cobblestones, old brick warehouses with green shutters, moored fishing boats, distant lighthouse, early morning, soft golden sunlight, film grain"
)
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


def test_a_card_with_sets(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}}
    )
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
    tabs.get_by_role("button", name="Select none").click()
    tabs.get_by_role("checkbox", name="Make Red bike too").check()
    expect(card.get_by_role("button", name="Generate 1 of 4")).to_be_visible()
    page.screenshot(path=SHOTS / "forge-sets-select.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(400)
    card.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-sets-select-390.png")
    page.set_viewport_size({"width": 1600, "height": 900})
    tabs.get_by_role("button", name="Select all").click()
    # All at once, with one seed. What was picked in a tab counts.
    one.get_by_label("Batches for").fill("2")
    card.get_by_role("button", name="Generate all 4").click()
    side = card.locator(".forge-side")
    expect(side.locator("img[alt^=Made]")).to_have_count(4, timeout=9000)
    expect(side.get_by_role("alert")).to_be_visible()
    sent = {r["prompt"].split(", ")[-1] + str(r["width"]): r for r in forge.app.state.requests}
    assert (
        len(forge.app.state.requests) == 4
        and len({r["seed"] for r in sent.values()}) == 1
        and sum(r.get("n_iter", 1) for r in forge.app.state.requests) == 5
    )
    page.wait_for_timeout(400)
    card.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-sets-made.png")
    tabs.get_by_role("button", name="Select new").click()  # Only the one that failed has nothing yet.
    expect(card.get_by_role("button", name="Generate 1 of 4")).to_be_visible()
    expect(tabs.get_by_role("button", name="Select new")).to_be_disabled()
    page.screenshot(path=SHOTS / "forge-sets-new.png")
    tabs.get_by_role("button", name="Select all").click()
    # In a chat that was exported and imported, they are in the card as well, and not below it.
    here = page.url
    file = client.call("GET", f"/api/chats/{here.rsplit('/', 1)[1]}/export.json")
    copy = client.call("POST", "/api/chats/import", file, expect=201)["id"]
    page.goto(f"{client.base}/#/chat/{copy}")
    expect(page.get_by_role("button", name="Only the one that failed")).to_have_count(0)  # It is the other chat.
    expect(side.locator("img[alt^=Made]")).to_have_count(4)
    expect(page.locator("article img[alt^=Made]")).to_have_count(4)
    page.goto(here)
    expect(page.get_by_role("button", name="Only the one that failed")).to_be_visible()
    side.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-sets-side.png")
    # No empty bands around a picture that is wider than its column.
    assert page.evaluate(
        "() => [...document.querySelectorAll('.forge-side img[alt^=Made]')].every((i) => Math.abs(i.clientWidth / i.clientHeight - i.naturalWidth / i.naturalHeight) < 0.05)"
    )
    # Everything in the card starts at one edge.
    left = "(s) => Math.round(document.querySelector(s).getBoundingClientRect().left)"
    assert len({page.evaluate(left, s) for s in (".forge-tabs", ".forge-side", ".forge-all")}) == 1
    page.emulate_media(color_scheme="dark")
    tabs.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-sets-dark.png")
    page.emulate_media(color_scheme="light")

    # Only what failed, only some, only one.
    def count(n):
        return page.wait_for_function(f"() => document.querySelectorAll('.forge-side section.extra').length === {n}")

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


def test_the_model_makes_sets(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}}
    )
    fresh(page)
    say(
        page,
        "call plugin_forge__generate_image "
        + json.dumps(
            {
                "id": "cars",
                "title": "Cars",
                "positive": PROMPT,
                "sets": [{}, {"replace": {"blue racing car": "red bike"}}, {"title": "Wide", "size": "16:9"}],
            }
        ),
    )
    ask = page.get_by_role("region", name="Allow generate_image?")
    expect(ask).to_contain_text("Make 3 images “Cars”?")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-sets-ask.png")
    ask.get_by_role("button", name="Proceed").click()
    finished(page, "They are queued")
    card = page.get_by_role("region", name="Cars", exact=True)
    expect(card.locator(".forge-side img[alt^=Made]")).to_have_count(3, timeout=9000)
    expect(page.locator("section.extra")).to_have_count(3)  # Each stands once.


def test_taking_out_and_saying_what_should_be_different(page, client, forge_on, forge, fake):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}}
    )
    fresh(page)
    say(page, BLOCK)
    card = page.get_by_role("region", name="Various vehicles", exact=True)
    tabs = card.get_by_role("group", name="Sets of Various vehicles")
    tab = lambda name: tabs.get_by_role("button", name=name, exact=True)  # noqa: E731
    boxes = tabs.get_by_role("checkbox")
    # By a right click, and back again.
    tab("Fails").click(button="right")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-sets-menu.png")
    page.get_by_role("menuitem", name="Take it out").click()
    expect(boxes).to_have_count(3)
    expect(card.get_by_role("button", name="Generate all 3")).to_be_visible()
    card.get_by_role("button", name="Bring back Fails").click()
    expect(boxes).to_have_count(4)
    expect(tab("Fails")).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("Tab")
    tab("Fails").focus()
    page.keyboard.press("Delete")
    expect(boxes).to_have_count(3)
    expect(tab("At night")).to_be_focused()
    # The model writes the next one from the one that is open, with what was changed there by hand.
    tab("Red bike").click()
    one = card.get_by_role("region", name="Various vehicles, Red bike")
    one.get_by_role("button", name="Edit the text").click()
    one.get_by_label("Prompt", exact=True).fill("a red bike in the rain")
    one.get_by_role("button", name="Done").click()
    messages = page.locator("article.message").count()
    tabs.get_by_role("button", name="Smart").click()
    field = card.get_by_label("What should be different")
    expect(field).to_be_focused()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-smart.png")
    field.fill("Change it to a yellow bike instead, slowly")
    page.keyboard.press("Enter")
    expect(card.get_by_role("status")).to_contain_text("Red bike")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-smart-writing.png")
    expect(tab("Yellow bike")).to_have_attribute("aria-pressed", "true", timeout=9000)
    expect(boxes).to_have_count(4)
    expect(boxes.last).to_have_accessible_name("Make Yellow bike too")
    expect(card.get_by_role("region", name="Various vehicles, Yellow bike").locator(".forge-text").first).to_have_text(
        "a yellow bike in the rain"
    )
    sent = str(fake.app.state.requests[-1]["messages"])
    assert "a red bike in the rain" in sent and "moonlight" in sent and "Selected: 2" in sent and "Fails" not in sent
    assert page.locator("article.message").count() == messages  # Nothing of it stands in the chat.
    # Several at once, only settings, and an answer that is none.
    tab("As it is").click()
    field.fill("one in yellow and one in green")
    page.keyboard.press("Enter")
    expect(boxes).to_have_count(6)
    expect(tab("Yellow bike 2")).to_be_visible()
    tab("At night").click()
    field.fill("as a portrait")
    page.keyboard.press("Enter")
    portrait = card.get_by_role("region", name="Various vehicles, Portrait")
    expect(portrait).to_contain_text("moonlight")
    field.fill("badly")
    page.keyboard.press("Enter")
    expect(card.get_by_role("alert")).to_contain_text("Try it again")
    expect(field).to_have_value("badly")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-smart-problem.png")
    # Stopped: nothing comes, and what was typed is still there.
    field.fill("yellow slowly")
    page.keyboard.press("Enter")
    card.get_by_role("button", name="Stop", exact=True).click()
    expect(card.get_by_role("status")).to_have_count(0)
    expect(field).to_have_value("yellow slowly")
    page.wait_for_timeout(3200)
    expect(boxes).to_have_count(7)
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(300)
    card.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-smart-phone.png")
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
    page.reload()
    expect(boxes).to_have_count(7)
    expect(card.get_by_role("button", name="Bring back Fails")).to_be_visible()


def test_two_pictures_side_by_side(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}}
    )
    forge.app.state.varied = True
    fresh(page)
    say(page, BLOCK.replace('<set>{"title": "Fails", "add": "refuse"}</set>\n', ""))
    card = page.get_by_role("region", name="Various vehicles", exact=True)
    card.get_by_role("button", name="Generate all 3").click()
    images = card.locator(".forge-side img[alt^=Made]")
    expect(images).to_have_count(3, timeout=9000)
    page.wait_for_timeout(400)
    images.first.click()
    large = page.locator("dialog.spotlight")
    large.get_by_role("button", name="Side by side").click()
    halves, names = large.locator(".half"), large.locator(".side-name")
    expect(halves).to_have_count(2)
    expect(names.nth(0)).to_contain_text("1.")
    expect(names.nth(1)).to_contain_text("2.")
    expect(large.locator(".side-name[aria-pressed=true]")).to_contain_text("2.")
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "side-by-side.png")
    boxes = lambda: [halves.nth(i).locator("img").bounding_box() for i in (0, 1)]  # noqa: E731
    left, right = boxes()
    assert abs(left["width"] - right["width"]) < 3 and left["x"] + left["width"] <= right["x"] + 1
    # Zoomed and moved alike, at the same place of each.
    page.mouse.move(right["x"] + right["width"] / 4, right["y"] + right["height"] / 4)
    for _ in range(4):
        page.mouse.wheel(0, -300)
    page.wait_for_timeout(200)

    def inside():
        return [
            (round((b["x"] - h["x"]) / b["width"], 2), round((b["y"] - h["y"]) / b["height"], 2), round(b["width"]))
            for b, h in zip(boxes(), [halves.nth(i).bounding_box() for i in (0, 1)])
        ]

    one, two = inside()
    assert one[2] > left["width"] * 1.5 and all(abs(a - b) <= 0.02 for a, b in zip(one[:2], two[:2])), (one, two)
    under = (right["x"] + right["width"] / 4 - boxes()[1]["x"]) / boxes()[1]["width"]
    assert abs(under - 0.25) < 0.02, under  # What was under the mouse still is.
    page.screenshot(path=SHOTS / "side-by-side-near.png")
    # The arrow keys change one side, past the other, and a click on a name chooses the side.
    page.keyboard.press("ArrowRight")
    expect(large.locator(".side-name[aria-pressed=true]")).to_contain_text("3.")
    page.wait_for_timeout(300)
    assert boxes()[0]["width"] > left["width"] * 1.5  # As near as before.
    page.keyboard.press("ArrowRight")
    expect(large.locator(".side-name[aria-pressed=true]")).to_contain_text("2.")
    large.locator(".side-name", has_text="1.").click()
    page.keyboard.press("ArrowLeft")
    expect(large.locator(".side-name[aria-pressed=true]")).to_contain_text("3.")
    page.keyboard.press("0")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "side-by-side-phone.png")
    a, b = boxes()
    assert max(a["y"], b["y"]) >= min(a["y"] + a["height"], b["y"] + b["height"]) - 1  # One above the other.
    page.keyboard.press("b")
    expect(halves).to_have_count(1)
    expect(names).to_have_count(0)


def test_going_on_from_one_and_finishing_it(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}}
    )
    forge.app.state.requests.clear()
    forge.app.state.varied = True
    fresh(page)
    say(page, BLOCK.replace('<set>{"title": "Fails", "add": "refuse"}</set>\n', ""))
    card = page.get_by_role("region", name="Various vehicles", exact=True)
    card.get_by_role("group", name="Sets of Various vehicles").get_by_role(
        "button", name="Red bike", exact=True
    ).click()
    one = card.get_by_role("region", name="Various vehicles, Red bike")
    one.get_by_label("Hires for").select_option("off")
    one.get_by_label("Batches for").fill("3")
    one.get_by_role("button", name="Only this one").click()
    images = card.locator(".forge-side img[alt^=Made]")
    expect(images).to_have_count(3, timeout=9000)
    draft = forge.app.state.requests[-1]
    # The buttons stand on the picture, all of them inside it.
    second = card.locator(".one-of").nth(1)
    second.hover()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-finish.png")
    frame, tools = second.bounding_box(), second.locator("> span").bounding_box()
    assert tools["x"] >= frame["x"] and tools["y"] + tools["height"] <= frame["y"] + frame["height"]
    second.get_by_role("button", name="Finish this one: picture 2").click()
    expect(images).to_have_count(4, timeout=9000)
    finer = forge.app.state.requests[-1]
    assert (
        finer["enable_hr"]
        and "enable_hr" not in draft
        and finer["seed"] == draft["seed"] + 1
        and finer["prompt"] == draft["prompt"]
    )
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-finished.png")
    expect(card.get_by_role("button", name="Finish this one")).to_have_count(3)  # Not at the finished one.
    # From the large view: a card of its own at the end.
    images.nth(2).click()
    large = page.locator("dialog.spotlight")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-go-on-large.png")
    large.get_by_role("button", name="Go on from this one").click()
    expect(large).to_have_count(0)
    new = page.locator(".forge-prompt").last
    expect(new.get_by_label("Size for Various vehicles, Red bike", exact=True)).to_have_value(
        ""
    )  # It is that of the preset.
    expect(new.get_by_label("Seed for")).to_have_value(str(draft["seed"] + 2))
    expect(new.locator(".forge-text")).to_contain_text("a red bike parked on a wet harbour quay")
    page.wait_for_timeout(500)
    page.screenshot(path=SHOTS / "forge-go-on.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(color_scheme="dark")
    second.scroll_into_view_if_needed()
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-finish-phone.png")


def test_saved_sets_and_every_combination(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}}
    )
    forge.app.state.requests.clear()
    fresh(page)
    say(
        page,
        BLOCK.replace(
            '<set>{"title": "Fails", "add": "refuse"}</set>',
            '<set>{"title": "Green truck", "replace": {"blue racing car": "green truck"}}</set>\n<set>{"title": "Snow", "add": "deep snow"}</set>',
        ),
    )
    card = page.get_by_role("region", name="Various vehicles", exact=True)
    tabs = card.get_by_role("group", name="Sets of Various vehicles")
    more, item = tabs.get_by_role("button", name="More for sets"), lambda name: page.get_by_role("menuitem", name=name)
    # The vehicles with the times: those that change the same words are one list.
    tabs.get_by_role("button", name="Red bike", exact=True).click()
    more.click()
    page.screenshot(path=SHOTS / "forge-sets-more.png")
    item("Combine sets").click()
    panel = card.get_by_role("group", name="Combine sets")
    first, second = (
        panel.get_by_role("group", name="Each of", exact=True),
        panel.get_by_role("group", name="with each of"),
    )
    expect(first.get_by_role("button", pressed=True)).to_have_text(["Red bike", "Green truck"])
    expect(second.get_by_role("button", pressed=True)).to_have_text(["At night", "Snow"])
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-combine.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(color_scheme="dark")
    panel.scroll_into_view_if_needed()
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-combine-phone.png")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1600, "height": 900})
    panel.get_by_role("button", name="Add 4 sets").click()
    expect(tabs.get_by_role("button", pressed=True)).to_have_text("Red bike + At night")
    # What went into them is no longer made alone, so only these and the prompt as it is.
    card.get_by_role("button", name="Generate 5 of 9").click()
    expect(card.locator(".forge-side img[alt^=Made]")).to_have_count(5, timeout=9000)
    prompts = [r["prompt"] for r in forge.app.state.requests]
    assert sorted(("red bike" in p, "green truck" in p, "night" in p, "deep snow" in p) for p in prompts) == sorted(
        [
            (False,) * 4,
            (True, False, True, False),
            (True, False, False, True),
            (False, True, True, False),
            (False, True, False, True),
        ]
    )
    # Some are saved, and used with another prompt, which gets sets by hand.
    for name in ("As it is", "Red bike + At night", "Red bike + Snow", "Green truck + At night", "Green truck + Snow"):
        tabs.get_by_label(f"Make {name} too", exact=True).uncheck()
    for name in ("At night", "Snow"):
        tabs.get_by_label(f"Make {name} too", exact=True).check()
    more.click()
    item("Save these sets").click()
    card.get_by_label("Name of these sets").fill("Weathers")
    page.screenshot(path=SHOTS / "forge-sets-keep.png")
    page.keyboard.press("Enter")
    expect(card.get_by_label("Name of these sets")).to_have_count(0)
    [kept] = client.call("GET", "/api/plugins")["plugins"][
        [p["id"] for p in client.call("GET", "/api/plugins")["plugins"]].index("forge")
    ]["values"]["saved_sets"]
    assert kept["name"] == "Weathers" and [json.loads(line)["title"] for line in kept["sets"].splitlines()] == [
        "At night",
        "Snow",
    ]
    say(page, "another\n```forgeui\n<title>Fox</title>\n<positive>\na red fox, early morning\n</positive>\n```")
    fox = page.get_by_role("region", name="Fox", exact=True)
    fox.get_by_label("Hires for Fox").select_option("off")
    fox.get_by_role("button", name="Generate", exact=True).click()
    expect(fox.locator("img[alt^=Made]")).to_have_count(1, timeout=9000)
    fox.get_by_role("button", name="Several pictures from this prompt").click()
    expect(fox.locator("img[alt^=Made]")).to_have_count(1)  # What was made before stays in the card.
    tabs = fox.get_by_role("group", name="Sets of Fox")
    expect(tabs.get_by_role("button", name="Back to one prompt")).to_be_visible()
    tabs.get_by_role("button", name="More for sets").click()
    item("Weathers").click()
    expect(tabs.get_by_role("button", pressed=True)).to_have_text("At night")
    expect(fox.get_by_text("does not stand in the prompt")).to_be_visible()  # Only the hour is in this prompt.
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-sets-used.png")
    page.reload()
    expect(fox.get_by_role("button", name="Generate all 3")).to_be_visible()


def test_all_blocks_are_folded_from_the_palette(page, client, forge_on, forge):
    client.call(
        "PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": PRESETS}}
    )
    fresh(page)
    say(page, BLOCK.replace('<set>{"title": "Fails", "add": "refuse"}</set>\n', ""))
    sets = page.get_by_role("region", name="Various vehicles", exact=True)
    sets.get_by_role("button", name="Generate all 3").click()
    expect(sets.locator("img[alt^=Made]")).to_have_count(3, timeout=9000)
    say(page, "one more\n```forgeui\n<id>fox</id>\n<title>Fox</title>\n<positive>\na red fox in snow\n</positive>\n```")
    fox = page.get_by_role("region", name="Fox", exact=True)
    fox.get_by_role("button", name="Generate", exact=True).click()
    expect(fox.locator("img[alt^=Made]")).to_have_count(1, timeout=9000)
    images, texts = page.locator(".forge-prompt img[alt^=Made]"), page.locator(".forge-text:visible")
    expect(images).to_have_count(4)

    def run(title):
        palette(page, title)
        page.get_by_role("option", name=title).first.click()

    def fold(prompts: bool, pictures: bool):
        """In the second step both are set, and count once Apply is pressed."""
        run("Forge blocks: Change visibility")
        for name, wanted in (("Collapse prompts", prompts), ("Collapse pictures", pictures)):
            switch = page.get_by_role("option", name=name)
            if (switch.get_attribute("aria-checked") == "true") != wanted:
                switch.click()
            expect(switch).to_have_attribute("aria-checked", str(wanted).lower())
        page.screenshot(path=SHOTS / "palette-folding.png")
        page.get_by_role("option", name="Apply").click()

    # Under the name of the plugin, and what is for this chat comes first.
    box = palette(page, "forge", "Control+p")
    expect(box.get_by_role("group").first).to_have_accessible_name("This chat")
    expect(box.get_by_role("option").first).to_contain_text("Forge image generator")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "palette-forge.png")
    page.keyboard.press("Escape")
    # By keys alone: into the step, back along the path, in again, both on, Apply.
    box = palette(page, "forge blocks")
    page.keyboard.press("Enter")
    where = box.get_by_role("navigation", name="Where you are")
    expect(where.get_by_role("button")).to_have_text(["All commands", "Forge blocks: Change visibility"])
    page.keyboard.press("Escape")
    expect(where).to_have_count(0)
    box.get_by_role("combobox").fill("> forge blocks")
    page.keyboard.press("Enter")
    page.keyboard.press("Space")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(box.locator("[aria-checked=true]")).to_have_count(2)
    expect(images).to_have_count(4)  # Nothing counts before it is applied.
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(box).to_have_count(0)
    expect(images).to_have_count(0)
    expect(texts).to_have_count(0)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-folded.png")
    fold(True, False)
    expect(images).to_have_count(4)
    expect(texts).to_have_count(0)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-only-pictures.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-only-pictures-phone.png")
    page.emulate_media(color_scheme="dark")
    run("Forge blocks: Change visibility")
    expect(page.get_by_role("option", name="Collapse prompts")).to_have_attribute("aria-checked", "true")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "palette-folding-phone.png")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1600, "height": 900})
    # A press on one counts from then on, also for what is in it.
    sets.get_by_role("button", name="Unfold Various vehicles").click()
    expect(texts).to_have_count(1)
    sets.get_by_role("button", name="Fold Various vehicles").click()
    expect(sets.locator("img[alt^=Made]")).to_have_count(0)
    expect(fox.locator("img[alt^=Made]")).to_have_count(1)
    fold(True, False)
    expect(images).to_have_count(4)
    fold(True, True)
    expect(images).to_have_count(0)
    fold(False, False)
    expect(images).to_have_count(4)
    expect(texts).to_have_count(2)
    # It is a passing thing: after a load each is as it was left. The one with sets was folded by hand.
    page.reload()
    expect(fox.locator(".forge-text")).to_be_visible()
    expect(sets.locator(".forge-text:visible")).to_have_count(0)


KLEIN = {"id": "k", "name": "Klein 4B", "kind": "Flux.2 Klein", "width": 1024, "height": 1024, "edit": True}


def test_edits_with_sets(page, client, forge_on, forge):
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": [*PRESETS, KLEIN]}},
    )
    fresh(page)
    for name in ("Fox", "Owl"):
        say(
            page,
            f"one\n```forgeui\n<id>{name.lower()}</id>\n<title>{name}</title>\n<positive>\na {name.lower()} in snow\n</positive>\n```",
        )
        one = page.get_by_role("region", name=name, exact=True)
        one.get_by_role("button", name="Generate", exact=True).click()
        expect(one.locator("img[alt^=Made]")).to_have_count(1, timeout=9000)
    forge.app.state.requests.clear()
    edits = """now
```forgeedit
<title>Coat</title>
<picture>#forge:fox-1.1</picture>
<edit>
Change the fur to deep red. Keep everything else as it is.
</edit>
<set>{"title": "Red"}</set>
<set>{"title": "Green", "replace": {"deep red": "dark green"}, "size": "1:1"}</set>
<set>{"title": "The owl", "pictures": ["#forge:owl-1.1"]}</set>
```"""
    say(page, edits)
    card = page.get_by_role("region", name="Coat", exact=True)
    tabs = card.get_by_role("group", name="Sets of Coat")
    expect(card.get_by_role("button", name="Edit all 3")).to_be_enabled()
    page.wait_for_timeout(400)
    card.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-edit-sets.png")
    tabs.get_by_role("button", name="Green", exact=True).click()
    expect(card.get_by_label("Instruction for Coat, Green")).to_have_value(
        "Change the fur to dark green. Keep everything else as it is."
    )
    card.get_by_role("button", name="Edit all 3").click()
    side = card.locator(".forge-side")
    expect(side.locator("img[alt^=Made]")).to_have_count(3, timeout=9000)
    sent = forge.app.state.requests
    assert (
        len(sent) == 3
        and len({r["seed"] for r in sent}) == 1
        and sorted("dark green" in r["prompt"] for r in sent) == [False, False, True]
    )
    assert [(r["width"], r["height"]) for r in sent if "dark green" in r["prompt"]] == [(1024, 1024)]
    page.wait_for_timeout(400)
    side.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-edit-sets-made.png")
    # One more from what stands there, with another picture. It is still there after a load.
    card.get_by_role("button", name="Add a set").click()
    mine = card.get_by_role("region", name="Coat, Green, changed")
    mine.get_by_label("Instruction for").fill("Give it a hat.")
    page.wait_for_timeout(700)
    page.reload()
    expect(mine.get_by_label("Instruction for")).to_have_value("Give it a hat.")
    mine.get_by_role("button", name="Only this one").click()
    expect(side.locator("img[alt^=Made]")).to_have_count(4, timeout=9000)
    page.emulate_media(color_scheme="dark")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(400)
    card.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "forge-edit-sets-phone.png")
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")


def test_one_edit_becomes_several(page, client, forge_on, forge):
    kept = {
        "id": "s1",
        "name": "Colours",
        "for": "Edits",
        "sets": '{"title": "Blue", "instruction": "Make the fur blue."}\n{"title": "Pink", "instruction": "Make the fur pink."}',
    }
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": [*PRESETS, KLEIN], "saved_sets": [kept]}},
    )
    fresh(page)
    say(page, "one\n```forgeui\n<id>fox</id>\n<title>Fox</title>\n<positive>\na fox in snow\n</positive>\n```")
    page.get_by_role("region", name="Fox", exact=True).get_by_role("button", name="Generate", exact=True).click()
    expect(page.locator("img[alt^=Made]")).to_have_count(1, timeout=9000)
    forge.app.state.requests.clear()
    say(
        page,
        "now\n```forgeedit\n<title>Coat</title>\n<picture>#forge:fox-1.1</picture>\n<edit>\nPut snow on it.\n</edit>\n```",
    )
    card = page.get_by_role("region", name="Coat", exact=True)
    card.get_by_label("Seed for Coat").fill("77")
    card.get_by_role("button", name="Several edits of this picture").click()
    tabs = card.get_by_role("group", name="Sets of Coat")
    tabs.get_by_role("button", name="More for sets").click()
    page.get_by_role("menuitem", name="Colours").click()
    expect(card.get_by_label("Instruction for Coat, Blue")).to_have_value("Make the fur blue.")
    expect(card.get_by_role("button", name="Edit all 3")).to_be_enabled()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-edit-grown.png")
    card.get_by_role("button", name="Edit all 3").click()
    expect(card.locator(".forge-side img[alt^=Made]")).to_have_count(3, timeout=9000)
    assert sorted(r["prompt"].splitlines()[0] for r in forge.app.state.requests) == [
        "Make the fur blue.",
        "Make the fur pink.",
        "Put snow on it.",
    ] and {r["seed"] for r in forge.app.state.requests} == {77}


def test_the_model_edits_with_sets(page, client, forge_on, forge):
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {"settings": {"url": f"http://127.0.0.1:{forge.port}", "presets": [*PRESETS, KLEIN]}},
    )
    fresh(page)
    say(page, "one\n```forgeui\n<id>fox</id>\n<title>Fox</title>\n<positive>\na fox in snow\n</positive>\n```")
    fox = page.get_by_role("region", name="Fox", exact=True)
    fox.get_by_role("button", name="Generate", exact=True).click()
    expect(fox.locator("img[alt^=Made]")).to_have_count(1, timeout=9000)
    say(
        page,
        "call plugin_forge__edit_image "
        + json.dumps(
            {
                "title": "Coat",
                "pictures": ["latest"],
                "instruction": "Change the fur to deep red.",
                "sets": [{"title": "Red"}, {"replace": {"deep red": "dark green"}}],
            }
        ),
    )
    ask = page.get_by_role("region", name="Allow edit_image?")
    expect(ask).to_contain_text("Make 2 edited pictures “Coat”?")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "forge-edit-sets-ask.png")
    ask.get_by_role("button", name="Proceed").click()
    finished(page, "They are queued")
    card = page.get_by_role("region", name="Coat", exact=True)
    expect(card.locator(".forge-side img[alt^=Made]")).to_have_count(2, timeout=9000)
    expect(page.locator("section.extra")).to_have_count(3)  # The fox, and each edit once.
