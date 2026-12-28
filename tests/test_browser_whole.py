"""Whole files as the user sees them: chosen at a file, pinned, offered in a newer version, and refused when too large."""

from __future__ import annotations

from .test_browser import SHOTS, browser, expect, page  # noqa: F401  (fixtures)
from .test_whole import WORDS, book, file_of, roomy, sent  # noqa: F401  (fixture)


def test_whole_files_on_the_page(page, roomy):  # noqa: F811
    page.set_viewport_size({"width": 1600, "height": 950})
    text = WORDS[:120_000] + "\nThe hidden word is pomegranate."
    item = roomy.call("POST", "/api/library", {"name": "log.md", "folder": "House", "text": text})["id"]
    roomy.call("PUT", "/api/library/knowledge?workspace=default", {"path": "House"})
    chat = roomy.new_chat()
    page.goto(f"{roomy.base}/#/chat/{chat}")
    page.reload()
    box, chips = page.locator("#composer"), page.locator(".composer .attachments li")
    # From the Library: all of it, with what it takes.
    page.get_by_role("button", name="Library", exact=True).first.click()
    page.get_by_role("list", name="Library").get_by_role("button", name="House").first.click()
    page.get_by_role("button", name="More for log.md").click()
    page.get_by_role("menuitem", name="Put all of it in the message").click()
    expect(box).to_have_value("#kb:log.md ")
    expect(chips).to_have_count(1)
    expect(chips.first).to_contain_text("~32K tokens, 27% of the context")
    whole = chips.first.get_by_role("button", name="Whole in the chat")
    expect(whole).to_have_attribute("aria-pressed", "true")
    whole.click()
    expect(chips.first).to_contain_text("Only the start goes along")
    chips.first.get_by_role("button", name="Keep whole").click()
    expect(whole).to_have_attribute("aria-pressed", "true")
    page.screenshot(path=SHOTS / "whole-box.png")
    page.reload()
    expect(chips.first.get_by_role("button", name="Kept whole")).to_be_visible()  # The choice is part of the draft.
    box.press("End")
    page.keyboard.type("What is in it?")
    page.get_by_role("button", name="Send (Enter)").click()
    asked = page.locator("article.user")
    expect(asked.get_by_role("button", name="Kept whole")).to_be_visible()
    expect(chips).to_have_count(0)
    roomy.wait(chat)
    assert text in sent(roomy)
    # Listed in what fills the context, where it can be unpinned too.
    page.get_by_role("button", name="Show what fills the context").click()
    listed = page.get_by_role("dialog", name="Context").locator(".whole-list li")
    expect(listed).to_have_count(1)
    page.screenshot(path=SHOTS / "whole-context.png")
    listed.get_by_role("button", name="Unpin: log.md").click()
    expect(asked.get_by_role("button", name="Keep whole")).to_be_visible()
    page.keyboard.press("Escape")
    # A newer version is offered.
    roomy.call("PATCH", f"/api/library/{item}", {"text": text + "\nMore."})
    expect(asked).to_contain_text("Changed in the Library since")
    page.screenshot(path=SHOTS / "whole-newer.png")
    asked.get_by_role("button", name="Use the new version").click()
    expect(asked.get_by_text("Changed in the Library since")).to_have_count(0)
    assert file_of(roomy, chat)[1]["text"].endswith("More.")
    # The article can go into every chat.
    page.get_by_role("list", name="Library").get_by_role("button", name="House").first.click()
    page.get_by_role("list", name="Library").get_by_role("button", name="log.md").first.click()
    page.get_by_role("switch", name="Always give the model all of this").click()
    page.wait_for_function("id => fetch(`/api/library/${id}`).then(r => r.json()).then(i => !!i.always)", arg=item)
    page.screenshot(path=SHOTS / "whole-article.png")
    # Too large: said before it is sent.
    page.locator(".composer input[type=file]").set_input_files(
        {"name": "big.txt", "mimeType": "text/plain", "buffer": (WORDS * 2).encode()}
    )
    chips.first.get_by_role("button", name="Whole in the chat").click()
    expect(page.locator(".composer")).to_contain_text("This does not fit")
    page.screenshot(path=SHOTS / "whole-too-much.png")
