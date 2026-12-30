"""The prompt of a picture, from the upload to the page."""

from __future__ import annotations

from .test_browser import SHOTS, browser, enter, expect, finished, page
from .test_picture_info import TEXT, items, png


def test_an_upload_keeps_its_prompt(page, client, tmp_path):
    client.served.app.state.api.prompts.tick = 0.1
    page.set_viewport_size({"width": 1500, "height": 1000})
    page.goto(client.base)
    page.get_by_role("button", name="Library", exact=True).click()
    panel = page.get_by_role("complementary", name="Library")
    # Larger than what is drawn again otherwise.
    panel.get_by_label("Files for the Library").set_input_files(
        str(png(tmp_path / "fox.png", (2400, 1600), parameters=TEXT))
    )
    items(client, "fox.png")
    panel.get_by_role("button", name="fox.png").first.click()
    how = page.get_by_role("region", name="How it was made")
    expect(how).to_contain_text("made with Forge Neo")
    expect(how).to_contain_text("a fox in the snow, <lora:winter:0.8>")
    expect(how).to_contain_text("blurry, text")
    how.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "picture-prompt.png")


def shoot(page, name: str) -> None:
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        page.wait_for_timeout(300)
        page.screenshot(path=SHOTS / f"prompt-mark-{name}-{scheme}.png")


def test_the_prompt_of_an_attached_picture_is_a_switch(browser, client, requests, tmp_path):
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    fox = png(tmp_path / "fox.png", (832, 1216), parameters=TEXT)
    plain = png(tmp_path / "plain.png", (800, 600))
    for name, size, touch in (("wide", (1300, 850), False), ("phone", (390, 844), True)):
        context = browser.new_context(viewport={"width": size[0], "height": size[1]}, has_touch=touch, is_mobile=touch)
        enter(context, client)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.goto(client.base)
        press = (lambda what: what.tap()) if touch else (lambda what: what.click())
        box = page.locator(".composer")
        box.locator("input[type=file]").first.set_input_files([str(fox), str(plain)])
        mark = box.get_by_role("button", name="Give the model the prompt of fox.png")
        expect(mark).to_have_attribute("aria-pressed", "false")
        expect(box.locator(".attachments img")).to_have_count(2)
        expect(box.locator(".prompt-mark")).to_have_count(1)
        shoot(page, f"{name}-off")
        press(mark)
        expect(mark).to_have_attribute("aria-pressed", "true")
        shoot(page, f"{name}-on")
        # Taking the picture out is still another button.
        apart = mark.bounding_box(), box.get_by_role("button", name="Remove fox.png").bounding_box()
        assert apart[0]["y"] > apart[1]["y"] + apart[1]["height"]
        requests.clear()
        box.get_by_role("textbox").first.fill("what is this")
        box.get_by_role("textbox").first.press("Control+Enter" if touch else "Enter")
        sent = page.locator("article .prompt-mark")
        expect(sent).to_have_attribute("aria-pressed", "true")
        finished(page, "")
        assert any("a fox in the snow" in str(r["messages"]) for r in requests)
        press(sent)
        expect(sent).to_have_attribute("aria-pressed", "false")
        shoot(page, f"{name}-sent")
        context.close()
