"""Dropping and pasting a chat, and choosing what of it comes along."""

from __future__ import annotations

import json

from playwright.sync_api import expect

from .test_browser import SHOTS, browser, page  # noqa: F401  (fixtures)
from .test_browser_look import too_wide
from .test_import import conversation  # noqa: F401  (fixture)

DROP = """([name, text]) => {
  const data = new DataTransfer(); data.items.add(new File([text], name, { type: "application/json" }));
  window.dispatchEvent(new DragEvent("drop", { dataTransfer: data, bubbles: true, cancelable: true }));
}"""
PASTE = """(text) => {
  const data = new DataTransfer(); data.setData("text/plain", text);
  document.getElementById("composer").dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
}"""


def test_choose_what_to_import(page, client, conversation):  # noqa: F811
    page.evaluate(DROP, ["1.conversation.json", json.dumps(conversation)])
    box = page.get_by_role("dialog", name="Import a chat from LM Studio")
    expect(box.get_by_role("status")).to_have_text("7 of 7 messages")
    expect(box.get_by_label("Post process")).to_be_checked()
    expect(box.get_by_role("button", name="Import", exact=True)).to_be_focused()
    page.screenshot(path=SHOTS / "import.png")
    box.get_by_label("Tool calls").uncheck()
    box.get_by_label("Other versions").uncheck()
    expect(box.get_by_role("status")).to_have_text("4 of 7 messages")
    box.get_by_label("run_js, message 2").first.check()
    box.get_by_label("You, message 4").uncheck()
    expect(box.get_by_role("status")).to_have_text("3 of 7 messages")
    box.get_by_role("button", name="Thought, show all of it").click()
    box.get_by_label("Title").fill("Only the lamp")
    page.screenshot(path=SHOTS / "import-picked.png")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(200)
    assert too_wide(page, "dialog[open]") == []
    page.screenshot(path=SHOTS / "import-390.png")
    page.set_viewport_size({"width": 1600, "height": 900})
    box.get_by_role("button", name="Import", exact=True).click()
    expect(page.get_by_role("heading", name="Only the lamp")).to_be_visible()
    expect(page.locator(".thread")).to_contain_text("Hello hello")
    expect(page.locator(".thread")).not_to_contain_text("Say hello twice")
    chat = client.call("GET", "/api/chats")[0]["id"]
    messages = client.state(chat)["messages"]
    assert len(messages) == 3 and sum(p["type"] == "tool" for m in messages for p in m["parts"]) == 1
    expect(page.locator(".working")).to_have_count(0, timeout=15000)
    assert any(p.get("summary") for p in client.state(chat)["messages"][1]["parts"])


def test_paste_and_several_at_once(page, client, conversation):  # noqa: F811
    page.evaluate(PASTE, json.dumps(conversation))
    page.wait_for_selector("dialog[open]")
    box = page.get_by_role("dialog")
    box.get_by_role("button", name="Untick all").click()
    expect(box.get_by_role("button", name="Import", exact=True)).to_be_disabled()
    box.get_by_role("button", name="Cancel").click()
    expect(page.get_by_label("Message", exact=True)).to_have_value("")
    # Other JSON is only a file, as before.
    page.evaluate(DROP, ["data.json", '{"messages": [{"role": "user"}]}'])
    expect(page.locator(".composer .attachments")).to_contain_text("data.json")
    page.evaluate(PASTE, json.dumps(conversation))
    page.wait_for_selector("dialog[open]")
    page.evaluate(
        """([a, b]) => { const input = document.querySelector('input[aria-label="Chat file to import"]'); const d = new DataTransfer(); d.items.add(new File([b], "b.json")); input.files = d.files; input.dispatchEvent(new Event("change", { bubbles: true })); }""",
        ["", json.dumps({**conversation, "name": "The second one"})],
    )
    expect(box.get_by_role("tab")).to_have_count(2)
    box.get_by_label("Post process").uncheck()
    box.get_by_role("button", name="Import 2 chats").click()
    expect(page.locator(".sidebar .chat-link")).to_have_count(2)
    expect(page.get_by_role("heading", name="The second one")).to_be_visible()
