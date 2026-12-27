"""The command palette, the marks beside the chat, the card in the chat list, and the text box while a reply runs."""

from __future__ import annotations

import re
import pytest
from playwright.sync_api import expect

from .test_browser import SHOTS, browser, choose_model, finished, last, page, say  # noqa: F401  (fixtures)
from .test_plugins import forge, forged  # noqa: F401
from .tool_helpers import add, config


def palette(page, query: str = "", keys: str = "Control+Shift+P"):
    page.keyboard.press(keys)
    box = page.get_by_role("dialog", name="Command palette")
    expect(box).to_be_visible()
    if query:
        box.get_by_role("combobox").fill(query if query[0] in "@#!:?" or keys == "Control+p" else f"> {query}")
    return box


def test_palette_finds_and_does_things(page, client):
    say(page, "hello lighthouse")
    finished(page, "You said: hello lighthouse")
    box = palette(page)
    expect(box.get_by_role("option", name="New chat")).to_be_visible()
    expect(box.get_by_role("combobox")).to_have_value(">")
    page.keyboard.press("Control+p")  # The same box, now for everything.
    expect(box.get_by_role("combobox")).to_have_value("")
    expect(box.get_by_role("group", name="Chats")).to_contain_text("hello lighthouse")
    page.screenshot(path=SHOTS / "palette-all.png")
    page.keyboard.press("Control+p")
    expect(box).to_have_count(0)
    other = client.new_chat()
    client.send(other, "a quiet harbour")
    palette(page, "quiet harbour", "Control+p")
    expect(box.get_by_role("option")).to_have_count(1)  # Messages are not mixed in, only offered.
    page.keyboard.press("Enter")
    expect(box.get_by_role("combobox")).to_have_value("#quiet harbour")
    expect(box.get_by_role("group", name="In other chats")).to_contain_text("a quiet harbour")
    page.keyboard.press("Escape")
    # Every prefix, from the help.
    palette(page, "?")
    expect(box.get_by_role("option")).to_have_count(6)
    page.screenshot(path=SHOTS / "palette-help.png")
    box.get_by_role("option", name="Messages, in this chat").click()
    expect(box.get_by_role("combobox")).to_have_value("#")
    expect(box.get_by_role("option")).to_have_count(2)
    box.get_by_role("combobox").fill(":temperature")
    expect(box.get_by_role("group")).to_have_count(1)
    expect(box.get_by_role("option").first).to_contain_text("Temperature")
    page.keyboard.press("Escape")
    page.keyboard.press("F1")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "palette-light.png")
    # A second list, with Escape one step back.
    box.get_by_role("combobox").fill("> theme")
    expect(box.get_by_role("option").first).to_contain_text("Change the theme")
    page.keyboard.press("Enter")
    expect(box.get_by_role("button", name="Change the theme")).to_be_visible()
    page.keyboard.press("Escape")
    box.get_by_role("combobox").fill("> change theme")
    page.keyboard.press("Enter")
    box.get_by_role("combobox").fill("dracula")
    page.emulate_media(color_scheme="dark")
    page.screenshot(path=SHOTS / "palette-themes.png")
    page.keyboard.press("Enter")
    expect(box).to_have_count(0)
    page.wait_for_timeout(700)
    assert client.call("GET", "/api/settings")["appearance"]["theme"] == "dracula"
    # What was used last comes first.
    box = palette(page)
    expect(box.get_by_role("group", name="Used last")).to_contain_text("Change the theme")
    # A setting: it opens there and marks it.
    box.get_by_role("combobox").fill("steps per reply")
    expect(box.get_by_role("option", name="Tool steps per reply")).to_be_visible()
    page.keyboard.press("Enter")
    field = page.get_by_role("dialog", name="Settings").get_by_label("Tool steps per reply")
    expect(field).to_be_focused()
    expect(field).to_be_in_viewport()
    page.screenshot(path=SHOTS / "palette-setting.png")
    # It also works over the settings.
    palette(page, "words that nothing has")
    expect(page.get_by_role("status").filter(has_text="Nothing matches")).to_be_visible()
    page.get_by_role("combobox", name="Find anything").fill(">new chat")
    page.keyboard.press("Enter")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.get_by_role("textbox", name="Message")).to_be_focused()
    # Text in chats.
    box = palette(page, "#lighthouse")
    expect(box.get_by_role("group", name="In chats")).to_contain_text("You said")
    page.keyboard.press("Enter")
    finished(page, "You said: hello lighthouse")
    palette(page, "delete this chat")
    page.keyboard.press("Enter")
    expect(page.get_by_role("dialog", name="Delete this chat?")).to_be_visible()
    page.keyboard.press("Escape")


