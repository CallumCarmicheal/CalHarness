"""The reader of visual replies in the terminal, and its charts and tables, without a screen.

Against the real reader of the page it was tried with thousands of blocks, good and spoilt. Here it is held to the same list of parts and the same samples."""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

import pytest

from tui import charts, openui
from tui.openui import LATER, Node, read, split
from tui.visual import chart_table, table_of, texts

from .fake_lmstudio import OPENUI

ROOT = Path(__file__).parents[1]
PROMPTS = ROOT / "server/prompts"
INK = charts.Ink(["red", "blue", "green"])


def blocks(text: str) -> list[str]:
    return [p.text for p in split(text) if p.kind == "visual"]


def samples() -> list[str]:
    """What the prompts show the models."""
    guides = [one["text"] for one in json.loads((PROMPTS / "openui-guides.json").read_text("utf-8"))]
    return [
        b
        for t in [
            (PROMPTS / "openui-compact.txt").read_text("utf-8"),
            (PROMPTS / "openui-full.txt").read_text("utf-8"),
            *guides,
        ]
        for b in re.findall(r"^root = .*?(?=\n\n|\n```|\Z)", t, re.M | re.S)
    ]


def names(value) -> list[str]:
    return [n.name for n in openui.every(value)]


def test_the_parts_are_those_of_the_page():
    page = json.loads((PROMPTS / "openui-components.json").read_text("utf-8"))
    assert set(openui.PARTS) == set(page)
    for name, params in openui.PARTS.items():
        assert [p.name for p in params] == page[name]["params"], name
        assert (
            {p.name for p in params if p.needed and p.usual is None}
            <= set(page[name]["required"])
            <= {p.name for p in params if p.needed}
        ), name


def test_the_samples_of_the_prompts_have_no_problems():
    found = samples()
    assert len(found) > 5
    for code in found:
        reply = read(code)
        assert reply.root and reply.root.name == "Card" and not reply.said, (code, reply.said)
    for name in ("laptops", "trip", "charts", "nested grid", "two languages", "bare", "mislabelled"):
        (code,) = blocks(OPENUI[name])
        assert read(code).root and not read(code).said, name


def test_values_and_names():
    r = read(
        'root = Card([a, a, b])\na = TextContent("x \\"y\\" \\u00e9", "small")  # a note\nb = Slider(\'n\', "continuous", -5, 1e3, .5, [2])\n'
    )
    a, again, b = r.root.get("children")
    assert a is again and a.props == {"text": 'x "y" é', "size": "small"}
    assert b.get("min") == -5 and b.get("max") == 1000 and b.get("name") == "n"
    code = read("root = Card([c])\nc = CodeBlock(\"py\", '''\ndef f():\n    return \"a\" # kept\n''')")
    assert code.root.get("children")[0].get("codeString") == 'def f():\n    return "a" # kept'
    icon = read('root = Card([SnippetCardBlock([SnippetCardItem("1", IconText("star", "neutral", "m", "Name"))])])')
    assert not icon.said and "Icon" in names(icon.root)


@pytest.mark.parametrize(
    "code, says",
    [
        ('root = Card([a, b])\na = TextContent("ok")', '"b" is used but never defined.'),
        ('root = Card([Bogus("x")])', 'Unknown component "Bogus"'),
        ("root = Card([Table()])", 'missing required field "/columns"'),
        ("root = Card([TextContent(5)])", 'field "/text" expects string but got number'),
        ('root = Card([Callout("loud", "a", "b")])', "expects one of"),
        ('x = TextContent("a")', "No root statement"),
        ('root = "text"', "root does not evaluate to a component"),
        ("$n = 1\nroot = Card([TextContent($n)])", "which only the page in a browser can work out"),
        ('q = Query("tool", {})\nroot = Card([Table(q)])', "which only the page in a browser can work out"),
        ('root = Card([TextContent("a" + "b")])', "which only the page in a browser can work out"),
        ("root = Card([" * 200, "nested too deeply"),
        (
            "root = Card([a, a, a, a])\n"
            + "\n".join(f"{c} = Grid([[{d}], [{d}], [{d}], [{d}]])" for c, d in zip("abcdefghij", "bcdefghijk"))
            + '\nk = TextContent("x")',
            "too many parts",
        ),
        ("root = Card([" + '"a", ' * 100_000, "too long"),
    ],
)
def test_problems_are_said(code, says):
    assert any(says in p for p in read(code).said), read(code).said


