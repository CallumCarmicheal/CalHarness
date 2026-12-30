"""The page as an app on a phone or computer: whether the browser itself says that it can be installed."""

import io

import httpx2 as httpx
from PIL import Image

from .test_browser import browser, page


def test_the_browser_can_install_it(client, page):
    page.goto(client.base)
    chrome = page.context.new_cdp_session(page)
    found = chrome.send("Page.getAppManifest")
    assert found["url"] == f"{client.base}/app.webmanifest" and not found["errors"]
    against = chrome.send("Page.getInstallabilityErrors")["installabilityErrors"]
    assert [e["errorId"] for e in against] == ["in-incognito"]  # As every page of these tests.


def test_the_manifest_and_its_icons(client):
    with httpx.Client(base_url=client.base) as nobody:  # Also before signing in.
        told = nobody.get("/app.webmanifest")
        assert told.status_code == 200 and told.headers["content-type"].startswith("application/manifest+json")
        for icon in told.json()["icons"]:
            with Image.open(io.BytesIO(nobody.get(icon["src"]).content)) as picture:
                assert picture.format == "PNG" and "{}x{}".format(*picture.size) == icon["sizes"]
