"""Search, attachments, export, import, the meter and the side panel in a real browser."""

from __future__ import annotations

import json

from playwright.sync_api import expect

from .conftest import path_of, text_of
from .fake_mcp import png
from .test_browser import SHOTS, browser, choose_model, finished, last, page, say  # noqa: F401  (fixtures)

PNG = png((60, 120, 200), (600, 400))


def file(name: str, data: bytes, kind: str = "") -> dict:
    return {"name": name, "mimeType": kind, "buffer": data}


def test_attach_by_button_paste_and_drop(page, client, requests):
    page.get_by_label("Files to attach").set_input_files(
        [file("cat.png", PNG, "image/png"), file("notes.txt", b"some notes", "text/plain")]
    )
    waiting = page.locator(".composer .attachments li")
    expect(waiting).to_have_count(2)
    # A very large photo arrives smaller. A PNG stays as it is, as a generator can have hidden the prompt in its pixels.
    page.evaluate("""async () => {
        const c = new OffscreenCanvas(3000, 1500); c.getContext('2d').fillRect(0, 0, 3000, 1500);
        const as = async (type, name) => new File([await c.convertToBlob({type})], name, {type});
        for (const [type, where, f] of [['paste', '#composer', await as('image/jpeg', 'wide.jpg')], ['drop', 'body', await as('image/png', 'wide.png')]]) {
            const d = new DataTransfer(); d.items.add(f);
            document.querySelector(where).dispatchEvent(type === 'paste'
                ? new ClipboardEvent('paste', {clipboardData: d, bubbles: true, cancelable: true})
                : new DragEvent('drop', {dataTransfer: d, bubbles: true, cancelable: true}));
        }
    }""")
    expect(waiting).to_have_count(4)
    sizes = sorted(
        waiting.nth(n).locator("img").evaluate("e => e.decode().then(() => [e.naturalWidth, e.naturalHeight])")
        for n in (2, 3)
    )
    assert sizes == [[2048, 1024], [3000, 1500]]
    page.screenshot(path=SHOTS / "attach-draft.png")
    with page.expect_request(lambda r: r.method == "DELETE" and "/api/attachments/" in r.url):
        waiting.nth(3).get_by_role("button", name="Remove").click()
    expect(waiting).to_have_count(3)
    assert (
        client.http.get(waiting.nth(2).locator("img").get_attribute("src")).status_code == 200
    )  # The other one is the same image.
    page.reload()
    choose_model(page, "fake-good")
    expect(waiting).to_have_count(3)
    say(page, "what do you see")
    finished(page, "I see 2 images.")
    expect(waiting).to_have_count(0)
    mine = page.locator("article").first
    expect(mine.locator(".attachments img")).to_have_count(2)
    mine.get_by_text("notes.txt").click()
    expect(mine).to_contain_text("some notes")
    page.get_by_label("Files to attach").set_input_files([file("a.zip", b"PK\0\0")])
    expect(page.get_by_role("alert")).to_contain_text("a.zip is not a text file")
    page.screenshot(path=SHOTS / "attached.png")


def test_search_opens_the_right_version(page, client):
    chat = client.new_chat()
    client.send(chat, "the first question about walruses")
    user = path_of(client.state(chat))[0]
    client.call("PATCH", f"/api/messages/{user['id']}", {"texts": {"0": "something else"}, "regenerate": True})
    client.wait(chat)
    client.send(client.new_chat(), "unrelated")
    box = page.get_by_label("Search chats")
    box.fill("walrus")
    results = page.get_by_role("list", name="Search results")
    expect(results.locator("mark").first).to_have_text("walrus")
    page.screenshot(path=SHOTS / "search.png")
    results.get_by_role("button", name="You:").click()
    expect(page.locator("article.found")).to_contain_text("walruses")
    expect(page.locator("article")).to_have_count(2)
    box.fill("nothing like this")
    expect(page.get_by_role("navigation")).to_contain_text("Nothing found.")
    box.press("Escape")
    expect(page.get_by_role("navigation")).to_contain_text("unrelated")