def test_nothing_that_is_there_is_lost_beside_a_problem():
    r = read(blocks(OPENUI["partial"])[0])
    assert texts(r.root) == ["This part is fine."] and len(r.said) == 2


def test_half_written():
    code = blocks(OPENUI["laptops"])[0]
    for end in range(0, len(code), 7):
        assert not read(code[:end], done=False).problems
    assert names(read(code[: code.index('"Weight"')], done=False).root) == ["Card", "CardHeader", "Table", "Col", "Col"]


def test_spoilt_blocks_never_stop_it():
    dice, found = random.Random(5), [*samples(), *(b for t in OPENUI.values() for b in blocks(t))]
    for _ in range(1500):
        code = dice.choice(found)
        for _ in range(3):
            at = dice.randrange(len(code) + 1)
            code = (
                code[:at]
                + dice.choice(
                    [
                        "",
                        "(",
                        ")",
                        "[",
                        "]",
                        "{",
                        "}",
                        '"',
                        "'",
                        ",",
                        "\n",
                        "\\",
                        "=",
                        "null",
                        "@x(",
                        "$y",
                        "?",
                        "\ud800",
                        "\x1b[2J",
                    ]
                )
                + code[at + dice.randrange(6) :]
            )
        reply = read(code)
        said = "".join(texts(reply.root))
        assert "\x1b" not in said and (reply.root or reply.said)


def test_where_the_blocks_are():
    def got(t):
        return [(p.kind, p.at) for p in split(t)]

    assert got(OPENUI["laptops"]) == [("text", 0), ("visual", 1), ("text", 2)]
    assert got(OPENUI["bare"]) == [("visual", 0)] and "visual" in [k for k, _ in got(OPENUI["mislabelled"])]
    # Live HTML counts as a piece, as on the page.
    assert got("a\n```html-live\n<b>\n```\n```openui\nroot = Card([])\n```") == [
        ("text", 0),
        ("live", 1),
        ("visual", 2),
    ]
    assert got("```own-text:a:b\nx\n```openui\nroot = Card([])\n```\n```\nafter") == [("text", 0)]
    assert got("```python\nprint(1)\n```") == [("text", 0)] and got("") == []
    assert not split("```openui\nroot = Card([")[0].closed


def test_forms_as_words():
    root = read(blocks(OPENUI["trip"])[0]).root
    called = openui.labels(root)
    state = {
        "destination": {"value": "Rome"},
        "pace": {"value": "relaxed"},
        "extras": {"value": {"museums": True, "food": False}},
        "empty": {"value": ""},
    }
    assert openui.describe(state, called) == "- Where to? Rome\n- Pace: Relaxed\n- Extras: Museums"
    there = openui.moment(openui.day("2027-01-31"))
    assert openui.day(there).isoformat() == "2027-01-31"
    assert (
        openui.describe({"when": {"value": {"from": there, "to": there}}}, called)
        == "- when: 31 January 2027 to 31 January 2027"
    )


@pytest.mark.parametrize(
    "value, rules, says",
    [
        ("", {"required": True}, "This field is required"),
        ({"a": False}, {"required": True}, "At least one option is required"),
        ("x", {"required": True}, ""),
        ("", {"email": True, "min": 3}, ""),
        ("a@b", {"email": True}, "Please enter a valid email"),
        ("a@b.c", {"email": True}, ""),
        ("nope", {"url": True}, "Please enter a valid URL"),
        ("x", {"numeric": True}, "Must be a number"),
        ("2", {"min": 3}, "Must be at least 3"),
        ([12], {"max": 10}, "Must be no more than 10"),
        ("ab", {"minLength": 3}, "Must be at least 3 characters"),
        ("abcd", {"maxLength": 3}, "Must be no more than 3 characters"),
        ("a" * 40, {"pattern": "(a+)+$b"}, ""),
    ],
)
def test_rules_of_fields(value, rules, says):
    assert openui.wrong(value, rules) == says


