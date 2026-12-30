"""The "Generated" view: what is being made, what waits, and the way to all that is finished. Forge is a stand-in."""

from __future__ import annotations

from .test_browser import SHOTS, browser, expect, page
from .test_browser_look import view as open_view
from .test_browser_plugin_ui import forge_on
from .test_plugins import forge, start, until

LONG = "a very long title of a picture that never fits into one line of the side panel, with a lighthouse"


def shoot(page, name: str) -> None:
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        page.wait_for_timeout(350)
        page.screenshot(path=SHOTS / f"generated-{name}-{scheme}.png")


def test_a_long_queue_is_slim_and_hides_nothing(page, client, forge_on, forge):
    client.call("PATCH", "/api/plugins/forge", {"settings": {"url": f"http://127.0.0.1:{forge.port}"}})
    chat = client.new_chat(title="Lighthouses")
    message = client.send(chat, "hello")
    extras = lambda: client.message(chat, message)["extras"]  # noqa: E731
    for n in range(3):
        start(client, message, f"finished {n}", "generate")
    until(lambda: all(e["status"] == "done" for e in extras()))
    start(client, message, "endless tower", "generate")
    until(lambda: forge.app.state.now)
    for n in range(12):
        start(client, message, f"{LONG} endless {n}" if n == 1 else f"endless waiting {n}", "generate")
    # What is made or waits does not count for how many are asked for.
    got = client.call("GET", f"/api/chats/{chat}/made?limit=2")
    assert [e["status"] for e in got["items"]].count("running") == 13 and got["more"]
    assert [e["status"] for e in got["items"]].count("done") == 2

    page.goto(f"{client.base}/#/chat/{chat}")
    page.get_by_role("button", name="Generated", exact=True).click()
    view = page.get_by_role("complementary", name="Generated")
    expect(view.locator(".finder")).to_have_count(1)
    expect(view.get_by_alt_text("How it looks so far")).to_be_visible()
    queue = view.get_by_role("region", name="Waiting")
    expect(queue.get_by_role("listitem")).to_have_count(5)
    assert all(row.bounding_box()["height"] <= 36 for row in queue.get_by_role("listitem").all())
    shoot(page, "queue")
    tall = view.locator(".finder").bounding_box()["height"]
    queue.get_by_role("button", name="Show all").click()
    expect(queue.get_by_role("listitem")).to_have_count(12)
    # What is at the top stays there while the rest scrolls below it.
    top = view.get_by_role("button", name="View all").bounding_box()["y"]
    view.locator(".page").evaluate("e => e.scrollTo(0, 260)")
    assert view.locator(".page").evaluate("e => e.scrollTop") > 100
    assert abs(view.get_by_role("button", name="View all").bounding_box()["y"] - top) <= 8
    shoot(page, "scrolled")
    view.locator(".page").evaluate("e => e.scrollTo(0, 0)")
    queue.get_by_role("button", name="Show fewer").click()

    # One that waits is taken out, and the large one stays as tall for the next.
    row = queue.get_by_role("listitem").first
    row.get_by_role("button", name="Stop").click()
    expect(queue.locator("header small")).to_have_text("11")
    view.locator(".made-now").get_by_role("button", name="Stop", exact=True).click()
    expect(queue.locator("header small")).to_have_text("10", timeout=15000)
    assert view.locator(".finder").bounding_box()["height"] == tall

    view.get_by_role("radio", name="Workspace").click()
    expect(queue.get_by_role("listitem").first).to_contain_text("Lighthouses")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(400)
    if not view.is_visible():
        open_view(page, "Generated")
    expect(view.locator(".finder")).to_be_visible()
    shoot(page, "phone")
    page.set_viewport_size({"width": 1600, "height": 900})
    view.get_by_role("button", name="View all").click()
    pictures = page.locator(".gallery-body img")
    expect(pictures.first).to_be_visible()
    page.screenshot(path=SHOTS / "generated-view-all.png")
    for e in extras():
        if e["status"] == "running":
            client.call("POST", f"/api/messages/{message}/extras/{e['id']}/stop")
