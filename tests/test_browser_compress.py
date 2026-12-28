"""Compressing a picture where it is looked at, and in the settings."""

from __future__ import annotations

from .test_browser import SHOTS, browser, expect, page  # noqa: F401
from .test_compress import as_made, drawn, used
from .test_picture_info import TEXT


def test_compress_in_the_viewer_and_the_library(page, client):
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    part, chat = used(client, drawn(parameters=TEXT))
    page.set_viewport_size({"width": 1500, "height": 1000})
    page.goto(f"{client.base}/#/chat/{chat}")
    if not page.locator(".message img").count():
        page.locator(".chat-link").first.click()
    page.locator(".message .picture img, .message img").first.click()
    viewer = page.locator("dialog.spotlight")
    expect(viewer.locator("> header small")).to_contain_text("KB")
    viewer.get_by_role("button", name="Compress").click()
    expect(viewer.locator("> header small")).to_contain_text("compressed")
    expect(viewer.get_by_role("status")).to_contain_text("is now")
    page.screenshot(path=SHOTS / "compress-viewer.png")
    expect(viewer.get_by_role("button", name="Compress")).to_have_count(0)
    expect(viewer.get_by_role("link", name="Save the picture")).to_have_attribute("download", "fox.jpg")
    assert client.call("GET", f"{part['url']}/file")["compressed"]
    page.keyboard.press("Escape")

    other, _ = used(client, drawn(seed=5))
    page.reload()
    page.get_by_role("button", name="Library", exact=True).click()
    panel = page.get_by_role("complementary", name="Library")
    folder = panel.get_by_role("button", name="Attachments").first
    folder.click()
    menus = panel.get_by_role("button", name="More for fox")
    expect(menus).to_have_count(2)
    offered = 0
    for n in range(2):
        menus.nth(n).click()
        item = page.get_by_role("menuitem", name="Compress")
        if item.count():
            offered += 1
            page.screenshot(path=SHOTS / "compress-menu.png")
            item.click()
            page.wait_for_function(
                "async (u) => (await (await fetch(u)).json()).compressed", arg=f"{other['url']}/file"
            )
        else:
            page.keyboard.press("Escape")
    assert offered == 1


def test_settings(page, client):
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    as_made(client, used(client, drawn(seed=1))[0], used(client, drawn(seed=2))[0])
    page.set_viewport_size({"width": 1300, "height": 900})
    page.goto(client.base)
    page.get_by_role("button", name="Settings", exact=True).first.click()
    switch = page.get_by_role("checkbox", name="Compress made pictures").or_(
        page.get_by_role("switch", name="Compress made pictures")
    )
    expect(switch).not_to_be_checked()
    expect(page.get_by_text("2 pictures still are PNGs")).to_be_visible()
    page.get_by_role("button", name="Compress them now").click()
    expect(page.get_by_text("2 pictures compressed")).to_be_visible()
    page.get_by_text("Compress made pictures").click()
    expect(page.get_by_label("Hours until then")).to_have_value("24")
    page.get_by_text("Quality of compressed pictures").scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "compress-settings.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.screenshot(path=SHOTS / "compress-settings-phone.png")