def test_pictures_only_from_the_server():
    ours = "/api/media/" + "a" * 32 + ".png"
    assert openui.picture(ours) == ours
    assert (
        openui.picture("C:\\My pictures\\a b.png")
        == openui.picture("file:///C:/My%20pictures/a%20b.png").replace("%2F", "%5C")
        == "/api/local-image?path=C%3A%5CMy%20pictures%5Ca%20b.png"
    )
    assert all(
        openui.picture(x) == ""
        for x in (
            "https://example.com/a.png",
            "//example.com" + ours,
            "/api/chats",
            "/api/media/../chats",
            "data:image/png;base64,x",
            None,
            5,
        )
    )


def test_no_line_is_wider_than_there_is_room():
    labels, series = (
        ["January", "Feb", "Mar", "Apr"],
        [("North", [12.0, 18.0, None, 4.5]), ("South and the islands", [7.0, 11.0, 15.0, 3.0])],
    )
    below = [("Change", [3.0, -5.0, 0.0, 2.5])]
    table = charts.Table(
        ["Model", "Price", "What it is good for"],
        [
            ["Alpha", "$999", "Light, with a long battery life"],
            ["漢字かな", "$1,249", "Averyveryverylongwordwithoutanyroom"],
        ],
        [False, True, False],
    )
    for fine in (True, False):
        ink = charts.Ink(INK.colours, fine)
        for width in range(24, 130, 5):
            for name, lines in {
                "standing": charts.standing(labels, series, width, 8, ink, about=("Month", "Units")),
                "stacked": charts.standing(labels, series, width, 8, ink, True),
                "lying": charts.lying(labels, series, width, ink),
                "below": charts.standing(labels, below, width, 8, ink),
                "lines": charts.lines(labels, series, width, 8, ink),
                "area": charts.lines(labels, below, width, 8, ink, area=True),
                "steps": charts.lines(labels, series, width, 8, ink, steps=True),
                "points": charts.points([("a", [(1, 2), (3, -8)]), ("b", [(5.5, 1)])], width, 8, ink),
                "shares": charts.shares(labels, [1.0, 2.0, None, 400.0], width, ink),
                "one": charts.shares(labels, [1.0, 2.0, 3.0, 4.0], width, ink, True),
                "table": charts.table(table, width, ink),
            }.items():
                assert lines and max(line.cell_length for line in lines) <= width, (name, width, fine)
                assert fine or not re.search("[█▁-▉⠀-⣿●■─│]", "".join(line.plain for line in lines)), name
    assert (
        charts.standing([], [], 80, 8, INK) == []
        and charts.lines(["a"], [("x", [0.0])], 80, 8, INK)
        and charts.shares(["a"], [0.0], 80, INK)
    )


@pytest.mark.parametrize("written, means", json.loads((ROOT / "tests/openui_strings.json").read_text("utf-8")))
def test_strings_that_are_not_quite_right(written, means):
    """The same cases as in text.test.ts of the page."""
    assert read(f"root = Card([t])\nt = TextContent({written}").root.get("children")[0].get("text") == means


def test_the_numbers_behind_tables_and_charts():
    r = read(blocks(OPENUI["laptops"])[0]).root
    t = table_of(next(n for n in openui.every(r) if n.name == "Table"))
    assert (
        t.columns == ["Model", "Price", "Weight"]
        and t.rows[1] == ["Beta", "$1,249", "1.4 kg"]
        and t.numeric == [False, True, True]
    )
    bars = next(n for n in openui.every(read(blocks(OPENUI["charts"])[0]).root) if n.name == "BarChart")
    t = chart_table(bars)
    assert [t.columns, *t.rows][:2] == [["Month", "North", "South"], ["Jan", "12", "7"]]
    assert openui.as_csv([["a,b", 'c"d', "e"], ["1", "2", "3"]]) == '"a,b","c""d",e\r\n1,2,3'
    assert LATER is not None and Node("Text", {}).get("value") is None


def test_a_name_with_a_hyphen_is_one_name():
    reply = openui.read('root = Card([solo-bed])\nsolo-bed = TextContent("solo-bed")')
    assert reply.root and not reply.problems
    assert openui._plain_names('a-b = 1\nc = a-b + d-e + "a-b"') == 'a_b = 1\nc = a_b + d-e + "a-b"'
