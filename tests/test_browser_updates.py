"""The notice of a newer version in the bell, and what About shows. GitHub is a stand-in, see test_updates.py."""

import re

import pytest

from .test_browser import SHOTS, browser, enter, expect
from .test_browser_look import settings
from .test_compaction import wait_for
from .test_updates import github, look, program, restarts, told


@pytest.fixture
def shown(browser, client, told):
    contexts = []

    def go(width: int, height: int, scheme: str):
        context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme)
        contexts.append(context)
        enter(context, client)
        page = context.new_page()
        page.goto(client.base)
        return page

    look(client)
    yield go
    for context in contexts:
        context.close()


@pytest.mark.parametrize(("name", "width", "height"), [("wide", 1300, 900), ("phone", 390, 844)])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_how_it_looks(client, shown, name, width, height, scheme):
    page = shown(width, height, scheme)
    page.get_by_role("button", name="CalHarness 1.1.0 is out").click()
    notice = page.get_by_role("region", name="Newer version")
    expect(notice).to_contain_text("You have 1.0.0")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / f"update-notice-{name}-{scheme}.png")
    page.keyboard.press("Escape")
    dialog = settings(page, "About CalHarness")
    expect(dialog).to_contain_text("CalHarness 1.1.0 is out")
    dialog.get_by_text("What is new in 1.1.0").click()
    expect(dialog).to_contain_text("Everything")
    dialog.get_by_role("switch", name="Update at the next start").or_(
        dialog.get_by_label("Update at the next start")
    ).first.scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    page.screenshot(path=SHOTS / f"update-about-{name}-{scheme}.png")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_choosing_the_channel(client, github, told, shown):
    github.release("1.1.0", b"", prerelease=True)
    look(client, told)
    page = shown(1300, 900, "light")
    dialog = settings(page, "About CalHarness")
    expect(dialog).to_contain_text("CalHarness 1.1.0 is out")
    dialog.get_by_role("radio", name="Stable").click()
    expect(dialog).to_contain_text("There is no newer version")
    expect(page.get_by_role("button", name="CalHarness 1.1.0 is out")).to_have_count(0)
    dialog.get_by_role("radio", name="Pre-release").click()
    expect(dialog).to_contain_text("CalHarness 1.1.0 is out")


def test_ignoring_and_updating(client, shown):
    asked = restarts(client)
    page = shown(1300, 900, "dark")
    bell = page.get_by_role("button", name="CalHarness 1.1.0 is out")
    bell.click()
    page.get_by_role("button", name="Ignore this version").click()
    expect(bell).to_have_count(0)
    dialog = settings(page, "About CalHarness")
    dialog.get_by_role("button", name="Tell me again").click()
    expect(dialog.get_by_role("button", name="Tell me again")).to_have_count(0)
    page.keyboard.press("Escape")
    bell.click()
    page.get_by_role("button", name="Update…").click()
    assert not asked
    sure = page.get_by_role("dialog", name="Update to CalHarness 1.1.0?").or_(page.get_by_role("alertdialog"))
    expect(sure).to_contain_text("the one you have comes back")
    sure.get_by_role("button", name=re.compile("^Update")).click()
    wait_for(lambda: asked, "the restart")
    expect(
        page.get_by_role("status").filter(has_text="is updating").or_(page.get_by_text("CalHarness is updating"))
    ).not_to_have_count(0)
