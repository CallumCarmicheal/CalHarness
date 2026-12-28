"""All pictures over the page, and the viewer on a phone. All pictures are drawn here."""

from __future__ import annotations

import re
import time

from .test_browser import SHOTS, browser, expect, last, page, say  # noqa: F401  (fixtures)
from .test_browser_hold import finger, phone  # noqa: F401
from .test_compress import drawn
from .test_gallery import SAID, put

SIZES = [(360, 480), (800, 300), (480, 480), (300, 520), (640, 400), (360, 480), (520, 300), (480, 640)]


def fill(client):
    for n, size in enumerate(SIZES):
        put(
            client,
            f"Picture {n}.png",
            drawn(size, seed=n, parameters=SAID.replace("cliff", f"cliff number{n}")),
            "Cars" if n % 2 else "",
        )
    until = time.time() + 15  # Their prompts are read in the background, and the search looks there.
    while not all(i["made"] for i in client.call("GET", "/api/library/pictures")["items"]) and time.time() < until:
        time.sleep(0.2)


def opened(page, client):  # noqa: F811
    page.evaluate("localStorage.setItem('pictures-of', 'library')")
    page.goto(f"{client.base}/#/pictures")
    page.reload()
    expect(page.locator(".tiles > button")).to_have_count(len(SIZES))
    return page.locator("dialog.spotlight")


def test_all_pictures_over_the_page(page, client):  # noqa: F811
    fill(client)
    page.set_viewport_size({"width": 1500, "height": 950})
    page.get_by_role("button", name="Library", exact=True).first.click()
    page.get_by_role("button", name="All pictures").click()
    tiles = page.locator(".tiles > button")
    expect(tiles).to_have_count(8)
    expect(page.get_by_role("radio", name="Library")).to_be_checked()
    expect(page.get_by_role("heading", name="Today")).to_be_visible()
    # Whole pictures in rows, nothing beside the page.
    page.wait_for_timeout(500)
    for n in range(8):
        box, (w, h) = tiles.nth(n).bounding_box(), SIZES[7 - n]
        assert abs(box["width"] / box["height"] - w / h) < 0.03
    assert all("/small" in src for src in page.locator(".tiles img").evaluate_all("all => all.map(i => i.currentSrc)"))
    page.screenshot(path=SHOTS / "gallery.png")
    high = tiles.first.bounding_box()["height"]
    page.get_by_role("slider", name="Size of the pictures").fill("360")
    assert tiles.first.bounding_box()["height"] > high * 1.2
    page.get_by_role("slider", name="Size of the pictures").fill("220")
    page.get_by_role("radio", name="Folder", exact=True).check()
    expect(page.locator(".gallery h3")).to_have_text(["Cars4", "Library4"])
    page.get_by_role("searchbox", name="Search the pictures").fill("number3")
    expect(tiles).to_have_count(1)
    page.get_by_role("searchbox", name="Search the pictures").fill("")
    expect(tiles).to_have_count(8)
    # Large, with how it was made beside it.
    page.get_by_role("button", name="Open Picture 3.png").click()
    box = page.locator("dialog.spotlight")
    info = box.get_by_role("complementary", name="About this picture")
    expect(info.get_by_role("region", name="Prompt")).to_contain_text("a red car on a cliff number3")
    expect(info.get_by_role("region", name="Settings")).to_contain_text("Euler")
    kept = info.get_by_role("region", name="Kept out")
    expect(kept.locator(".story")).to_have_count(0)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "gallery-large.png")
    kept.get_by_role("button", name="Kept out").first.click()
    expect(kept.locator(".story")).to_have_text("blurry")
    page.keyboard.press("ArrowRight")
    expect(box).to_contain_text("Picture 1.png")
    expect(kept.locator(".story")).to_have_text("blurry")  # It stays as it was left.
    page.keyboard.press("i")
    expect(info).to_have_count(0)
    # Deleted, the next one takes its place, here and on the page.
    box.get_by_role("button", name="Delete the picture").click()
    page.get_by_role("dialog", name="Delete this picture?").get_by_role("button", name="Delete", exact=True).click()
    expect(box).not_to_contain_text("Picture 1.png")
    assert client.call("GET", "/api/library/pictures")["all"] == 7
    page.keyboard.press("Escape")
    expect(box).to_have_count(0)
    expect(tiles).to_have_count(7)
    # The menu of a tile, and into the message box.
    tiles.first.click(button="right")
    expect(page.get_by_role("menu")).to_contain_text("Show in the Library")
    page.keyboard.press("Escape")
    tiles.first.click()
    box.get_by_role("button", name="Attach to your message").click()
    expect(page.locator(".composer .attachments li")).to_have_count(1)
    expect(page.locator(".gallery")).to_have_count(0)


