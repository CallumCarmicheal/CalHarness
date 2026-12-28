"""Pictures in replies: over the whole window, with a follow-up, and in live blocks."""

from __future__ import annotations

import re
from urllib.parse import quote

import pytest

from .fake_mcp import png
from .test_browser import SHOTS, browser, expect, finished, last, page, say  # noqa: F401
from .test_browser_live import show

COLOURS = [(200, 80, 60), (60, 120, 200), (90, 160, 90)]


@pytest.fixture
def pictures(client, tmp_path):
    folder = tmp_path / "output images"
    folder.mkdir()
    for i, colour in enumerate(COLOURS):
        (folder / f"{i}.png").write_bytes(png(colour, (1600, 2400)))
    client.call("PATCH", "/api/settings", {"image_folders": [str(folder)], "default_model": "fake-good"})
    return folder.as_posix()


def carousel(folder):
    slides = "\n".join(
        f't{i} = TextContent("Picture {i}", "large-heavy")\ni{i} = Image("Girl {i}", "{folder}/{i}.png")\ns{i} = [t{i}, i{i}]'
        for i in range(3)
    )
    return f"```openui\nroot = Card([c])\nc = Carousel([s0, s1, s2])\n{slides}\n```"


def test_a_picture_over_the_whole_window(page, client, pictures, requests):
    page.set_viewport_size({"width": 1400, "height": 900})
    show(page, client, carousel(pictures))
    images = last(page).locator(".openui-block img")
    expect(images).to_have_count(3)
    images.first.click()
    box = page.locator("dialog.spotlight")
    expect(box).to_contain_text("Girl 0")
    expect(box).to_contain_text("1 of 3 · 1600 × 2400 · 0.png")
    whole = box.locator(".stage-of-one img")
    assert whole.bounding_box()["height"] < 900
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "picture.png")
    # A click shows it at its real size, where it was clicked, and a second one fits it again.
    whole.click()
    expect(box.locator(".zoom")).to_have_text("100%")
    assert round(whole.bounding_box()["height"]) == 2400
    page.mouse.move(700, 400)
    page.mouse.down()
    before = whole.bounding_box()["y"]
    page.mouse.move(700, 300, steps=4)
    page.mouse.up()
    assert abs(whole.bounding_box()["y"] - before + 100) < 3
    expect(box.locator(".zoom")).to_have_text("100%")
    whole.click(position={"x": 800, "y": 1200})
    expect(box.locator(".zoom")).not_to_have_text("100%")
    page.mouse.wheel(0, -600)
    expect(box.locator(".zoom")).to_have_attribute("title", "Fit into the window (0)")
    # To the next one, by key and by the row of small ones.
    page.keyboard.press("ArrowRight")
    expect(box).to_contain_text("2 of 3")
    box.get_by_role("group", name="Pictures of this message").get_by_role("button").last.click()
    expect(box).to_contain_text("3 of 3")
    # The follow-up sends the file and what was typed.
    box.get_by_role("button", name="Follow up").click()
    box.get_by_label("Follow-up about this picture").fill("make her smile")
    page.screenshot(path=SHOTS / "picture-follow-up.png")
    page.keyboard.press("Escape")
    expect(box.get_by_role("button", name="Follow up")).to_be_visible()
    box.get_by_role("button", name="Follow up").click()
    expect(box.get_by_label("Follow-up about this picture")).to_have_value("make her smile")
    page.keyboard.press("Enter")
    expect(box).to_have_count(0)
    finished(page, "make her smile")
    sent = next(
        r["messages"][-1]["content"]
        for r in reversed(requests)
        if "make her smile" in str(r["messages"][-1]["content"])
    )
    assert any(p["type"] == "image_url" for p in sent) and "2.png" in str(sent)
    # Its own attachment opens the same way.
    page.locator("article.user .picture").last.click()
    expect(box).to_contain_text("2.png")
    page.keyboard.press("Escape")
    expect(box).to_have_count(0)
    # Attached to the message box in place of sent.
    images.first.click() if images.count() else page.locator(".openui-block img").first.click()
    box.get_by_role("button", name="Follow up").click()
    box.get_by_role("button", name="Attach to my message instead").click()
    expect(page.locator(".composer .attachments li")).to_have_count(1)
    page.set_viewport_size({"width": 390, "height": 800})
    page.locator(".openui-block img").first.click()
    box.get_by_role("button", name="Follow up").click()
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "picture-390.png")


def test_pictures_in_a_live_block(page, client, pictures, tmp_path):
    (tmp_path / "private.png").write_bytes(png())
    code = f"""```html-live
<img id="a" src="{pictures}/0.png" onerror="this.dataset.failed = 1" width="60">
<img id="b" src="/api/local-image?path={quote(pictures + "/1.png", safe="")}" onerror="this.dataset.failed = 1" width="60">
<div id="c" style="width: 60px; height: 60px; background: url('{pictures}/2.png') center / cover"></div>
<style>#d {{ width: 60px; height: 60px; background-image: url({pictures}/0.png); }}</style><div id="d"></div>
<div id="list"></div>
<img id="big" width="100">
<script>
for (const n of [0, 1, 2]) {{
  const img = new Image(60); img.src = `{pictures}/${{n}}.png`; img.className = "made"; list.append(img);
}}
list.insertAdjacentHTML("beforeend", `<img class="made" width="60" src="{pictures}/0.png">`);
list.onclick = (e) => {{ big.src = e.target.src; }};
</script>
```"""
    frame = show(page, client, code)
    drawn = "e => new Promise((done) => { const look = (n) => e.naturalWidth === 1600 ? done(true) : n ? setTimeout(look, 100, n - 1) : done(false); look(40); })"
    for img in ("#a", "#b"):
        assert frame.locator(img).evaluate(drawn), img
        assert frame.locator(img).get_attribute("data-failed") is None
    expect(frame.locator(".made")).to_have_count(4)
    for i in range(4):
        assert frame.locator(".made").nth(i).evaluate(drawn), i
    for box in ("#c", "#d"):
        expect(frame.locator(box)).to_have_css("background-image", re.compile("blob:"))
    page.wait_for_timeout(500)  # The chat follows the growing frame.
    frame.locator(".made").nth(1).click()
    assert frame.locator("#big").evaluate(drawn)
    page.screenshot(path=SHOTS / "live-pictures.png")
    # Not from a folder that was not opened, and nothing else from this app.
    frame = show(
        page,
        client,
        f"""```html-live
<img id="a" src="{(tmp_path / "private.png").as_posix()}" onerror="this.dataset.failed = 1"><img id="b" src="/api/settings" onerror="this.dataset.failed = 1">
```""",
    )
    expect(frame.locator("#a")).to_have_attribute("data-failed", "1")
    expect(frame.locator("#b")).to_have_attribute("data-failed", "1")
    expect(last(page).locator(".block-notice")).to_contain_text("Ask the model to fix it")
    page.problems.clear()  # The browser says what it refused.
