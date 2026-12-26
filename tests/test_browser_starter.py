"""The restart button, on a server that a starter runs."""
import os
import subprocess
import sys

import httpx2

from server import starter

from .conftest import Client, free_port
from .test_browser import SHOTS, browser, expect  # noqa: F401
from .test_browser_look import settings
from .test_compaction import wait_for


def test_restart_button(browser, tmp_path):  # noqa: F811
    port = free_port()
    program = subprocess.Popen([sys.executable, "-m", "server"], cwd=starter.ROOT, env={**os.environ, "CALHARNESS_PORT": str(port), "CALHARNESS_DATA": str(tmp_path / "data")},
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    client = Client(port)

    def about():
        try:
            return client.call("GET", "/api/about")
        except httpx2.HTTPError:
            return None

    page = browser.new_page(viewport={"width": 1300, "height": 900})
    try:
        first = wait_for(about, "the server")
        client.call("PATCH", "/api/settings", {"lmstudio_url": "http://127.0.0.1:9/v1"})  # So no welcome either.
        page.goto(client.base)
        dialog = settings(page, "About CalHarness")
        button = dialog.get_by_role("button", name="Restart CalHarness")
        page.wait_for_timeout(1500)
        page.screenshot(path=SHOTS / "restart.png")
        button.click()
        expect(dialog).to_contain_text("The page comes back by itself")
        expect(dialog).to_have_count(0, timeout=30000)  # The page was loaded anew.
        expect(page.get_by_role("textbox", name="Message", exact=True)).to_be_visible(timeout=15000)
        assert about()["started"] != first["started"]
    finally:
        page.close()
        program.kill()
    wait_for(lambda: about() is None, "the end")