def test_export_and_import(page, client):
    say(page, "hello export")
    finished(page, "You said: hello export")
    with page.expect_download() as saved:
        page.get_by_role("button", name="Chat menu").click()
        page.screenshot(path=SHOTS / "export-menu.png")
        page.get_by_role("menuitem", name="JSON").click()
        page.get_by_role("dialog").get_by_role("button", name="Export as JSON").click()
    assert saved.value.suggested_filename == "hello export.json"
    path = saved.value.path()
    assert json.loads(path.read_text(encoding="utf-8"))["format"] == "calharness-chat"
    old = page.url
    page.get_by_label("Chat file to import").set_input_files(path)
    page.get_by_role("dialog", name="Import a chat from CalHarness").get_by_role(
        "button", name="Import", exact=True
    ).click()
    page.wait_for_function("old => location.href !== old", arg=old)
    expect(last(page)).to_contain_text("You said: hello export")
    page.get_by_label("Chat file to import").set_input_files([file("x.json", b"nope")])
    expect(page.get_by_role("alert")).to_contain_text("neither a chat exported")
    assert len(client.call("GET", "/api/chats")) == 2


def test_meter_warns_and_shows_what_was_left_out(page):
    say(page, "hello")
    finished(page, "You said: hello")
    meter = page.get_by_role("meter", name="Context used")
    before = int(meter.get_attribute("aria-valuenow"))
    page.get_by_label("Message", exact=True).fill("lorem ipsum " * 2100)
    expect(page.locator(".meter")).to_contain_text("oldest messages will be left out")
    warning, numbers = (page.locator(".meter small > span").nth(i).bounding_box() for i in (0, 1))
    assert warning["y"] + warning["height"] <= numbers["y"] + 1 and warning["height"] < 24 and numbers["height"] < 24
    page.locator(".composer").screenshot(path=SHOTS / "meter-warning.png")
    assert int(meter.get_attribute("aria-valuenow")) > before + 5000
    page.keyboard.press("Enter")
    expect(last(page)).to_have_attribute("aria-busy", "false")
    expect(last(page)).to_contain_text("The 2 oldest messages no longer fit")
    page.get_by_label("Message", exact=True).fill("short")
    expect(page.locator(".meter")).not_to_contain_text("Too long")
    page.screenshot(path=SHOTS / "meter.png")


def test_side_panel(page, client):
    client.call("PATCH", "/api/settings", {"ui_mode": "auto"})
    page.set_viewport_size({"width": 2560, "height": 900})
    say(page, "show trip")
    finished(page, "Plan a trip")
    block = last(page).locator(".openui-block")
    block.get_by_placeholder("City or country").fill("Rome")
    block.hover()
    block.get_by_role("button", name="Open in side panel").click()
    panel = page.get_by_role("complementary", name="Side panel")
    expect(panel.get_by_placeholder("City or country")).to_have_value("Rome")  # Nothing typed is lost.
    expect(last(page)).to_contain_text("Shown in the side panel.")
    width = panel.bounding_box()["width"]
    panel.get_by_role("separator").focus()
    page.keyboard.press("ArrowRight")
    assert panel.bounding_box()["width"] < width
    panel.get_by_placeholder("City or country").fill("Oslo")
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(600)  # Colours fade.
    page.screenshot(path=SHOTS / "side-panel.png")
    panel.get_by_text("Relaxed").click()
    panel.get_by_role("button", name="Plan it").click()
    finished(page, "You said: ")
    assert "Oslo" in text_of(path_of(client.state(page.url.rsplit("/", 1)[1]))[-1])
    panel.get_by_role("button", name="Close side panel").click()
    expect(page.get_by_placeholder("City or country")).to_have_value("Oslo")
