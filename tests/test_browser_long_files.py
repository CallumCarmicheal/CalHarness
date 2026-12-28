"""The line where a reply made notes to go on, in the page."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from .test_browser import SHOTS, browser, page  # noqa: F401  (fixtures)
from .test_library import attach
from .test_long_files import ledger, lib  # noqa: F401


@pytest.mark.parametrize("width", [1600, 390])
def test_the_line_among_the_steps(page, lib, width):  # noqa: F811
    data, total = ledger(60_000)
    part, chat = attach(lib, "ledger.jsonl", data), lib.new_chat()
    lib.send(chat, f"add up {part['id']}", attachments=[part])
    page.set_viewport_size({"width": width, "height": 844})
    page.goto(f"{lib.base}/#/chat/{chat}")
    page.reload()
    expect(page.locator("article").last).to_contain_text(f"The sum is {total}.")
    page.locator(".steps-title").click()
    line = page.get_by_role("region", name="Notes to go on").first
    line.get_by_role("button").click()
    expect(line).to_contain_text("Total so far")
    line.get_by_text("What the app added").click()
    line.scroll_into_view_if_needed()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=SHOTS / f"step-notes-{width}.png")
