"""A chat that is being written stays at its end, until the reader scrolls up even a little."""

from __future__ import annotations

import pytest

from .test_browser import expect, browser, last, page, say  # noqa: F401
from .test_browser_long import long_chat  # noqa: F401

LEFT = "e => e.scrollHeight - e.scrollTop - e.clientHeight"


def started(page):
    page.set_viewport_size({"width": 900, "height": 420})
    say(page, "slow count")
    expect(last(page)).to_contain_text("150 ", timeout=20000)
    scroller = page.locator(".scroller").first
    scroller.hover()
    page.wait_for_timeout(300)
    return scroller


def grown(page, scroller):
    """Waits until there are a few more lines."""
    before = scroller.evaluate("e => e.scrollHeight")
    page.wait_for_function(
        "(h) => document.querySelector('.scroller').scrollHeight > h + 40", arg=before, timeout=15000
    )


@pytest.fixture(params=["short", "long"])
def chat(page, request):  # noqa: F811
    if request.param == "long":
        request.getfixturevalue("long_chat")
    return page


def test_one_turn_of_the_wheel_is_enough(chat):
    scroller = started(chat)
    assert scroller.evaluate(LEFT) < 3
    top = scroller.evaluate("e => e.scrollTop")
    chat.mouse.wheel(0, -40)
    chat.wait_for_timeout(400)
    there = scroller.evaluate("e => e.scrollTop")
    assert top - 45 < there < top - 30
    grown(chat, scroller)
    assert abs(scroller.evaluate("e => e.scrollTop") - there) < 2
    expect(chat.get_by_role("button", name="Jump to latest")).to_be_visible()
    # Back at the end it goes along again.
    chat.mouse.wheel(0, 3000)
    chat.wait_for_timeout(300)
    grown(chat, scroller)
    chat.wait_for_timeout(100)
    assert scroller.evaluate(LEFT) < 3
    expect(chat.get_by_role("button", name="Jump to latest")).to_have_count(0)
    chat.keyboard.press("Escape")


def test_a_few_pixels_at_a_time(chat):
    """A trackpad, or the first pictures of an animated wheel."""
    scroller = started(chat)
    top = scroller.evaluate("e => e.scrollTop")
    for _ in range(20):
        chat.mouse.wheel(0, -3)
        chat.wait_for_timeout(40)
    assert scroller.evaluate("e => e.scrollTop") < top - 50
    chat.keyboard.press("Escape")


def test_with_the_scroll_bar_or_keys(chat):
    """No wheel says it beforehand: only the place changes."""
    scroller = started(chat)
    top = scroller.evaluate("e => e.scrollTop")
    for _ in range(12):
        scroller.evaluate("e => { e.scrollTop -= 4 }")
        chat.wait_for_timeout(50)
    assert scroller.evaluate("e => e.scrollTop") < top - 40
    chat.get_by_role("button", name="Jump to latest").click()
    grown(chat, scroller)
    chat.wait_for_timeout(100)
    assert scroller.evaluate(LEFT) < 3
    chat.keyboard.press("Escape")
