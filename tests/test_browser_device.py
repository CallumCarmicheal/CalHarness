"""An appearance for this browser alone, which is kept in a cookie."""

from __future__ import annotations

import json
from urllib.parse import quote, unquote

from .test_browser import SHOTS, browser, expect, page  # noqa: F401
from .test_browser_look import settings


def cookie(page):
    return next((c for c in page.context.cookies() if c["name"].startswith("calharness_look_")), None)


def size(page):
    return page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--size')")


def until(page, wanted):
    assert any(size(page) == wanted or page.wait_for_timeout(100) for _ in range(50)), size(page)


def test_only_in_this_browser(page, client, browser):  # noqa: F811
    client.call("PATCH", "/api/settings", {"appearance": {"theme": "tokyo", "size": 17, "css": ".mine{}"}})
    page.reload()
    until(page, "17px")
    dialog = settings(page, "Where it counts")
    own = dialog.get_by_role("switch", name="Different appearance on this device")
    expect(own).not_to_be_checked()
    own.click()
    expect(own).to_be_checked()
    expect(dialog.get_by_role("switch", name="Different appearance for this workspace")).to_be_disabled()
    expect(dialog.locator(".look-chip").first).to_contain_text("Only this device")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "look-of-device.png")
    dialog.get_by_role("radio", name="Dark").check()
    page.wait_for_timeout(700)
    kept = json.loads(unquote(cookie(page)["value"]))
    assert kept == {"mode": "dark", "theme": "tokyo", "size": 17} and cookie(page)["sameSite"] == "Strict"
    assert "mode" not in client.call("GET", "/api/settings")["appearance"]  # The account is as it was.
    # It is there again after a reload, also when the account changes.
    client.call("PATCH", "/api/settings", {"appearance": {"theme": "github", "size": 13, "css": ".mine{}"}})
    page.reload()
    expect(page.locator("#composer")).to_be_visible()
    page.wait_for_timeout(500)
    assert size(page) == "17px" and page.evaluate("document.documentElement.dataset.openuiTheme") == "dark"
    assert page.evaluate("document.getElementById('own-css').textContent") == ".mine{}"
    # The own CSS still goes to the account, and nothing else with it.
    dialog = settings(page, "Custom styles")
    dialog.get_by_label("CSS").first.fill(".new{}")
    dialog.get_by_label("CSS").first.blur()
    page.wait_for_timeout(700)
    saved = client.call("GET", "/api/settings")["appearance"]
    assert (saved["css"], saved["size"], saved["theme"]) == (".new{}", 13, "github") and "css" not in unquote(
        cookie(page)["value"]
    )
    # And off again.
    settings_switch = dialog.get_by_role("switch", name="Different appearance on this device")
    settings_switch.scroll_into_view_if_needed()
    settings_switch.click()
    page.get_by_role("button", name="Use the shared look").click()
    until(page, "13px")
    assert cookie(page) is None


def test_a_cookie_that_somebody_else_wrote(page, client):  # noqa: F811
    """Another program at another port of this computer can write cookies for it."""
    asked = []
    page.on("request", lambda r: asked.append(r.url) if not r.url.startswith((client.base, "data:", "blob:")) else None)
    page.evaluate("window.pwned = undefined")
    bad = {
        "css": "body{background:url(https://evil.example/a)}",
        "accent": "red;}body{background:url(https://evil.example/b)}",
        "font": "custom",
        "size": "99px;}",
        "mode": "constructor",
        "width": 1e99,
        "fontName": 'x"\r;}\fbody{background:url(https://evil.example/c)}</style><script>window.pwned=1</script>',
        "own": {"light": ["url(https://evil.example/d)"]},
        "theme": "own",
        "__proto__": {"admin": True},
    }
    name = f"calharness_look_{client.served.port}_first"
    for value in (quote(json.dumps(bad)), "%", "%7B", "x" * 4000):
        page.context.add_cookies([{"name": name, "value": value, "url": client.base}])
        page.reload()
        expect(page.locator("#composer")).to_be_visible()
        page.wait_for_timeout(300)
        assert size(page) == "15px" and page.evaluate("[window.pwned, {}.admin]") == [None, None]
        assert page.evaluate(
            "getComputedStyle(document.body).backgroundImage"
        ) == "none" and "evil" not in page.evaluate("document.getElementById('own-css').textContent")
        assert (
            page.evaluate("document.getElementById('appearance').sheet.cssRules.length") == 1
        )  # Nothing got out of its rule.
    assert not asked
