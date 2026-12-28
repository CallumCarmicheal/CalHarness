"""The restart button, on a server that a starter runs."""

import os
import shutil
import subprocess
import sys

import httpx2

from server import starter

from server.app import create_app
from server.config import Config

from .conftest import Client, Served, free_port
from .test_browser import SHOTS, browser, enter, expect  # noqa: F401
from .test_browser_look import settings
from .test_compaction import wait_for
from .test_starter import claimed


def test_restart_button(browser, tmp_path):  # noqa: F811
    port = free_port()
    program = subprocess.Popen(
        [sys.executable, "-m", "server"],
        cwd=starter.ROOT,
        env={**os.environ, "CALHARNESS_PORT": str(port), "CALHARNESS_DATA": str(tmp_path / "data")},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    client = claimed(program, Client(port))

    def about():
        try:
            return client.call("GET", "/api/about")
        except httpx2.HTTPError:
            return None

    context = browser.new_context(viewport={"width": 1300, "height": 900})
    enter(context, client)
    page = context.new_page()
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
        second = about()["started"]
        assert second != first["started"]
        # The same with nothing but the keyboard. Escape leaves it.
        for key in ("Escape", "Enter"):
            page.keyboard.press("Control+Space")
            page.get_by_role("combobox").fill(">restart")
            expect(page.get_by_role("option", name="Restart CalHarness")).to_be_visible()
            page.keyboard.press("Enter")
            ask = page.get_by_role("dialog", name="Restart CalHarness?")
            expect(ask.get_by_role("button", name="Restart")).to_be_focused()
            page.screenshot(path=SHOTS / "restart-palette.png")
            page.keyboard.press(key)
            expect(ask).to_have_count(0)
        wait_for(lambda: (now := about()) and now["started"] != second, "the second restart")
    finally:
        context.close()
        program.kill()
    wait_for(lambda: about() is None, "the end")


def test_open_pages_load_anew_after_a_restart(browser, tmp_path):  # noqa: F811
    """Also when it was restarted in its window, and with the files that are there by then."""
    web, port = tmp_path / "web", free_port()
    shutil.copytree(starter.ROOT / "web" / "dist", web)
    start = lambda: Served(create_app(Config(data_dir=tmp_path / "data", web_dir=web, port=port, lm_home=None)), port)  # noqa: E731
    served, client = start(), Client(port)
    context = browser.new_context(viewport={"width": 1300, "height": 900})
    try:
        client.enter(served.app.state.api.users.code)
        enter(context, client)
        client.call("PATCH", "/api/settings", {"lmstudio_url": "http://127.0.0.1:9/v1"})
        chat = client.call("POST", "/api/chats", {})["id"]
        idle, editing = context.new_page(), context.new_page()
        idle.goto(client.base)
        idle.get_by_role("textbox", name="Message", exact=True).fill("Half a thought")
        item = client.call("POST", "/api/library", {"name": "note.md", "text": "Old text"})["id"]
        editing.goto(f"{client.base}/#/chat/{chat}")
        editing.get_by_role("button", name="Library", exact=True).first.click()
        editing.get_by_role("button", name="note.md").first.click()
        editing.get_by_role("button", name="Edit", exact=True).click()
        editing.get_by_role("textbox", name="Text", exact=True).fill("New text")
        idle.wait_for_timeout(500)
        served.stop()
        page = web / "index.html"
        page.write_text(
            page.read_text("utf-8").replace('<div id="root">', '<i id="newer"></i><div id="root">'), "utf-8"
        )
        served = start()
        expect(idle.locator("#newer")).to_be_attached(timeout=15000)
        expect(idle.get_by_role("textbox", name="Message", exact=True)).to_have_value("Half a thought")
        # What is not saved is not lost.
        expect(editing.get_by_text("CalHarness was restarted.")).to_be_visible(timeout=15000)
        editing.wait_for_timeout(9000)
        expect(editing.locator("#newer")).to_have_count(0)
        editing.get_by_role("button", name="Save").first.click()
        expect(editing.locator("#newer")).to_be_attached(timeout=15000)
        assert client.call("GET", f"/api/library/{item}")["text"] == "New text"
        # Only once.
        idle.evaluate("window.mine = 1")
        idle.wait_for_timeout(5000)
        assert idle.evaluate("window.mine") == 1
    finally:
        context.close()
        served.stop()
