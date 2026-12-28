"""The monitor page, the progress of reading, the line above what is new, the settings in the sidebar, and plain messages."""

from __future__ import annotations

import json

from playwright.sync_api import expect

from .test_browser import SHOTS, browser, choose_model, finished, last, page, say  # noqa: F401  (fixtures)
from .test_browser_look import settings, too_wide, view
from .test_monitor import EngineLog


def test_first_page(page, client):
    expect(page.get_by_role("heading", name="What would you like to do?")).to_be_visible()
    page.wait_for_timeout(700)
    page.screenshot(path=SHOTS / "first-light.png")
    page.get_by_role("button", name="Draw a chart").click()
    expect(page.get_by_role("textbox", name="Message")).to_have_value("Draw a chart of the planets by size")
    page.get_by_role("textbox", name="Message").fill("")
    say(page, "hello")
    finished(page, "You said: hello")
    page.keyboard.press("Alt+n")
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(700)
    page.screenshot(path=SHOTS / "first-dark.png")
    page.set_viewport_size({"width": 430, "height": 850})
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "first-430.png")
    assert too_wide(page, ".conversation") == []
    page.set_viewport_size({"width": 1600, "height": 900})
    page.locator(".recent button").click()
    finished(page, "You said: hello")


def test_monitor_page(page, client, tmp_path):
    client.served.app.state.api.monitor.hardware.power = lambda: 300.0
    log = EngineLog(tmp_path / "lm-studio")
    log.start(3, reused=9000)
    log.end(3, 12000, 3000, 800)
    say(page, "hold on " + "lighthouse " * 700)
    log.start(4, reused=100)
    log.progress(4, 1024, 0.5, 512)
    # The chat says how far it is, with the time that is left at this speed.
    expect(last(page).get_by_role("progressbar", name="Prompt read")).to_be_visible()
    expect(last(page)).to_contain_text("512 tokens/s")
    expect(last(page)).to_contain_text("left")
    expect(page.locator(".sidebar .spinner")).to_be_visible()
    page.screenshot(path=SHOTS / "reading.png")
    page.get_by_role("button", name="Monitor", exact=True).click()
    monitor = page.locator(".monitor")
    expect(monitor.get_by_role("status")).to_contain_text("Reading")
    expect(monitor.locator(".state")).to_contain_text("Reading the prompt")
    pill, dot = monitor.get_by_role("status").bounding_box(), monitor.locator(".monitor-head .pill i").bounding_box()
    assert (
        pill["height"] < 40
        and pill["width"] < 220
        and abs(dot["y"] + dot["height"] / 2 - pill["y"] - pill["height"] / 2) < 2
    )
    # What other programs ask looks different.
    log.start(90)
    log.progress(90, 40000, 0.5, 900)
    expect(monitor.locator(".state li.other")).to_contain_text("not CalHarness")
    expect(monitor.locator(".state li:not(.other)")).to_have_count(1)
    page.wait_for_timeout(400)
    expect(monitor.locator(".monitor-head .pill")).to_contain_text("50%")
    expect(monitor.locator("[data-tile=read] .number")).to_contain_text("tok/s")
    expect(monitor.locator("[data-tile=read]")).to_contain_text("of 82.0k tokens")
    page.screenshot(path=SHOTS / "monitor-reading.png")
    log.end(90, 80000, 80000, 10)
    expect(monitor.locator(".requests tbody tr")).to_have_count(3, timeout=12000)
    expect(monitor.locator(".requests tr.other")).to_have_count(2)
    expect(monitor.locator(".requests thead")).to_contain_text("Read tok/s")
    monitor.get_by_label("Also from other apps").uncheck()
    expect(monitor.locator(".requests tbody tr")).to_have_count(1)
    monitor.get_by_label("Also from other apps").check()
    expect(monitor.locator(".requests")).to_contain_text("Reply")
    expect(monitor.locator(".energy")).to_contain_text("Electricity for your replies")
    monitor.get_by_role("button", name="Set a price per kWh").click()
    field = page.get_by_role("dialog", name="Settings").get_by_label("Electricity price per kWh")
    expect(field).to_be_focused()
    field.fill("0.27")
    field.press("Enter")
    page.get_by_role("dialog", name="Settings").get_by_label("Currency").select_option("GBP")
    page.keyboard.press("Escape")
    expect(monitor.locator(".energy")).to_contain_text("£0.27 per kWh")
    expect(monitor.locator("[data-tile=cpu] .number")).to_contain_text("%")
    page.wait_for_timeout(5000)
    monitor.locator("[data-tile=cpu] .line").scroll_into_view_if_needed()
    box = monitor.locator("[data-tile=cpu] .line").bounding_box()
    page.mouse.move(box["x"] + box["width"] - 3, box["y"] + 20)
    expect(monitor.locator("[data-tile=cpu] .tip")).to_contain_text("%")
    page.screenshot(path=SHOTS / "monitor-light.png")
    monitor.get_by_label("Detailed").check()
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "monitor-dark.png")
    monitor.evaluate("e => e.scrollTo(0, 99999)")
    page.screenshot(path=SHOTS / "monitor-dark-2.png")
    programs = monitor.get_by_role("region", name="Memory by program")
    expect(programs.get_by_role("row", name="LM Studio")).to_be_visible(timeout=20000)
    # Both kinds of memory are a bar. A part says what it is, lights up its row, and can be picked like the row.
    ram = programs.get_by_role("group", name="Memory by program")
    ram.get_by_role("button", name="CalHarness:").hover()
    expect(ram.locator(".tip")).to_contain_text("CalHarness")
    expect(programs.locator("tr.lit")).to_contain_text("CalHarness")
    page.screenshot(path=SHOTS / "monitor-bars.png")
    ram.get_by_role("button", name="CalHarness:").click()
    expect(programs.locator("tr.process").first).to_be_visible()
    ram.get_by_role("button", name="CalHarness:").click()
    expect(programs.locator("tr.process")).to_have_count(0)
    programs.get_by_role("group", name="Show one program").get_by_role("button", name="CalHarness").click()
    expect(programs.locator("tr.process").first).to_be_visible()
    expect(monitor.locator("[data-tile=ram]")).to_contain_text("Memory · CalHarness")
    programs.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "monitor-programs-one.png")
    programs.get_by_role("button", name="All", exact=True).click()
    expect(monitor.locator("[data-tile=ram] h3")).to_have_text("Memory")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "monitor-programs.png")
    with page.expect_download() as download:
        monitor.get_by_role("button", name="Save snapshot").click()
    saved = json.loads(open(download.value.path(), encoding="utf-8").read())
    assert len(saved["requests"]) == 3 and saved["points"] and saved["hardware"]["cpu"]
    assert saved["programs"] and not any("path" in one for p in saved["programs"] for one in p["processes"])
    for width in (430, 1000):
        page.set_viewport_size({"width": width, "height": 850})
        page.wait_for_timeout(200)
        assert [b for b in too_wide(page, ".monitor") if "table-scroll" not in b] == []
        page.screenshot(path=SHOTS / f"monitor-{width}.png")
    page.reload()
    expect(page.locator(".monitor h2")).to_have_text("Monitor")
    page.set_viewport_size({"width": 1600, "height": 900})
    page.get_by_role("button", name="Hide chats").click()
    page.locator(".monitor").get_by_role("button", name="Show chats").click()
    page.locator(".chat-link").first.click()
    expect(page.locator("article")).to_have_count(2)