def test_more_come_while_scrolling(page, client):  # noqa: F811
    for n in range(130):
        put(client, f"{n}.png", drawn((60, 80), seed=n))
    page.evaluate("localStorage.setItem('pictures-of', 'library')")
    page.goto(f"{client.base}/#/pictures")
    tiles = page.locator(".tiles > button")
    expect(page.locator(".gallery h2")).to_contain_text("130")
    page.locator(".gallery-end").scroll_into_view_if_needed()
    expect(tiles).to_have_count(130)
    expect(page.locator(".gallery-end")).to_have_text("")


def test_swiping_on_a_phone(phone, client):  # noqa: F811
    fill(client)
    box = opened(phone, client)
    phone.wait_for_timeout(500)
    phone.screenshot(path=SHOTS / "gallery-390.png")
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    phone.get_by_role("button", name="Open Picture 5.png").tap()
    title, stage = box.locator("header b"), box.locator(".stage-of-one")
    expect(title).to_have_text("Picture 5.png")
    # The picture has the room: what is known is folded away, and Follow up is no larger than its neighbours.
    expect(box.get_by_role("complementary")).to_have_count(0)
    phone.wait_for_timeout(400)
    phone.screenshot(path=SHOTS / "viewer-390.png")
    assert stage.bounding_box()["height"] > 844 * 0.68 and stage.bounding_box()["width"] == 390

    def swipe(x, y=0, let_go=True, steps=8):
        finger(phone, "Start", (195, 350))
        for n in range(1, steps + 1):
            finger(phone, "Move", (195 + x * n / steps, 350 + y * n / steps))
            phone.wait_for_timeout(16)
        if let_go:
            finger(phone, "End")
            phone.wait_for_timeout(350)

    swipe(-160)
    expect(title).to_have_text("Picture 4.png")
    swipe(160)
    expect(title).to_have_text("Picture 5.png")
    swipe(-24, steps=20)  # Not far enough.
    expect(title).to_have_text("Picture 5.png")
    assert "translate(0px, 0px)" in box.locator(".stage-of-one img").first.get_attribute("style")
    swipe(-120, let_go=False)
    phone.screenshot(path=SHOTS / "viewer-swipe-390.png")
    finger(phone, "End")
    phone.wait_for_timeout(350)
    expect(title).to_have_text("Picture 4.png")
    # A tap leaves only the picture, two make it large, and then a finger moves it.
    at = lambda: (195, 350)  # noqa: E731

    def tap():
        finger(phone, "Start", at())
        finger(phone, "End")
        phone.wait_for_timeout(60)

    tap()
    expect(box.locator("header")).to_be_hidden()
    phone.wait_for_timeout(350)
    tap()
    expect(box.locator("header")).to_be_visible()
    phone.wait_for_timeout(350)
    tap()
    tap()
    expect(stage).to_have_class(re.compile("large"))
    swipe(-100)
    expect(title).to_have_text("Picture 4.png")
    tap()
    tap()
    expect(stage).not_to_have_class(re.compile("large"))
    # What is known comes from below, and stays for the next one.
    box.get_by_role("button", name="About this picture").tap()
    box.get_by_role("button", name="Prompt", exact=False).first.tap()
    expect(box.get_by_role("region", name="Prompt")).to_contain_text("cliff number4")
    box.get_by_role("button", name="More", exact=True).tap()
    phone.wait_for_timeout(300)
    phone.screenshot(path=SHOTS / "viewer-info-390.png")
    assert (
        min(
            b.bounding_box()["height"]
            for b in box.locator(".picture-tools button:visible, .picture-tools a:visible").all()
        )
        >= 42
    )
    swipe(-160)
    expect(box.get_by_role("region", name="Prompt")).to_contain_text("cliff number3")
    box.get_by_role("button", name="About this picture").tap()
    # Down closes it.
    swipe(0, 220)
    expect(box).to_have_count(0)
    expect(phone.locator(".gallery")).to_be_visible()


def test_follow_up_from_the_page(page, client):  # noqa: F811
    put(client, "one.png", drawn())
    say(page, "hello")
    expect(last(page)).to_be_visible()
    chat = page.url
    page.evaluate("localStorage.setItem('pictures-of', 'library')")
    page.evaluate("location.hash = '/pictures'")
    page.locator(".tiles > button").click()
    box = page.locator("dialog.spotlight")
    box.get_by_role("button", name="Follow up").click()
    box.get_by_label("Follow-up about this picture").fill("what is this?")
    page.keyboard.press("Enter")
    expect(page.locator("article.user").last).to_contain_text("what is this?")
    assert page.url == chat and page.locator("article.user .picture").count() == 1
