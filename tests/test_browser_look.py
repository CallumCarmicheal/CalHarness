"""The Appearance page, the thinking box, editing tool results, and that nothing is wider than its box."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

from .test_browser import SHOTS, browser, choose_model, finished, last, page, say
from .test_plugins import chance, forge
from .tool_helpers import add, allow, config


def var(page, name: str) -> str:
    return page.evaluate("n => getComputedStyle(document.documentElement).getPropertyValue(n)", name).strip()


def too_wide(page, inside: str) -> list[str]:
    """Boxes that need sideways scrolling although they are not made for it."""
    return page.evaluate(
        """s => [...document.querySelectorAll(`${s}, ${s} *`)].filter(e => !e.matches('.section-nav .parts') && e.scrollWidth > e.clientWidth + 1 && e.clientWidth
        && ['auto', 'scroll'].includes(getComputedStyle(e).overflowX)).map(e => e.tagName + '.' + e.className)""",
        inside,
    )


def view(page, name: str):
    open_view(page, name)
    return page.get_by_role("complementary", name=name)


def open_view(page, name: str):
    if page.viewport_size["width"] <= 720:  # There it is one button in the top bar.
        page.get_by_role("button", name="Views and settings").click()
        page.get_by_role("menuitem", name=name, exact=True).click()
    else:
        page.get_by_role("toolbar", name="Right sidebar").get_by_role("button", name=name, exact=True).click()


def settings(page, section: str | None = None, chats: bool = False):
    """`chats`: on the side of what chats start with."""
    open_view(page, "Settings")
    dialog = page.get_by_role("dialog", name="Settings")
    if chats:
        dialog.get_by_role("radio", name="Chat", exact=True).check()
        dialog.get_by_role("radio", name="Defaults").check()
    if section:
        dialog.get_by_role("navigation").get_by_role("button", name=section, exact=True).click()
    return dialog


def test_appearance_applies_and_is_kept(page, client):
    say(page, "markdown please")
    finished(page, "Second point")
    panel = view(page, "Appearance")
    page.screenshot(path=SHOTS / "appearance-light.png")
    panel.get_by_label("Dark", exact=True).check()
    panel.get_by_role("button", name="Show all").click()
    panel.get_by_role("radio", name="Tokyo Night").click()
    panel.get_by_role("radio", name="Orange").click()
    panel.get_by_role("slider", name="Text size").fill("18")
    panel.get_by_role("slider", name="Rounded corners").fill("0")
    panel.get_by_role("combobox", name="Font", exact=True).select_option("serif")
    panel.get_by_label("Plain", exact=True).check()
    panel.get_by_label("Your own CSS").fill(".topbar h1 { letter-spacing: 3px }")
    page.screenshot(path=SHOTS / "appearance-dark.png")
    for check in ("before", "after"):
        assert (var(page, "--size"), var(page, "--openui-radius-m")) == ("18px", "0px")
        assert page.evaluate("getComputedStyle(document.querySelector('main')).backgroundColor") == "rgb(26, 27, 38)"
        assert "Georgia" in page.evaluate("getComputedStyle(document.body).fontFamily")
        assert "18px" in var(page, "--openui-text-body-default")  # Visual replies follow too.
        assert page.evaluate("getComputedStyle(document.querySelector('.topbar h1')).letterSpacing") == "3px"
        if check == "before":
            page.wait_for_timeout(700)
            page.evaluate("localStorage.clear()")  # So it must come from the server.
            page.reload()
            expect(page.locator("html")).to_have_attribute("data-messages", "plain")
    page.goto(client.base + "/?safe")
    expect(page.locator("html")).to_have_attribute("data-messages", "plain")
    assert page.evaluate("getComputedStyle(document.querySelector('.topbar h1')).letterSpacing") == "normal"
    view(page, "Appearance").get_by_role("button", name="Back to the original look").click()
    page.get_by_role("dialog", name="Go back to the original look?").get_by_role("button", name="Restore").click()
    expect(page.get_by_role("dialog", name="Go back to the original look?")).to_have_count(0)
    assert var(page, "--size") == "15px"


CODE = '```python\ndef total(prices):  # adds\n    return sum(prices) + 1\n```\n\n```\n{"name": "lamp", "price": 40, "tags": ["a", "b"], "on": true}\n```\n\n```nonsense\nx\n```'


def test_code_is_coloured_by_the_theme(page, client):
    say(page, "hello")
    finished(page, "You said: hello")
    client.call("PATCH", f"/api/messages/{last(page).get_attribute('data-message-id')}", {"texts": {"0": CODE}})
    blocks = last(page).locator(".code-block")
    expect(blocks.first.locator(".code-title")).to_contain_text("Python")
    colour = "e => getComputedStyle(e).color"
    before = blocks.first.locator(".hljs-keyword").first.evaluate(colour)
    assert before != blocks.first.locator(".hljs-comment").evaluate(colour)
    view(page, "Appearance").get_by_label("Code colours").select_option("dracula")
    page.wait_for_function("old => getComputedStyle(document.querySelector('.hljs-keyword')).color !== old", arg=before)
    page.screenshot(path=SHOTS / "code-light.png")
    blocks.first.get_by_role("button", name="Copy code").click()
    assert page.evaluate("navigator.clipboard.readText()").startswith("def total(prices):  # adds")


def test_context_popover(page):
    say(page, "hello there")
    finished(page, "You said: hello there")
    page.get_by_label("Message", exact=True).fill("a draft " * 60)
    page.get_by_role("button", name="Show what fills the context").click()
    box = page.get_by_role("dialog", name="Context")
    for name in ("Your messages", "Replies", "Draft", "Kept for the reply", "Free"):
        expect(box).to_contain_text(name)
    page.screenshot(path=SHOTS / "context-popover.png")
    page.keyboard.press("Escape")
    expect(box).to_have_count(0)
    expect(page.get_by_role("complementary", name="Session")).to_contain_text("Your messages")


def test_plugin_buttons(page, client, forge):
    # Before it is on, so that it never asks at its usual address, where the user's own may be.
    client.call("PATCH", "/api/plugins/forge", {"settings": {"url": "http://127.0.0.1:9"}})
    page.reload()
    choose_model(page, "fake-good")
    panel = settings(page, "Plugins")
    panel.get_by_role("switch", name="Forge image generator").click()
    panel.get_by_label("Forge address").fill(f"http://127.0.0.1:{forge.port}")
    panel.get_by_label("Forge address").press("Enter")
    nav = panel.get_by_role("navigation")
    # What only counts without a preset is folded, until one goes there, looks for it or gives a chat its own.
    width = panel.get_by_label("Width", exact=True)
    expect(panel.get_by_role("heading", name="Without a preset")).to_be_visible()
    expect(width).to_be_hidden()
    panel.get_by_role("searchbox", name="Search settings").fill("cfg scale")
    expect(panel.get_by_label("CFG scale").first).to_be_visible()
    panel.get_by_role("searchbox", name="Search settings").fill("")
    expect(width).to_be_hidden()
    panel.get_by_role("button", name="Without a preset", expanded=False).scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "plugins-folded.png")
    nav.get_by_role("button", name="Without a preset", exact=True).click()  # A part of the plugin's own section.
    expect(nav.locator("[aria-current]")).to_have_text("Forge image generator")
    expect(panel.get_by_role("heading", name="Without a preset")).to_be_in_viewport()
    expect(width).to_be_visible()
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "plugins.png")
    panel.get_by_role("button", name="Close").click()
    say(page, "say ```forgeui.positive\nslow lighthouse at dusk\n```")
    finished(page, "lighthouse")
    client.call(
        "PATCH",
        f"/api/messages/{last(page).get_attribute('data-message-id')}",
        {
            "texts": {
                "0": "Here is a prompt:\n\n```forgeui.positive\nslow lighthouse at dusk, waves, warm light\n```\n\n```forgeui.negative\nfog\n```"
            }
        },
    )
    last(page).get_by_role("button", name="Generate", exact=True).click()
    expect(last(page).locator(".extra .shimmer")).to_have_text("Generating the image…")
    expect(last(page).locator(".extra img")).to_be_visible()
    page.screenshot(path=SHOTS / "plugin-image.png")
    extra = last(page).locator(".extra")
    expect(extra).to_contain_text("Seed 4242")
    eye = lambda name: extra.get_by_role("button", name=name).locator("path").get_attribute("d")  # noqa: E731
    hidden = eye("Show to the model")
    extra.get_by_role("button", name="Show to the model").click()
    expect(extra.get_by_role("button", name="Hide from the model")).to_be_visible()
    assert eye("Hide from the model") != hidden  # The icon says it as well.
    last(page).get_by_role("button", name="Generate and review").click()
    expect(page.locator("article")).to_have_count(4, timeout=15000)
    finished(page, "You said")
    page.screenshot(path=SHOTS / "plugin-review.png")


def test_thinking_box(page):
    say(page, "slow long thoughts")
    box = last(page).get_by_role("region", name="Thinking")
    expect(box.locator(".shimmer")).to_have_text("Thinking")
    expect(box).to_contain_text("Thought 10.", timeout=15000)
    body = box.locator(".fold-body")
    assert (
        body.evaluate("e => e.scrollHeight - e.scrollTop - e.clientHeight") < 60
        and body.evaluate("e => e.clientHeight") < 140
    )
    page.screenshot(path=SHOTS / "thinking-light.png")
    box.get_by_role("button").click()
    assert body.evaluate("e => e.clientHeight") > 140
    box.get_by_role("button").click()  # Folding it goes back to the small area.
    assert 0 < body.evaluate("e => e.clientHeight") < 140
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(250)
    page.screenshot(path=SHOTS / "thinking-dark.png")
    expect(last(page)).to_contain_text("You said: slow long thoughts", timeout=15000)
    expect(body).to_have_count(0)
    expect(box.get_by_role("button")).to_contain_text("Thought for")
    box.get_by_role("button").click()
    expect(box).to_contain_text("Thought 1.")


def test_tool_results_can_be_edited(page, client):
    add(client, fake=config())
    client.wait_server("fake")
    allow(client, "echo")
    say(page, 'call fake__echo {"text": "wrong"}')
    finished(page, "Tool said: echo: wrong")
    last(page).get_by_role("button", name="Edit").click()
    page.locator(".editor").get_by_role("button", name="echo", exact=False).first.click()
    page.get_by_label("Result of echo").fill("right")
    page.screenshot(path=SHOTS / "edit-tool.png")
    page.get_by_role("button", name="Save", exact=True).click()
    card = last(page).get_by_role("region", name="Tool call: echo")
    expect(card).to_contain_text("Edited")
    card.get_by_role("button").first.click()
    expect(card).to_contain_text("right")
    card.get_by_role("button", name="Result").click()
    card.get_by_role("button", name="Show the original").click()
    expect(card).to_contain_text("echo: wrong")


def test_thoughts_and_calls_can_be_edited(page, client):
    add(client, fake=config())
    client.wait_server("fake")
    allow(client, "echo")
    say(page, 'call pondering fake__echo {"text": "wrong"}')
    finished(page, "Tool said: echo: wrong")
    last(page).get_by_role("button", name="Edit").click()
    editor = page.locator(".editor")
    expect(editor.locator("textarea")).to_have_count(1)  # The steps start closed.
    editor.get_by_role("button", name="Open all steps").click()
    editor.get_by_label("Thought", exact=True).last.fill("I will echo it.")
    args = editor.get_by_label("Arguments of echo")
    args.fill("{oops")
    expect(editor.get_by_role("alert")).to_contain_text("Not valid JSON")
    expect(editor.get_by_role("button", name="Save")).to_be_disabled()
    args.fill('{"text": "right"}')
    page.screenshot(path=SHOTS / "editor.png")
    editor.get_by_role("button", name="Save 2 changes").click()
    expect(editor).to_have_count(0)
    chat = page.url.rsplit("/", 1)[1]
    parts = client.state(chat)["messages"][-1]["parts"]
    assert parts[0]["text"] == "I will echo it." and parts[1]["args"] == parts[1]["input"] == {"text": "right"}
    page.set_viewport_size({"width": 390, "height": 800})
    page.reload()
    last(page).get_by_role("button", name="Edit").click()
    editor.get_by_role("button", name="Remove Thought").click()
    expect(editor.locator(".edit-part.gone")).to_have_count(1)
    page.screenshot(path=SHOTS / "editor-390.png")
    editor.get_by_role("button", name="Save", exact=True).click()
    expect(editor).to_have_count(0)
    assert [p["type"] for p in client.state(chat)["messages"][-1]["parts"]] == ["tool", "text"]


@pytest.mark.parametrize("width", [1600, 700])
def test_nothing_is_wider_than_its_box(page, client, width):
    page.set_viewport_size({"width": width, "height": 800})
    client.call("PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"url": "http://127.0.0.1:9"}})
    page.reload()
    choose_model(page, "fake-good")
    for name in ("Chat settings", "Session", "Appearance"):
        if name == "Chat settings" and width == 1600:
            say(page, "hello")
            finished(page, "You said: hello")
        view(page, name)
        page.wait_for_timeout(150)
        assert too_wide(page, ".inspector") == [], name
        page.screenshot(path=SHOTS / f"{name.lower().replace(' ', '-')}-{width}.png")
    dialog = settings(page)
    for name in ("Model server", "Thinking and tool calls", "Colours and theme", "Tools", "Plugins"):
        dialog.get_by_role("navigation").get_by_role("button", name=name, exact=True).click()
        page.wait_for_timeout(500)
        if name == "Tools":
            dialog.locator("[data-section=Tools] .fold").first.click()
            expect(dialog.get_by_label("Permission for view_images")).to_be_visible()
        assert too_wide(page, ".settings-content") == [], name
        page.screenshot(path=SHOTS / f"settings-{name.split()[0].lower()}-{width}.png")


def test_settings_search_and_scroll_spy(page, client):
    dialog = settings(page)
    nav, search = dialog.get_by_role("navigation"), dialog.get_by_label("Search settings")
    current = nav.locator("[aria-current]")
    expect(current).to_have_text("Model server")
    content = dialog.locator(".settings-content")
    content.hover()
    page.mouse.wheel(0, 30000)
    expect(current).to_have_text("About CalHarness")
    page.mouse.wheel(0, -30000)
    expect(current).to_have_text("Model server")
    nav.get_by_role("button", name="Size and layout").click()
    expect(dialog.get_by_role("heading", name="Size and layout")).to_be_in_viewport()
    expect(current).to_have_text("Size and layout")

    search.fill("summar")
    expect(dialog.get_by_label("Model for summaries")).to_be_visible()
    expect(dialog.get_by_label(re.compile("^Address(?! of)"))).to_be_hidden()
    expect(dialog.get_by_text("While the model thinks")).to_be_hidden()
    page.screenshot(path=SHOTS / "settings-search.png")
    search.fill("mcp")  # Another word for Tools.
    expect(dialog.get_by_role("button", name="Add a server")).to_be_visible()
    search.fill("dracula")  # A choice inside a list.
    expect(dialog.get_by_label("Code colours")).to_be_visible()
    search.fill("127.0.0.1")  # A value.
    expect(dialog.get_by_label(re.compile("^Address(?! of)"))).to_be_visible()
    search.fill("list_images")  # A tool.
    expect(nav.get_by_role("button", name="Tools", exact=True)).to_be_visible()
    search.fill("zzz")
    expect(dialog.get_by_role("status")).to_contain_text("No setting matches")
    page.keyboard.press("Escape")
    expect(search).to_have_value("")
    dialog.get_by_role("radio", name="Chat", exact=True).check()
    dialog.get_by_label("Tool steps per reply").fill("7")
    dialog.get_by_label("Tool steps per reply").press("Enter")
    dialog.get_by_label("Seconds per tool call").fill("0")  # Not allowed, so not sent.
    dialog.get_by_role("switch", name="Generate summaries").click()
    page.wait_for_timeout(200)
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    saved = client.call("GET", "/api/settings")
    assert saved["max_steps"] == 7 and saved["tool_timeout"] > 0 and saved["summaries"]


def test_worked_section_with_summaries(page, client):
    add(client, fake=config())
    client.wait_server("fake")
    allow(client, "echo")
    client.call("PATCH", "/api/settings", {"summaries": True})
    say(page, 'call pondering fake__echo {"text": "a"} >> fake__echo {"text": "b"}')
    finished(page, "Tool said:")
    worked = last(page).locator(".steps-title")
    expect(worked).to_contain_text("Used echo ×2 – Echoed the words back")
    page.screenshot(path=SHOTS / "worked-closed.png")
    worked.click()
    expect(last(page).get_by_role("region", name="Thinking").first).to_contain_text(
        "I worked out what the lamp is for."
    )
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(250)
    page.screenshot(path=SHOTS / "worked-open.png")
    thought = last(page).get_by_role("region", name="Thinking").first
    thought.get_by_role("button").click()
    expect(thought.get_by_role("heading")).to_have_text(["Summary", "Full thought"])
    page.screenshot(path=SHOTS / "thought-open.png")
    thought.get_by_role("button").click()
    worked.click(button="right")
    page.get_by_role("menuitem", name="Summarise again").click()
    expect(worked).to_contain_text("Echoed the words back")
    panel = view(page, "Appearance")
    panel.get_by_role("switch", name="Compact reasoning").click()
    expect(worked).to_have_count(0)
    page.screenshot(path=SHOTS / "steps-inline.png")
    # One line each, however long the text beside a label is.
    card = last(page).locator(".tool-card").first
    card.get_by_role("button").first.click()
    assert card.get_by_role("button", name="Result").evaluate("e => e.clientHeight") < 45


def test_right_click_menus_and_new_title(page, client):
    say(page, "why do cats purr")
    finished(page, "You said")
    row = page.locator(".sidebar .current")
    row.click(button="right")
    menu = page.get_by_role("menu")
    page.wait_for_timeout(300)
    assert menu.evaluate("e => e.clientHeight") > 200
    page.screenshot(path=SHOTS / "context-menu.png")
    page.keyboard.press("ArrowDown")
    expect(menu.get_by_role("menuitem", name="Open in a new tab")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(menu.get_by_role("menuitem", name="Pin")).to_be_focused()
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)
    row.click(button="right")
    menu.get_by_role("menuitem", name="Regenerate smart title").click()
    dialog = page.get_by_role("dialog", name="Regenerate smart title")
    expect(dialog.get_by_label("Side chat")).to_contain_text("why do cats purr")
    name = dialog.get_by_label("Do you want to rename")
    expect(name).to_have_value("A fresh name")
    page.screenshot(path=SHOTS / "new-title.png")
    dialog.get_by_role("button", name="Try again").click()
    expect(name).to_have_value("A second name")
    expect(row).not_to_contain_text("A second name")  # Nothing changes before the answer.
    dialog.get_by_role("button", name="Rename").click()
    expect(row).to_contain_text("A second name")
    last(page).locator(".content").click(button="right", position={"x": 300, "y": 5})
    expect(menu.get_by_role("menuitem", name="Continue")).to_be_visible()
    page.mouse.click(5, 5)
    expect(menu).to_have_count(0)


def test_smart_title_reaches_the_list(page, client):
    client.call("PATCH", "/api/settings", {"smart_titles": True})
    say(page, "why do cats purr")
    expect(page.get_by_role("heading", level=1)).to_have_text("A fresh name")
    expect(page.locator(".sidebar .current")).to_contain_text("A fresh name")


def test_settings_of_one_chat(page, client):
    say(page, "hello")
    finished(page, "You said: hello")
    dialog = settings(page, "Visual replies", chats=True)
    dialog.get_by_label("Visual replies").select_option("always")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "settings-defaults.png")
    # The title stays in view while its settings scroll by.
    dialog.locator(".settings-content").evaluate("e => e.scrollBy(0, 260)")
    title = dialog.get_by_role("heading", name="Visual replies").bounding_box()
    assert abs(title["y"] - dialog.locator(".settings-content").bounding_box()["y"]) < 40
    dialog.get_by_role("radio", name="Current (1)").check()  # Its model was chosen.
    nav = dialog.get_by_role("navigation")
    expect(nav.get_by_role("button", name="Colours and theme")).to_have_count(0)
    expect(dialog.get_by_label(re.compile("^Address(?! of)"))).to_have_count(0)
    box = dialog.get_by_label("Visual replies")
    expect(box).to_have_value("always")
    box.select_option("off")
    replies = dialog.locator("[data-section='Visual replies']")
    expect(replies.get_by_text("Only in this chat")).to_contain_text("By default: Always")
    dialog.get_by_label("Tool steps per reply").fill("5")
    page.keyboard.press("Tab")
    expect(dialog.get_by_text("Current (3)")).to_be_visible()
    # The list says where they are, and a button goes from one to the next.
    expect(nav.locator(".own-count")).to_have_text(["1", "1", "1"])
    expect(nav.get_by_role("button", name="Limits").locator(".own-count")).to_be_visible()
    page.screenshot(path=SHOTS / "settings-chat.png")
    after = dialog.get_by_role("button", name="Show the next of 3 that differ")
    for section in ("Model and prompt", "Visual replies", "Limits", "Model and prompt"):
        after.click()
        expect(nav.locator("[aria-current]")).to_contain_text(section)
        expect(dialog.locator(".found-setting").last).to_be_in_viewport()
    chat = client.call("GET", "/api/chats")[0]
    assert (chat["ui_mode"], chat["overrides"]) == ("off", {"max_steps": 5})
    dialog.get_by_role("radio", name="Defaults").check()
    expect(dialog.get_by_text("The open chat has its own: Off")).to_be_visible()
    dialog.get_by_role("radio", name="Current (3)").check()
    replies.get_by_role("button", name="Use the default").click()
    expect(dialog.get_by_label("Visual replies")).to_have_value("always")
    dialog.get_by_label("Search settings").fill("steps")
    expect(dialog.get_by_label("Tool steps per reply")).to_be_visible()
    expect(dialog.get_by_label("System prompt")).to_be_hidden()


def test_themes_of_ones_own(page, client):
    page.set_viewport_size({"width": 1500, "height": 950})
    open_view(page, "Appearance")
    box = page.get_by_role("complementary", name="Appearance")
    # Nine at first. The chosen one stays when the rest is hidden again.
    themes = box.get_by_role("radiogroup", name="Colours", exact=True)
    expect(themes.get_by_role("radio")).to_have_count(9)
    page.screenshot(path=SHOTS / "themes-few.png")
    themes.get_by_role("button", name="Show all").click()
    themes.get_by_role("radio", name="Sakura").click()
    themes.get_by_role("button", name="Show fewer").click()
    expect(themes.get_by_role("radio")).to_have_count(9)
    expect(themes.get_by_role("radio", name="Sakura")).to_be_checked()
    box.get_by_role("switch", name="Separate themes for light and dark").click()
    box.get_by_role("radiogroup", name="Theme when it is dark").get_by_role("radio", name="Your own").click()
    box.get_by_label("Start from").select_option("ocean")
    own = box.get_by_role("group", name="Your own theme")
    expect(own).to_contain_text("#071a24")
    own.get_by_role("button", name="Accent, dark").click()
    picker = page.get_by_role("dialog", name="Accent, dark")
    picker.get_by_label("Colour code").fill("f80")
    expect(own).to_contain_text("#ff8800")
    page.keyboard.press("Escape")
    # The wheel: red is at the right edge, and the middle is white.
    box.get_by_role("button", name="Custom colour").click()
    picker = page.get_by_role("dialog", name="Custom colour")
    wheel, code = picker.get_by_role("slider", name="Colour"), picker.get_by_label("Colour code")
    picker.get_by_label("Brightness").fill("100")
    wheel.click(position={"x": 199, "y": 100})
    expect(code).to_have_value(re.compile("^#ff0[0-9a-f]0[0-9a-f]$"))
    wheel.click(position={"x": 100, "y": 100})
    expect(code).to_have_value("#ffffff")
    code.fill("#3366cc")
    page.keyboard.press("Tab")
    picker.get_by_role("button", name="Save").click()
    code.fill("#cc3366")
    picker.get_by_role("button", name="Save").click()
    assert picker.bounding_box()["height"] > 300 and wheel.bounding_box()["width"] == 200
    page.screenshot(path=SHOTS / "colour-wheel.png")
    picker.get_by_role("button", name="Remove #cc3366").click()
    page.keyboard.press("Escape")
    expect(picker).to_have_count(0)
    expect(box.get_by_role("radio", name="Your colour #cc3366")).to_have_count(0)
    box.get_by_role("radio", name="Your colour #3366cc").click()
    expect(box.get_by_role("radio", name="Your colour #3366cc")).to_be_checked()
    box.get_by_role("radiogroup", name="Accent colour").get_by_role("radio", name="The theme's own").click()
    box.get_by_role("radio", name="Dots").check(force=True)
    page.emulate_media(color_scheme="dark")
    expect(page.locator("main")).to_have_css("background-color", "rgb(7, 26, 36)")
    page.screenshot(path=SHOTS / "themes-dark.png")
    page.emulate_media(color_scheme="light")
    expect(page.locator("main")).to_have_css("background-color", "rgb(255, 246, 248)")
    page.screenshot(path=SHOTS / "themes-light.png")
    box.get_by_role("group", name="Your own theme").screenshot(path=SHOTS / "themes-own.png")


def test_the_accent_goes_round_as_a_rainbow(page, client):
    box = view(page, "Appearance")

    def now():
        return page.evaluate(
            "getComputedStyle(document.querySelector('.bright, button.primary, .group > header svg')).color"
        )

    box.get_by_role("radio", name="Rainbow").click()
    box.get_by_role("slider", name="Rainbow speed").fill("100")
    expect(box.get_by_text("4 s a round")).to_be_visible()
    seen = set()
    for _ in range(8):
        seen.add(now())
        page.wait_for_timeout(250)
    assert len(seen) >= 6, seen
    for kind in ("Pastel", "Vibrant", "Deep", "Classic"):
        box.get_by_role("radio", name=kind).check(force=True)
        page.screenshot(path=SHOTS / f"rainbow-{kind.lower()}.png")
    page.wait_for_timeout(700)
    page.reload()
    expect(page.locator("html")).to_have_attribute("style", re.compile("--accent"))  # It is kept.
    expect(page.get_by_role("complementary").first).to_be_visible()  # Some panel is open again.
    box = page.get_by_role("complementary", name="Appearance")
    if not box.is_visible():
        view(page, "Appearance")
    # Without animations it stands still, and says so.
    box.get_by_role("switch", name="Animations").click()
    expect(box.get_by_text("It stands still now")).to_have_count(1)
    before = now()
    page.wait_for_timeout(600)
    assert now() == before
    box.get_by_role("radio", name="Blue").click()
    expect(page.locator("html")).not_to_have_attribute("style", re.compile("--accent"))
    expect(box.get_by_role("slider", name="Rainbow speed")).to_have_count(0)


def test_the_light_behind_the_chat_goes_after_the_mouse(page, client):
    box = view(page, "Appearance")
    switch = box.get_by_role("switch", name="Follow the mouse")
    expect(switch).to_have_count(0)  # Nothing is behind the chat.
    for kind in ("Dots", "Grid", "Lines", "Weave", "Rings", "Scales", "Glow"):
        # On its label, as a forced click on the hidden button itself does not wait until the panel stands still.
        box.locator("label").filter(has=page.get_by_role("radio", name=kind, exact=True)).click()
        expect(box.get_by_role("radio", name=kind, exact=True)).to_be_checked()
        if kind == "Dots":
            expect(page.locator(".mouse-light")).to_have_count(0)  # Only for those who want it.
            switch.click()
        page.mouse.move(400, 300)
        page.mouse.move(640, 620, steps=6)
        expect(page.locator(".mouse-light")).to_have_class(re.compile("near"))
        near = "(() => { const b = document.querySelector('.mouse-light'), r = b.getBoundingClientRect(), m = new DOMMatrix(getComputedStyle(b.children[0]).transform); return Math.hypot(m.e + r.left - 640, m.f + r.top - 620) < 2 })()"
        assert any(page.evaluate(near) or page.wait_for_timeout(100) for _ in range(50))
        if kind != "Glow":  # The lit pattern lies exactly on the one behind it.
            assert (
                page.evaluate(
                    "(() => { const a = document.querySelector('.mouse-light b').getBoundingClientRect(), m = document.querySelector('.mouse-light').getBoundingClientRect(); return Math.hypot(a.x - m.x, a.y - m.y) + Math.abs(a.width - m.width) + Math.abs(a.height - m.height) })()"
                )
                < 1
            )
        page.wait_for_timeout(500)
        page.screenshot(path=SHOTS / f"follow-{kind.lower()}.png")
    page.get_by_placeholder("Write a message").click()  # It is never in the way.
    page.mouse.move(5, 5)
    expect(page.locator(".mouse-light")).not_to_have_class(re.compile("near"))
    page.emulate_media(reduced_motion="reduce")
    box.get_by_role("radio", name="Dots", exact=True).check(force=True)
    expect(page.locator(".mouse-light")).to_have_count(0)


def test_the_wheel_in_the_settings_window(page, client):
    page.set_viewport_size({"width": 390, "height": 800})
    dialog = settings(page, "Colours and theme")
    dialog.get_by_role("button", name="Custom colour").click()
    picker = page.get_by_role("dialog", name="Custom colour")
    wheel = picker.get_by_role("slider", name="Colour")
    expect(wheel).to_be_in_viewport(ratio=1)
    wheel.press("ArrowRight")
    page.screenshot(path=SHOTS / "colour-wheel-390.png")
    page.keyboard.press("Escape")
    expect(picker).to_have_count(0)
    expect(dialog).to_be_visible()  # Only the wheel closes.


def test_the_list_of_settings_follows_the_reader(page, client):
    """In a low window the list is longer than its room."""
    page.set_viewport_size({"width": 1300, "height": 560})
    dialog = settings(page)
    nav, content = dialog.get_by_role("navigation"), dialog.locator(".settings-content")
    now = nav.locator("[aria-current]")
    content.hover()
    seen = set()
    for _ in range(60):
        page.mouse.wheel(0, 900)
        page.wait_for_timeout(60)
        seen.add(now.inner_text())
        if content.evaluate("e => e.scrollTop + e.clientHeight >= e.scrollHeight - 4"):
            break
    expect(now).to_contain_text("About CalHarness")
    expect(now).to_be_in_viewport(ratio=0.95)
    assert nav.locator(".sections").evaluate("e => e.scrollTop") > 0 and len(seen) > 6
    page.screenshot(path=SHOTS / "settings-follow.png")
    content.evaluate("e => e.scrollTo(0, 0)")
    expect(now).to_contain_text("Model server")
    expect(now).to_be_in_viewport(ratio=0.95)


def test_the_sidebar_says_where_you_are(page, client):
    box = view(page, "Appearance")
    nav = box.get_by_role("navigation", name="Sections of this view")
    here, part = nav.get_by_role("button", name="Section:"), nav.locator(".parts [aria-current]")
    expect(here).to_contain_text("Where it counts")
    nav.get_by_role("button", name="Next section").click()
    expect(here).to_contain_text("Colours and theme")
    expect(part).to_have_text("Theme")
    nav.get_by_role("button", name="Behind the chat").click()
    expect(box.get_by_role("heading", name="Behind the chat")).to_be_in_viewport()
    expect(part).to_have_text("Behind the chat")
    page.screenshot(path=SHOTS / "sidebar-nav.png")
    here.click()
    page.get_by_role("menuitemradio", name="Message display").or_(
        page.get_by_role("menuitem", name="Message display")
    ).click()
    expect(here).to_contain_text("Message display")
    expect(box.get_by_role("heading", name="Message display")).to_be_in_viewport()
    nav.get_by_role("button", name="Next section").click()
    expect(here).to_contain_text("Thinking and tool calls")
    # It goes along when the reader scrolls.
    box.locator(".page").hover()
    page.mouse.wheel(0, -20000)
    expect(here).to_contain_text("Where it counts")
    expect(nav.get_by_role("button", name="Section before this one")).to_be_disabled()
    page.mouse.wheel(0, 20000)
    expect(nav.get_by_role("button", name="Next section")).to_be_disabled()
    # A view without sections has none.
    page.get_by_role("toolbar", name="Right sidebar").get_by_role("button", name="Session").click()
    expect(page.get_by_role("navigation", name="Sections of this view")).to_have_count(0)


def test_the_library_of_the_workspace_at_hand(page, client):
    work = client.call("POST", "/api/workspaces", {"name": "Work"})["workspaces"][-1]["id"]
    client.call("POST", "/api/library", {"name": "home.md", "text": "a"})
    client.call("POST", f"/api/library?workspace={work}", {"name": "work.md", "text": "b"})
    page.reload()
    box = view(page, "Library")
    expect(box.get_by_role("button", name="home.md").first).to_be_visible()
    expect(box.get_by_text("work.md")).to_have_count(0)
    box.get_by_role("button", name="More for home.md").click()
    page.get_by_role("menuitem", name="Move to Work").click()
    expect(box.get_by_text("home.md")).to_have_count(0)
    page.evaluate("id => localStorage.setItem('workspace', id)", work)
    page.reload()
    for name in ("home.md", "work.md"):
        expect(box.get_by_text(name)).to_be_visible()


def test_a_chat_is_compared_with_the_prompt_of_its_place(page, client):
    client.call("PATCH", "/api/settings", {"system_prompt": "You are general."})
    choose_model(page, "fake-good")
    say(page, "hello")
    finished(page, "You said: hello")
    client.call(
        "PATCH",
        f"/api/workspaces/{client.call('GET', '/api/workspaces')['workspaces'][0]['id']}",
        {"system_prompt": "You are of this place."},
    )
    page.reload()
    dialog = settings(page, "Model and prompt", chats=True)
    names = dialog.get_by_role("navigation").locator("h3").all_inner_texts()
    assert [n.lower() for n in names] == [
        "model",
        "replies",
        "tools and files",
    ]  # What chats start with, and nothing of the app.
    dialog.get_by_role("radio", name="Current").check()
    box = dialog.get_by_label("System prompt")
    expect(box).to_have_value("You are of this place.")
    expect(dialog.get_by_text("This is the one of")).to_be_visible()
    box.fill("Mine.")
    page.keyboard.press("Tab")
    expect(dialog.get_by_text("Only in this chat. In “")).to_contain_text("You are of this place.")
    page.screenshot(path=SHOTS / "settings-place.png")
    dialog.get_by_role("button", name="Use that of").click()
    expect(box).to_have_value("You are of this place.")


def test_settings_over_the_whole_window(page):
    page.set_viewport_size({"width": 2600, "height": 900})
    dialog = settings(page, "Fonts and text")
    size = lambda: dialog.evaluate("e => [e.offsetWidth, e.offsetHeight]")  # noqa: E731
    assert size()[0] <= 1400
    dialog.get_by_role("button", name="Full screen").click()
    assert size() == [2600, 900] and too_wide(page, ".settings-content") == []
    page.screenshot(path=SHOTS / "settings-full.png")
    dialog.get_by_role("button", name="Close").click()
    settings(page)
    assert size() == [2600, 900]  # It stays that way.
    dialog.get_by_role("button", name="Make the window smaller").click()
    assert size()[0] <= 1400


def test_what_folds_is_open_for_a_chat(page, client, forge):
    client.call("PATCH", "/api/plugins/forge", {"enabled": True, "settings": {"url": "http://127.0.0.1:9"}})
    chat = client.new_chat()
    client.send(chat, "hello")
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    panel = settings(page, "Forge image generator")
    width, head = (
        panel.get_by_label("Width", exact=True),
        panel.get_by_role("button", name="Without a preset", expanded=False),
    )
    expect(width).to_be_hidden()
    head.click()
    expect(width).to_be_visible()
    panel.get_by_role("button", name="Without a preset", expanded=True).click()
    expect(width).to_be_hidden()
    panel.get_by_role("radio", name="Chat", exact=True).check()
    expect(width).to_be_visible()
    expect(panel.get_by_role("navigation").get_by_role("button", name="Presets", exact=True)).to_be_visible()
    expect(panel.get_by_role("navigation").get_by_role("button", name="Quick hires")).to_have_count(
        0
    )  # Not there for one chat.
    width.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "plugins-chat.png")


def test_general_and_chat_settings(page, client):
    dialog = settings(page, "Model server")
    general, chats = dialog.get_by_role("radio", name="General"), dialog.get_by_role("radio", name="Chat", exact=True)
    nav = dialog.get_by_role("navigation")
    expect(general).to_be_checked()
    expect(dialog.get_by_role("radio", name="Defaults")).to_have_count(0)
    for gone in ("System prompt", "Temperature", "Tool steps per reply", "Suggest follow-up messages"):
        expect(dialog.get_by_text(gone, exact=True)).to_have_count(0)  # Nothing about chats is in general.
    for section in ("Model and prompt", "Sampling", "Long chats", "Limits"):
        expect(nav.get_by_role("button", name=section, exact=True)).to_have_count(0)
    expect(dialog.get_by_label("Smart chat titles")).to_be_attached()
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "settings-general.png")
    chats.check()
    expect(dialog.get_by_role("radio", name="Defaults")).to_be_checked()
    expect(dialog.get_by_role("radio", name="Current")).to_be_disabled()  # No chat is open.
    expect(dialog.get_by_label(re.compile("^Address(?! of)"))).to_have_count(0)
    expect(dialog.get_by_label("Smart chat titles")).to_have_count(0)
    expect(nav.get_by_role("button", name="Plugins")).to_have_count(0)
    dialog.get_by_label("Tool steps per reply").fill("7")
    page.keyboard.press("Tab")
    page.wait_for_timeout(400)
    assert client.call("GET", "/api/settings")["max_steps"] == 7
    page.screenshot(path=SHOTS / "settings-defaults-alone.png")
    # Searching looks on both sides.
    dialog.get_by_label("Search settings").fill("address")
    expect(dialog.get_by_label(re.compile("^Address(?! of)"))).to_be_visible()
    dialog.get_by_label("Search settings").fill("")
    chats.focus()
    page.keyboard.press("ArrowLeft")
    expect(general).to_be_checked()
    dialog.get_by_label("Search settings").fill("temperature")
    expect(dialog.get_by_text("Temperature", exact=True)).to_be_visible()
    dialog.get_by_role("button", name="Close").click()
    # From the palette it opens on the right side.
    page.keyboard.press("Control+Space")
    page.get_by_role("dialog", name="Command palette").get_by_role("combobox").fill("steps per reply")
    page.get_by_role("option", name="Tool steps per reply").first.click()
    expect(dialog.get_by_role("radio", name="Defaults")).to_be_checked()
    expect(dialog.get_by_label("Tool steps per reply")).to_be_in_viewport()
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "settings-sides-phone.png")
    assert too_wide(page, ".settings-content") == []


def test_the_model_of_a_workspace(page, client):
    page.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="Mounts and settings").click()
    box = page.get_by_role("dialog", name="Workspace")
    box.locator("[data-section='Model and presets'] .model-picker button").first.click()
    page.get_by_role("option", name="Fake Good").first.click()
    expect(page.get_by_role("listbox", name="Models")).to_be_hidden()  # It does not open again.
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "workspace-defaults.png")
    assert client.call("GET", "/api/workspaces")["workspaces"][0]["defaults"] == {"model": "fake-good"}
    box.get_by_role("button", name="Close").click()
    expect(page.get_by_role("button", name="Model: Fake Good")).to_be_visible()  # For the next chat.
    say(page, "hello")
    finished(page, "You said: hello")


def test_a_look_of_its_own_for_a_workspace(page, client):
    accent = lambda: page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()")  # noqa: E731

    def remembers(colour):
        assert any(
            colour in (page.evaluate("localStorage.getItem('appearance')") or "") or page.wait_for_timeout(100)
            for _ in range(50)
        ), colour

    before = {w["id"] for w in client.call("GET", "/api/workspaces")["workspaces"]}
    red = next(
        w["id"]
        for w in client.call("POST", "/api/workspaces", {"name": "Red"}, expect=201)["workspaces"]
        if w["id"] not in before
    )
    client.call("PATCH", "/api/settings", {"appearance": {"accent": "#2255cc", "size": 17}})
    page.reload()
    expect(page.locator(".workspace-button")).to_contain_text("Home")
    remembers("#2255cc")
    blue = accent()

    def go(name):
        return (
            page.locator(".workspace-button").click(),
            page.get_by_role("menuitemradio", name=re.compile(name)).click(),
        )

    go("Red")
    assert accent() == blue
    dialog = settings(page, "Where it counts")
    own = dialog.get_by_role("switch", name="Different appearance for this workspace")
    expect(own).not_to_be_checked()
    expect(dialog.locator(".look-chip")).to_have_count(0)
    own.click()
    expect(own).to_be_checked()
    assert accent() == blue  # It starts from what there was.
    expect(dialog.locator(".look-chip").first).to_contain_text("Only Red")
    dialog.get_by_label("Theme").first.scroll_into_view_if_needed()
    client.call("PUT", f"/api/workspaces/{red}/look", {"look": {"accent": "#cc2222", "size": 17}})
    dialog.get_by_role("button", name="Close").click()
    page.reload()
    remembers("#cc2222")
    assert accent() != blue
    dialog = settings(page, "Where it counts")
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "look-of-workspace.png")
    dialog.get_by_role("button", name="Close").click()
    go("Home")
    remembers("#2255cc")
    assert accent() == blue
    # A change here is shared, and leaves the other one alone.
    dialog = settings(page, "Message display")
    dialog.get_by_role("radio", name="Dark").check()
    page.wait_for_timeout(700)
    looks = {w["name"]: w["look"] for w in client.call("GET", "/api/workspaces")["workspaces"]}
    assert (
        client.call("GET", "/api/settings")["appearance"]["mode"] == "dark"
        and looks["Home"] is None
        and looks["Red"] == {"accent": "#cc2222", "size": 17}
    )
    dialog.get_by_role("button", name="Close").click()
    go("Red")
    dialog = settings(page, "Message display")
    dialog.get_by_role("radio", name="Light").check()
    page.wait_for_timeout(700)
    looks = {w["name"]: w["look"] for w in client.call("GET", "/api/workspaces")["workspaces"]}
    assert client.call("GET", "/api/settings")["appearance"]["mode"] == "dark" and looks["Red"]["mode"] == "light"
    # And back to the shared one, from the settings of the workspace.
    dialog.get_by_role("button", name="Close").click()
    page.locator(".workspace-button").click()
    page.get_by_role("menuitem", name="Mounts and settings").click()
    box = page.get_by_role("dialog", name="Workspace")
    box.get_by_role("switch", name="Different appearance for this workspace").click()
    page.get_by_role("button", name="Use the shared look").click()
    remembers("#2255cc")
    page.wait_for_timeout(300)
    assert next(w for w in client.call("GET", "/api/workspaces")["workspaces"] if w["id"] == red)["look"] is None
