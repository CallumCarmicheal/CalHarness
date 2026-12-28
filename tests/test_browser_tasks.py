"""The view with all work in the background."""

from __future__ import annotations

import time

from .test_background import WORK, summing  # noqa: F401
from .test_browser import SHOTS, browser, expect, page  # noqa: F401
from .test_tasks import lacking
from .tool_helpers import fake_server  # noqa: F401


def test_the_view_of_tasks(summing, page):  # noqa: F811
    client = summing
    chat = client.new_chat()
    lacking(client, chat)
    client.call("PATCH", f"/api/chats/{chat}", {"title": "The lamps"})
    client.call("PATCH", "/api/settings", {"library_summaries": True})
    for name in ("one", "two"):
        client.call("POST", "/api/library", {"name": f"{name}.md", "text": f"About {name}. " * 60})
    page.goto(client.base)
    expect(
        page.get_by_role("button", name="The lamps", exact=True)
    ).to_be_visible()  # Before that the page may not listen to keys yet.
    page.keyboard.press("Control+Space")
    expect(page.get_by_role("combobox", name="Find anything")).to_be_focused()
    page.keyboard.type("tasks")
    page.keyboard.press("Enter")
    view = page.get_by_role("complementary", name="Tasks")
    waiting = view.get_by_role("region", name="Waiting")
    expect(waiting.get_by_role("listitem")).to_have_count(3)
    expect(waiting).to_contain_text("Goes on once CalHarness was quiet for a minute")
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "tasks.png")
    view.get_by_role("button", name="Leave out: Summary, one.md").click()
    expect(view.get_by_role("region", name="Left out")).to_contain_text("one.md")
    view.get_by_role("button", name="Start all now").click()
    done = view.get_by_role("region", name="Finished")
    expect(done.get_by_role("listitem")).to_have_count(2, timeout=20_000)
    expect(waiting).to_have_count(0)
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "tasks-done.png")
    done.get_by_role("button", name="The lamps").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("The lamps")
    client.call("PATCH", "/api/settings", {"library_summaries": False})
    view.get_by_role("button", name="Change that in the settings").click()
    expect(page.get_by_role("switch", name="Describe the files of the Library")).to_be_in_viewport()


def test_one_thought_summed_up_by_hand(client, page):  # noqa: F811
    chat = client.new_chat()
    client.send(chat, "think field")
    page.goto(f"{client.base}/#/chat/{chat}")
    page.locator(".thinking").click(button="right")
    page.screenshot(path=SHOTS / "thought-menu.png")
    page.get_by_role("menuitem", name="Summarise this thought").click()
    expect(page.locator(".thinking .summed")).to_be_visible(timeout=10_000)


def test_what_waits_for_the_user(client, page):  # noqa: F811
    client.call("PATCH", "/api/servers/user", {"enabled": True})
    page.goto(client.base)
    bell = page.get_by_role("button", name="Nothing waits for you")
    bell.click()
    panel = page.get_by_role("region", name="Waiting for you")
    expect(panel).to_contain_text("No chat has a question")
    page.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    chats = []
    for n, colour in enumerate(("lamp", "table")):
        chats.append(client.new_chat())
        client.call("PATCH", f"/api/chats/{chats[n]}", {"title": f"The {colour}"})
        client.send(
            chats[n],
            f'call user__ask_user {{"question": "Which colour for the {colour}?", "choices": ["Red", "Blue"]}}',
            wait=False,
        )
    end = time.time() + 10
    while sum(bool(c.get("waits_for")) for c in client.call("GET", "/api/chats")) < 2:
        assert time.time() < end
        time.sleep(0.05)
    page.reload()
    page.get_by_role("button", name="2 chats wait for you").click()
    expect(panel.get_by_role("listitem")).to_have_count(2)
    expect(panel).to_contain_text("Which colour for the lamp?")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "alerts.png")
    panel.get_by_role("button", name="The lamp").click()
    card = page.get_by_role("region", name="The model asks you")
    expect(card).to_be_in_viewport()
    card.get_by_label("Red").check()
    card.get_by_role("button", name="Send answer").click()
    expect(page.get_by_role("button", name="1 chat waits for you")).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 800})
    page.get_by_role("button", name="1 chat waits for you").click()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "alerts-390.png")
