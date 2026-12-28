"""Visual replies on the screen of the terminal: each of their parts by the keyboard alone and by the mouse."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from tui.box import Box
from tui.pictures import Picture
from tui.viewer import Viewer
from tui.visual import Beside, Control, Visual
from tui.windows import Choose, Line, Menu, Palette, Write

from .fake_lmstudio import OPENUI
from .test_plugins import reply_with
from .test_tui import Screen, home, play  # noqa: F401
from .test_tui_pictures import drawing

FORM = """```openui-lang
root = Card([f])
f = Form("order", Buttons([Button("Order", @ToAssistant("Order this"), "primary"), Button("Never mind", @ToAssistant("Forget it"), "secondary")]), [a, p, b, c, d, e, g, h])
a = FormControl("Your name", Input("name", "First and last", "text", {required: true, minLength: 3}))
p = FormControl("Secret", Input("pass", "", "password"))
b = FormControl("Size", Select("size", [SelectItem("s", "Small"), SelectItem("l", "Large")], "Pick one"))
c = FormControl("How many", Slider("count", "discrete", 1, 20, 1, [4]))
d = FormControl("When", DatePicker("when", "single"))
e = FormControl("Toppings", Chips("top", "multiple", [ChipItem("ham", "Ham"), ChipItem("olive", "Olives")], null, ["ham"]))
g = FormControl("A note", TextArea("note", "Anything else?"))
h = FormControl("Extras", SwitchGroup("x", [SwitchItem("Gift wrap", "In paper", "gift"), SwitchItem("Receipt", "", "receipt", true)]))
```"""
TABLE = (
    """```openui-lang
root = Card([t, big])
t = EditableTable("stock", [{type: "text", key: "n", header: "Item"}, {type: "number", key: "c", header: "Left"}, {type: "select", key: "s", header: "State", options: [{value: "ok", label: "Fine"}, {value: "low", label: "Low"}]}], [{id: "1", values: ["Flour", 12, "ok"]}, {id: "2", values: ["Yeast", 2, "low"]}])
big = Table([Col("Row", ["""
    + ", ".join(f'"r{n}"' for n in range(1, 26))
    + """]), Col("Value", ["""
    + ", ".join(map(str, range(1, 26)))
    + """])])
```"""
)


def visual(s: Screen) -> Visual:
    return s.app.main.query(Visual).last()


def control(s: Screen, text: str) -> Control:
    return next(c for c in visual(s).controls if any(text in line.plain for line in c.draw(80)))


async def inside(s: Screen, text: str) -> None:
    """To a part of the block by the keyboard."""
    if not s.app.inside:
        await s.press("ctrl+x", "tab")
        await s.until(lambda: s.app.inside, "being inside")
    await s.press("home")
    for _ in range(60):
        if (c := s.app.inside.chosen) and any(text in line.plain for line in c.draw(80)):
            return
        await s.press("tab")
        await s.pilot.pause()
    raise AssertionError(f"{text!r} cannot be reached")


async def window(s: Screen, kind) -> None:
    await s.until(lambda: isinstance(s.app.screen, kind), kind.__name__)


async def alone(s: Screen) -> None:
    await s.until(lambda: len(s.app.screen_stack) == 1, "no window")
    await s.pilot.pause()


def test_a_reply_while_it_is_written_and_after(client):
    async def story(s: Screen):
        await s.say("show laptops")
        await s.done()
        await s.shows("Three laptops")
        assert (
            "Here are three laptops." in s.text()
            and "Ask if you want more detail." in s.text()
            and "root =" not in s.text()
            and "$1,249" in s.text()
        )
        assert visual(s).block == "0.1"
        # The slides, and the question at the end.
        await inside(s, "1 of 3")
        await s.press("right")
        await s.shows("The fastest of the three.")
        await s.press("left", "left")
        await s.shows("The cheapest, and the heaviest.")
        await inside(s, "Which one is best for travel?")
        await s.shows("Enter ask")
        await s.press("enter")
        await s.until(lambda: len(s.app.chat.path) == 4, "the question as a message")
        assert s.app.chat.path[2]["parts"][-1]["text"] == "Which one is best for travel?" and not s.app.inside
        await s.done()

    play(client, story)


def test_tabs_charts_and_their_numbers(client, tmp_path, monkeypatch):
    chat, _ = reply_with(client, OPENUI["charts"])
    copied, monkey = [], monkeypatch
    monkey.chdir(tmp_path)

    async def story(s: Screen):
        s.app.copy = lambda text, said="": copied.append(text)
        await s.shows("Sales")
        await s.press("ctrl+x", "g")
        await s.shows("Tab into it")
        await s.press("tab")
        await s.shows("← → tabs")
        await s.press("right", "right")
        await s.shows("54%")
        await s.press("left", "left", "down")
        await s.shows("Enter show the numbers")
        await s.press("t")
        await s.until(lambda: "Month" in s.text() and "18" in s.text() and "├" not in s.text(), "the numbers")
        await s.press("c")
        assert copied == ["Month\tNorth\tSouth\nJan\t12\t7\nFeb\t18\t11\nMar\t9\t15"]
        await s.press("s")
        await window(s, Line)
        await s.press("enter")
        await s.until(lambda: (tmp_path / "data.csv").exists(), "the file")
        assert (tmp_path / "data.csv").read_text("utf-8-sig").splitlines()[1] == "Jan,12,7"
        await alone(s)
        await s.press("m")
        await window(s, Menu)
        assert [c.title for c in s.app.screen.commands][-3:] == [
            "Copy its text",
            "Copy its code",
            "Open the chat in the browser",
        ]
        await s.press("escape")
        await alone(s)
        # Back, one step at a time.
        await s.press("escape")
        assert not s.app.inside and s.app.chosen
        await s.press("escape")
        assert not s.app.chosen
        # The same by mouse.
        strip = control(s, "Pie")
        await s.pilot.click(strip, offset=(8, 0))
        await s.until(lambda: visual(s).ui["1"] == 1, "the line")
        await s.pilot.click(control(s, "20"), button=3)
        await window(s, Menu)
        assert s.app.screen.commands[0].title == "Show the numbers"
        await s.press("escape")

    play(client, story, chat=chat)


def test_a_form_by_keyboard(client):
    chat, message = reply_with(client, FORM)
    kept = lambda: (client.message(chat, message)["form_state"] or {}).get("0.0", {}).get("order", {})  # noqa: E731

    async def story(s: Screen):
        await s.shows("Your name *")
        await inside(s, "[ Order ]")
        await s.press("enter")
        await s.shows("This field is required")  # And it stands there.
        assert s.app.inside.chosen.field == "order.name" and len(s.app.chat.path) == 2
        await s.press("enter")
        await window(s, Line)
        await s.press(*"Ada", "enter")
        await alone(s)
        assert "This field is required" not in s.text()
        await s.until(
            lambda: kept().get("name") == {"value": "Ada", "componentType": "Input"}, "the name on the server"
        )
        await s.press("tab", "enter")
        await window(s, Line)
        await s.press(*"hush", "enter")
        await alone(s)
        await s.shows("••••")
        assert "hush" not in s.text()
        await s.press("tab", "right")
        await s.shows("Small")
        await s.press("enter")
        await window(s, Palette)
        await s.press(*"Lar", "enter")
        await alone(s)
        await s.press("tab", "right", "right")
        await s.until(lambda: kept().get("count", {}).get("value") == [6], "six")
        await s.press("enter")
        await window(s, Line)
        await s.press("end", "ctrl+u", "9", "9", "enter")
        await s.shows("from 1 to 20")
        await s.press("backspace", "enter")
        await alone(s)
        await s.press("tab", "enter")
        await window(s, Line)
        await s.press(*"soon", "enter")
        await s.shows("Write it as 2027-01-31")
        await s.press("end", "ctrl+u", *"2027-02-27", "enter")
        await alone(s)
        await s.press("right", "right")
        await s.shows("2027-03-01")
        await inside(s, "Olives")
        await s.press("space")
        await inside(s, "Anything else?")
        await s.press("enter")
        await window(s, Write)
        await s.press(*"two", "enter", *"lines", "ctrl+s")
        await alone(s)
        await inside(s, "Gift wrap")
        await s.press("space")
        await inside(s, "[ Order ]")
        await s.press("enter")
        await s.until(lambda: len(s.app.chat.path) == 4, "the answer")
        said = s.app.chat.path[2]["parts"][-1]["text"]
        assert (
            said
            == "Order this\n\n- Your name: Ada\n- Secret: hush\n- Size: Large\n- How many: 9\n- When: 1 March 2027\n- Toppings: Ham, Olives\n- A note: two\nlines\n- Extras: Gift wrap, Receipt"
        )
        await s.done()

    play(client, story, size=(120, 60), chat=chat)
    assert "hush" not in json.dumps(client.message(chat, message)["form_state"]) and kept()["size"]["value"] == "l"


def test_a_form_by_mouse_and_from_the_browser(client):
    chat, message = reply_with(client, OPENUI["trip"])
    client.call(
        "PUT",
        f"/api/messages/{message}/form-state",
        {"block": "0.0", "state": {"trip": {"destination": {"value": "Rome", "componentType": "Input"}}}},
    )

    async def story(s: Screen):
        await s.shows("Rome")  # Begun in the browser.
        await s.pilot.click(control(s, "Relaxed"))
        await s.pilot.click(control(s, "Museums"))
        await s.pilot.click(control(s, "Food"))
        await s.pilot.click(control(s, "Food"))
        await s.pilot.click(control(s, "Rome"))
        await window(s, Line)
        await s.press("end", "ctrl+u", *"Oslo", "enter")
        await alone(s)
        # Links are shown before they open, and odd ones never do.
        opened = []
        s.app.open_url = lambda url, **_: opened.append(url)
        await s.pilot.click(control(s, "Odd link"))
        await s.until(lambda: any("not opened" in str(n.message) for n in s.app._notifications), "no")
        await s.pilot.click(control(s, "Travel advice"))
        await window(s, Choose)
        await s.shows("https://example.com/advice")
        await s.press("enter")
        await alone(s)
        assert opened == ["https://example.com/advice"]
        await s.pilot.click(control(s, "Plan it"))
        await s.until(lambda: len(s.app.chat.path) == 4, "the answer")
        assert (
            s.app.chat.path[2]["parts"][-1]["text"]
            == "Plan my trip\n\n- Where to? Oslo\n- Pace: Relaxed\n- Extras: Museums"
        )
        assert not s.app.main.query_one(Box).text
        await s.done()
        # From an older message it says which block it is about.
        await s.pilot.click(control_of(s, message, "Plan it"))
        await s.until(lambda: len(s.app.chat.path) == 6, "the second answer")
        about = next(p["about"] for p in s.app.chat.path[4]["parts"] if p.get("about"))
        assert about["message"] == message and about["card"] == "0.0" and about["title"] == "Plan a trip"

    play(client, story, size=(120, 60), chat=chat)


def control_of(s: Screen, message: str, text: str) -> Control:
    return next(c for v in s.app.visuals(message) for c in v.controls if any(text in line.plain for line in c.draw(80)))


def test_tables_that_can_be_changed_and_long_ones(client):
    chat, message = reply_with(client, TABLE)

    async def story(s: Screen):
        await s.shows("Yeast")
        await inside(s, "Flour")
        await s.press("right", "enter")
        await window(s, Line)
        await s.press("end", "ctrl+u", *"none", "enter")
        await s.shows("Write a number")
        await s.press("end", "ctrl+u", *"15", "enter")
        await alone(s)
        await s.shows("Save the changes to 1 cell")
        await s.press("down", "right", "enter")
        await window(s, Palette)
        await s.press(*"Fine", "enter")
        await alone(s)
        await s.shows("Save the changes to 2 cells")
        await inside(s, "Undo them")
        await s.press("enter")
        await s.until(lambda: "Save the changes" not in s.text() and "15" not in s.text().split("Row")[0], "as before")
        await s.pilot.click(control(s, "Yeast"), offset=(1, 0))
        await window(s, Line)
        await s.press("end", "ctrl+u", *"Salt", "enter")
        await alone(s)
        # The long table opens by itself only as far as ten rows.
        assert "r10" in s.text() and "r11" not in s.text() and "10 of 25 rows" in s.text()
        await inside(s, "10 of 25")
        await s.press("enter")
        await s.shows("r25")
        await inside(s, "Save the changes")
        await s.press("enter")
        await s.until(lambda: len(s.app.chat.path) == 4, "the answer")
        assert (
            s.app.chat.path[2]["parts"][-1]["text"].startswith("Save Changes\n\n- stock: ")
            and "Salt" in s.app.chat.path[2]["parts"][-1]["text"]
        )
        await s.done()

    play(client, story, size=(120, 60), chat=chat)
    assert client.message(chat, message)["form_state"]["0.0"]["stock"]["stock"]["value"][1] == {
        "id": "2",
        "values": ["Salt", 2, "low"],
    }


@pytest.mark.parametrize(
    "name, says",
    [("partial", "was only partly shown"), ("broken", "could not be shown"), ("blank", "could not be shown")],
)
def test_what_does_not_work_is_said_and_can_be_fixed(client, name, says):
    chat, _ = reply_with(client, OPENUI[name])

    async def story(s: Screen):
        await s.shows("could not be shown")
        if name == "blank":
            await s.pilot.pause()
            s.app.action_fix_visual(s.app.chat.path[-1]["id"], "0.0")
        else:
            await s.press("ctrl+x", "tab", "f")
        await s.until(lambda: len(s.app.chat.path) == 4, "the request")
        text = s.app.chat.path[2]["parts"][-1]["text"]
        assert text.startswith(f"Your OpenUI block {says}. The renderer reported:\n- ") and text.endswith(
            "Write the whole block again with this corrected."
        )
        await s.done()

    play(client, story, chat=chat)


def test_side_by_side_and_in_a_small_window(client):
    chat, _ = reply_with(client, OPENUI["nested grid"])

    async def story(s: Screen):
        await s.shows("Two regions")
        await s.until(
            lambda: (
                "North" in s.text()
                and "South" in s.text()
                and any("North" in row and "South" in row for row in s.text().split("\n"))
            ),
            "both on one line",
        )
        await s.pilot.resize_terminal(50, 40)
        await s.until(lambda: s.app.main.query(Beside).first().across == 1, "below each other")
        for width in (34, 20, 100):
            await s.pilot.resize_terminal(width, 30)
            await s.pilot.pause(0.1)
        await s.until(lambda: s.app.main.query(Beside).first().across == 2, "side by side again")

    play(client, story, size=(130, 50), chat=chat)


def test_pictures_of_a_visual_reply(client, tmp_path):
    folder = tmp_path / "drawn here"
    folder.mkdir()
    (folder / "one.png").write_bytes(drawing(300, 200))
    (tmp_path / "outside.png").write_bytes(drawing(300, 200))
    client.call("PATCH", "/api/admin/settings", {"image_folders": [str(folder)]})
    up = client.call(
        "POST", "/api/attachments", {"name": "p.png", "data": base64.b64encode(drawing(200, 300)).decode()}
    )
    chat, message = reply_with(client, "x")
    client.send(chat, "look", attachments=[up])
    media = next(
        p["url"]
        for m in client.call("GET", f"/api/chats/{chat}")["messages"]
        for p in m["parts"]
        if p["type"] == "image"
    )
    gallery = ", ".join(
        json.dumps({"src": src, "alt": alt}).replace('"src"', "src").replace('"alt"', "alt")
        for src, alt in (
            ((folder / "one.png").as_uri(), "First"),
            (media, "Second"),
            ("https://example.com/far.png", "Far away"),
        )
    )
    client.call(
        "PATCH",
        f"/api/messages/{message}",
        {
            "texts": {
                "0": f'```openui-lang\nroot = Card([g, o])\ng = ImageGallery([{gallery}])\no = Image("Not allowed", {json.dumps((tmp_path / "outside.png").as_uri())})\n```'
            }
        },
    )

    async def story(s: Screen):
        await s.shows("First, Second")
        await s.shows("Far away  from example.com, open it in the browser")
        s.app.go_inside(message)
        await s.until(lambda: s.app.inside, "being inside")
        await s.until(lambda: sum(bool(p.last) for p in s.app.inside.query(Picture)) >= 2, "the pictures")
        await inside(s, "First, Second")
        await s.press("enter")
        await window(s, Viewer)
        await s.shows("1 of 2")
        await s.shows("300 × 200")
        await s.press("right")
        await s.shows("200 × 300")
        await s.press("escape")
        await alone(s)
        first = s.app.inside.query(Picture).first()
        await s.pilot.click(first, offset=(2, 1))
        await window(s, Viewer)
        await s.press("escape")
        await alone(s)
        # One outside the folders is refused by the server, and that is said in its place.
        last = s.app.inside.query(Picture).last()
        assert last.shown.url.endswith("outside.png")
        await s.until(
            lambda: "not in a folder" in s.text() or "not there" in s.text() or "not be" in s.text(), "the refusal"
        )

    play(client, story, size=(120, 70), chat=chat)


def test_as_one_line_when_that_is_wanted(client):
    chat, _ = reply_with(client, OPENUI["laptops"])

    async def story(s: Screen):
        await s.shows("Three laptops")
        s.app.change_look()
        await s.pilot.pause()
        s.app.screen._set("visuals", "line")
        await s.press("escape")
        await s.shows("▦ Visual reply")
        assert not s.app.main.query(Visual)

    play(client, story, chat=chat)


def test_every_sample_can_be_drawn_and_walked_through(client):
    guides = json.loads((Path(__file__).parents[1] / "server/prompts/openui-guides.json").read_text("utf-8"))
    from .test_tui_openui import samples

    found = samples()
    assert guides
    chat, message = reply_with(client, "\n\n".join(f"```openui-lang\n{code}\n```" for code in found))

    async def story(s: Screen):
        await s.until(
            lambda: (
                len(there := list(s.app.main.query(Visual))) == len(found) and all(v.read_ is not None for v in there)
            ),
            "all of them",
        )
        assert not [p for v in s.app.main.query(Visual) for p in v.problems]
        all_ = sum(len(v.controls) for v in s.app.visuals())
        await s.press("ctrl+x", "tab")
        await s.until(lambda: s.app.inside, "being inside")
        for _ in range(all_):
            assert s.app.inside.chosen
            s.app.visual_commands(s.app.inside, s.app.inside.chosen)
            s.app.inside_hint()
            await s.press("right")
            await s.press("tab")
        # All kinds of parts are known. What is not says at least what it is.
        assert not [
            w
            for v in s.app.main.query(Visual)
            for w in v.query("*")
            if type(w).__name__ == "Static" and str(w.render()) in ("Card", "Table")
        ]

    play(client, story, size=(120, 50), chat=chat)
