"""Drives the built app in Chromium. Screenshots go to test-output/."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from . import guard
from .conftest import MAIL, PASSWORD, Client
from .fake_lmstudio import STORY

SHOTS = Path(__file__).parent.parent / "test-output"


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        installed = Path(p.chromium.executable_path).exists()
        b = p.chromium.launch(
            channel=None if installed else "msedge",
            env={**os.environ, **guard.HOME},
            # Nothing but this computer is found, also when a page asks for more by mistake.
            args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE *.localhost, EXCLUDE 127.0.0.1"],
        )  # Edge comes with Windows.
        yield b
        b.close()


@pytest.fixture
def page(browser, client):
    SHOTS.mkdir(exist_ok=True)
    context = browser.new_context(viewport={"width": 1600, "height": 900}, color_scheme="light")
    context.grant_permissions(["clipboard-read", "clipboard-write"], origin=client.base)
    enter(context, client)
    page = context.new_page()
    page.set_default_timeout(8000)
    outside, problems = [], []
    page.on("request", lambda r: None if r.url.startswith((client.base, "data:", "blob:")) else outside.append(r.url))
    page.on(
        "console",
        lambda m: (
            problems.append(f"{m.text} {m.location.get('url', '')}")
            if m.type == "error" and "400 (Bad Request)" not in m.text and "423 (Locked)" not in m.text
            else None
        ),
    )  # A refusal the user is shown.
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.problems, page.outside = problems, outside
    page.goto(client.base)
    choose_model(page, "fake-good")
    yield page
    page.unroute_all(behavior="ignoreErrors")  # A request may still be on its way.
    context.close()
    assert outside == [], "the app contacted another host"
    assert problems == []


def enter(context, client, login=MAIL):
    """Signs a browser in, with a session of its own."""
    own = Client(int(client.base.rsplit(":", 1)[1]))
    own.call("POST", "/api/session", {"login": login, "password": PASSWORD})
    context.add_cookies(
        [{"name": name, "value": value, "url": client.base} for name, value in own.http.cookies.items()]
    )


def choose_model(page, name: str):
    page.get_by_role("button", name="Model: ").click()
    page.get_by_role("combobox", name="Search models").fill(name)
    expect(
        page.get_by_role("option").filter(has_text=name).first
    ).to_be_visible()  # The models may still be on their way.
    page.keyboard.press("Enter")


def say(page, text: str):
    page.get_by_role("textbox", name="Message").fill(text)
    page.keyboard.press("Enter")


def last(page):
    return page.locator("article").last


def finished(page, text: str):
    expect(last(page)).to_contain_text(text)
    expect(last(page)).to_have_attribute("aria-busy", "false")


def test_markdown_in_both_themes(page):
    say(page, "markdown please")
    finished(page, "Second point")
    expect(last(page).locator("table")).to_contain_text("1249")
    expect(last(page).locator(".model-name")).to_have_text("fake-good")
    say(page, "think tag")
    finished(page, "You said: think tag")
    last(page).get_by_text("Thought for").click()
    expect(last(page)).to_contain_text("Tagged thoughts here.")
    page.screenshot(path=SHOTS / "chat-light.png")
    page.emulate_media(color_scheme="dark")
    page.screenshot(path=SHOTS / "chat-dark.png")
    page.set_viewport_size({"width": 3840, "height": 1080})
    page.screenshot(path=SHOTS / "chat-ultrawide.png")
    expect(page.get_by_role("navigation", name="Chats")).to_contain_text("markdown please")


def test_versions_edit_and_reload(page):
    say(page, "one")
    finished(page, "You said: one")
    last(page).get_by_role("button", name="Regenerate", exact=True).click()
    expect(last(page)).to_contain_text("2/2")
    finished(page, "You said: one")

    last(page).get_by_role("button", name="Edit").click()
    page.get_by_label("Message text").fill("My own **words**")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(last(page).locator("strong")).to_have_text("words")

    page.get_by_role("button", name="Previous version").click()
    expect(last(page)).to_contain_text("You said: one")
    page.reload()
    expect(last(page)).to_contain_text("1/2")
    page.get_by_role("button", name="Next version").click()
    expect(last(page)).to_contain_text("My own words")

    page.keyboard.press("Alt+ArrowUp")
    page.get_by_label("Message text").fill("uno")
    page.screenshot(path=SHOTS / "editing.png")
    page.get_by_role("button", name="Save and regenerate").click()
    finished(page, "You said: uno")
    page.locator("article").first.get_by_role("button", name="Previous version").click()
    expect(last(page)).to_contain_text("My own words")


def test_stop_continue_and_undo(page):
    say(page, "slow story")
    expect(last(page)).to_contain_text("lighthouse keeper")
    page.keyboard.press("Escape")
    expect(last(page)).to_contain_text("You stopped this reply")
    page.screenshot(path=SHOTS / "stopped.png")
    partial = last(page).locator(".content p").inner_text()
    last(page).get_by_role("button", name="Continue", exact=True).click()
    expect(last(page).locator(".content p")).to_have_text(STORY, timeout=20000)
    last(page).get_by_role("button", name="Undo continue").click()
    expect(last(page).locator(".content p")).to_have_text(partial)


def test_reload_during_a_reply(page):
    say(page, "slow story")
    expect(last(page)).to_contain_text("lighthouse keeper")
    page.reload()
    expect(last(page)).to_have_attribute("aria-busy", "true")
    expect(last(page).locator(".content p")).to_have_text(STORY, timeout=20000)


def test_scrolling_up_is_respected(page):
    page.set_viewport_size({"width": 900, "height": 420})
    say(page, "slow count")
    expect(last(page)).to_contain_text("150 ", timeout=20000)
    scroller = page.locator(".scroller")
    page.set_viewport_size({"width": 500, "height": 360})
    expect(last(page)).to_contain_text("170 ", timeout=20000)
    expect(page.get_by_role("button", name="Hide chats")).to_have_count(0)  # Both would lie over the chat.
    if page.get_by_role("button", name="Close sidebar").count():
        page.get_by_role("button", name="Close sidebar").click()
    scroller.hover()
    page.mouse.wheel(0, -2000)
    expect(page.get_by_role("button", name="Jump to latest")).to_be_visible()
    top = scroller.evaluate("e => e.scrollTop")
    expect(last(page)).to_contain_text("200 ", timeout=20000)
    assert scroller.evaluate("e => e.scrollTop") == top
    page.get_by_role("button", name="Jump to latest").click()
    assert scroller.evaluate("e => e.scrollHeight - e.scrollTop - e.clientHeight") < 60
    page.keyboard.press("Escape")


def test_other_model_delete_branch_and_chats(page):
    say(page, "one")
    finished(page, "You said: one")
    last(page).get_by_role("button", name="Regenerate with another model").click()
    page.screenshot(path=SHOTS / "model-menu.png")
    page.get_by_role("menuitem", name="Fake Empty").click()
    expect(last(page).locator(".model-name")).to_have_text("fake-empty")
    last(page).get_by_role("button", name="Branch into a new chat").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("one (branch)")
    last(page).get_by_role("button", name="Delete", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.locator("article")).to_have_count(1)
    page.get_by_role("button", name="Delete one (branch)").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete").click()
    expect(page.locator(".sidebar li:not(.group-name)")).to_have_count(1)


def test_deleting_one_message_or_all_after_it(page):
    for _n, text in enumerate(("one", "two", "three")):
        say(page, text)
        finished(page, f"You said: {text}")
    ask = page.get_by_role("dialog", name="Delete this message?")
    remove = lambda n: page.locator("article").nth(n).get_by_role("button", name="Delete", exact=True).click()  # noqa: E731
    remove(1)
    expect(ask.get_by_role("switch")).not_to_be_checked()
    expect(ask).to_contain_text("the 4 messages after it stay")
    page.screenshot(path=SHOTS / "delete-one.png")
    ask.get_by_role("button", name="Delete", exact=True).click()
    expect(page.locator("article")).to_have_count(5)
    remove(2)
    ask.get_by_text("Also delete everything after it").click()
    expect(ask.get_by_role("alert")).to_contain_text(
        "This deletes this message and everything after it, in every version."
    )
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "delete-after.png")
    ask.get_by_role("button", name="Delete everything…").click()
    sure = page.get_by_role("dialog", name="Really delete 3 messages?")
    expect(
        sure.get_by_role("button", name="Yes, delete 3 messages")
    ).not_to_be_focused()  # Enter alone deletes nothing.
    page.screenshot(path=SHOTS / "delete-sure.png")
    sure.get_by_role("button", name="Go back").click()
    expect(ask.get_by_role("switch")).to_be_checked()
    expect(page.locator("article")).to_have_count(5)
    ask.get_by_role("button", name="Delete everything…").click()
    sure.get_by_role("button", name="Yes, delete 3 messages").click()
    expect(page.locator("article")).to_have_count(2)
    remove(1)
    expect(ask.get_by_role("switch")).to_have_count(0)  # Nothing is after it.


def test_raw_html_and_bad_links_are_inert(page):
    say(page, "<img src=x onerror=alert(1)> [bad](javascript:alert(1)) <script>alert(2)</script>")
    finished(page, "onerror")
    assert last(page).locator("img, script").count() == 0
    assert not re.search("javascript", last(page).locator("a").first.get_attribute("href") or "")


def test_errors_and_settings(page, client):
    say(page, "too long")
    expect(last(page).get_by_role("alert")).to_contain_text("no longer fits")
    page.get_by_role("button", name="Chat settings").click()
    page.get_by_role("spinbutton", name="Temperature").fill("0.3")
    page.screenshot(path=SHOTS / "chat-settings.png")
    page.keyboard.press("Tab")  # Saved when the field is left.
    expect(page.locator("[data-section=Sampling] .level")).to_contain_text("By default: The model server's values")
    # Boxes for numbers take nothing else, and stay in their range. The bar does the same by dragging.
    chat = page.url.rsplit("/", 1)[1]
    sampling = lambda: client.state(chat)["chat"]["sampling"]  # noqa: E731
    box, bar = page.get_by_role("spinbutton", name="Top P"), page.get_by_role("slider", name="Drag to set: Top P")
    box.press_sequentially("abe7-")
    expect(box).to_have_value("7")
    page.keyboard.press("Tab")
    expect(box).to_have_value("1")
    expect(bar).to_have_value("1")
    at = bar.bounding_box()
    page.mouse.move(at["x"] + at["width"] - 8, at["y"] + at["height"] / 2)
    page.mouse.down()
    page.mouse.move(at["x"] + at["width"] / 2, at["y"] + at["height"] / 2, steps=5)
    assert sampling()["top_p"] == 1  # Saved when it is let go.
    page.mouse.up()
    expect(box).not_to_have_value("1")
    page.wait_for_timeout(300)
    assert 0.45 <= sampling()["top_p"] <= 0.55
    page.get_by_role("spinbutton", name="Top K").fill("12.7")
    page.keyboard.press("Tab")
    expect(page.get_by_role("spinbutton", name="Top K")).to_have_value("13")
    page.screenshot(path=SHOTS / "sampling.png")
    page.get_by_role("button", name="Clear Top P").click()
    expect(box).to_have_value("")
    page.wait_for_timeout(300)
    assert sampling() == {"temperature": 0.3, "top_k": 13}
    page.get_by_role("button", name="Settings", exact=True).click()
    page.get_by_label(re.compile("^Address(?! of)")).press_sequentially(" nowhere")
    page.get_by_label(re.compile("^Address(?! of)")).fill("nowhere")
    page.keyboard.press("Tab")
    expect(page.get_by_text("This must start with http://")).to_be_visible()
    dialog = page.get_by_role("dialog", name="Settings")
    dialog.get_by_role("radio", name="Chat", exact=True).check()
    dialog.get_by_role("radio", name="Defaults").check()
    page.get_by_role("dialog", name="Settings").get_by_role(
        "spinbutton", name="Temperature"
    ).scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "sampling-window.png")
    dialog.get_by_role("radio", name="General", exact=True).check()
    page.get_by_label(re.compile("^Address(?! of)")).fill("http://127.0.0.1:9/v1")
    page.keyboard.press("Escape")  # Closing saves what was typed.
    expect(page.locator(".banner")).to_contain_text("not reachable")
    page.screenshot(path=SHOTS / "disconnected.png")
    # A line above the user says it, and beside the gear there is only the light.
    side, foot = page.locator(".sidebar"), page.locator(".sidebar > footer")
    expect(side.get_by_role("status").filter(has_text="Model server is not connected")).to_be_visible()
    user, gear, light = (foot.locator(s).first.bounding_box() for s in (".user-button", ".icon-button", ".connection"))
    assert user["width"] >= 100 and user["x"] + user["width"] <= gear["x"] and gear["x"] + gear["width"] <= light["x"]
    assert light["width"] < 30
    side.get_by_role("status").get_by_role("button").click()
    expect(page.get_by_label(re.compile("^Address(?! of)"))).to_have_value("http://127.0.0.1:9/v1")
    page.screenshot(path=SHOTS / "disconnected-settings.png")


def test_the_message_box_fits_when_the_window_gets_wider(page, client):
    box = page.get_by_role("textbox", name="Message")
    usual = box.bounding_box()["height"]
    page.set_viewport_size({"width": 160, "height": 900})
    page.reload()  # The page begins in a window that is still very narrow.
    expect(box).to_be_visible()
    assert box.bounding_box()["height"] > usual * 1.5
    page.set_viewport_size({"width": 1400, "height": 900})
    expect(box).to_have_css("height", f"{usual:g}px")
    box.fill("a lamp for the hall " * 30)
    long = box.bounding_box()["height"]
    page.set_viewport_size({"width": 500, "height": 900})
    page.wait_for_timeout(200)
    assert box.bounding_box()["height"] > long
