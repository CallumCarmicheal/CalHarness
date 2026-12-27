"""The page for the user's own words for plugins and MCP servers."""

from __future__ import annotations

from .test_browser import SHOTS, browser, choose_model, expect, last, page, say  # noqa: F401
from .test_browser_look import settings
from .test_texts import plugin, rows, save


def test_own_words_and_a_new_original(page, client, tmp_path):
    plugin(client, tmp_path)
    page.set_viewport_size({"width": 1400, "height": 1000})
    page.goto(client.base)
    settings(page)
    page.get_by_role("button", name="What the model is told…").click()
    box = page.get_by_role("region", name="What Lamps tells the model")
    box.get_by_role("button", name="What it tells the model").click()
    expect(box.locator("pre").first).to_contain_text("Use the lamp.")
    box.get_by_role("radio", name="My own text").check()
    field = box.get_by_role("textbox", name="Your text")
    expect(field).to_have_value("Be brief.\nUse the lamp.\nSay please.")  # It starts from the original.
    field.fill("Be brief.\nUse MY lamp.\nSay please.")
    box.get_by_role("button", name="Compare with the original").click()
    expect(box.locator(".diff .added")).to_have_text("+Use MY lamp.")
    # What is not saved is there again.
    box.get_by_role("button", name="Close").click()
    settings(page)
    page.get_by_role("button", name="What the model is told…").click()
    expect(box.get_by_text("Not saved", exact=True)).to_be_visible()
    box.get_by_role("button", name="What it tells the model").click()
    box.get_by_role("button", name="Save", exact=True).click()
    expect(box.get_by_role("button", name="Save", exact=True)).to_be_disabled()
    page.screenshot(path=SHOTS / "own-texts.png")
    assert rows(client)["prompt"]["result"] == "Be brief.\nUse MY lamp.\nSay please."
    # The original changes at the same place.
    plugin(client, tmp_path, prompt="Be brief.\nUse no lamp.\nSay please.")
    page.reload()
    page.get_by_role("button", name="New texts of plugins or servers").click()
    page.get_by_role("button", name="Lamps has new texts").click()
    news = box.get_by_role("region", name="The original has changed")
    expect(news.locator(".diff .added")).to_have_text("+Use no lamp.")
    expect(news.get_by_role("button", name="Merge", exact=True)).to_have_count(0)
    page.screenshot(path=SHOTS / "own-texts-changed.png")
    news.get_by_role("button", name="Merge in a chat").click()
    expect(box).to_have_count(0)
    composer = page.locator("#composer")
    expect(composer).not_to_have_value("")
    for words in ("Use the lamp.", "Use no lamp.", "Use MY lamp.", "```own-text:plugin-lamps:prompt"):
        assert words in composer.input_value()
    # A reply with the text, which goes into the window and counts once it is saved.
    composer.fill("")
    choose_model(page, "Fake Good")
    say(page, "\n\n```own-text:plugin-lamps:prompt\nBe brief.\nUse no lamp but MINE.\n```")
    last(page).get_by_role("button", name="Use this text").click()
    expect(field).to_have_value("Be brief.\nUse no lamp but MINE.")
    page.screenshot(path=SHOTS / "own-texts-draft.png")
    assert "MY lamp" in rows(client)["prompt"]["result"]
    box.get_by_role("button", name="Save", exact=True).click()
    expect(news).to_have_count(0)
    box.get_by_role("button", name="Close").click()
    expect(page.get_by_role("button", name="Nothing waits for you")).to_be_visible()
    assert rows(client)["prompt"]["result"] == "Be brief.\nUse no lamp but MINE."


def test_merging_without_a_clash(page, client, tmp_path):
    plugin(client, tmp_path)
    save(client, "prompt", "replace", "Be brief.\nUse MY lamp.\nSay please.")
    plugin(client, tmp_path, prompt="Always.\nBe brief.\nUse the lamp.\nSay please.")
    page.goto(client.base)
    page.get_by_role("button", name="New texts of plugins or servers").click()
    page.get_by_role("button", name="Lamps has new texts").click()
    box = page.get_by_role("region", name="What Lamps tells the model")
    box.get_by_role("button", name="Merge", exact=True).click()
    box.get_by_role("button", name="Save", exact=True).click()
    expect(box.get_by_role("region", name="The original has changed")).to_have_count(0)
    assert rows(client)["prompt"]["result"] == "Always.\nBe brief.\nUse MY lamp.\nSay please."
