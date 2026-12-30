"""Sizes, the model list, follow-up suggestions, and menus on charts and tables."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

from .test_browser import SHOTS, browser, choose_model, finished, last, page, say

BARS = 'BarChart(["Jan", "Feb", "Mar"], [Series("North", [12, 18, 9]), Series("South", [7, 11, 15])], "grouped")'


def show(page, client, code: str):
    """Puts a visual reply in the chat."""
    client.call("PATCH", "/api/settings", {"ui_mode": "auto"})
    say(page, "hello")
    finished(page, "You said")
    client.call(
        "PATCH",
        f"/api/messages/{last(page).get_attribute('data-message-id')}",
        {"texts": {"0": f"```openui-lang\n{code}\n```"}},
    )
    expect(last(page).locator(".openui-block")).to_be_visible()
    page.wait_for_timeout(1300)  # Charts grow at first.


def pasted(page) -> str:
    return page.evaluate("navigator.clipboard.readText()").replace("\r\n", "\n")


def width(page, selector: str) -> float:
    return page.locator(selector).last.bounding_box()["width"]


def choice(page, name: str):
    return page.get_by_role("menuitemradio", name=name, exact=True)


def test_visual_replies_stay_inside_the_chat(page, client):
    page.set_viewport_size({"width": 2400, "height": 900})
    show(page, client, f'root = Card([t, b])\nt = Table([Col("Name", ["a", "b"]), Col("Use", ["c", "d"])])\nb = {BARS}')
    room = page.locator(".thread .content").last.bounding_box()
    assert room["width"] < 830
    for part in (".openui-block", ".openui-block table", ".chart-box"):
        box = last(page).locator(part).bounding_box()
        assert box["x"] >= room["x"] - 1 and box["x"] + box["width"] <= room["x"] + room["width"] + 1, part


def test_sizes_and_box_style(page):
    page.set_viewport_size({"width": 2400, "height": 900})
    page.get_by_role("toolbar", name="Right sidebar").get_by_role("button", name="Appearance").click()
    panel = page.get_by_role("complementary", name="Appearance")
    row = page.locator(".composer-row")
    corner = {"x": page.locator(".composer-row").bounding_box()["width"] / 2, "y": 14}
    before = width(page, ".composer")
    panel.get_by_role("radio", name="Wide", exact=True).check()
    assert width(page, ".composer") == before + 280  # Follows the chat until it has its own size.
    panel.get_by_label("Text box size").select_option("Full")
    assert width(page, ".composer") > 1500 and width(page, ".thread") == 1100
    row.click(button="right", position=corner)
    expect(choice(page, "Wide")).to_have_count(2)
    page.screenshot(path=SHOTS / "box-menu.png")
    choice(page, "Minimal").click()
    look = page.locator(".composer").evaluate(
        "e => { const s = getComputedStyle(e); return [s.backgroundImage, s.backgroundColor, s.borderTopWidth, s.borderLeftWidth, s.borderRadius] }"
    )
    assert look == ["none", "rgba(0, 0, 0, 0)", "1px", "0px", "0px"]
    row.click(button="right", position=corner)
    choice(page, "Same as the chat").click()
    page.screenshot(path=SHOTS / "box-minimal.png")


def loaded(page, *names: str):
    def change(route):
        answer = route.fetch()
        data = answer.json()
        for m in data["models"]:
            m["loaded"] = m["id"] in names
        route.fulfill(response=answer, json=data)

    page.route("**/api/status", change)
    page.reload()


def test_the_only_loaded_model_is_chosen(page, client):
    loaded(page, "fake-good")
    button = page.get_by_role("button", name="Model: ")
    expect(button).to_have_text("Fake Good")
    say(page, "hello")
    finished(page, "You said: hello")
    button.click()
    options = page.get_by_role("listbox", name="Models")
    expect(options.get_by_role("heading")).to_have_text(["Loaded", "All models"])
    expect(options.get_by_role("option", name="Fake Good")).to_have_count(2)
    page.screenshot(path=SHOTS / "model-list.png")
    page.keyboard.press("Escape")
    expect(options).to_be_hidden()
    choose_model(page, "fake-empty")
    expect(button).to_have_text("Fake Empty")


def test_several_loaded_models_need_a_choice(page, client):
    loaded(page, "fake-good", "fake-empty")
    button = page.get_by_role("button", name="Model: ")
    expect(button).to_have_text("Choose a model")
    say(page, "hello")
    expect(page.get_by_role("listbox", name="Models")).to_be_visible()
    expect(page.locator(".toast")).to_contain_text("Several models are loaded")
    page.keyboard.type("good")
    page.keyboard.press("Enter")
    box = page.get_by_role("textbox", name="Message")
    expect(box).to_have_value("hello")  # Nothing was lost.
    box.press("Enter")
    finished(page, "You said: hello")
    page.reload()
    expect(button).to_have_text("Fake Good")


def test_follow_up_suggestions(page, client):
    client.call("PATCH", "/api/settings", {"suggestions": True})
    say(page, "hello")
    offered = page.get_by_role("region", name="Suggested messages")
    expect(offered.get_by_role("button")).to_have_text(["What else can you do?", "Tell me more", "Show it as a table"])
    page.screenshot(path=SHOTS / "suggestions.png")
    offered.get_by_role("button", name="Tell me more").click(button="right")
    page.get_by_role("menuitem", name="Edit before sending").click()
    box = page.get_by_role("textbox", name="Message")
    expect(box).to_have_value("Tell me more")
    box.fill("")
    offered.get_by_role("button", name="What else").click()
    finished(page, "You said: What else can you do?")
    expect(offered).to_have_count(1)


def test_a_suggestion_is_selected_like_text(page, client):
    client.call("PATCH", "/api/settings", {"suggestions": True})
    say(page, "hello")
    offered = page.get_by_role("region", name="Suggested messages")
    expect(offered.get_by_role("button")).to_have_count(3)
    page.wait_for_timeout(500)
    boxes = [b.bounding_box() for b in offered.get_by_role("button").all()]
    one, middle = boxes[1], boxes[1]["y"] + boxes[1]["height"] / 2
    selected = lambda: page.evaluate("getSelection().toString().trim()")  # noqa: E731

    def drag(*points) -> list[str]:
        page.mouse.move(*points[0])
        page.mouse.down()
        seen = []
        for point in points[1:]:
            page.mouse.move(*point, steps=8)
            seen.append(selected())
        page.mouse.up()
        return [*seen, selected()]

    right, left = one["x"] + one["width"] + 60, one["x"] + 3
    assert drag((right, middle), (left, middle)) == ["Tell me more"] * 2
    assert drag((right, middle + 9), (left, middle)) == ["Tell me more"] * 2
    assert drag((left, middle), (right, middle)) == ["Tell me more"] * 2
    # Over the next ones it still is only this one.
    below = boxes[2]["y"] + boxes[2]["height"] / 2
    seen = drag((right, middle), (right - 20, below), (left, middle))
    assert seen[-1] == "Tell me more" and "table" not in "".join(seen)
    page.screenshot(path=SHOTS / "suggestion-selected.png")
    # From the text to its end lets go on the text, which is no press.
    drag((left + 40, middle), (one["x"] + one["width"] - 4, middle))
    assert selected() and page.locator("article").count() == 2
    page.evaluate("getSelection().removeAllRanges()")
    offered.get_by_role("button", name="Tell me more").click(button="right")
    expect(page.get_by_role("menuitem", name="Copy")).to_be_visible()
    page.keyboard.press("Escape")
    offered.get_by_role("button", name="Tell me more").focus()
    page.keyboard.press("Enter")
    finished(page, "You said: Tell me more")


def test_menus_look_alike_and_mark_the_pointer(page):
    say(page, "hello")
    finished(page, "You said")
    button = page.get_by_role("button", name="Chat menu")
    button.click()
    item = page.get_by_role("menuitem", name="Export as Markdown")
    colour = "e => getComputedStyle(e).backgroundColor"
    before = item.evaluate(colour)
    item.hover()
    assert item.evaluate(colour) != before
    page.screenshot(path=SHOTS / "chat-menu.png")
    button.click()
    expect(page.get_by_role("menu")).to_have_count(0)


def menu_at(page, box: dict, x: float, y: float):
    page.mouse.click(box["x"] + box["width"] * x, box["y"] + box["height"] * y, button="right")
    return page.get_by_role("menu")


def middle_of(page, locator):
    return menu_at(page, locator.bounding_box(), 0.5, 0.5)


def test_bar_chart_menu(page, client):
    show(page, client, f"root = Card([b])\nb = {BARS}")
    chart = last(page).locator(".chart-box")
    menu = middle_of(
        page, chart.locator(".openui-bar-chart-bar").nth(3)
    )  # Two for each month, so this is South in February.
    expect(menu.get_by_role("heading").first).to_have_text("South, Feb: 11")
    first = menu.get_by_role("menuitem").first.bounding_box()
    assert page.evaluate(
        "([x, y]) => !!document.elementsFromPoint(x, y)[0].closest('[role=menu]')", [first["x"] + 40, first["y"] + 10]
    )  # The chart's tooltip is not over it.
    page.screenshot(path=SHOTS / "chart-menu.png")
    menu.get_by_role("menuitem", name="Copy series “South”").click()
    assert pasted(page) == "\tSouth\nJan\t7\nFeb\t11\nMar\t15"
    middle_of(page, chart.locator(".openui-bar-chart-bar").nth(3)).get_by_role(
        "menuitem", name="Copy everything for “Feb”"
    ).click()
    assert pasted(page) == "North\t18\nSouth\t11"
    middle_of(page, chart.get_by_text("North")).get_by_role("menuitem", name="Ask about North").click()
    expect(page.get_by_role("textbox", name="Message")).to_have_value("About North in the chart: ")
    with page.expect_download() as got:
        middle_of(page, chart.get_by_text("North")).get_by_role("menuitem", name="Save data as CSV").click()
    assert got.value.path().read_text(encoding="utf-8-sig").splitlines() == [
        ",North,South",
        "Jan,12,7",
        "Feb,18,11",
        "Mar,9,15",
    ]
    with page.expect_download() as got:
        middle_of(page, chart).get_by_role("menuitem", name="Save as picture").click()
    got.value.save_as(SHOTS / "saved-chart.png")
    from PIL import Image

    with Image.open(SHOTS / "saved-chart.png") as image:
        assert image.width > 1000 and len(image.convert("RGB").getcolors(1_000_000)) > 20


@pytest.mark.parametrize(
    "code, mark, expected",
    [
        (
            'LineChart(["Jan", "Feb", "Mar"], [Series("North", [12, 18, 9]), Series("South", [7, 11, 15])])',
            None,
            "North, Feb: 18",
        ),
        ('PieChart(["Lamps", "Chairs"], [30, 70])', None, "Chairs: 70"),
        (
            'HorizontalBarChart(["Jan", "Feb"], [Series("North", [12, 18]), Series("South", [7, 11])])',
            ".openui-horizontal-bar-chart-bar >> nth=2",
            "North, Feb: 18",
        ),
        (
            'ScatterChart([ScatterSeries("Old", [Point(1, 2), Point(2, 4)]), ScatterSeries("New", [Point(3, 1)])], "x", "y")',
            ".openui-scatter-chart-dot >> nth=2",
            "New",
        ),
    ],
)
def test_other_charts(page, client, code, mark, expected):
    show(page, client, f"root = Card([c])\nc = {code}")
    chart = last(page).locator(".chart-box")
    if mark:
        menu = middle_of(page, chart.locator(mark))
    elif code.startswith("Pie"):
        menu = middle_of(page, chart.get_by_text("Chairs"))
    else:
        at = chart.locator(".openui-line-chart-line").first.evaluate(
            "e => { const p = e.getPointAtLength(0), m = e.getScreenCTM(), b = e.getBBox(); return [m.a * (b.x + b.width / 2) + m.e, m.d * b.y + m.f] }"
        )
        page.mouse.click(at[0], at[1] + 3, button="right")
        menu = page.get_by_role("menu")
    expect(menu.get_by_role("heading").first).to_have_text(expected)


MANY = 'PieChart(["A", "B", "C", "D", "E", "F", "G", "H"], [30, 50, 20, 10, 11, 21, 31, 40])'
THREE = '(["Lamps", "Chairs", "Tables"], [30, 50, 20])'
RADAR = 'RadarChart(["Speed", "Power", "Range", "Price"], [Series("North", [12, 18, 9, 4]), Series("South", [7, 11, 15, 9])])'


# Slices go from the largest to the smallest, clockwise from the top. Places are from the middle, in parts of half the drawing.
@pytest.mark.parametrize(
    "code, x, y, expected",
    [
        (f"PieChart{THREE}", 0.5, 0, "Chairs: 50"),
        (f"PieChart{THREE}", -0.5, 0.2, "Lamps: 30"),
        (f"PieChart{THREE}", -0.3, -0.5, "Tables: 20"),
        (f'PieChart{THREE[:-1]}, "donut")', 0.8, 0, "Chairs: 50"),
        (f'PieChart{THREE[:-1]}, "donut")', -0.78, 0.2, "Lamps: 30"),
        (f'PieChart{THREE[:-1]}, "donut")', 0, 0, None),
        (MANY, 0.3, -0.4, "B: 50"),  # More slices than colours.
        (MANY, -0.08, -0.7, "D: 10"),
        (f"RadialChart{THREE}", 0.05, -0.34, "Chairs: 50"),  # The largest is the inner ring.
        (f"RadialChart{THREE}", 0.05, -0.8, "Tables: 20"),
        (RADAR, 0.7, 0, "North, Power: 18"),
        (RADAR, 0, 0.583, "South, Range: 15"),
        (RADAR, -0.35, 0, "South, Price: 9"),
        (RADAR, 0.9, 0.2, "Power"),  # Outside of both.
    ],
)
def test_round_charts(page, client, code, x, y, expected):
    show(page, client, f"root = Card([c])\nc = {code}")
    svg = last(page).locator(".chart-box svg").first
    svg.scroll_into_view_if_needed()
    heading = menu_at(page, svg.bounding_box(), 0.5 + x / 2, 0.5 + y / 2).get_by_role("heading")
    page.screenshot(path=SHOTS / f"round-{code[:5]}.png")
    if expected:
        expect(heading).to_have_text(expected)
    else:
        expect(heading).to_have_count(0)
        expect(page.get_by_role("menuitem", name="Ask about this chart")).to_be_visible()


def test_stacked_bar_legend_and_area(page, client):
    show(
        page,
        client,
        """root = Card([s, a, p])
