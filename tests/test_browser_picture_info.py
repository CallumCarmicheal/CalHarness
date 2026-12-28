"""The prompt of a picture, from the upload to the page."""

from __future__ import annotations

from .test_browser import SHOTS, browser, expect, page  # noqa: F401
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
