"""The dialogs for exporting and importing a chat with its pictures, and sharing a look."""

from __future__ import annotations

import io
import json
import re
import zipfile

from PIL import Image
from playwright.sync_api import expect

from server import media

from .fake_mcp import png
from .test_browser import SHOTS, browser, page  # noqa: F401  (fixtures)
from .test_browser_look import too_wide
from .test_files import attach


def begun(client) -> str:
    client.call("PATCH", "/api/servers/chats", {"enabled": True})
    chat = client.new_chat(title="The lamps")
    client.send(
        chat,
        "look",
        attachments=[
            attach(client, f"{n}.png", png(c))
            for n, c in (("red", (200, 0, 0)), ("blue", (0, 0, 200)), ("green", (0, 160, 0)))
        ],
    )
    client.send(chat, 'call chats__run_agent {"task": "count them"}')
    client.send(chat, "think field")
    return chat


def test_choose_what_to_export_and_bring_it_back(page, client):  # noqa: F811
    chat = begun(client)
    page.goto(f"{client.base}/#/chat/{chat}")
    page.get_by_role("button", name="Chat menu").click()
    page.get_by_role("menuitem", name="JSON or ZIP").click()
    box = page.get_by_role("dialog", name="Export “The lamps”")
    pictures = box.get_by_role("region", name="Pictures")
    expect(pictures.get_by_role("listitem")).to_have_count(3)
    pack = box.get_by_role("switch", name="Pack it as a ZIP file")
    expect(pack).to_be_checked()
    page.wait_for_function("[...document.querySelectorAll('.pick-media img')].every(i => i.complete && i.naturalWidth)")
    page.screenshot(path=SHOTS / "export.png")
    pictures.get_by_label(re.compile("^Pictures")).uncheck()
    expect(pack).not_to_be_checked()
    expect(box.get_by_role("button", name="Export as JSON")).to_be_enabled()
    pictures.get_by_label("Picture red.png").check()
    pictures.get_by_label("Picture blue.png").check()
    expect(pack).to_be_checked()
    box.get_by_label("Thoughts").uncheck()
    page.screenshot(path=SHOTS / "export-picked.png")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(200)
    assert too_wide(page, "dialog[open]") == []
    page.screenshot(path=SHOTS / "export-390.png")
    page.set_viewport_size({"width": 1600, "height": 900})
    with page.expect_download() as saved:
        box.get_by_role("button", name="Export as ZIP").click()
    path = saved.value.path()
    assert saved.value.suggested_filename == "The lamps.zip"
    with zipfile.ZipFile(path) as z:
        assert (
            len([n for n in z.namelist() if n.startswith("media/")]) == 2
            and '"reasoning"' not in z.read("chat.json").decode()
        )
        # The same, packed again by another program: in a folder, and compressed.
        with zipfile.ZipFile(path.with_suffix(".again"), "w", zipfile.ZIP_DEFLATED) as again:
            for n in z.namelist():
                again.writestr(f"lamps/{n}", z.read(n))

    page.goto(client.base)
    page.get_by_role("heading", name="What would you like to do?").wait_for()
    client.call("DELETE", f"/api/chats/{chat}")
    page.get_by_label("Chat file to import").set_input_files(
        [{"name": "x.zip", "mimeType": "application/zip", "buffer": path.with_suffix(".again").read_bytes()}]
    )
    box = page.get_by_role("dialog", name="Import a chat from CalHarness")
    pictures = box.get_by_role("region", name="Pictures")
    expect(pictures.get_by_role("listitem")).to_have_count(2)
    page.wait_for_function("[...document.querySelectorAll('.pick-media img')].every(i => i.complete && i.naturalWidth)")
    pictures.get_by_label("Picture blue.png").uncheck()
    box.get_by_label("Post process").uncheck()
    page.screenshot(path=SHOTS / "import-zip.png")
    box.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_role("heading", name="The lamps", level=1)).to_be_visible()
    new = next(c for c in client.call("GET", "/api/chats") if not c["parent_id"])["id"]
    first = client.state(new)["messages"][0]["parts"]
    assert [p.get("name") or p["text"] for p in first][:3] == [
        "red.png",
        "[Image missing from the file: blue.png]",
        "[Image missing from the file: green.png]",
    ]
    assert len(client.call("GET", f"/api/chats/{new}/agents")) == 1


def test_a_file_that_is_too_large(page, client, tmp_path):  # noqa: F811
    data = client.call("GET", f"/api/chats/{begun(client)}/export")["chat"]
    parts = data["messages"][0]["parts"]
    with zipfile.ZipFile(path := tmp_path / "large.zip", "w") as z:
        for n in range(4):
            Image.new("RGB", (2400, 2400), (n * 60, 90, 90)).save(out := io.BytesIO(), "BMP")
            picture = out.getvalue()
            name = media.name_of(picture, "image/bmp")
            z.writestr(f"media/{name}", picture)
            parts.append({"type": "image", "url": f"/api/media/{name}", "name": f"large {n}"})
        z.writestr("chat.json", json.dumps(data))
    page.get_by_label("Chat file to import").set_input_files(path)
    box = page.get_by_role("dialog", name="Import a chat from CalHarness")
    expect(box.get_by_role("note")).to_contain_text("This has 69 MB, and the limit is 64 MB")
    go = box.get_by_role("button", name="Import", exact=True)
    expect(go).to_be_disabled()
    box.get_by_label("Picture large 3").uncheck()
    expect(box.get_by_role("note")).to_have_count(0)
    box.get_by_label("Picture large 3").check()
    box.get_by_label("Import anyway").check()
    page.screenshot(path=SHOTS / "import-large.png")
    before = len(client.call("GET", "/api/chats"))
    go.click()
    expect(box).to_have_count(0, timeout=20000)
    assert len(client.call("GET", "/api/chats")) == before + 2
    expect(page.get_by_role("heading", name="The lamps", level=1)).to_be_visible()


def test_a_look_is_copied_and_pasted(page, client):  # noqa: F811
    client.call("PATCH", "/api/settings", {"appearance": {"theme": "tokyo", "css": ".nothing { color: red }"}})
    page.reload()
    page.get_by_role("button", name="Appearance", exact=True).click()
    part = page.locator('[data-section="Share your look"]')
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    part.get_by_role("button", name="Copy my look").click()
    expect(part.get_by_role("button", name="Copied")).to_be_visible()
    text = page.evaluate("navigator.clipboard.readText()")
    look = json.loads(text)
    assert look["look"]["theme"] == "tokyo"
    look["look"] |= {"theme": "github", "size": 19, "css": ".other { color: blue }"}
    part.get_by_role("button", name="Paste a look").click()
    box = page.get_by_role("dialog", name="Paste a look")
    box.get_by_role("textbox").fill("nope")
    expect(box.get_by_role("alert")).to_contain_text("not a look")
    box.get_by_role("textbox").fill(json.dumps(look))
    expect(box.get_by_role("status")).to_have_text("Changes: Colours and theme, Fonts and text.")
    expect(box.get_by_role("switch")).not_to_be_checked()
    page.screenshot(path=SHOTS / "look-paste.png")
    box.get_by_role("button", name="Use this look").click()
    page.wait_for_timeout(1000)
    now = client.call("GET", "/api/settings")["appearance"]
    assert (now["theme"], now["size"], now["css"]) == ("github", 19, ".nothing { color: red }")
    page.screenshot(path=SHOTS / "look-share.png")
    part.get_by_role("button", name="Back to how it was").click()
    page.wait_for_timeout(1000)
    assert client.call("GET", "/api/settings")["appearance"]["theme"] == "tokyo"
