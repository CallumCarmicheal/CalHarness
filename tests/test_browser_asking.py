"""Prompts with controls, their time limit, and the call for attention, in a real browser."""

from __future__ import annotations

import json

import pytest
from PIL import Image
from playwright.sync_api import expect

from .test_browser import SHOTS, browser, finished, last, page, say  # noqa: F401  (fixtures)
from .test_browser_look import too_wide

COUNT = """
window.sounds = 0; window.notes = [];
const start = OscillatorNode.prototype.start; OscillatorNode.prototype.start = function (...a) { window.sounds++; return start.apply(this, a); };
window.Notification = class { static permission = "granted"; static async requestPermission() { return "granted"; } constructor(title, more) { window.notes.push([title, more.body]); } close() {} };
"""


@pytest.fixture(autouse=True)
def questions(client):
    client.call("PATCH", "/api/servers/user", {"enabled": True})


def ask(**args) -> str:
    return f"call user__ask_user {json.dumps(args)}"


def test_the_model_asks_and_the_user_answers(page, client):
    say(page, ask(question="Which colour should the lamp have?", choices=["Warm red", "Deep blue", "No colour at all"]))
    card = page.get_by_role("region", name="The model asks you")
    expect(card).to_contain_text("Which colour should the lamp have?")
    expect(card.locator(".ask-always")).to_have_count(0)
    page.screenshot(path=SHOTS / "ask-user.png")
    card.get_by_role("button", name="Send answer").click()
    expect(card.get_by_role("alert")).to_contain_text("Pick or write an answer first")
    card.get_by_label("Deep blue").check()
    card.get_by_label("Your own answer").fill("Dark green")
    expect(card.get_by_label("Other", exact=True)).to_be_checked()
    expect(card.get_by_label("Deep blue")).not_to_be_checked()
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(300)
    assert too_wide(page, "main") == []
    page.screenshot(path=SHOTS / "ask-user-390.png")
    page.set_viewport_size({"width": 1600, "height": 900})
    page.keyboard.press("Control+Enter")
    settled = page.get_by_role("region", name="Question from the model")
    expect(settled).to_contain_text("Dark green")
    finished(page, "The user answered: Dark green")
    page.screenshot(path=SHOTS / "ask-user-done.png")


def test_a_folder_prompt_with_a_time_limit(page, client, tmp_path):
    client.call("PATCH", "/api/servers/images", {"enabled": True})
    for name in ("in", "Holidays 2026"):
        (tmp_path / name).mkdir()
    Image.new("RGB", (8, 8), "red").save(tmp_path / "Holidays 2026" / "b.png")
    client.call("PATCH", "/api/settings", {"image_folders": [str(tmp_path / "in")]})
    client.call("PUT", "/api/permissions", {"server": "images", "tool": "list_images", "limit": 20})
    say(page, "call images__list_images " + json.dumps({"folder": str(tmp_path / "Holidays 2026")}))
    card = page.get_by_role("region", name="Allow list_images?")
    expect(card).to_contain_text("not in a folder you allowed")
    expect(card).to_contain_text("left to answer")
    page.screenshot(path=SHOTS / "ask-folder.png")
    card.get_by_role("button", name="Take your time").click()
    expect(card).not_to_contain_text("left to answer")
    card.get_by_label("Allow it in this chat").check()
    card.get_by_role("button", name="Proceed").click()
    expect(last(page)).to_contain_text("b.png")
    client.call("PUT", "/api/permissions", {"server": "user", "tool": "ask_user", "limit": 1})
    say(page, ask(question="Are you there?"))
    late = page.get_by_role("region", name="Question from the model")
    expect(late).to_contain_text("You did not answer in time", timeout=8000)
    late.get_by_role("button", name="Answer now").click()
    expect(page.get_by_label("Message", exact=True)).to_have_value("> Are you there?\n\n")


def test_only_one_tab_calls_the_user(page, client):
    """The question comes in a chat that no tab has open, so each of them would have a reason to call."""
    context = page.context
    context.add_init_script(COUNT)
    page.evaluate("localStorage.setItem('notify', 'on')")
    tabs = [page, context.new_page(), context.new_page()]
    for tab in tabs:
        tab.goto(client.base)
        tab.get_by_label("Message", exact=True).click()
    chat = client.new_chat()
    client.call("PATCH", f"/api/chats/{chat}", {"title": "Lamps"})
    client.send(chat, ask(question="Which one?"), wait=False)
    for tab in tabs:
        tab.reload()
        tab.get_by_label("Message", exact=True).click()
    page.wait_for_timeout(2500)
    notes = [n for tab in tabs for n in tab.evaluate("window.notes")]
    assert notes == [["CalHarness needs your answer", "Lamps"]]
    assert sum(tab.evaluate("window.sounds") for tab in tabs) == 2  # Two notes of one chime.


def test_no_call_for_the_chat_in_view(page, client):
    page.evaluate(f"() => {{ {COUNT} }}")
    say(page, ask(question="Which one?"))
    expect(page.get_by_role("region", name="The model asks you")).to_be_visible()
    page.wait_for_timeout(1500)
    assert page.evaluate("[window.sounds, window.notes.length]") == [0, 0]


def test_the_settings(page, client):
    page.get_by_role("button", name="App settings").click()
    box = page.get_by_role("dialog", name="Settings")
    box.get_by_role("searchbox", name="Search settings").fill("notification")
    expect(box.get_by_label("Show a notification")).to_be_visible()
    expect(box.get_by_label("Seconds a tool waits for your answer").first).to_be_visible()
    page.screenshot(path=SHOTS / "attention-settings.png")
    box.get_by_role("searchbox", name="Search settings").fill("tools")
    box.get_by_role("region", name="Questions to you").locator(".fold").click()
    wait = box.get_by_label("How long ask_user waits for you")
    wait.select_option("300")
    expect(wait).to_have_value("300")
    page.screenshot(path=SHOTS / "wait-per-tool.png")
    assert client.call("GET", "/api/settings")["answer_limits"]["user/ask_user"] == 300


def test_about(page):
    page.get_by_role("button", name="App settings").click()
    box = page.get_by_role("dialog", name="Settings")
    box.get_by_role("searchbox", name="Search settings").fill("version")
    expect(box.locator(".about")).to_contain_text("The source code")
    page.screenshot(path=SHOTS / "about.png")


def test_choices_that_are_pictures(page, client):
    import base64

    from .fake_mcp import png

    chat = client.new_chat()
    for i, colour in enumerate(((200, 60, 50), (40, 120, 200), (60, 160, 90))):
        photo = client.call(
            "POST",
            "/api/attachments",
            {"name": f"{i}.png", "data": base64.b64encode(png(colour, (300, 200 + 100 * i))).decode()},
        )
        client.send(chat, "look", attachments=[photo])
    client.send(
        chat,
        'call user__ask_user {"question": "Which picture do you mean?", "choices": ["#img:1", "#img:2", "#img:3"]}',
        wait=False,
    )
    page.goto(f"{client.base}/#/chat/{chat}")
    card = page.locator(".tool-ask")
    page.wait_for_timeout(500)
    page.screenshot(path=SHOTS / "choices-pictures.png")
    expect(card.locator(".choices label img")).to_have_count(3)
    card.get_by_role("radio", name="#img:2").check()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "choices-pictures.png")
    card.get_by_role("button", name="Send answer").click()
    expect(page.locator(".settled")).to_contain_text("#img:2")