s = SingleStackedBarChart(["Lamps", "Chairs"], [30, 70])
a = AreaChart(["Jan", "Feb", "Mar"], [Series("North", [12, 18, 14]), Series("South", [7, 11, 5])])
p = PieChart(["Chair", "Chairs"], [30, 70])""",
    )
    charts = last(page).locator(".chart-box")
    heading = page.get_by_role("menu").get_by_role("heading").first
    middle_of(page, charts.nth(0).locator(".openui-segmented-bar-segment").nth(1))
    expect(heading).to_have_text("Chairs: 70")
    page.keyboard.press("Escape")
    line = charts.nth(1).locator("path.openui-area-chart-area-line").nth(1)
    line.scroll_into_view_if_needed()
    at = line.evaluate(
        "e => { const p = e.getPointAtLength(e.getTotalLength() / 2), m = e.getScreenCTM(); return [m.a * p.x + m.e, m.d * p.y + m.f] }"
    )
    page.mouse.click(at[0], at[1] + 40, button="right")  # In the area, well below the line.
    expect(heading).to_have_text("South, Feb: 11")
    page.keyboard.press("Escape")
    middle_of(page, charts.nth(2).get_by_text("Chairs", exact=True))
    expect(heading).to_have_text("Chairs: 70")


def test_every_part_of_a_visual_reply_has_a_menu(page, client):
    show(
        page,
        client,
        """root = Card([h, t, l, e, d, b])
