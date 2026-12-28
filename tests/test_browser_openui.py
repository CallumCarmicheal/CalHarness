"""OpenUI blocks, forms, links, local images and the context panel in a real browser."""

from __future__ import annotations

import struct
import zlib

import pytest
from playwright.sync_api import expect

from .conftest import path_of
from .test_browser import SHOTS, browser, finished, last, page, say  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def visual(client):
    client.call("PATCH", "/api/settings", {"ui_mode": "auto", "turn_context": True})


def png(path, rgb, size=(300, 200)):
    rows = (b"\0" + bytes(rgb) * size[0]) * size[1]
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    header = struct.pack(">IIBBBBB", *size, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    )


def block(page):
    return last(page).locator(".openui-block")


def test_table_and_carousel_render_live(page):
    say(page, "slow show laptops")
    expect(block(page)).to_contain_text("Three laptops")  # Before the reply is finished.
    expect(last(page)).to_have_attribute("aria-busy", "true")
    expect(last(page)).to_contain_text("Ask if you want more detail.", timeout=20000)
    finished(page, "Ask if you want more detail.")
    price = block(page).locator("td", has_text="$1,249")
    assert price.evaluate("e => getComputedStyle(e).textAlign") == "right"
    assert block(page).locator("td", has_text="Beta").evaluate("e => getComputedStyle(e).textAlign") != "right"
    page.screenshot(path=SHOTS / "openui-light.png")
    page.emulate_media(color_scheme="dark")
    page.screenshot(path=SHOTS / "openui-dark.png")
    block(page).hover()
    block(page).get_by_role("button", name="View code").click()
    expect(block(page).locator("pre")).to_contain_text("root = Card(")
    block(page).get_by_role("button", name="View result").click()
    block(page).get_by_text("Which one is best for travel?").click()
    finished(page, "You said: Which one is best for travel?")


def test_form_is_sent_and_survives_a_reload(page, client):
    say(page, "show trip")
    finished(page, "Plan a trip")
    block(page).get_by_role("button", name="Plan it").click()
    expect(page.locator("article")).to_have_count(2)  # A required field is empty.
    block(page).get_by_placeholder("City or country").fill("Rome")
    block(page).get_by_text("Relaxed").click()
    block(page).get_by_text("Museums").click()
    page.screenshot(path=SHOTS / "openui-form.png")
    expect(page.locator(".running-dot")).to_have_count(0)
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(500)  # OpenUI fades between themes.
    page.screenshot(path=SHOTS / "openui-form-dark.png")
    page.reload()
    expect(block(page).get_by_placeholder("City or country")).to_have_value("Rome")
    block(page).get_by_role("button", name="Plan it").click()
    finished(page, "You said: Plan my trip")
    sent = path_of(client.state(page.url.split("/")[-1]))[2]["parts"][-1]["text"]
    assert sent == "Plan my trip\n\n- Where to? Rome\n- Pace: Relaxed\n- Extras: Museums"
    page.screenshot(path=SHOTS / "openui-form-sent.png")


def test_links_show_where_they_go(page):
    say(page, "show trip")
    finished(page, "Plan a trip")
    block(page).get_by_role("button", name="Travel advice").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("https://example.com/advice")
    dialog.get_by_role("button", name="Cancel").click()
    block(page).get_by_role("button", name="Odd link").click()
    expect(page.locator(".toast")).to_contain_text("Only web addresses are allowed")


def test_problems_are_explained_and_never_blank(page, client):
    say(page, "show partial")
    finished(page, "This part is fine.")
    expect(block(page).locator(".block-notice")).to_contain_text("Some of this block could not be shown")
    page.screenshot(path=SHOTS / "openui-partial.png")
    for count, word in ((4, "broken"), (6, "blank")):
        say(page, f"show {word}")
        expect(page.locator("article")).to_have_count(count)
        finished(page, "This block could not be shown")
        expect(block(page).locator("pre")).to_be_visible()
    block(page).get_by_role("button", name="Ask the model to fix it").click()
    expect(page.locator("article")).to_have_count(8)
    request = path_of(client.wait(page.url.split("/")[-1]))[6]["parts"]
    assert "gone" in request[-1]["text"] and "root = Card([gone])" in request[-2]["text"]


def test_missing_and_wrong_fences(page):
    say(page, "show bare")
    finished(page, "No fence at all.")
    expect(block(page)).to_have_count(1)
    expect(block(page).locator("pre")).to_have_count(0)
    say(page, "show mislabelled")
    finished(page, "Wrong label.")
    expect(block(page)).to_have_count(1)


def test_charts_in_tabs(page):
    say(page, "show charts")
    finished(page, "Sales")
    for tab in ("Bars", "Line", "Pie"):
        block(page).get_by_role("tab", name=tab).click()
        chart = block(page).get_by_role("tabpanel").locator("svg").first
        expect(chart).to_be_visible()
        assert chart.bounding_box()["width"] > 100
        page.wait_for_timeout(700)  # The drawing animation.
        page.screenshot(path=SHOTS / f"openui-chart-{tab.lower()}.png")


def test_images_from_disk(page, client, tmp_path):
    folder = tmp_path / "My Pictures"
    folder.mkdir()
    for i, colour in enumerate([(200, 80, 60), (60, 120, 200), (70, 160, 90)], 1):
        png(folder / f"photo ({i}).png", colour)
    client.call("PATCH", "/api/settings", {"image_folders": [str(folder)]})
    paths = "|".join((folder / f"photo ({i}).png").as_posix() for i in (1, 2, 3))
    say(page, f"show pictures {paths}")
    expect(last(page)).to_have_attribute("aria-busy", "false")
    expect(block(page).locator("img")).to_have_count(3)
    page.wait_for_function("[...document.querySelectorAll('.openui-block img')].every(i => i.naturalWidth === 300)")
    page.screenshot(path=SHOTS / "openui-local-images.png")