def away(page, minutes):
    page.evaluate(
        "m => { const all = JSON.parse(localStorage.seen); for (const s of Object.values(all)) s.at -= m * 60000; localStorage.seen = JSON.stringify(all); }",
        minutes,
    )


def test_line_above_what_is_new(page, client):
    say(page, "slow story")
    expect(last(page)).to_contain_text("lighthouse", ignore_case=True)
    page.wait_for_timeout(600)
    first = page.url
    page.keyboard.press("Alt+n")
    expect(page.locator("article")).to_have_count(0)
    expect(page.locator(".new-line")).to_have_count(0)
    chat = first.rsplit("/", 1)[1]
    expect(page.locator(".sidebar .spinner")).to_be_visible()
    client.wait(chat)
    expect(page.locator(".sidebar .spinner")).to_have_count(0)
    away(page, 4)
    page.locator(".chat-link").first.click()
    line = page.get_by_role("button", name="New since you were last here")
    expect(line).to_be_in_viewport()
    expect(line).to_contain_text("New · Seen 4 minutes ago")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "new-line.png")
    # A click takes it away for good, wherever the reader is.
    line.click()
    expect(line).to_have_count(0)
    page.keyboard.press("Alt+n")
    expect(page.locator("article")).to_have_count(0)
    page.locator(".chat-link").first.click()
    expect(page.locator("article")).to_have_count(2)
    page.wait_for_timeout(200)
    expect(line).to_have_count(0)
    # Read to the end, it is gone the next time.
    page.locator(".scroller").evaluate("e => e.scrollTo(0, e.scrollHeight)")
    page.wait_for_timeout(200)
    page.keyboard.press("Alt+n")
    expect(page.locator("article")).to_have_count(0)
    page.locator(".chat-link").first.click()
    expect(page.locator("article")).to_have_count(2)
    page.wait_for_timeout(200)
    expect(line).to_have_count(0)
    # Someone who was gone for only a moment sees no line.
    page.keyboard.press("Alt+n")
    client.send(chat, "a quick one")
    away(page, 2)
    page.locator(".chat-link").first.click()
    expect(page.locator("article")).to_have_count(4)
    page.wait_for_timeout(200)
    expect(line).to_have_count(0)
    # A whole new message gets the line above it.
    page.keyboard.press("Alt+n")
    client.send(chat, "written elsewhere")
    away(page, 3 * 1440)
    page.locator(".chat-link").first.click()
    expect(line).to_contain_text("Seen 3 days ago")
    # Read to the end, it goes by itself after a while.
    page.wait_for_timeout(3000)
    expect(line).to_be_visible()
    expect(line).to_have_count(0, timeout=12000)