def test_palette_switches_tools_and_runs_plugin_commands(page, forged, forge):  # noqa: F811
    client = forged
    add(client, fake=config())
    client.wait_server("fake")
    page.reload()
    choose_model(page, "fake-good")
    say(page, "a red boat")
    finished(page, "You said: a red boat")
    palette(page, "!echo")
    expect(page.get_by_role("option", name="echo fake")).to_contain_text("On")
    page.keyboard.press("Enter")
    policy = lambda: next(t["policy"] for t in client.servers()["fake"]["tools"] if t["name"] == "echo")  # noqa: E731
    page.wait_for_timeout(300)
    assert policy() == "deny"
    # The marked text is what the command starts with.
    last(page).locator("p").first.click(click_count=3)
    palette(page, "generate image")
    page.keyboard.press("Enter")
    box = page.get_by_role("combobox", name="Generate an image from text")
    expect(box).to_have_value("You said: a red boat")
    page.screenshot(path=SHOTS / "palette-plugin.png")
    page.keyboard.press("Enter")
    expect(last(page).locator(".extra img")).to_be_visible()
    assert "You said: a red boat" in forge.app.state.requests[-1]["prompt"]


def test_jump_marks(page, client):
    chat = client.new_chat()
    for i in range(24):
        client.send(chat, f"question {i}" if i != 3 else "# A heading\n\nand text")
    page.goto(f"{client.base}/#/chat/{chat}")
    marks = page.get_by_role("navigation", name="Jump to a message")
    expect(marks.locator(".marks i")).to_have_count(24)  # One for each message, as many as the setting says.
    expect(marks.locator(".marks i").last).to_have_class(re.compile("on"))
    expect(marks.locator(".marks")).to_have_class(re.compile("above"))
    marks.locator(".marks").hover()
    items = marks.get_by_role("listitem")
    expect(items).to_have_count(48)
    expect(items.nth(6)).to_have_text("A heading")
    page.wait_for_timeout(250)
    page.screenshot(path=SHOTS / "jump-marks.png")
    items.nth(4).get_by_role("button").click()
    article = page.locator("article").nth(4)
    expect(article).to_be_in_viewport()
    expect(items).to_have_count(0)
    page.mouse.move(800, 400)
    page.wait_for_timeout(400)
    expect(marks.locator(".marks i.on")).to_have_count(1)
    assert marks.locator(".marks i").evaluate_all("l => l.findIndex(e => e.classList.contains('on'))") == 4
    # Each mark can be pointed at and pressed by itself.
    narrow = marks.locator(".marks").bounding_box()
    chips = marks.locator(".marks i")
    for i, said in ((5, "You said: question 2"), (9, "You said: question 4"), (10, "question 5")):
        box = chips.nth(i).bounding_box()
        page.mouse.move(box["x"] + 3, box["y"] + box["height"] / 2)
        expect(chips.nth(i)).to_have_class(re.compile("aimed"))
        expect(marks.locator("li.aimed")).to_have_text(said)
        expect(marks.locator("li.aimed")).to_be_in_viewport()
    page.wait_for_timeout(300)
    wide = marks.locator(".marks").bounding_box()
    assert wide["width"] > narrow["width"] + 8 and wide["height"] == narrow["height"]
    page.screenshot(path=SHOTS / "jump-marks-aimed.png")
    page.mouse.down()
    page.mouse.up()
    expect(page.locator("article").nth(10)).to_be_in_viewport()
    # On the outermost marks the strip moves along, up to the end of the chat, and there the marks can be picked as well.
    box = chips.last.bounding_box()
    page.mouse.move(box["x"] + 3, box["y"] + box["height"] / 2)
    expect(marks.locator("li.aimed")).to_have_text("You said: question 23")
    expect(chips).to_have_count(24)
    page.screenshot(path=SHOTS / "jump-marks-end.png")
    box = chips.nth(20).bounding_box()
    page.mouse.move(box["x"] + 3, box["y"] + box["height"] / 2)
    expect(marks.locator("li.aimed")).to_have_text("question 22")
    page.mouse.down()
    page.mouse.up()
    page.mouse.move(800, 400)
    page.wait_for_timeout(400)
    client.call("PATCH", "/api/settings", {"appearance": {"jumpLimit": "window"}})
    page.reload()
    expect(chips).to_have_count(48)
    client.call("PATCH", "/api/settings", {"appearance": {"jumpCount": 10}})
    page.reload()
    expect(chips).to_have_count(10)
    items.first.wait_for(state="detached")
    page.mouse.move(800, 400)
    expect(items).to_have_count(0)
    # With the keyboard.
    marks.get_by_role("button", name="List of messages").focus()
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowDown")
    expect(items.nth(47).get_by_role("button")).to_be_focused()
    page.keyboard.press("Escape")
    expect(items).to_have_count(0)
    # Never over the text, also on a phone.
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(300)
    edge = marks.locator(".marks").bounding_box()
    text = page.locator("article.assistant .content").last.bounding_box()
    page.screenshot(path=SHOTS / "jump-marks-390.png")
    assert edge["x"] + edge["width"] <= text["x"] + 4
    client.call("PATCH", "/api/settings", {"appearance": {"jumpMarks": False}})
    page.reload()
    finished(page, "question 23")
    expect(marks).to_have_count(0)


