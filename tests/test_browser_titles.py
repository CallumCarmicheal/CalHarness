"""What the server is called: its title for whoever signed in, and the public one for everybody else."""

from __future__ import annotations

import re
import urllib.request

from .test_browser import SHOTS, browser, expect, page
from .test_users import visitor


def test_title_and_public_title(page, browser, client):
    def tab(headers=()) -> str:
        """As it is served, before any script runs."""
        with urllib.request.urlopen(urllib.request.Request(client.base, headers=dict(headers))) as r:
            return re.search("<title>(.*?)</title>", r.read().decode())[1]

    page.set_viewport_size({"width": 1400, "height": 950})
    page.goto(client.base)
    expect(page).to_have_title(re.compile("CalHarness$"))
    page.get_by_role("button", name="Settings", exact=True).first.click()
    box = page.get_by_role("dialog", name="Settings")
    box.get_by_role("navigation", name="Settings sections").get_by_text("Name of this server").click()
    title, public = (
        box.get_by_role("textbox", name=re.compile("^Title")),
        box.get_by_role("textbox", name=re.compile("^Public title")),
    )
    linked = box.get_by_role("switch", name="Linked")
    expect(linked).to_be_checked()
    expect(public).to_be_disabled()
    title.fill("Sam's <workshop>")
    title.press("Tab")
    expect(public).to_have_value("Sam's <workshop>")
    expect(page).to_have_title(re.compile("Sam's <workshop>$"))
    assert tab() == "Sam&#x27;s &lt;workshop&gt;"

    linked.click()
    public.fill("Nothing to see")
    public.press("Tab")
    expect(page).to_have_title(re.compile("Sam's <workshop>$"))
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "titles-settings.png")

    # Somebody who is not signed in never gets the other one.
    assert tab() == "Nothing to see"
    other = browser.new_context().new_page()
    seen = []
    other.on("response", lambda r: seen.append(r))
    other.goto(client.base)
    expect(other).to_have_title("Nothing to see")
    expect(other.get_by_role("heading", name="Nothing to see")).to_be_visible()
    assert not any("workshop" in r.text() for r in seen if "/api/" in r.url or r.url.rstrip("/") == client.base)
    other.screenshot(path=SHOTS / "titles-sign-in.png")
    other.context.close()

    # Empty is the name it came with, and only an administrator may change it.
    assert client.call("PATCH", "/api/settings", {"title": "  "})["title"] == "CalHarness"