def test_settings_in_the_sidebar(page, client):
    say(page, "hello")
    finished(page, "You said: hello")
    dialog = settings(page, "Message display")
    dialog.get_by_role("button", name="Move to the sidebar").click()
    expect(dialog).to_have_count(0)
    panel = page.get_by_role("complementary", name="Settings")
    expect(panel.get_by_label("Settings section")).to_have_value("Message display")
    expect(panel.get_by_role("heading", name="Message display")).to_be_in_viewport()
    # The chat is in view and follows at once.
    panel.get_by_label("Plain", exact=True).check()
    expect(page.locator("html")).to_have_attribute("data-plain-look", "tint")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "plain-tint.png")
    left = page.locator(".message.user .content").bounding_box()
    panel.get_by_label("Right", exact=True).check()
    panel.get_by_role("switch", name="Write “You” above them").click()
    for look in ("Accent bar", "Card", "Text only", "Soft glow"):
        panel.get_by_label(look, exact=True).check()
        page.screenshot(path=SHOTS / f"plain-right-{look.split()[0].lower()}.png")
    right = page.locator(".message.user .content").bounding_box()
    assert right["x"] > left["x"] + 200 and right["width"] < left["width"]
    panel.get_by_role("slider", name="Space around them").fill("60")
    assert page.locator(".message.user").evaluate("e => getComputedStyle(e).marginBottom") == "60px"
    panel.get_by_label("Settings section").select_option("Visual replies")
    expect(panel.get_by_role("heading", name="Visual replies")).to_be_in_viewport()
    panel.get_by_role("radio", name="Chat", exact=True).check()
    panel.get_by_label("Search settings").fill("steps")
    expect(panel.get_by_label("Tool steps per reply")).to_be_visible()
    assert too_wide(page, ".inspector") == []
    page.screenshot(path=SHOTS / "settings-docked.png")
    panel.get_by_role("button", name="Open in a large window").click()
    dialog = page.get_by_role("dialog", name="Settings")
    expect(dialog.get_by_role("radio", name="Current")).to_be_checked()
    expect(panel).to_have_count(0)
    dialog.get_by_role("button", name="Move to the sidebar").click()
    page.reload()
    expect(panel).to_be_visible()  # It stays there.
    page.get_by_role("toolbar", name="Right sidebar").get_by_role("button", name="Settings", exact=True).click()
    expect(panel).to_have_count(0)