def test_context_panel(page, client):
    client.call("PATCH", "/api/settings", {"system_prompt": "Be brief."})
    say(page, "one")
    finished(page, "You said: one")
    page.get_by_role("button", name="What the model sees").click()
    dialog = page.get_by_role("dialog")
    part = dialog.locator(".piece")
    expect(part).to_contain_text("You said: one")  # The newest part is shown first.
    expect(dialog).to_contain_text("The fixed start is the same as last time")
    dialog.locator(".pieces").get_by_role("button", name="Your system prompt").click()
    expect(part).to_contain_text("Be brief.")
    page.keyboard.press("ArrowDown")
    expect(part).to_contain_text("Date and time:")
    expect(part.locator("header")).to_contain_text("Added by CalHarness")
    dialog.locator(".map button").first.hover()
    expect(dialog.locator(".tip")).to_contain_text("App basics")
    page.screenshot(path=SHOTS / "context-panel.png")
    dialog.get_by_label("Search the request").fill("be brief")
    expect(dialog.locator("[data-piece]")).to_have_count(1)
    dialog.get_by_label("Search the request").fill("")
    dialog.get_by_role("button", name="Replies").first.click()
    expect(dialog.locator("[data-piece]")).to_have_count(1)
    part.get_by_label("Exactly as sent").check()
    expect(part).to_contain_text('"role": "assistant"')
    dialog.get_by_role("button", name="Close").click()
    page.get_by_role("button", name="Chat settings").click()
    page.get_by_label("Visual replies").select_option("off")
    expect(page.get_by_text("Only in this chat")).to_be_visible()
    say(page, "two")
    finished(page, "Changed since the last reply: OpenUI instructions")


def test_code_between_three_quotes_is_shown(page):
    say(page, "show two languages")
    box = block(page)
    expect(box.locator(".code-block")).to_have_count(2)
    expect(box.locator(".code-block").first).to_contain_text('return f"{name} is {age} years old"')
    expect(box).to_contain_text("Show an async example in both")
    expect(page.locator(".block-notice")).to_have_count(0)
    page.screenshot(path=SHOTS / "openui-code.png")


def test_grids_hold_anything(page):
    say(page, "show nested grid")
    box = block(page)
    expect(box.locator(".ui-grid")).to_have_count(3)
    expect(page.locator(".block-notice")).to_have_count(0)
    first, second = box.get_by_text("North", exact=True).first, box.get_by_text("South", exact=True).first
    page.wait_for_timeout(600)
    # Both at once: the page can still scroll between two questions.
    at = box.evaluate(
        "b => ['North', 'South'].map((name) => [...b.querySelectorAll('*')].find((e) => !e.children.length && e.textContent.trim() === name).getBoundingClientRect()).map((r) => [r.x, r.y])"
    )
    assert abs(at[0][1] - at[1][1]) < 3 and at[0][0] < at[1][0]
    codes = box.locator(".code-block")
    expect(codes.nth(1)).to_be_visible()  # They are loaded when they are needed.
    tops = codes.evaluate_all("all => all.slice(0, 2).map((e) => e.getBoundingClientRect().y)")
    assert abs(tops[0] - tops[1]) < 3
    expect(codes.nth(1)).to_contain_text("`Hello, ${name}!`")
    page.screenshot(path=SHOTS / "openui-grid.png")
    codes.nth(1).scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "openui-grid-2.png")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(500)
    assert first.bounding_box()["y"] < second.bounding_box()["y"] - 50  # Below each other when there is no room.
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=SHOTS / "openui-grid-390.png")


def test_a_guide_the_model_viewed(page, client):
    client.call("PATCH", "/api/settings", {"ui_mode": "auto"})
    client.call("PATCH", "/api/servers/guides", {"enabled": True})
    say(page, 'call guides__read {"topics": ["visual-charts"]}')
    line = page.get_by_role("region", name="Tool call: read").get_by_role("button").first
    expect(line).to_have_text("Model viewed guide: visual-charts", timeout=15000)
    line.click()
    expect(page.get_by_text("Result", exact=True).first).to_be_visible()
    page.screenshot(path=SHOTS / "guide.png")


def test_an_icon_by_its_name(page, client):
    chat = client.new_chat()
    message = client.send(chat, "plans")
    lines = [
        "root = Card([plans])",
        "plans = CompositeCardBlock([pro])",
        'pro = CompositeCardItem("pro", IconText("sparkles", "soft", "m", "Pro", "Most popular"), [TagBlock(["API access"])], {price: BoldText("text", "$29"), button: Button("Choose Pro", null, "primary")})',
    ]
    client.call("PATCH", f"/api/messages/{message}", {"texts": {"0": "```openui\n" + "\n".join(lines) + "\n```"}})
    page.goto(f"{client.base}/#/chat/{chat}")
    shown = page.locator(".openui-block")
    expect(shown.get_by_text("Most popular")).to_be_visible()
    expect(shown.locator("svg").first).to_be_visible()
    page.wait_for_timeout(500)
    expect(page.locator(".block-notice")).to_have_count(0)
    page.screenshot(path=SHOTS / "openui-icon.png")
    shown.hover()
    shown.get_by_role("button", name="View code").click()
    expect(shown.locator(".code-block")).to_contain_text('IconText("sparkles"')  # As the model wrote it.
    shown.get_by_role("button", name="Copy code").click()
    assert page.evaluate("navigator.clipboard.readText()").splitlines() == lines
    page.mouse.move(5, 5)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "openui-view-code.png")