def test_card_in_the_chat_list(page, client):
    client.call("PATCH", "/api/settings", {"recaps": True})
    say(page, "hello")
    finished(page, "You said: hello")
    page.wait_for_timeout(500)
    row = page.locator(".sidebar .chat-link").first
    assert row.get_attribute("title") is None
    row.hover()
    card = page.get_by_role("tooltip")
    expect(card).to_contain_text("The lamp was measured, and its colour is still open.")
    expect(card).to_contain_text("Context")
    expect(card).to_contain_text("Last active just now")
    expect(card.locator("small.model")).to_have_text("Fake Good")
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "chat-card.png")
    page.mouse.move(900, 300)
    expect(card).to_have_count(0)


def test_text_box_changes_calmly_while_a_reply_runs(page):
    composer = page.locator(".composer")
    submit = composer.locator("button.submit")
    stop = composer.locator("button[aria-label='Stop (Esc)']")
    expect(stop).to_be_hidden()
    width = composer.bounding_box()["height"]
    say(page, "slow story")
    expect(stop).to_be_visible()
    expect(submit).to_be_hidden()  # Nothing to queue yet.
    page.get_by_role("textbox", name="Message").fill("and then?")
    expect(page.get_by_role("button", name="Add to the queue (Enter)")).to_be_visible()
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "queue-button.png")
    assert submit.evaluate("e => getComputedStyle(e).backgroundColor") == "rgba(0, 0, 0, 0)"
    a, b = stop.bounding_box(), submit.bounding_box()
    assert 0 < b["x"] - a["x"] - a["width"] < 12  # Side by side.
    assert abs(composer.bounding_box()["height"] - width) < 1
    page.get_by_role("textbox", name="Message").fill("")
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name="Send (Enter)")).to_be_visible()
    expect(stop).to_be_hidden()


def test_a_forge_prompt_without_the_model(page, client, forged, requests):  # noqa: F811
    from .test_plugins import KLEIN

    client.call("PATCH", "/api/plugins/forge", {"settings": {"presets": [KLEIN]}})
    page.reload()
    before = len(requests)
    box = page.get_by_label("Message", exact=True)
    box.fill("/forge")
    expect(page.locator("#slash-list [role=option]")).to_have_count(3)  # Also the one that starts at once.
    page.screenshot(path=SHOTS / "forge-commands.png")
    box.fill("/forge:gen a lighthouse at dusk, waves")
    page.keyboard.press("Enter")  # In a new chat.
    expect(page.get_by_role("button", name="Generate", exact=True).first).to_be_visible()
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "forge-gen.png")
    page.get_by_role("button", name="Generate", exact=True).first.click()
    expect(page.locator(".message.assistant img, .extra img").first).to_be_visible(timeout=10_000)
    box.fill("/forge:edit make the sky green")
    page.keyboard.press("Enter")
    page.wait_for_timeout(900)
    page.screenshot(path=SHOTS / "forge-edit.png")
    assert len(requests) == before
    # The pictures of the chat are suggested after a command too.
    expect(page.get_by_role("button", name="Edit", exact=True).last).to_be_visible()
    box = page.get_by_label("Message", exact=True)
    box.fill("/forge:edit ")
    box.press_sequentially("make #for")
    names = page.get_by_role("listbox", name="What can be named")
    expect(names.get_by_role("option").first).to_contain_text("#forge:")
    page.screenshot(path=SHOTS / "forge-edit-names.png")
    page.keyboard.press("Enter")
    expect(box).to_have_value(re.compile(r"^make #forge:\S+\.1 $"))
    expect(page.locator(".slash-chip")).to_have_text("/forge:edit")
    expect(page.locator(".composer-tags mark")).to_have_count(1)
    box.press_sequentially("green")
    page.keyboard.press("Enter")
    expect(page.locator(".forge-pictures, .forge-card, .message.assistant").last).to_be_visible()
    expect(box).to_have_value("")
    # What cannot work leaves the text where it was.
    page.get_by_label("Message", exact=True).fill("/forge:edit #img:9 blue")
    page.keyboard.press("Enter")
    expect(page.get_by_label("Message", exact=True)).not_to_have_value("")
