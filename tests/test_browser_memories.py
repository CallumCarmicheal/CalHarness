"""The editor of memories in a browser: the box, levels, moving, Undo, and pictures of it."""

from __future__ import annotations

import json

from .test_browser import SHOTS, browser, expect, page
from .test_memory_levels import home, put


def test_the_editor(page, client, home):
    client.call("PATCH", "/api/servers/memory", {"enabled": True})
    first = put(client, home, "workspace", "The user likes tea, and drinks it without milk.")
    put(client, home, "workspace", "Answers should be short.", always=True)
    long = (
        "The weather station sends every 15 minutes on port 8231. "
        + "It was moved off MQTT because of the router. " * 4
    )
    put(client, home, "mount", long, headline="Weather station: every 15 minutes, port 8231, no MQTT")
    put(client, home, "folder", "Lamps are measured in lumen.")
    page.goto(f"{client.base}/#/chat/{home['chat']}")
    if not page.get_by_role("complementary", name="Session").is_visible():
        page.get_by_role("button", name="Session", exact=True).click()
    page.get_by_role("button", name="All memories").click()
    places = page.get_by_role("navigation", name="Places")
    expect(places.locator("[aria-current=true]")).to_contain_text("This chat")

    # The box. The fake model answers with what it is told.
    said = {
        "do": [
            {"do": "save", "place": "P1", "text": "The user likes using computers."},
            {"do": "forget", "name": first},
        ],
        "say": "Noted, and the tea is forgotten.",
    }
    box = page.get_by_role("textbox", name="Something to remember")
    box.fill(json.dumps(said))
    page.keyboard.press("Enter")
    told = page.locator(".tell-answer")
    expect(told).to_contain_text("Noted, and the tea is forgotten.")
    expect(told.get_by_role("listitem")).to_have_count(2)
    page.screenshot(path=SHOTS / "memories-told.png")
    told.get_by_role("listitem").nth(1).get_by_role("button", name="Undo").click()
    expect(told.get_by_role("listitem")).to_have_count(1)
    told.get_by_role("button", name="Move to…").click()
    page.get_by_role("menuitem", name="Move to Lamps").click()
    expect(told).to_contain_text("Lamps")

    # By hand.
    places.get_by_role("button", name="Lamps").click()
    here = page.get_by_role("list", name="Memories", exact=True)
    expect(here.get_by_role("listitem")).to_have_count(2)
    here.get_by_text("Lamps are measured in lumen.").click()
    here.get_by_role("textbox", name="Memory").fill("Lamps are measured in lux.")
    page.keyboard.press("Enter")
    expect(here).to_contain_text("in lux")
    page.get_by_role("button", name="Add a memory").click()
    here.get_by_role("textbox", name="Memory").fill("Bulbs are E27.")
    here.get_by_role("button", name="Save").click()
    expect(here.get_by_role("listitem")).to_have_count(3)
    here.get_by_role("listitem").last.get_by_role("button", name="More for").click()
    page.get_by_role("menuitem", name="Forget").click()
    expect(here.get_by_role("listitem")).to_have_count(2)
    page.locator(".memories-undo").filter(has_text="Forgotten").get_by_role("button", name="Undo").click()
    expect(here).to_contain_text("Bulbs are E27.")
    page.screenshot(path=SHOTS / "memories-wide.png")
    page.emulate_media(color_scheme="dark")
    page.screenshot(path=SHOTS / "memories-dark.png")

    # A level that is off keeps them.
    page.get_by_role("switch", name="Folders").click()
    expect(page.get_by_text("3 memories are kept")).to_be_visible()
    page.screenshot(path=SHOTS / "memories-off.png")
    page.get_by_role("switch", name="Folders").click()
    expect(here.get_by_role("listitem")).to_have_count(3)

    page.get_by_role("searchbox", name="Search the memories").fill("mqtt")
    expect(page.get_by_role("heading", name="1 found")).to_be_visible()
    page.get_by_role("searchbox", name="Search the memories").fill("")

    page.set_viewport_size({"width": 390, "height": 800})
    page.reload()
    expect(page.get_by_role("heading", name="Memories")).to_be_visible()
    expect(places).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    page.screenshot(path=SHOTS / "memories-390-dark.png")
    page.emulate_media(color_scheme="light")
    page.locator(".memories-body").evaluate("e => e.scrollTo(0, 400)")
    page.screenshot(path=SHOTS / "memories-390.png")