h = CardHeader("Big title", "Sub title")
t = TextContent("Some plain words")
l = ListBlock([l1])
l1 = ListItem("Option A", "Details about A")
e = EntityList([{left: "Height", right: "12 m"}, {left: "Width", right: "4 m"}])
d = EditableTable("e", [{type: "text", key: "n", header: "Name"}, {type: "number", key: "p", header: "Price"}], [{id: "1", values: ["Lamp", 30]}])
b = Buttons([Button("Press")])""",
    )
    block, menu = last(page).locator(".openui-block"), page.get_by_role("menu")
    pick = lambda name: menu.get_by_role("menuitem", name=name).click()  # noqa: E731
    for text in ("Big title", "Some plain words", "Press"):
        block.get_by_text(text).click(button="right")
        expect(menu.get_by_role("menuitem").first).to_have_text(f"Copy “{text}”")
        page.keyboard.press("Escape")
    block.get_by_text("4 m").click(button="right")
    page.screenshot(path=SHOTS / "part-menu.png")
    pick("Ask about")
    expect(page.get_by_role("textbox", name="Message")).to_have_value("About “Width 4 m”: ")
    block.get_by_text("Details about A").click(button="right")
    pick("Copy this item")
    assert "Option A" in pasted(page) and "Details about A" in pasted(page)
    block.get_by_text("Lamp").click(button="right")
    pick("Copy row")
    assert pasted(page) == "Lamp\t30"
    block.get_by_text("Some plain words").click(button="right")
    pick("Copy all as text")
    assert "Big title" in pasted(page) and "Press" in pasted(page)


def test_buttons_of_long_code_stay_in_view(page, client):
    rows = "\n".join(f't{i} = TextContent("Row {i} of the plan")' for i in range(80))
    show(page, client, f"root = Card([{', '.join(f't{i}' for i in range(80))}])\n{rows}")
    scroller, block = page.locator(".scroller"), last(page).locator(".openui-block")
    top = scroller.bounding_box()["y"]

    def past(target, by: int):
        """Scrolls until the start of it is this far above the view."""
        target.evaluate(
            "(e, by) => { const s = e.closest('.scroller'); s.scrollTop += e.getBoundingClientRect().top - s.getBoundingClientRect().top + by }",
            by,
        )
        page.wait_for_timeout(200)

    past(block, 900)
    block.hover(position={"x": 200, "y": 1100})
    code = block.get_by_role("button", name="View code")
    assert 0 <= code.bounding_box()["y"] - top < 12
    page.screenshot(path=SHOTS / "sticky-visual.png")
    code.click()
    expect(block.locator("pre").first).to_be_visible()
    past(block, 700)
    back = block.get_by_role("button", name="View result")
    assert 0 <= back.bounding_box()["y"] - top < 12
    page.screenshot(path=SHOTS / "sticky-source.png")
    back.click()
    page.wait_for_timeout(200)
    assert 0 <= block.bounding_box()["y"] - top < 60  # The start of the result, not somewhere below it.

    text = "before\n\n```python\n" + "\n".join(f"line_{i} = {i}" for i in range(120)) + "\n```\n\nafter"
    client.call("PATCH", f"/api/messages/{last(page).get_attribute('data-message-id')}", {"texts": {"0": text}})
    box = last(page).locator(".code-block")
    expect(box).to_be_visible()
    past(box, 800)
    copy = box.get_by_role("button", name="Copy code")
    assert 0 <= copy.bounding_box()["y"] - top < 12
    page.screenshot(path=SHOTS / "sticky-code.png")
    copy.click()
    assert pasted(page).endswith("line_119 = 119")
    past(last(page).get_by_text("after", exact=True), -300)
    assert copy.bounding_box()["y"] < box.bounding_box()["y"] + box.bounding_box()["height"]  # It ends with its block.


def test_table_menus(page, client):
    names = ", ".join(f'"item {i}"' for i in range(14))
    show(
        page,
        client,
        f'root = Card([t])\nt = Table([Col("Name", [{names}]), Col("Price", [{", ".join(str(i) for i in range(14))}])])',
    )
    cell = last(page).get_by_role("cell", name="item 3")
    cell.click(button="right")
    page.screenshot(path=SHOTS / "table-menu.png")
    page.get_by_role("menuitem", name="Copy row").click()
    assert pasted(page) == "item 3\t3"
    cell.click(button="right")
    page.get_by_role("menuitem", name="Copy column “Name”").click()
    assert pasted(page).split("\n")[-1] == "item 13"  # Also what is on the other pages.
    client.call(
        "PATCH",
        f"/api/messages/{last(page).get_attribute('data-message-id')}",
        {"texts": {"0": "| A | B |\n|---|---|\n| 1 | two |"}},
    )
    last(page).get_by_role("cell", name="two").click(button="right")
    page.get_by_role("menuitem", name="Copy all data").click()
    assert pasted(page) == "A\tB\n1\ttwo"


def test_the_thinking_preview_always_shows_the_newest(page, client):
    from .test_browser import say

    say(page, "slow, with long thoughts")
    box = page.locator(".thinking.peek .fold-body")
    expect(box).to_contain_text("Thought 5.", timeout=15000)
    page.wait_for_function(
        "() => { const e = document.querySelector('.thinking.peek .fold-body'); return e && e.scrollHeight > e.clientHeight + 20; }"
    )
    box.hover()
    page.mouse.wheel(0, -400)
    box.evaluate("e => { e.scrollTop = 0; }")
    page.wait_for_timeout(150)
    assert box.evaluate("e => e.scrollHeight - e.scrollTop - e.clientHeight") < 4
    box.click()
    expect(page.locator(".thinking:not(.peek) .fold-body")).to_contain_text("Thought 1.")


def test_long_lines_of_code_wrap_until_turned_off(page, client):
    from .test_browser import last

    say(page, "hello")
    finished(page, "You said")
    client.call(
        "PATCH",
        f"/api/messages/{last(page).get_attribute('data-message-id')}",
        {"texts": {"0": "```python\nprint('" + "a long line " * 60 + "')\n```\n\n```text\n" + "b" * 900 + "\n```"}},
    )
    blocks = page.locator(".code-block pre")
    expect(blocks).to_have_count(2)
    wide = "all => all.map(e => e.scrollWidth > e.clientWidth + 1)"
    assert blocks.evaluate_all(wide) == [False, False]
    page.screenshot(path=SHOTS / "code-wrap.png")
    page.get_by_role("button", name="Do not wrap long lines").first.click()
    expect(page.get_by_role("button", name="Wrap long lines", exact=True)).to_have_count(2)  # All blocks follow.
    assert blocks.evaluate_all(wide) == [True, True]
    page.wait_for_timeout(700)
    assert client.call("GET", "/api/settings")["appearance"]["wrapCode"] is False


def test_work_in_the_background_is_shown(page, client):
    client.call("PATCH", "/api/settings", {"summaries": True, "summary_min": 100})
    # The stand-in for the model is so fast that the line may be there for a moment only.
    page.evaluate("""() => new MutationObserver(() => { const line = document.querySelector(".working"); if (line) window.worked = line.textContent; })
        .observe(document.body, { subtree: true, childList: true, characterData: true })""")
    say(page, "slow, with long thoughts")
    page.wait_for_function("() => window.worked?.includes('Summarising thoughts')", timeout=20000)
    page.wait_for_function("() => document.querySelector('.thinking .summed')", timeout=20000)
    expect(page.locator(".working")).to_have_count(0)
    # Held still for a picture, also with numbers and on a phone.
    background, chat = client.served.app.state.api.agent.background, client.call("GET", "/api/chats")[0]["id"]
    background.doing[chat], background.behind[chat] = "Summarising thoughts", {"done": 3, "total": 12}
    page.reload()
    expect(page.locator(".working")).to_contain_text("Summarising thoughts · 3 of 12")
    page.wait_for_timeout(600)
    page.locator(".composer").screenshot(path=SHOTS / "working.png")
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(200)
    page.locator(".composer").screenshot(path=SHOTS / "working-390.png")
    page.get_by_role("button", name="Stop this work in the background").click()
    expect(page.locator(".working")).to_have_count(0)
